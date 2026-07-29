import time
from typing import Any, Optional

import requests


class RdmpApiError(Exception):
    def __init__(self, message: str, status_code: int = 0, payload: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


class RdmpClient:
    ITEM_NODE_TYPE = 6
    FORM_NODE_TYPE = 3
    RULE_SCENE = 'LOGIC_CHECK'

    def __init__(self, base_url: str, token: str, timeout: int = 60):
        self.base_url = base_url.rstrip('/')
        self.token = token.strip()
        self.timeout = timeout
        self._ctx_counter = 0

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

    def _request(self, method: str, path: str, **kwargs) -> dict:
        resp = requests.request(
            method,
            self._url(path),
            headers=self._headers(),
            timeout=self.timeout,
            **kwargs,
        )
        try:
            data = resp.json()
        except Exception as exc:
            raise RdmpApiError(
                f'RDMP 响应非 JSON: HTTP {resp.status_code}',
                resp.status_code,
            ) from exc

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
        return self._request('POST', '/objectselector/promptlistinver', json=payload)

    def grammar_check(self, detail: dict) -> dict:
        return self._request('POST', '/rule/grammarCheck', json=detail)

    def create_rule(self, rule: dict) -> dict:
        return self._request('POST', '/rule/createRule', json=rule)

    def generate_rule_oid(self) -> str:
        data = self._request('GET', '/rule/generate/oid')
        return data.get('data') or f'DVP_{int(time.time())}'

    def next_context_key(self) -> str:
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
