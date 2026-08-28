"""已缓存 RDMP 规则的逆向构建预检；只执行解析与 grammarCheck，不创建规则。"""

from models.account_config_store import get_effective_rdmp_base_url, get_effective_rdmp_token
from services.object_resolver import build_visit_map
from services.rdmp_client import RdmpClient
from services.rdmp_id_utils import as_rdmp_id
from services.rdmp_sync import RdmpProjectSync
from services.rule_ast_binding import build_current_project_bindings
from services.rule_ast_compiler import compile_supported_logic_check


def preview_supported_rule(project: dict, manifest: dict, parsed_content: dict) -> dict:
    """把一条缓存规则编译到项目当前快照，再调用 RDMP grammarCheck 验证。

    返回的 detail 只用于给界面展示编译结果；本函数没有 createRule 调用。
    """
    ast = (parsed_content or {}).get('ast') or {}
    rdmp = manifest.get('rdmp') or {}
    token = (get_effective_rdmp_token() or rdmp.get('token') or '').strip()
    base_url = (rdmp.get('base_url') or get_effective_rdmp_base_url()).strip()
    project_id = as_rdmp_id(rdmp.get('project_id') or project.get('rdmp_project_id'))
    if not token:
        raise ValueError('缺少 RDMP Token，请先在系统设置中获取')
    if project_id is None:
        raise ValueError('项目未配置有效 RDMP 项目 ID')
    if not ast:
        raise ValueError('该规则没有可用的 AST，请先刷新 RDMP 规则')

    resolver = RdmpProjectSync(base_url, token)
    version_id, snapshot_id, _ = resolver.resolve_context(
        project_id, rdmp.get('version_id'), rdmp.get('snapshot_id'),
    )
    client = RdmpClient(base_url, token)
    visit_map = build_visit_map(
        client, project_id=project_id, version_id=version_id, snapshot_id=snapshot_id,
    )
    bindings = build_current_project_bindings(
        client,
        ast,
        project_id=project_id,
        version_id=version_id,
        snapshot_id=snapshot_id,
        visit_map=visit_map,
    )
    detail = compile_supported_logic_check(ast, bindings)
    grammar = client.grammar_check(detail)
    grammar_data = grammar.get('data') or {}
    return {
        'supported': True,
        'project_id': project_id,
        'version_id': version_id,
        'snapshot_id': snapshot_id,
        'binding_count': len(bindings),
        'grammar_valid': grammar_data.get('validOrNot'),
        'grammar_message': grammar_data.get('completeSentence') or grammar.get('message') or '',
        'detail': detail,
    }
