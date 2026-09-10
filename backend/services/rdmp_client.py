import copy
import json
import threading
import time
from typing import Any, Optional

import requests


class RdmpApiError(Exception):
    def __init__(self, message: str, status_code: int = 0, payload: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


class RdmpAuthenticationError(RdmpApiError):
    """RDMP 登录态失效，继续逐条试运行没有意义。"""


class RdmpClient:
    VISIT_NODE_TYPE = 2
    ITEM_NODE_TYPE = 6
    FORM_NODE_TYPE = 3
    RULE_SCENE = 'LOGIC_CHECK'

    def __init__(self, base_url: str, token: str, timeout: int = 60):
        self.base_url = base_url.rstrip('/')
        self.token = token.strip()
        self.timeout = timeout
        self._ctx_counter = 0
        self._ctx_lock = threading.Lock()
        self._object_cache: dict[str, dict] = {}
        self._object_cache_lock = threading.RLock()

    def _headers(self) -> dict:
        headers = {'Content-Type': 'application/json'}
        if self.token:
            headers['token'] = self.token
        return headers

    def _url(self, path: str) -> str:
        if not path.startswith('/'):
            path = '/' + path
        if path.startswith('/api/'):
            return f'{self.base_url}{path}'
        return f'{self.base_url}/api{path}'

    @staticmethod
    def _is_auth_error(data: dict) -> bool:
        """兼容 RDMP 用 HTTP 200 返回“用户未登录”的业务鉴权错误。"""
        message = str(data.get('message') or data.get('msg') or '').lower()
        return any(marker in message for marker in (
            '用户未登录', '未登录', '登录失效', '登录已超时', '登录超时',
            'token失效', 'token 失效',
            'not login', 'not logged in', 'token expired',
        ))

    def _request(self, method: str, path: str, **kwargs) -> dict:
        try:
            resp = requests.request(
                method,
                self._url(path),
                headers=self._headers(),
                timeout=self.timeout,
                **kwargs,
            )
        except requests.RequestException as exc:
            raise RdmpApiError(f'RDMP 网络请求失败: {exc}', 0) from exc
        try:
            data = resp.json()
        except Exception as exc:
            raise RdmpApiError(
                f'RDMP 响应非 JSON: HTTP {resp.status_code}',
                resp.status_code,
            ) from exc

        if resp.status_code in (401, 403) or self._is_auth_error(data):
            # Token 过期，尝试自动重新登录
            if not self._try_renew_token():
                raise RdmpAuthenticationError('RDMP 登录已失效，请重新获取 Token 后再试运行', resp.status_code, data)
            try:
                resp = requests.request(
                    method,
                    self._url(path),
                    headers=self._headers(),
                    timeout=self.timeout,
                    **kwargs,
                )
            except requests.RequestException as exc:
                raise RdmpApiError(f'RDMP 网络请求失败: {exc}', 0) from exc
            try:
                data = resp.json()
            except Exception as exc:
                raise RdmpApiError(
                    f'RDMP 响应非 JSON: HTTP {resp.status_code}',
                    resp.status_code,
                ) from exc
            if resp.status_code in (401, 403) or self._is_auth_error(data):
                raise RdmpAuthenticationError('RDMP 登录已失效，请重新获取 Token 后再试运行', resp.status_code, data)

        if resp.status_code >= 400:
            raise RdmpApiError(
                data.get('message') or data.get('msg') or f'HTTP {resp.status_code}',
                resp.status_code,
                data,
            )
        if data.get('code') not in (0, None):
            raise RdmpApiError(
                data.get('message') or data.get('msg') or 'RDMP 业务错误',
                resp.status_code,
                data,
            )
        return data

    def _try_renew_token(self) -> bool:
        """Token 过期时自动重新登录，返回是否成功续期。"""
        try:
            from models.account_config_store import load_account_config, update_token
            from services.rdmp_login import iter_rdmp_login, RdmpLoginError
            from models.llm_config_store import get_enabled_llm_config

            cfg = load_account_config()
            # 用户可能在任务启动后刚刚于系统设置重新登录。优先复用新保存的
            # Token，避免旧的长任务继续拿着过期 Token 做无效请求。
            latest_token = (cfg.get('token') or '').strip()
            if latest_token and latest_token != self.token:
                self.token = latest_token
                print('[info] 已切换为系统设置中最新的 RDMP Token')
                return True
            username = (cfg.get('username') or '').strip()
            password = cfg.get('password') or ''
            llm_id = (cfg.get('captcha_llm_config_id') or '').strip()
            llm_config = get_enabled_llm_config(llm_id)

            if not username or not password or not llm_config:
                print('[warn] Token 过期但缺少自动登录凭据')
                return False

            new_token = ''
            for event in iter_rdmp_login(
                base_url=self.base_url,
                username=username,
                password=password,
                llm_config=llm_config,
            ):
                if event.get('token'):
                    new_token = event['token']

            if new_token:
                self.token = new_token
                update_token(new_token)
                print('[info] Token 已自动续期')
                return True
            return False
        except Exception as exc:
            print(f'[warn] Token 自动续期失败: {exc}')
            return False

    def search_objects(
        self,
        *,
        snapshot_id: int,
        version_id: int,
        content: str = '',
        node_type: int = ITEM_NODE_TYPE,
        object_type: int = 1,
        cur_selector: Optional[dict] = None,
        target_selector: Optional[dict] = None,
        visit_event_id: Optional[int] = None,
    ) -> dict:
        payload = {
            'snapshotId': snapshot_id,
            'versionId': version_id,
            'ruleScene': self.RULE_SCENE,
            'objectType': object_type,
            'objectSelectorScene': 0,
            'content': content or '',
            'nodeType': node_type,
        }
        if cur_selector:
            payload['curSelector'] = cur_selector
        if target_selector:
            payload['targetSelector'] = target_selector
        if visit_event_id:
            payload['visitEventId'] = visit_event_id

        # 同一次试运行内，很多规则会反复解析同一个字段/表单。缓存 RDMP 原始
        # 查询结果可避免数百次重复网络调用；返回副本，防止解析器修改共享数据。
        cache_key = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
        with self._object_cache_lock:
            cached = self._object_cache.get(cache_key)
            if cached is not None:
                return copy.deepcopy(cached)

        response = self._request('POST', '/objectselector/promptlistinver', json=payload)
        with self._object_cache_lock:
            # 为防止异常 DVP 产生无界缓存，保留当前运行中最近 2,000 个查询即可。
            if len(self._object_cache) >= 2000:
                self._object_cache.pop(next(iter(self._object_cache)))
            self._object_cache[cache_key] = copy.deepcopy(response)
        return response

    def grammar_check(self, detail: dict) -> dict:
        return self._request('POST', '/rule/grammarCheck', json=detail)

    def create_rule(self, rule: dict) -> dict:
        return self._request('POST', '/rule/createRule', json=rule)

    def generate_rule_oid(self) -> str:
        data = self._request('GET', '/rule/generate/oid')
        return data.get('data') or f'DVP_{int(time.time())}'

    def next_context_key(self) -> str:
        with self._ctx_lock:
            self._ctx_counter += 1
            return f'var{int(time.time() * 1000)}{self._ctx_counter}'

    @staticmethod
    def flatten_items(search_resp: dict) -> list[dict]:
        items = []
        for group in search_resp.get('data', {}).get('itemList') or []:
            for item in group.get('list') or []:
                items.append(item)
        return items

    def list_crf_projects(self, project_flag: str = '') -> list:
        params = {'projectFlag': project_flag} if project_flag else None
        data = self._request('GET', '/project/crfProjectList', params=params)
        return data.get('data') or []

    def get_project_basic(self, project_id: int) -> dict:
        data = self._request('GET', f'/project/getProjectBasicById/{project_id}')
        return data.get('data') or data

    def list_versions(self, project_id: int, page_no: int = 1, page_size: int = 50) -> dict:
        return self._request('POST', '/ver/manage/list', json={
            'pageNo': page_no,
            'pageSize': page_size,
            'param': {'projectId': project_id},
        })

    def get_version_detail(self, version_id: int) -> dict:
        data = self._request('GET', '/ver/manage/detail', params={'versionId': version_id})
        return data.get('data') or data

    def list_snapshots(self, version_id: int, snapshot_name: str = '') -> list:
        data = self._request('POST', '/ver/crfconstruct/snapshotlist', json={
            'versionId': version_id,
            'snapshotName': snapshot_name or '',
        })
        return data.get('data') or []

    def list_visits(self, *, project_id: int, version_id: int, snapshot_id: int) -> dict:
        return self._request('GET', '/visit/list', params={
            'projectId': project_id,
            'versionId': version_id,
            'snapshotId': snapshot_id,
        })

    def list_forms(
        self,
        *,
        project_id: int,
        version_id: int,
        snapshot_id: int,
        page_no: int = 1,
        page_size: int = 100,
    ) -> dict:
        return self._request('POST', '/formProject/formList', json={
            'pageNo': page_no,
            'pageSize': page_size,
            'param': {
                'projectId': project_id,
                'versionId': version_id,
                'snapshotId': snapshot_id,
            },
        })

    def list_form_groups(
        self,
        *,
        project_id: int,
        version_id: int,
        snapshot_id: int,
        form_id: int,
        page_no: int = 1,
        page_size: int = 200,
    ) -> dict:
        return self._request('POST', '/formProject/formGroupList', json={
            'pageNo': page_no,
            'pageSize': page_size,
            'param': {
                'projectId': project_id,
                'versionId': version_id,
                'snapshotId': snapshot_id,
                'formId': form_id,
            },
        })

    def list_form_items(
        self,
        *,
        project_id: int,
        version_id: int,
        snapshot_id: int,
        form_id: int,
        page_no: int = 1,
        page_size: int = 500,
    ) -> dict:
        return self._request('POST', '/formProject/formItemList', json={
            'pageNo': page_no,
            'pageSize': page_size,
            'param': {
                'projectId': project_id,
                'versionId': version_id,
                'snapshotId': snapshot_id,
                'formId': form_id,
            },
        })

    def list_rules(
        self,
        *,
        project_id: int,
        snapshot_id: int,
        page_no: int = 1,
        page_size: int = 100,
    ) -> dict:
        return self._request('POST', '/rule/ruleList', json={
            'pageNo': page_no,
            'pageSize': page_size,
            'param': {
                'projectId': project_id,
                'snapshotId': snapshot_id,
            },
        })

    def get_rule_detail(self, rule_id: int) -> dict:
        data = self._request('GET', f'/rule/detail/{rule_id}')
        return data.get('data') or data

    def get_func_and_variable(self) -> dict:
        return self._request('GET', '/ruleEngine/funcAndVariable')

    def get_symbol(self) -> dict:
        return self._request('GET', '/ruleEngine/symbol')
