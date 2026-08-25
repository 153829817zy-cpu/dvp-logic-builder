"""按本地项目映射拉取 RDMP 已建规则，并保存到 MongoDB。"""

from models.account_config_store import get_effective_rdmp_base_url, get_effective_rdmp_token
from models.rdmp_rule_cache_store import save_rule_refresh
from services.rdmp_client import RdmpClient
from services.rdmp_id_utils import as_rdmp_id
from services.rdmp_rule_detail_parser import parse_rule_detail
from services.rdmp_sync import RdmpProjectSync, _paginate_all


def refresh_project_rule_cache(project: dict, manifest: dict) -> dict:
    rdmp = manifest.get('rdmp') or {}
    token = (get_effective_rdmp_token() or rdmp.get('token') or '').strip()
    base_url = (rdmp.get('base_url') or get_effective_rdmp_base_url()).strip()
    project_id = as_rdmp_id(rdmp.get('project_id') or project.get('rdmp_project_id'))
    if not token:
        raise ValueError('缺少 RDMP Token，请先在系统设置中获取')
    if project_id is None:
        raise ValueError('项目未配置有效 RDMP 项目 ID')

    resolver = RdmpProjectSync(base_url, token)
    version_id, snapshot_id, _ = resolver.resolve_context(
        project_id, rdmp.get('version_id'), rdmp.get('snapshot_id'),
    )
    client = RdmpClient(base_url, token)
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
        project['id'], project_id, version_id, snapshot_id, rows, errors,
    )
