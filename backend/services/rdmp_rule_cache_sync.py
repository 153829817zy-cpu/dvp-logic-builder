"""拉取 RDMP 已建规则，并保存到 MongoDB。"""

from datetime import datetime
from threading import Lock, Thread

from models.account_config_store import get_effective_rdmp_base_url, get_effective_rdmp_token
from models.rdmp_rule_cache_store import save_rule_refresh
from models.rdmp_rule_cache import RdmpRuleProfileSyncState
from services.rdmp_client import RdmpClient
from services.rdmp_id_utils import as_rdmp_id
from services.rdmp_rule_detail_parser import parse_rule_detail
from services.rdmp_sync import RdmpProjectSync, _paginate_all


_ACCOUNT_SYNC_LOCK = Lock()
_account_sync_running = False


def _project_metadata(project: dict) -> tuple[str, str]:
    return (
        str(project.get('projectName') or project.get('name') or project.get('project_name') or ''),
        str(project.get('projectCode') or project.get('projectNo') or project.get('code') or project.get('project_code') or ''),
    )


def _refresh_rule_cache(*, client: RdmpClient, resolver: RdmpProjectSync, local_project_id: str, project_id: int, project_name='', project_code='', version_id=None, snapshot_id=None) -> dict:
    """同步单个 RDMP 项目的规则列表和详情；local_project_id 可为本地项目或账号命名空间。"""
    # 规则画像统一只读取每个项目最后一个已发布/已部署快照；构建 DVP 的工作快照
    # 不受此处影响，仍由其调用方使用默认 workspace 策略。
    version_id, snapshot_id, _ = resolver.resolve_context(
        project_id, version_id, snapshot_id, snapshot_policy='published',
    )
    rules = _paginate_all(
        lambda page, size: client.list_rules(
            project_id=project_id, snapshot_id=snapshot_id, page_no=page, page_size=size,
        ),
        lambda data: data.get('results') or [],
    )

    rows, errors = [], []
    for rule in rules:
        rule_id = as_rdmp_id(rule.get('id') or rule.get('ruleId'))
        if rule_id is None:
            errors.append({'id': rule.get('id') or rule.get('ruleId'), 'error': '规则列表未返回有效规则 ID'})
            continue
        try:
            detail = client.get_rule_detail(rule_id)
            if not isinstance(detail, dict):
                raise ValueError('规则详情格式无效')
            detail.setdefault('_list_rule_id', str(rule_id))
            rows.append({
                'rule_id': str(rule_id),
                'rule_oid': rule.get('oid') or rule.get('ruleOid') or detail.get('oid') or detail.get('ruleOid'),
                'rule_name': rule.get('name') or rule.get('ruleName') or detail.get('name') or detail.get('ruleName'),
                'list_data': rule,
                'detail_data': detail,
                'parsed_content': parse_rule_detail(detail),
            })
        except Exception as exc:
            errors.append({'id': str(rule_id), 'error': str(exc)})
    return save_rule_refresh(
        local_project_id, project_id, version_id, snapshot_id, rows, errors,
        project_name=project_name, project_code=project_code,
    )


def refresh_project_rule_cache(project: dict, manifest: dict) -> dict:
    rdmp = manifest.get('rdmp') or {}
    token = (get_effective_rdmp_token() or rdmp.get('token') or '').strip()
    base_url = (rdmp.get('base_url') or get_effective_rdmp_base_url()).strip()
    project_id = as_rdmp_id(rdmp.get('project_id') or project.get('rdmp_project_id'))
    if not token:
        raise ValueError('缺少 RDMP Token，请先在系统设置中获取')
    if project_id is None:
        raise ValueError('项目未配置有效 RDMP 项目 ID')

    client = RdmpClient(base_url, token)
    return _refresh_rule_cache(
        client=client, resolver=RdmpProjectSync(base_url, token), local_project_id=project['id'], project_id=project_id,
        version_id=rdmp.get('version_id'), snapshot_id=rdmp.get('snapshot_id'),
        project_name=project.get('name') or '', project_code=project.get('code') or '',
    )


def _serialize_account_sync(state):
    return {
        'status': state.status or 'idle', 'total_projects': state.total_projects or 0,
        'completed_projects': state.completed_projects or 0, 'synced_projects': state.synced_projects or 0,
        'failed_projects': state.failed_projects or 0, 'synced_rules': state.synced_rules or 0,
        'current_project_id': state.current_project_id or '', 'current_project_name': state.current_project_name or '',
        'started_at': state.started_at.isoformat() + 'Z' if state.started_at else None,
        'finished_at': state.finished_at.isoformat() + 'Z' if state.finished_at else None,
        'last_error': state.last_error or '',
    }


def get_account_rule_profile_sync_state():
    state = RdmpRuleProfileSyncState.objects(scope='current_account').first()
    if state and state.status == 'running' and not _account_sync_running:
        # 服务进程重启后后台线程不会恢复，避免前端永久显示“同步中”。
        state.update(set__status='failed', set__last_error='同步服务已重启，请重新开始同步', set__finished_at=datetime.utcnow(), set__updated_at=datetime.utcnow())
        state.reload()
    return _serialize_account_sync(state) if state else _serialize_account_sync(RdmpRuleProfileSyncState())


def start_account_rule_profile_sync():
    """异步同步当前账号可访问的所有项目；只启动任务，不阻塞 HTTP 请求。"""
    global _account_sync_running
    token = (get_effective_rdmp_token() or '').strip()
    base_url = get_effective_rdmp_base_url().strip()
    if not token:
        raise ValueError('缺少 RDMP Token，请先在系统设置中重新登录')
    with _ACCOUNT_SYNC_LOCK:
        if _account_sync_running:
            return get_account_rule_profile_sync_state()
        now = datetime.utcnow()
        state = RdmpRuleProfileSyncState.objects(scope='current_account').modify(
            upsert=True, new=True, set__status='running', set__total_projects=0, set__completed_projects=0,
            set__synced_projects=0, set__failed_projects=0, set__synced_rules=0, set__current_project_id='',
            set__current_project_name='', set__started_at=now, set__finished_at=None, set__last_error='',
            set__updated_at=now, set_on_insert__scope='current_account',
        )
        _account_sync_running = True
        Thread(target=_run_account_rule_profile_sync, args=(base_url, token), daemon=True).start()
        return _serialize_account_sync(state)


def _run_account_rule_profile_sync(base_url: str, token: str):
    global _account_sync_running
    try:
        client = RdmpClient(base_url, token)
        resolver = RdmpProjectSync(base_url, token)
        projects = client.list_crf_projects()
        valid_projects = [item for item in projects if as_rdmp_id(item.get('id') or item.get('projectId')) is not None]
        RdmpRuleProfileSyncState.objects(scope='current_account').update_one(
            set__total_projects=len(valid_projects), set__updated_at=datetime.utcnow(),
        )
        for item in valid_projects:
            project_id = as_rdmp_id(item.get('id') or item.get('projectId'))
            project_name, project_code = _project_metadata(item)
            RdmpRuleProfileSyncState.objects(scope='current_account').update_one(
                set__current_project_id=str(project_id), set__current_project_name=project_name,
                set__updated_at=datetime.utcnow(),
            )
            try:
                result = _refresh_rule_cache(
                    client=client, resolver=resolver, local_project_id=f'account:{project_id}', project_id=project_id,
                    project_name=project_name, project_code=project_code,
                )
                if result.get('failed_count'):
                    raise ValueError(result.get('last_error') or '规则详情拉取不完整')
                RdmpRuleProfileSyncState.objects(scope='current_account').update_one(
                    inc__completed_projects=1, inc__synced_projects=1, inc__synced_rules=result.get('detail_count', 0),
                    set__updated_at=datetime.utcnow(),
                )
            except Exception as exc:
                RdmpRuleProfileSyncState.objects(scope='current_account').update_one(
                    inc__completed_projects=1, inc__failed_projects=1, set__last_error=f'项目 {project_id}: {exc}',
                    set__updated_at=datetime.utcnow(),
                )
        RdmpRuleProfileSyncState.objects(scope='current_account').update_one(
            set__status='completed', set__current_project_id='', set__current_project_name='',
            set__finished_at=datetime.utcnow(), set__updated_at=datetime.utcnow(),
        )
    except Exception as exc:
        RdmpRuleProfileSyncState.objects(scope='current_account').update_one(
            set__status='failed', set__last_error=str(exc), set__finished_at=datetime.utcnow(), set__updated_at=datetime.utcnow(),
        )
    finally:
        with _ACCOUNT_SYNC_LOCK:
            _account_sync_running = False
