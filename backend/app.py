import json
import os
import traceback
import uuid
from queue import Empty, Queue
from threading import Thread
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_file, stream_with_context
from flask_cors import CORS
from mongoengine import connect, disconnect

from config import MONGODB_URI, UPLOAD_DIR, MAX_CONTENT_LENGTH, RDMP_API_BASE, RDMP_TOKEN, SECRET_KEY
from utils.time_format import format_beijing_time
from models.build_record import BuildRecord, GeneratedRuleEmbedded
from services.dvp_parser import parse_dvp_excel
from services.dvp_filename import timestamped_dvp_filename, validate_dvp_filename
from services.knowledge_base import KNOWLEDGE_BASE
from services.cursor_agent_service import (
    chat_test,
    get_agent_config,
    get_token_stats,
    list_available_models,
    save_agent_config,
)
from services.rule_generator import generate_rules
from services.required_rule_metrics import summarize_required_rules
from services.rdmp_rule_pusher import push_dvp_to_rdmp
from services.feedback_store import (
    ATTACH_DIR,
    create_feedback,
    delete_feedback,
    get_feedback,
    list_feedback,
    save_attachment_file,
    update_feedback,
)
from models.build_record_store import (
    create_build_record,
    delete_build_record,
    get_build_record,
    list_build_records,
)
from models.push_record_store import create_push_record, delete_push_record, get_push_record, list_push_records

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = MAX_CONTENT_LENGTH
app.secret_key = SECRET_KEY
_cors_origins = os.getenv('CORS_ORIGINS', '').strip()
if _cors_origins:
    CORS(app, origins=_cors_origins.split(','))
else:
    CORS(app)

_BUILD_CHECK_TYPES = {
    'REQUIRED', 'CONDITIONAL_REQUIRED', 'COMPARISON', 'LAB',
    'INTABLE_ACTIVATION', 'DYNAMIC_ACTIVATION', 'DERIVED_CALCULATE', 'VERIFIED_REBIND', 'CUSTOM',
}


def _selected_build_check_types() -> list[str]:
    """读取构建类别范围；空列表表示处理全部类别。"""
    raw = (request.form.get('check_types') or '').strip()
    if not raw:
        return []
    try:
        values = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError('构建类别参数格式错误') from exc
    if not isinstance(values, list):
        raise ValueError('构建类别参数格式错误')
    selected = []
    for value in values:
        check_type = str(value or '').strip().upper()
        if not check_type:
            continue
        if check_type not in _BUILD_CHECK_TYPES:
            raise ValueError(f'不支持的构建类别：{check_type}')
        if check_type not in selected:
            selected.append(check_type)
    return selected


def _filter_checks_by_type(checks: list[dict], selected_types: list[str]) -> list[dict]:
    if not selected_types:
        return checks
    selected = set(selected_types)
    return [check for check in checks if check.get('check_type') in selected]

try:
    connect(host=MONGODB_URI, alias='default')
    from models.agent_config import AgentConfig
    from models.agent_config_store import mirror_agent_config_to_file

    _boot_cfg = AgentConfig.objects.first()
    if _boot_cfg and _boot_cfg.cursor_api_key:
        mirror_agent_config_to_file(_boot_cfg)
except Exception as exc:
    # `connect()` may have already created a client before the first query proves
    # the server is unavailable. Close that partial client so local JSON-fallback
    # mode does not leave an unclosed MongoClient warning in tests or on startup.
    try:
        disconnect(alias='default')
    except Exception:
        pass
    print(f'[warn] MongoDB 连接失败，历史记录功能不可用: {exc}')

from services.project_init import reset_stuck_initializing
reset_stuck_initializing()


@app.route('/api/health', methods=['GET'])
def health():
    return jsonify({'status': 'ok', 'service': 'dvp-logic-builder'})


# ---- 生产模式：托管前端构建产物（Vue SPA） ----
# 路由在文件末尾注册，确保 /api/* 路由优先匹配


@app.route('/api/knowledge', methods=['GET'])
def get_knowledge():
    return jsonify({'code': 0, 'data': KNOWLEDGE_BASE})


@app.route('/api/rule-profile', methods=['GET'])
def get_rule_profile():
    """返回 06 逻辑规则库筛选后全量规则的画像摘要。"""
    from services.rdmp_rule_profile import load_cached_rule_profile_summary
    from services.rule_profile import load_rule_profile_summary

    try:
        return jsonify({'code': 0, 'data': load_cached_rule_profile_summary() or load_rule_profile_summary()})
    except FileNotFoundError as exc:
        return jsonify({'code': 404, 'message': str(exc)}), 404
    except Exception as exc:
        return jsonify({'code': 500, 'message': f'加载规则画像失败: {exc}'}), 500


@app.route('/api/rule-profile/rules', methods=['GET'])
def get_rule_profile_rules():
    """服务端分页查询画像基础规则全集。"""
    from services.rdmp_rule_profile import list_cached_rule_profile_rules
    from services.rule_profile import list_rule_profile_rules

    try:
        scene_value = request.args.get('scene')
        project_value = request.args.get('project_id')
        params = dict(
            page=int(request.args.get('page', 1) or 1),
            size=int(request.args.get('size', 20) or 20),
            keyword=(request.args.get('keyword') or '').strip(),
            category=(request.args.get('category') or '').strip(),
            signal_type=(request.args.get('signal_type') or '').strip(),
            missing_type=(request.args.get('missing_type') or '').strip(),
            complexity_level=(request.args.get('complexity_level') or '').strip(),
            scene=int(scene_value) if scene_value not in (None, '') else None,
            project_id=int(project_value) if project_value not in (None, '') else None,
        )
        data = list_cached_rule_profile_rules(**params) or list_rule_profile_rules(**params)
        return jsonify({'code': 0, 'data': data})
    except FileNotFoundError as exc:
        return jsonify({'code': 404, 'message': str(exc)}), 404
    except (TypeError, ValueError):
        return jsonify({'code': 400, 'message': '分页或筛选参数无效'}), 400
    except Exception as exc:
        return jsonify({'code': 500, 'message': f'查询画像规则失败: {exc}'}), 500


@app.route('/api/rule-profile/rules/<rule_id>/detail', methods=['GET'])
def get_rule_profile_rule_detail(rule_id):
    """返回规则画像中单条规则的构建 AST 与原始 RDMP 详情 JSON。"""
    from services.rdmp_rule_profile import get_cached_rule_profile_detail

    try:
        project_id = int(request.args.get('project_id') or 0)
        if not project_id:
            return jsonify({'code': 400, 'message': '缺少有效项目 ID'}), 400
        data = get_cached_rule_profile_detail(project_id, rule_id)
        if not data:
            return jsonify({'code': 404, 'message': '当前缓存快照中未找到该规则详情'}), 404
        return jsonify({'code': 0, 'data': data})
    except ValueError:
        return jsonify({'code': 400, 'message': '项目 ID 无效'}), 400
    except Exception as exc:
        return jsonify({'code': 500, 'message': f'读取规则详情失败: {exc}'}), 500


@app.route('/api/rule-profile/account-sync', methods=['GET'])
def get_rule_profile_account_sync():
    """读取当前账号全量规则同步进度。"""
    from services.rdmp_rule_cache_sync import get_account_rule_profile_sync_state
    try:
        return jsonify({'code': 0, 'data': get_account_rule_profile_sync_state()})
    except Exception as exc:
        return jsonify({'code': 500, 'message': f'读取规则同步进度失败: {exc}'}), 500


@app.route('/api/rule-profile/account-sync', methods=['POST'])
def start_rule_profile_account_sync():
    """异步拉取当前 RDMP 账号有权限的所有项目规则与详情。"""
    from services.rdmp_rule_cache_sync import start_account_rule_profile_sync
    try:
        data = start_account_rule_profile_sync()
        return jsonify({'code': 0, 'data': data, 'message': '已开始同步当前账号可访问项目的规则详情'})
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400
    except Exception as exc:
        return jsonify({'code': 500, 'message': f'启动规则同步失败: {exc}'}), 500


@app.route('/api/rule-profile/projects/<int:project_id>', methods=['GET'])
def get_rule_profile_project(project_id):
    """返回单个已刷新 RDMP 项目的规则画像。"""
    from services.rdmp_rule_profile import load_cached_project_rule_profile

    try:
        return jsonify({'code': 0, 'data': load_cached_project_rule_profile(project_id)})
    except Exception as exc:
        return jsonify({'code': 500, 'message': f'加载项目规则画像失败: {exc}'}), 500


# ---------- 系统设置：RDMP 账号 & 大模型 ----------

@app.route('/api/settings/account', methods=['GET'])
def get_account_settings():
    from models.account_config_store import load_account_config, to_safe_dict
    return jsonify({'code': 0, 'data': to_safe_dict(load_account_config())})


@app.route('/api/settings/account', methods=['PUT'])
def save_account_settings():
    from models.account_config_store import save_account_config
    data = request.get_json(silent=True) or {}
    saved = save_account_config(data)
    return jsonify({'code': 0, 'message': '账号配置已保存', 'data': saved})


def _resolve_login_credentials(payload: dict | None = None):
    from models.account_config_store import load_account_config
    from models.llm_config_store import get_enabled_llm_config

    payload = payload or {}
    cfg = load_account_config()
    base_url = (payload.get('rdmp_base_url') or cfg.get('rdmp_base_url') or RDMP_API_BASE).strip()
    username = (payload.get('username') or cfg.get('username') or '').strip()
    password = payload['password'] if 'password' in payload else (cfg.get('password') or '')
    llm_id = (payload.get('captcha_llm_config_id') or cfg.get('captcha_llm_config_id') or '').strip()
    llm_config = get_enabled_llm_config(llm_id)
    if not base_url:
        raise ValueError('请配置 RDMP 地址')
    if not username:
        raise ValueError('请填写登录账号')
    if not password:
        raise ValueError('请填写登录密码')
    if not llm_config or not llm_config.get('api_key'):
        raise ValueError('请先在大模型设置中添加并启用可用配置')
    return base_url, username, password, llm_config


@app.route('/api/settings/account/fetch-token', methods=['POST'])
def fetch_account_token():
    from models.account_config_store import save_account_config, update_token
    from services.rdmp_login import RdmpLoginError, iter_rdmp_login

    try:
        base_url, username, password, llm_config = _resolve_login_credentials(request.get_json(silent=True))
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400

    token = ''
    steps = []
    try:
        for event in iter_rdmp_login(
            base_url=base_url,
            username=username,
            password=password,
            llm_config=llm_config,
        ):
            steps.append(event)
            if event.get('token'):
                token = event['token']
        if not token:
            raise RdmpLoginError('未获取到 Token')
        update_token(token)
        save_account_config({
            'rdmp_base_url': base_url,
            'username': username,
            'password': password,
            'captcha_llm_config_id': llm_config.get('id', ''),
        })
        return jsonify({'code': 0, 'message': 'Token 获取成功', 'data': {'steps': steps, 'has_token': True}})
    except RdmpLoginError as exc:
        return jsonify({'code': 400, 'message': str(exc), 'data': {'steps': steps}}), 400
    except Exception as exc:
        return jsonify({'code': 500, 'message': str(exc), 'data': {'steps': steps}}), 500


@app.route('/api/settings/account/fetch-token-stream', methods=['POST'])
def fetch_account_token_stream():
    import json
    from models.account_config_store import save_account_config, update_token
    from services.rdmp_login import RdmpLoginError, iter_rdmp_login

    try:
        base_url, username, password, llm_config = _resolve_login_credentials(request.get_json(silent=True))
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400

    def generate():
        token = ''
        try:
            for event in iter_rdmp_login(
                base_url=base_url,
                username=username,
                password=password,
                llm_config=llm_config,
            ):
                if event.get('token'):
                    token = event['token']
                yield f"data: {json.dumps({'type': 'progress', 'data': event}, ensure_ascii=False)}\n\n"
            if not token:
                raise RdmpLoginError('未获取到 Token')
            update_token(token)
            save_account_config({
                'rdmp_base_url': base_url,
                'username': username,
                'password': password,
                'captcha_llm_config_id': llm_config.get('id', ''),
            })
            yield f"data: {json.dumps({'type': 'done', 'message': 'Token 获取成功'}, ensure_ascii=False)}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc), 'traceback': traceback.format_exc()}, ensure_ascii=False)}\n\n"

    return Response(stream_with_context(generate()), mimetype='text/event-stream')


@app.route('/api/settings/account/fetch-captcha', methods=['POST'])
def fetch_captcha_api():
    from services.rdmp_login import RdmpLoginError, fetch_captcha_for_manual

    data = request.get_json(silent=True) or {}
    base_url = (data.get('rdmp_base_url') or '').strip()
    if not base_url:
        from models.account_config_store import load_account_config
        cfg = load_account_config()
        base_url = (cfg.get('rdmp_base_url') or RDMP_API_BASE).strip()
    if not base_url:
        return jsonify({'code': 400, 'message': '请配置 RDMP 地址'}), 400
    try:
        result = fetch_captcha_for_manual(base_url)
        return jsonify({'code': 0, 'data': result})
    except RdmpLoginError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400
    except Exception as exc:
        return jsonify({'code': 500, 'message': f'获取验证码失败: {exc}'}), 500


@app.route('/api/settings/account/manual-login', methods=['POST'])
def manual_login_api():
    from models.account_config_store import load_account_config, save_account_config, update_token
    from services.rdmp_login import RdmpLoginError, manual_login_with_captcha

    data = request.get_json(silent=True) or {}
    cfg = load_account_config()
    base_url = (data.get('rdmp_base_url') or cfg.get('rdmp_base_url') or RDMP_API_BASE).strip()
    username = (data.get('username') or cfg.get('username') or '').strip()
    password = data['password'] if 'password' in data else (cfg.get('password') or '')
    session_key = (data.get('session_key') or '').strip()
    uid = (data.get('uid') or '').strip()
    captcha = (data.get('captcha') or '').strip()

    if not base_url:
        return jsonify({'code': 400, 'message': '请配置 RDMP 地址'}), 400
    if not username:
        return jsonify({'code': 400, 'message': '请填写登录账号'}), 400
    if not password:
        return jsonify({'code': 400, 'message': '请填写登录密码'}), 400
    if not captcha:
        return jsonify({'code': 400, 'message': '请输入验证码'}), 400

    try:
        token = manual_login_with_captcha(
            base_url=base_url,
            session_key=session_key,
            username=username,
            password=password,
            uid=uid,
            captcha=captcha,
        )
        update_token(token)
        save_account_config({
            'rdmp_base_url': base_url,
            'username': username,
            'password': password,
        })
        return jsonify({'code': 0, 'message': 'Token 获取成功', 'data': {'has_token': True}})
    except RdmpLoginError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400
    except Exception as exc:
        return jsonify({'code': 500, 'message': f'登录失败: {exc}'}), 500


@app.route('/api/settings/llm-configs', methods=['GET'])
def list_llm_configs_api():
    from models.llm_config_store import list_llm_configs
    return jsonify({'code': 0, 'data': list_llm_configs()})


@app.route('/api/settings/llm-configs', methods=['POST'])
def create_llm_config_api():
    from models.llm_config_store import create_llm_config
    data = request.get_json(silent=True) or {}
    if not data.get('api_base') or not data.get('model_name') or not data.get('api_key'):
        return jsonify({'code': 400, 'message': '请填写 API 地址、模型名称和 API Key'}), 400
    item = create_llm_config(data)
    return jsonify({'code': 0, 'message': '已创建', 'data': item})


@app.route('/api/settings/llm-configs/<config_id>', methods=['PUT'])
def update_llm_config_api(config_id):
    from models.llm_config_store import update_llm_config
    data = request.get_json(silent=True) or {}
    item = update_llm_config(config_id, data)
    if not item:
        return jsonify({'code': 404, 'message': '配置不存在'}), 404
    return jsonify({'code': 0, 'message': '已更新', 'data': item})


@app.route('/api/settings/llm-configs/<config_id>', methods=['DELETE'])
def delete_llm_config_api(config_id):
    from models.llm_config_store import delete_llm_config
    if not delete_llm_config(config_id):
        return jsonify({'code': 404, 'message': '配置不存在'}), 404
    return jsonify({'code': 0, 'message': '已删除'})


@app.route('/api/settings/llm-configs/test-connect', methods=['POST'])
def test_llm_config_api():
    from models.llm_config_store import get_llm_config
    from services.llm_invoke import test_llm_connect

    data = request.get_json(silent=True) or {}
    config_id = (data.get('id') or '').strip()
    if config_id:
        cfg = get_llm_config(config_id)
        if not cfg:
            return jsonify({'code': 404, 'message': '配置不存在'}), 404
        if data.get('api_key'):
            cfg = {**cfg, 'api_key': data['api_key']}
    else:
        cfg = {
            'api_base': data.get('api_base'),
            'model_name': data.get('model_name'),
            'api_key': data.get('api_key'),
            'api_format': data.get('api_format', 'openai_chat'),
        }
    if not cfg.get('api_key'):
        return jsonify({'code': 400, 'message': '请填写 API Key'}), 400
    result = test_llm_connect(cfg)
    if result.get('success'):
        return jsonify({'code': 0, 'message': result.get('message'), 'data': result})
    return jsonify({'code': 400, 'message': result.get('message')}), 400


@app.route('/api/fs/roots', methods=['GET'])
def fs_roots():
    from services.fs_browser import get_roots
    return jsonify({'code': 0, 'data': get_roots()})


@app.route('/api/fs/list', methods=['GET'])
def fs_list():
    from services.fs_browser import list_directories
    path = request.args.get('path', '')
    search = request.args.get('search', '')
    if not path:
        return jsonify({'code': 400, 'message': '请指定 path 参数'}), 400
    try:
        data = list_directories(path, search)
        return jsonify({'code': 0, 'data': data})
    except (FileNotFoundError, NotADirectoryError, PermissionError, ValueError) as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400


@app.route('/api/fs/validate-empty', methods=['POST'])
def fs_validate_empty():
    from services.fs_browser import is_dir_empty
    data = request.get_json(silent=True) or {}
    path = (data.get('path') or '').strip()
    if not path:
        return jsonify({'code': 400, 'message': '请指定路径'}), 400
    from pathlib import Path
    p = Path(path).expanduser()
    if not p.exists():
        try:
            p.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            return jsonify({'code': 400, 'message': f'无法创建目录: {exc}'}), 400
    ok, msg = is_dir_empty(str(p))
    return jsonify({'code': 0 if ok else 400, 'data': {'empty': ok}, 'message': msg})


def _rdmp_client_from_request():
    from models.account_config_store import get_effective_rdmp_base_url, get_effective_rdmp_token

    payload = request.get_json(silent=True) if request.is_json else request.args.to_dict()
    payload = payload or {}
    if request.form:
        payload.update(request.form.to_dict())
    base_url = (payload.get('rdmp_base_url') or payload.get('base_url') or get_effective_rdmp_base_url()).strip()
    token = (payload.get('rdmp_token') or payload.get('token') or get_effective_rdmp_token()).strip()
    if not token:
        raise ValueError('缺少 RDMP Token，请先在系统设置中获取')
    from services.rdmp_client import RdmpClient
    return RdmpClient(base_url, token), base_url, token


@app.route('/api/rdmp/projects', methods=['GET'])
def rdmp_projects():
    try:
        from services.rdmp_id_utils import stringify_list_ids
        client, _, _ = _rdmp_client_from_request()
        projects = stringify_list_ids(client.list_crf_projects(), ('id', 'projectId'))
        return jsonify({'code': 0, 'data': projects})
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400
    except Exception as exc:
        return jsonify({'code': 500, 'message': str(exc)}), 500


@app.route('/api/rdmp/projects/<int:project_id>/versions', methods=['GET'])
def rdmp_project_versions(project_id):
    try:
        from services.rdmp_id_utils import stringify_list_ids
        client, _, _ = _rdmp_client_from_request()
        resp = client.list_versions(project_id, page_no=1, page_size=100)
        rows = stringify_list_ids(resp.get('data', {}).get('results') or [], ('id', 'projectId'))
        return jsonify({'code': 0, 'data': rows})
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400
    except Exception as exc:
        return jsonify({'code': 500, 'message': str(exc)}), 500


@app.route('/api/rdmp/versions/<version_id>/snapshots', methods=['GET'])
def rdmp_version_snapshots(version_id):
    try:
        from services.rdmp_id_utils import as_rdmp_id, stringify_list_ids
        client, _, _ = _rdmp_client_from_request()
        vid = as_rdmp_id(version_id)
        if vid is None:
            return jsonify({'code': 400, 'message': '版本 ID 无效'}), 400
        snapshots = stringify_list_ids(client.list_snapshots(vid), ('snapshotId', 'versionId', 'id'))
        return jsonify({'code': 0, 'data': snapshots})
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400
    except Exception as exc:
        return jsonify({'code': 500, 'message': str(exc)}), 500


@app.route('/api/rdmp/project-stats', methods=['GET'])
def rdmp_project_stats():
    """SSE 流式获取 RDMP 项目统计：先推送总数，再逐个推送每个项目结果。"""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    try:
        client, base_url, token = _rdmp_client_from_request()
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400

    def _fetch_one(proj):
        from services.rdmp_client import RdmpClient
        c = RdmpClient(base_url, token)
        pid = proj.get('id') or proj.get('projectId')
        if pid is None:
            return None
        pid = int(pid)
        pname = proj.get('projectName') or proj.get('name') or str(pid)
        result = {
            'project_id': pid, 'project_name': pname,
            'version_id': None, 'snapshot_id': None,
            'visit_count': 0, 'form_count': 0, 'form_group_count': 0,
            'field_count': 0, 'dictionary_count': 0, 'test_item_count': 0,
            'rule_count': 0, 'error': '',
        }

        try:
            ver_resp = c.list_versions(pid, page_no=1, page_size=1)
            ver_results = (ver_resp.get('data') or {}).get('results') or []
            if not ver_results:
                result['error'] = '无可用版本'
                return result
            vid = ver_results[0].get('id') or ver_results[0].get('versionId')
            result['version_id'] = vid
        except Exception as e:
            result['error'] = f'获取版本失败: {e}'
            return result

        try:
            snapshots = c.list_snapshots(vid)
            if not snapshots:
                result['error'] = '无可用快照'
                return result
            sid = snapshots[0].get('snapshotId') or snapshots[0].get('id')
            result['snapshot_id'] = sid
        except Exception as e:
            result['error'] = f'获取快照失败: {e}'
            return result

        try:
            visit_resp = c.list_visits(project_id=pid, version_id=vid, snapshot_id=sid)
            visit_data = visit_resp.get('data')
            if isinstance(visit_data, list):
                result['visit_count'] = len(visit_data)
            elif isinstance(visit_data, dict):
                result['visit_count'] = len(visit_data.get('results') or visit_data.get('list') or [])
        except Exception:
            pass

        try:
            form_resp = c.list_forms(project_id=pid, version_id=vid, snapshot_id=sid, page_no=1, page_size=1)
            form_data = form_resp.get('data') or {}
            result['form_count'] = form_data.get('totalCount') or len(form_data.get('results') or [])
        except Exception:
            pass

        try:
            forms = []
            form_page_no = 1
            while True:
                form_page = c.list_forms(
                    project_id=pid, version_id=vid, snapshot_id=sid,
                    page_no=form_page_no, page_size=100,
                )
                form_rows = (form_page.get('data') or {}).get('results') or []
                forms.extend(form_rows)
                if len(form_rows) < 100:
                    break
                form_page_no += 1

            # RDMP 的字段组/字段接口返回项目级结果；仅请求一次并按对象 ID 去重，
            # 避免因逐表单查询导致同一对象被重复累计。
            fid = (forms[0].get('id') or forms[0].get('formId')) if forms else None
            if fid is None:
                return result

            fg_resp = c.list_form_groups(
                project_id=pid, version_id=vid, snapshot_id=sid,
                form_id=int(fid), page_no=1, page_size=1,
            )
            fg_data = fg_resp.get('data') or {}
            result['form_group_count'] = fg_data.get('totalCount') or len(fg_data.get('results') or [])

            codelist_ids = set()
            field_ids = set()
            lab_form_oids = {}
            item_page_no = 1
            while True:
                item_resp = c.list_form_items(
                    project_id=pid, version_id=vid, snapshot_id=sid,
                    form_id=int(fid), page_no=item_page_no, page_size=500,
                )
                item_rows = (item_resp.get('data') or {}).get('results') or []
                for item in item_rows:
                    field_id = item.get('id') or item.get('fieldId')
                    if field_id in field_ids:
                        continue
                    field_ids.add(field_id)
                    if item.get('dataType') == 'CodeList':
                        value = str(item.get('dataTypeValue') or '').strip().strip('"')
                        if value:
                            codelist_ids.add(value)
                    oid = (item.get('oid') or '').upper()
                    form_id = item.get('formId') or fid
                    if oid in ('SYSLBORRES', 'LBCLSIG', 'ZCZFW'):
                        lab_form_oids.setdefault(str(form_id), set()).add(oid)
                if len(item_rows) < 500:
                    break
                item_page_no += 1

            result['field_count'] = len(field_ids)
            result['dictionary_count'] = len(codelist_ids)
            result['test_item_count'] = sum(
                1 for oids in lab_form_oids.values()
                if {'SYSLBORRES', 'LBCLSIG', 'ZCZFW'}.issubset(oids)
            )
        except Exception:
            pass

        try:
            rule_resp = c.list_rules(project_id=pid, snapshot_id=sid, page_no=1, page_size=1)
            rule_data = rule_resp.get('data') or {}
            result['rule_count'] = rule_data.get('totalCount') or len(rule_data.get('results') or [])
        except Exception:
            pass

        return result

    def generate():
        try:
            projects = client.list_crf_projects()
            total = len(projects)
            results = []
            # 先推送总数
            yield f"data: {json.dumps({'type': 'total', 'total': total}, ensure_ascii=False)}\n\n"

            completed = 0
            with ThreadPoolExecutor(max_workers=8) as executor:
                future_map = {executor.submit(_fetch_one, proj): proj for proj in projects}
                for future in as_completed(future_map):
                    try:
                        result = future.result(timeout=60)
                        if not result:
                            completed += 1
                            continue
                    except Exception:
                        proj = future_map[future]
                        pid = proj.get('id') or proj.get('projectId')
                        pname = proj.get('projectName') or proj.get('name') or str(pid)
                        result = {
                            'project_id': pid, 'project_name': pname,
                            'version_id': None, 'snapshot_id': None,
                            'visit_count': 0, 'form_count': 0, 'form_group_count': 0,
                            'field_count': 0, 'dictionary_count': 0, 'test_item_count': 0,
                            'rule_count': 0, 'error': '获取超时',
                        }

                    completed += 1
                    results.append(result)
                    yield f"data: {json.dumps({'type': 'progress', 'completed': completed, 'total': total, 'data': result}, ensure_ascii=False)}\n\n"

            try:
                from models.project_stats_store import save_latest_project_stats
                snapshot = save_latest_project_stats(results)
                done_event = {
                    'type': 'done', 'total': total,
                    'refreshed_at': snapshot['refreshed_at'],
                    'saved_to_database': True,
                }
            except Exception as exc:
                # 保存失败时保留旧快照，避免用不完整数据覆盖已有的可用结果。
                print(f'[warn] 保存项目概览统计快照失败: {exc}')
                done_event = {
                    'type': 'done', 'total': total,
                    'saved_to_database': False,
                    'message': '统计完成，但保存到数据库失败',
                }
            yield f"data: {json.dumps(done_event, ensure_ascii=False)}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc), 'traceback': traceback.format_exc()}, ensure_ascii=False)}\n\n"

    return Response(stream_with_context(generate()), mimetype='text/event-stream')


@app.route('/api/rdmp/project-stats/latest', methods=['GET'])
def latest_rdmp_project_stats():
    """读取数据库中最近一次完整的项目概览统计快照。"""
    try:
        from models.project_stats_store import get_latest_project_stats
        return jsonify({'code': 0, 'data': get_latest_project_stats()})
    except Exception as exc:
        return jsonify({'code': 500, 'message': f'读取项目概览缓存失败: {exc}'}), 500


@app.route('/api/projects', methods=['GET'])
def list_projects_api():
    from services.project_store import list_projects
    projects = list_projects()
    project_ids = [project['id'] for project in projects]
    metrics = {project_id: {'total_rules': 0, 'week_rules': 0} for project_id in project_ids}
    try:
        now = datetime.now(timezone(timedelta(hours=8)))
        week_start = (now - timedelta(days=now.weekday())).date()
        for record in BuildRecord.objects(project_id__in=project_ids):
            project_id = record.project_id
            rule_count = len(record.rules or [])
            metrics[project_id]['total_rules'] += rule_count
            created_at = record.created_at
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)
            if created_at.astimezone(now.tzinfo).date() >= week_start:
                metrics[project_id]['week_rules'] += rule_count
    except Exception as exc:
        print(f'[warn] MongoDB 读取项目构建指标失败，降级到 JSON: {exc}')
        from models.build_record_store import build_metrics_by_project
        metrics = build_metrics_by_project(project_ids)

    for project in projects:
        stats = metrics[project['id']]
        stats['saved_minutes'] = stats['total_rules'] * 5
        project['build_stats'] = stats
    return jsonify({'code': 0, 'data': projects})


@app.route('/api/projects/<project_id>', methods=['GET'])
def get_project_api(project_id):
    from services.project_store import (
        get_project,
        load_progress,
        load_manifest,
        resolve_project_path,
        sanitize_project_for_api,
    )

    project = get_project(project_id)
    if not project:
        return jsonify({'code': 404, 'message': '项目不存在'}), 404
    try:
        local_path = resolve_project_path(project)
        progress = load_progress(local_path)
        manifest = load_manifest(local_path)
        project = sanitize_project_for_api(
            {**project, 'progress': progress, 'manifest': manifest},
            include_manifest=True,
        )
    except Exception:
        project = sanitize_project_for_api(project, include_manifest=True)
    return jsonify({'code': 0, 'data': project})


@app.route('/api/projects/<project_id>', methods=['DELETE'])
def delete_project_api(project_id):
    from services.project_init import _running_inits
    from services.project_store import delete_project, get_project

    project = get_project(project_id)
    if not project:
        return jsonify({'code': 404, 'message': '项目不存在'}), 404
    if project.get('init_status') == 'initializing' or project_id in _running_inits:
        return jsonify({'code': 400, 'message': '项目正在初始化中，请稍后再删除'}), 400
    try:
        delete_project(project_id)
        return jsonify({'code': 0, 'message': '项目已删除'})
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400
    except Exception as exc:
        return jsonify({'code': 500, 'message': f'删除失败: {exc}'}), 500


@app.route('/api/projects/<project_id>/init-status', methods=['GET'])
def project_init_status(project_id):
    from services.project_store import get_project, load_progress, resolve_project_path

    project = get_project(project_id)
    if not project:
        return jsonify({'code': 404, 'message': '项目不存在'}), 404
    progress = load_progress(resolve_project_path(project))
    return jsonify({'code': 0, 'data': progress})


@app.route('/api/projects/<project_id>/rdmp-data', methods=['GET'])
def project_rdmp_data(project_id):
    from services.project_store import get_project, resolve_project_path
    from services.rdmp_cache_reader import load_rdmp_cache_summary

    project = get_project(project_id)
    if not project:
        return jsonify({'code': 404, 'message': '项目不存在'}), 404
    data = load_rdmp_cache_summary(resolve_project_path(project))
    return jsonify({'code': 0, 'data': data})


@app.route('/api/projects/<project_id>/rdmp-rules', methods=['GET'])
def project_rdmp_rules(project_id):
    """从 MongoDB 读取该项目最近一次同步的 RDMP 规则列表。"""
    from services.project_store import get_project
    from models.rdmp_rule_cache_store import list_cached_rules

    if not get_project(project_id):
        return jsonify({'code': 404, 'message': '项目不存在'}), 404
    try:
        page = max(1, int(request.args.get('page', 1) or 1))
        size = min(200, max(1, int(request.args.get('size', 50) or 50)))
    except (TypeError, ValueError):
        return jsonify({'code': 400, 'message': '分页参数无效'}), 400
    try:
        data = list_cached_rules(project_id, page, size, (request.args.get('keyword') or '').strip())
        return jsonify({'code': 0, 'data': data})
    except Exception as exc:
        return jsonify({'code': 500, 'message': f'读取 MongoDB 规则缓存失败: {exc}'}), 500


@app.route('/api/projects/<project_id>/rdmp-rules/refresh', methods=['POST'])
def refresh_project_rdmp_rules(project_id):
    """从 RDMP 拉取规则列表和每条详情后写入 MongoDB。"""
    from services.project_store import get_project, load_manifest, resolve_project_path
    from services.rdmp_rule_cache_sync import refresh_project_rule_cache

    project = get_project(project_id)
    if not project:
        return jsonify({'code': 404, 'message': '项目不存在'}), 404
    if project.get('init_status') == 'initializing':
        return jsonify({'code': 400, 'message': '项目初始化中，暂不能拉取规则'}), 400
    try:
        manifest = load_manifest(resolve_project_path(project))
        data = refresh_project_rule_cache(project, manifest)
        return jsonify({'code': 0, 'data': data, 'message': 'RDMP 规则已刷新并保存到 MongoDB'})
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400
    except Exception as exc:
        return jsonify({'code': 500, 'message': f'刷新 RDMP 规则失败: {exc}'}), 500


@app.route('/api/projects/<project_id>/rdmp-rules/<rule_id>', methods=['GET'])
def project_rdmp_rule_detail(project_id, rule_id):
    """从 MongoDB 读取一条已同步 RDMP 规则的完整详情。"""
    from services.project_store import get_project
    from models.rdmp_rule_cache_store import get_cached_rule_detail

    if not get_project(project_id):
        return jsonify({'code': 404, 'message': '项目不存在'}), 404
    try:
        data = get_cached_rule_detail(project_id, rule_id)
        if not data:
            return jsonify({'code': 404, 'message': '未找到该规则详情，请先刷新规则'}), 404
        return jsonify({'code': 0, 'data': data})
    except Exception as exc:
        return jsonify({'code': 500, 'message': f'读取 MongoDB 规则详情失败: {exc}'}), 500


@app.route('/api/projects/<project_id>/rdmp-rules/<rule_id>/inverse-preview', methods=['POST'])
def preview_project_rdmp_rule_inverse(project_id, rule_id):
    """逆向构建预检：只做字段重绑定和 grammarCheck，绝不创建或发布规则。"""
    from services.project_store import get_project, load_manifest, resolve_project_path
    from models.rdmp_rule_cache_store import get_cached_rule_detail
    from services.rule_ast_preview import preview_supported_rule

    project = get_project(project_id)
    if not project:
        return jsonify({'code': 404, 'message': '项目不存在'}), 404
    try:
        cached = get_cached_rule_detail(project_id, rule_id)
        if not cached:
            return jsonify({'code': 404, 'message': '未找到该规则详情，请先刷新规则'}), 404
        manifest = load_manifest(resolve_project_path(project))
        data = preview_supported_rule(project, manifest, cached.get('parsed_content') or {})
        return jsonify({'code': 0, 'data': data, 'message': '逆向构建预检完成，未创建或发布规则'})
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400
    except Exception as exc:
        return jsonify({'code': 500, 'message': f'逆向构建预检失败: {exc}'}), 500


@app.route('/api/projects/<project_id>/reinit', methods=['POST'])
def reinit_project_api(project_id):
    from services.project_init import start_project_init_async, _running_inits
    from services.project_store import get_project, save_progress, resolve_project_path

    project = get_project(project_id)
    if not project:
        return jsonify({'code': 404, 'message': '项目不存在'}), 404
    if project.get('init_status') == 'initializing' or project_id in _running_inits:
        return jsonify({'code': 400, 'message': '项目正在初始化中，请稍后再试'}), 400

    save_progress(resolve_project_path(project), {
        'status': 'running',
        'percent': 0,
        'message': '准备重新初始化…',
        'steps': [],
        'reinit': True,
    })
    start_project_init_async(project_id, reinit=True)
    return jsonify({'code': 0, 'message': '已开始重新初始化（DVP 文件将保留）'})


@app.route('/api/projects/<project_id>/dvp-files', methods=['GET'])
def list_project_dvp_files(project_id):
    from services.project_store import get_project, list_dvp_files

    project = get_project(project_id)
    if not project:
        return jsonify({'code': 404, 'message': '项目不存在'}), 404
    files = list_dvp_files(project)
    return jsonify({'code': 0, 'data': files})


@app.route('/api/projects/<project_id>/dvp-files/<path:filename>/download', methods=['GET'])
def download_project_dvp_file(project_id, filename):
    from services.project_store import get_project, resolve_dvp_file_path

    project = get_project(project_id)
    if not project:
        return jsonify({'code': 404, 'message': '项目不存在'}), 404
    try:
        file_path = resolve_dvp_file_path(project, filename)
        return send_file(
            file_path,
            as_attachment=True,
            download_name=file_path.name,
        )
    except FileNotFoundError as exc:
        return jsonify({'code': 404, 'message': str(exc)}), 404
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400


@app.route('/api/projects/<project_id>/dvp-files/<path:filename>', methods=['DELETE'])
def delete_project_dvp_file(project_id, filename):
    from services.project_store import delete_dvp_file, get_project

    project = get_project(project_id)
    if not project:
        return jsonify({'code': 404, 'message': '项目不存在'}), 404
    try:
        delete_dvp_file(project, filename)
        return jsonify({'code': 0, 'message': '已删除'})
    except FileNotFoundError as exc:
        return jsonify({'code': 404, 'message': str(exc)}), 404
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400


@app.route('/api/projects', methods=['POST'])
def create_project_api():
    from services.project_store import create_project_record
    from services.project_init import start_project_init_async

    data = request.get_json(silent=True) or {}
    name = (data.get('name') or '').strip()
    from models.account_config_store import get_effective_rdmp_base_url, get_effective_rdmp_token
    rdmp_base_url = (data.get('rdmp_base_url') or get_effective_rdmp_base_url()).strip()
    rdmp_token = get_effective_rdmp_token()
    rdmp_project_id = data.get('rdmp_project_id')
    rdmp_project_name = (data.get('rdmp_project_name') or '').strip()

    if not name:
        return jsonify({'code': 400, 'message': '请填写项目名称'}), 400
    if rdmp_project_id is None:
        return jsonify({'code': 400, 'message': '请选择 RDMP 项目'}), 400
    if not rdmp_token:
        return jsonify({'code': 400, 'message': '缺少 RDMP Token，请先在系统设置中获取'}), 400

    def _opt_int(key):
        from services.rdmp_id_utils import as_rdmp_id
        return as_rdmp_id(data.get(key))

    record = create_project_record(
        name=name,
        rdmp_base_url=rdmp_base_url,
        rdmp_token=rdmp_token,
        rdmp_project_id=int(rdmp_project_id),
        rdmp_project_name=rdmp_project_name,
        rdmp_version_id=_opt_int('rdmp_version_id'),
        rdmp_snapshot_id=_opt_int('rdmp_snapshot_id'),
    )
    start_project_init_async(record['id'])
    return jsonify({'code': 0, 'message': '项目创建成功，正在后台初始化…', 'data': record})


def _resolve_project_file_path(
    project_id: str,
    filename: str,
    *,
    require_ready: bool = True,
    add_timestamp: bool = False,
) -> tuple:
    from services.project_store import get_project, dvp_dir
    project = get_project(project_id)
    if not project:
        raise ValueError('项目不存在')
    if require_ready and project.get('init_status') != 'ready':
        raise ValueError('项目尚未就绪，请等待初始化完成')
    # 新上传文件持久保存时追加毫秒时间戳，避免同名文件互相覆盖；
    # 「使用已有文件」按历史列表中的实际文件名查找，不加时间戳。
    safe_name = timestamped_dvp_filename(filename) if add_timestamp else validate_dvp_filename(filename)
    save_path = dvp_dir(project) / safe_name
    return project, str(save_path), safe_name


def _resolve_dvp_input(*, persist_project_file: bool = True):
    """解析 DVP 输入：新上传文件，或项目 dvp/ 目录下已有文件。

    persist_project_file=False 时（预览解析），新上传文件只写入临时目录、
    解析后删除，不进入项目 dvp/ 目录，避免预览其他项目 DVP 时污染
    当前项目的历史文件列表；构建、推送等需要留存的步骤保持持久保存。
    """
    project_id = (request.form.get('project_id') or '').strip()
    dvp_filename = (request.form.get('dvp_filename') or '').strip()
    file = request.files.get('file')

    if file and file.filename:
        return _save_uploaded_dvp(file, persist_project_file=persist_project_file)

    if project_id and dvp_filename:
        project, save_path, safe_name = _resolve_project_file_path(
            project_id, dvp_filename, require_ready=False,
        )
        path = Path(save_path)
        if not path.exists() or not path.is_file():
            raise ValueError(f'DVP 文件不存在: {dvp_filename}')
        return save_path, False, safe_name, project_id, project

    raise ValueError('请上传 Excel 文件，或从下方列表选择已上传的 DVP 文件')


def _dvp_display_filename(safe_name: str) -> str:
    """返回项目内实际保存的 DVP 名称，供历史、列表和下载保持一致。"""
    return safe_name


def _attach_form_oids(parsed_checks: list[dict], project: dict | None):
    """为 parsed_checks 匹配 RDMP 表单 OID。

    委托给 services.form_resolver.resolve_batch，支持：
    1. 名称精确匹配
    2. 复合表单名括号拆分匹配
    3. LAB 结构自动发现（基于 SYSLBORRES/LBCLSIG/ZCZFW 字段三元组）
    4. 子串包含兜底

    Returns:
        (expanded_checks, form_mapping)
    """
    from services.form_resolver import resolve_batch
    from services.project_store import load_manifest, resolve_project_path
    from services.visit_scope_expander import expand_visit_scoped_checks
    selector_hints = {}
    if project:
        try:
            manifest = load_manifest(resolve_project_path(project))
            rdmp = manifest.get('rdmp') or {}
            from services.rule_selector_hints import load_rule_selector_hints
            selector_hints = load_rule_selector_hints(
                resolve_project_path(project),
                project_id=int(rdmp['project_id']),
                version_id=int(rdmp['version_id']),
                snapshot_id=int(rdmp['snapshot_id']),
            )
        except (KeyError, TypeError, ValueError, FileNotFoundError):
            selector_hints = {}
    # 对复杂写法，优先检查当前项目已缓存的已发布规则是否存在“编号/文案完全
    # 一致”的 AST；命中后仍在推送时重绑定当前 selector，而不是复制旧规则。
    from services.verified_rule_rebind import apply_verified_rule_rebinds
    parsed_checks = apply_verified_rule_rebinds(parsed_checks, project)
    result = resolve_batch(
        expand_visit_scoped_checks(parsed_checks, selector_hints=selector_hints), project,
        selector_hints=selector_hints,
    )
    return result['expanded_checks'], result.get('form_mapping', {})


def _next_step_checks(parsed_checks: list[dict]) -> tuple[list[dict], list[dict]]:
    """待人工完善规则仅展示在当前步骤，不参与后续构建、试运行或创建。"""
    from services.pipeline_filter import split_next_step_checks
    return split_next_step_checks(parsed_checks)


def _manual_rule_briefs(pending_manual_checks: list[dict]) -> list[dict]:
    """提取待人工完善规则的简要信息，供前端气泡展示原因。"""
    briefs = []
    for check in pending_manual_checks:
        row = check.get('dvp_row') or {}
        briefs.append({
            'seq': row.get('seq'),
            'check_type': check.get('check_type', ''),
            'check_type_label': check.get('check_type_label', ''),
            'target_field': check.get('target_field', ''),
            'manual_reason': check.get('manual_reason') or '需人工完善',
        })
    return briefs


def _check_type_stats(checks: list[dict]) -> dict[str, int]:
    """按表单匹配、已验证 AST 重绑定后的最终分类统计。"""
    stats: dict[str, int] = {}
    for check in checks:
        check_type = str(check.get('check_type') or 'CUSTOM')
        stats[check_type] = stats.get(check_type, 0) + 1
    return stats



def _save_uploaded_dvp(file, *, persist_project_file: bool = True):
    safe_name = timestamped_dvp_filename(file.filename)
    project_id = request.form.get('project_id', '').strip()
    delete_after = True

    if project_id and persist_project_file:
        project, save_path, safe_name = _resolve_project_file_path(
            project_id, file.filename, add_timestamp=True,
        )
        delete_after = False
        return save_path, delete_after, safe_name, project_id, project

    # 预览解析或未指定项目：文件只落临时目录，解析完成后删除，不进入项目历史。
    project = None
    if project_id:
        from services.project_store import get_project
        project = get_project(project_id)
        if not project:
            raise ValueError('项目不存在')
    temp_name = f"{uuid.uuid4().hex}_{safe_name}"
    save_path = str(UPLOAD_DIR / temp_name)
    file.save(save_path)
    return save_path, delete_after, safe_name, project_id, project


@app.route('/api/dvp/parse', methods=['POST'])
def parse_dvp():
    try:
        save_path, delete_after, safe_name, project_id, project = _resolve_dvp_input(
            persist_project_file=False,
        )
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400

    ext = os.path.splitext(safe_name)[1].lower()
    if ext not in ('.xlsx', '.xls'):
        return jsonify({'code': 400, 'message': '仅支持 .xlsx / .xls 文件'}), 400

    if request.files.get('file') and request.files['file'].filename and not Path(save_path).exists():
        request.files['file'].save(save_path)

    try:
        parsed = parse_dvp_excel(save_path, enrich_with_llm=True)
        parsed['parsed_checks'], form_mapping = _attach_form_oids(parsed['parsed_checks'], project)
        parsed['type_stats'] = _check_type_stats(parsed['parsed_checks'])
        # 预览是当前步骤，必须完整展示自动和待人工完善规则，供用户处理。
        rules = generate_rules(parsed['parsed_checks'])
        required_metrics = summarize_required_rules(parsed['parsed_checks'], rules)
        return jsonify({
            'code': 0,
            'data': {
                'filename': _dvp_display_filename(safe_name),
                'summary': {
                    'total_rows': parsed['total_rows'],
                    'type_stats': parsed['type_stats'],
                    'auto_count': sum(1 for r in rules if not r.get('needs_manual')),
                    'manual_count': sum(1 for r in rules if r.get('needs_manual')),
                },
                'classification_source': parsed.get('classification_source'),
                'classification_error': parsed.get('classification_error'),
                'rows': parsed['rows'],
                'parsed_checks': parsed['parsed_checks'],
                'rules': rules,
                'required_metrics': required_metrics,
                'form_mapping': form_mapping,
            },
        })
    except Exception as exc:
        return jsonify({'code': 500, 'message': f'解析失败: {exc}'}), 500
    finally:
        if delete_after and Path(save_path).exists():
            Path(save_path).unlink()


@app.route('/api/dvp/parse-stream', methods=['POST'])
def parse_dvp_stream():
    """SSE 流式解析 DVP：先推送总数，再分批分类推送进度，最后推送完整结果。"""
    try:
        save_path, delete_after, safe_name, project_id, project = _resolve_dvp_input(
            persist_project_file=False,
        )
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400

    ext = os.path.splitext(safe_name)[1].lower()
    if ext not in ('.xlsx', '.xls'):
        return jsonify({'code': 400, 'message': '仅支持 .xlsx / .xls 文件'}), 400

    if request.files.get('file') and request.files['file'].filename and not Path(save_path).exists():
        request.files['file'].save(save_path)

    def generate():
        try:
            from services.dvp_parser import enrich_local_checks_with_llm, read_dvp_rows, _fallback_classify
            rows = read_dvp_rows(save_path)
            total = len(rows)
            yield f"data: {json.dumps({'type': 'total', 'total': total}, ensure_ascii=False)}\n\n"

            if total == 0:
                yield f"data: {json.dumps({'type': 'done', 'message': '空文件'}, ensure_ascii=False)}\n\n"
                return

            def on_progress(completed, t):
                pass  # 进度在每批结束后由 yield 推送

            # 分批本地解析，避免外部 AI/代理超时让 SSE 长时间停在 0 条。
            batch_size = 10
            all_parsed_checks = []
            classification_source = 'local'
            classification_error = '已使用本地确定性规则模板解析；未覆盖的复杂写法已标记为需人工完善。'

            for start in range(0, total, batch_size):
                batch = rows[start:start + batch_size]
                yield f"data: {json.dumps({'type': 'progress', 'completed': len(all_parsed_checks), 'total': total, 'phase': 'classifying'}, ensure_ascii=False)}\n\n"
                batch_results = [_fallback_classify(r) for r in batch]

                all_parsed_checks.extend(batch_results)
                completed = len(all_parsed_checks)
                yield f"data: {json.dumps({'type': 'progress', 'completed': completed, 'total': total}, ensure_ascii=False)}\n\n"

            # 模板未命中的条目再使用“规则库结构参考 + AI”补充分类。调用失败
            # 会保留本地 CUSTOM/人工完善状态，不能让 AI 影响已验证模板结果。
            yield f"data: {json.dumps({'type': 'progress', 'completed': total, 'total': total, 'phase': 'ai_enrich'}, ensure_ascii=False)}\n\n"
            enrich = enrich_local_checks_with_llm(rows, all_parsed_checks)
            if enrich['enriched_count']:
                classification_source = 'local+llm'
            classification_error = enrich['message'] or classification_error

            # 构建完整结果
            from dataclasses import asdict as _asdict
            parsed_checks_dicts = [_asdict(p) for p in all_parsed_checks]
            parsed_checks_dicts, form_mapping = _attach_form_oids(parsed_checks_dicts, project)
            type_stats = _check_type_stats(parsed_checks_dicts)
            # 预览保留全部规则；门禁从“本地构建草案”开始生效。
            rules = generate_rules(parsed_checks_dicts)
            required_metrics = summarize_required_rules(parsed_checks_dicts, rules)

            result_data = {
                'filename': _dvp_display_filename(safe_name),
                'summary': {
                    'total_rows': total,
                    'type_stats': type_stats,
                    'auto_count': sum(1 for r in rules if not r.get('needs_manual')),
                    'manual_count': sum(1 for r in rules if r.get('needs_manual')),
                },
                'classification_source': classification_source,
                'classification_error': classification_error,
                'rows': [_asdict(r) for r in rows],
                'parsed_checks': parsed_checks_dicts,
                'rules': rules,
                'required_metrics': required_metrics,
                'form_mapping': form_mapping,
            }
            yield f"data: {json.dumps({'type': 'done', 'data': result_data}, ensure_ascii=False)}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc), 'traceback': traceback.format_exc()}, ensure_ascii=False)}\n\n"
        finally:
            if delete_after and Path(save_path).exists():
                Path(save_path).unlink()

    return Response(stream_with_context(generate()), mimetype='text/event-stream')


@app.route('/api/dvp/build', methods=['POST'])
def build_dvp():
    try:
        save_path, delete_after, safe_name, project_id, project = _resolve_dvp_input()
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400

    ext = os.path.splitext(safe_name)[1].lower()
    if ext not in ('.xlsx', '.xls'):
        return jsonify({'code': 400, 'message': '仅支持 .xlsx / .xls 文件'}), 400

    if request.files.get('file') and request.files['file'].filename and not Path(save_path).exists():
        request.files['file'].save(save_path)

    try:
        parsed = parse_dvp_excel(save_path, enrich_with_llm=True)
        parsed['parsed_checks'], form_mapping = _attach_form_oids(parsed['parsed_checks'], project)
        parsed['type_stats'] = _check_type_stats(parsed['parsed_checks'])
        executable_checks, pending_manual_checks = _next_step_checks(parsed['parsed_checks'])
        rules = generate_rules(executable_checks)
        required_metrics = summarize_required_rules(parsed['parsed_checks'], rules)

        record = None
        try:
            embedded_rules = [
                GeneratedRuleEmbedded(
                    rule_oid=r.get('rule_oid', ''),
                    rule_name=r.get('rule_name', ''),
                    rule_desc=r.get('rule_desc', ''),
                    scene=r.get('scene', 'LOGIC_CHECK'),
                    check_type=r.get('check_type', ''),
                    check_type_label=r.get('check_type_label', ''),
                    readable_rule=r.get('readable_rule', ''),
                    logic_expression=r.get('logic_expression', ''),
                    query_desc=r.get('query_desc', ''),
                    needs_manual=r.get('needs_manual', False),
                    manual_reason=r.get('manual_reason', ''),
                    detail=r.get('detail', {}),
                )
                for r in rules
            ]
            record = BuildRecord(
                project_id=project_id or '',
                filename=_dvp_display_filename(safe_name),
                total_rows=parsed['total_rows'],
                type_stats=parsed['type_stats'],
                required_metrics=required_metrics,
                rules=embedded_rules,
                created_at=datetime.utcnow(),
            )
            record.save()
        except Exception as db_exc:
            print(f'[warn] MongoDB 保存构建记录失败，降级到 JSON: {db_exc}')
            try:
                record = create_build_record(
                    project_id=project_id,
                    filename=_dvp_display_filename(safe_name),
                    total_rows=parsed['total_rows'],
                    type_stats=parsed['type_stats'],
                    rules=rules,
                    required_metrics=required_metrics,
                )
            except Exception as json_exc:
                print(f'[warn] JSON 保存构建记录也失败: {json_exc}')

        record_id = None
        if record:
            if isinstance(record, dict):
                record_id = record['id']
            else:
                record_id = str(record.id)

        return jsonify({
            'code': 0,
            'message': '构建完成',
            'data': {
                'record_id': record_id,
                'filename': _dvp_display_filename(safe_name),
                'summary': {
                    'total_rows': parsed['total_rows'],
                    'type_stats': parsed['type_stats'],
                    'auto_count': len(rules),
                    'manual_count': len(pending_manual_checks),
                },
                'excluded_manual_count': len(pending_manual_checks),
                'classification_source': parsed.get('classification_source'),
                'classification_error': parsed.get('classification_error'),
                'rules': rules,
                'required_metrics': required_metrics,
                'form_mapping': form_mapping,
            },
        })
    except Exception as exc:
        return jsonify({'code': 500, 'message': f'构建失败: {exc}'}), 500
    finally:
        if delete_after and Path(save_path).exists():
            Path(save_path).unlink()


@app.route('/api/dvp/build-stream', methods=['POST'])
def build_dvp_stream():
    """SSE 流式构建：解析进度 + 保存记录 + 完成结果。"""
    try:
        save_path, delete_after, safe_name, project_id, project = _resolve_dvp_input()
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400

    ext = os.path.splitext(safe_name)[1].lower()
    if ext not in ('.xlsx', '.xls'):
        return jsonify({'code': 400, 'message': '仅支持 .xlsx / .xls 文件'}), 400

    if request.files.get('file') and request.files['file'].filename and not Path(save_path).exists():
        request.files['file'].save(save_path)

    def generate():
        try:
            from services.dvp_parser import read_dvp_rows, _fallback_classify
            from dataclasses import asdict as _asdict

            rows = read_dvp_rows(save_path)
            total = len(rows)
            yield f"data: {json.dumps({'type': 'total', 'total': total, 'phase': 'classify'}, ensure_ascii=False)}\n\n"

            if total == 0:
                yield f"data: {json.dumps({'type': 'error', 'message': '空文件'}, ensure_ascii=False)}\n\n"
                return

            batch_size = 10
            all_parsed_checks = []
            classification_source = 'local'
            classification_error = '已使用本地确定性规则模板解析；未覆盖的复杂写法已标记为需人工完善。'

            for start in range(0, total, batch_size):
                batch = rows[start:start + batch_size]
                batch_results = [_fallback_classify(r) for r in batch]

                all_parsed_checks.extend(batch_results)
                completed = len(all_parsed_checks)
                yield f"data: {json.dumps({'type': 'progress', 'completed': completed, 'total': total, 'phase': 'classify'}, ensure_ascii=False)}\n\n"

            # 构建沿用预览的本地确定性结果，不能因外部 AI 超时而阻塞草案生成。
            classification_error = '已使用本地确定性规则模板解析；复杂写法已标记为需人工完善。'

            yield f"data: {json.dumps({'type': 'progress', 'completed': total, 'total': total, 'phase': 'save'}, ensure_ascii=False)}\n\n"

            parsed_checks_dicts = [_asdict(p) for p in all_parsed_checks]
            parsed_checks_dicts, form_mapping = _attach_form_oids(parsed_checks_dicts, project)
            type_stats = _check_type_stats(parsed_checks_dicts)
            executable_checks, pending_manual_checks = _next_step_checks(parsed_checks_dicts)
            rules = generate_rules(executable_checks)
            required_metrics = summarize_required_rules(parsed_checks_dicts, rules)

            record = None
            try:
                embedded_rules = [
                    GeneratedRuleEmbedded(
                        rule_oid=r.get('rule_oid', ''),
                        rule_name=r.get('rule_name', ''),
                        rule_desc=r.get('rule_desc', ''),
                        scene=r.get('scene', 'LOGIC_CHECK'),
                        check_type=r.get('check_type', ''),
                        check_type_label=r.get('check_type_label', ''),
                        readable_rule=r.get('readable_rule', ''),
                        logic_expression=r.get('logic_expression', ''),
                        query_desc=r.get('query_desc', ''),
                        needs_manual=r.get('needs_manual', False),
                        manual_reason=r.get('manual_reason', ''),
                        detail=r.get('detail', {}),
                    )
                    for r in rules
                ]
                record = BuildRecord(
                    project_id=project_id or '',
                    filename=_dvp_display_filename(safe_name),
                    total_rows=total,
                    type_stats=type_stats,
                    required_metrics=required_metrics,
                    rules=embedded_rules,
                    created_at=datetime.utcnow(),
                )
                record.save()
            except Exception as db_exc:
                print(f'[warn] MongoDB 保存构建记录失败，降级到 JSON: {db_exc}')
                try:
                    record = create_build_record(
                        project_id=project_id,
                        filename=_dvp_display_filename(safe_name),
                        total_rows=total,
                        type_stats=type_stats,
                        rules=rules,
                        required_metrics=required_metrics,
                    )
                except Exception as json_exc:
                    print(f'[warn] JSON 保存构建记录也失败: {json_exc}')


            record_id = None
            if record:
                if isinstance(record, dict):
                    record_id = record['id']
                else:
                    record_id = str(record.id)

            result_data = {
                'record_id': record_id,
                'filename': _dvp_display_filename(safe_name),
                'summary': {
                    'total_rows': total,
                    'type_stats': type_stats,
                    'auto_count': len(rules),
                    'manual_count': len(pending_manual_checks),
                },
                'excluded_manual_count': len(pending_manual_checks),
                'classification_source': classification_source,
                'classification_error': classification_error,
                'rules': rules,
                'required_metrics': required_metrics,
                'form_mapping': form_mapping,
            }
            yield f"data: {json.dumps({'type': 'done', 'data': result_data}, ensure_ascii=False)}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc), 'traceback': traceback.format_exc()}, ensure_ascii=False)}\n\n"
        finally:
            if delete_after and Path(save_path).exists():
                Path(save_path).unlink()

    return Response(stream_with_context(generate()), mimetype='text/event-stream')


@app.route('/api/admin/agent-config', methods=['GET'])
def admin_get_config():
    cfg = get_agent_config()
    return jsonify({'code': 0, 'data': cfg.to_safe_dict()})


@app.route('/api/admin/agent-config', methods=['PUT'])
def admin_save_config():
    data = request.get_json(silent=True) or {}
    try:
        cfg = save_agent_config(data)
        return jsonify({'code': 0, 'message': '配置已保存', 'data': cfg.to_safe_dict()})
    except Exception as exc:
        return jsonify({'code': 500, 'message': str(exc)}), 500


@app.route('/api/admin/models', methods=['GET'])
def admin_list_models():
    try:
        models = list_available_models()
        cfg = get_agent_config()
        return jsonify({
            'code': 0,
            'data': {
                'models': models,
                'default_model': cfg.default_model,
                'enabled_models': cfg.enabled_models or [],
            },
        })
    except Exception as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400


@app.route('/api/admin/chat', methods=['POST'])
def admin_chat():
    data = request.get_json(silent=True) or {}
    message = (data.get('message') or '').strip()
    if not message:
        return jsonify({'code': 400, 'message': '消息不能为空'}), 400
    try:
        result = chat_test(
            message=message,
            model=data.get('model'),
            session_id=data.get('session_id'),
        )
        return jsonify({'code': 0, 'data': result})
    except Exception as exc:
        return jsonify({'code': 500, 'message': str(exc)}), 500


@app.route('/api/admin/token-stats', methods=['GET'])
def admin_token_stats():
    return jsonify({'code': 0, 'data': get_token_stats()})


@app.route('/api/rdmp/config', methods=['GET'])
def rdmp_config():
    from models.account_config_store import get_effective_rdmp_base_url, get_effective_rdmp_token, to_safe_dict, load_account_config
    return jsonify({
        'code': 0,
        'data': {
            'base_url': get_effective_rdmp_base_url(),
            'has_token': bool(get_effective_rdmp_token()),
            'account': to_safe_dict(load_account_config()),
        },
    })


def _rdmp_params_from_request():
    payload = request.form.to_dict()
    if request.is_json:
        payload.update(request.get_json(silent=True) or {})

    dry_run = str(payload.get('dry_run', 'false')).lower() in ('1', 'true', 'yes')

    local_project_id = (payload.get('local_project_id') or payload.get('dvp_project_id') or '').strip()
    if local_project_id:
        from services.project_store import get_project, load_manifest, resolve_project_path
        from models.account_config_store import get_effective_rdmp_token
        project = get_project(local_project_id)
        if not project:
            raise ValueError('本地项目不存在')
        manifest = load_manifest(resolve_project_path(project))
        rdmp = manifest.get('rdmp') or {}
        # 账号重新登录会刷新全局 Token；项目 manifest 中的 Token 只是初始化时快照，
        # 可能已经过期。始终优先使用当前账号 Token，避免“已重新登录仍提示未登录”。
        token = (get_effective_rdmp_token() or rdmp.get('token') or '').strip()
        if not token:
            raise ValueError('缺少 RDMP Token')
        for key in ('project_id', 'version_id', 'snapshot_id'):
            if not rdmp.get(key):
                raise ValueError(f'项目 RDMP 上下文不完整，缺少 {key}')
        return {
            'base_url': rdmp.get('base_url') or RDMP_API_BASE,
            'token': token,
            'project_id': int(rdmp['project_id']),
            'version_id': int(rdmp['version_id']),
            'snapshot_id': int(rdmp['snapshot_id']),
            'dry_run': dry_run,
            'local_project_id': local_project_id,
        }

    from models.account_config_store import get_effective_rdmp_base_url, get_effective_rdmp_token
    base_url = (payload.get('rdmp_base_url') or get_effective_rdmp_base_url()).strip()
    token = (payload.get('rdmp_token') or get_effective_rdmp_token()).strip()

    def _int_field(name):
        raw = payload.get(name)
        if raw is None or raw == '':
            return None
        return int(raw)

    project_id = _int_field('project_id')
    version_id = _int_field('version_id')
    snapshot_id = _int_field('snapshot_id')

    missing = [n for n, v in [
        ('project_id', project_id),
        ('version_id', version_id),
        ('snapshot_id', snapshot_id),
    ] if v is None]
    if missing:
        raise ValueError(f'缺少 RDMP 参数: {", ".join(missing)}')
    if not token:
        raise ValueError('缺少 RDMP Token，请先在系统设置中获取')

    return {
        'base_url': base_url,
        'token': token,
        'project_id': project_id,
        'version_id': version_id,
        'snapshot_id': snapshot_id,
        'dry_run': dry_run,
        'local_project_id': '',
    }


def _load_push_selector_hints(project, rdmp_params):
    """只读取与当前项目/版本/快照一致的已发布规则路径提示。"""
    if not project:
        return {}
    from services.project_store import resolve_project_path
    from services.rule_selector_hints import load_rule_selector_hints
    return load_rule_selector_hints(
        resolve_project_path(project),
        project_id=rdmp_params['project_id'],
        version_id=rdmp_params['version_id'],
        snapshot_id=rdmp_params['snapshot_id'],
    )


@app.route('/api/dvp/push', methods=['POST'])
def push_dvp():
    try:
        rdmp_params = _rdmp_params_from_request()
        selected_check_types = _selected_build_check_types()
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400

    try:
        save_path, delete_after, safe_name, local_project_id, project = _resolve_dvp_input()
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400

    ext = os.path.splitext(safe_name)[1].lower()
    if ext not in ('.xlsx', '.xls'):
        return jsonify({'code': 400, 'message': '仅支持 .xlsx / .xls 文件'}), 400

    if request.files.get('file') and request.files['file'].filename and not Path(save_path).exists():
        request.files['file'].save(save_path)

    try:
        # 先解析 DVP 并生成规则草案（与构建预览保持一致，避免重复 OID）
        parsed = parse_dvp_excel(save_path, enrich_with_llm=True)
        parsed['parsed_checks'], form_mapping = _attach_form_oids(parsed['parsed_checks'], project)
        scoped_checks = _filter_checks_by_type(parsed['parsed_checks'], selected_check_types)
        executable_checks, pending_manual_checks = _next_step_checks(scoped_checks)
        rules = generate_rules(executable_checks)

        data = push_dvp_to_rdmp(
            executable_checks,
            rules,
            base_url=rdmp_params['base_url'],
            token=rdmp_params['token'],
            project_id=rdmp_params['project_id'],
            version_id=rdmp_params['version_id'],
            snapshot_id=rdmp_params['snapshot_id'],
            dry_run=rdmp_params['dry_run'],
            selector_hints=_load_push_selector_hints(project, rdmp_params),
        )
        required_metrics = summarize_required_rules(scoped_checks, rules, data['results'])
        data['required_metrics'] = required_metrics
        data['summary']['required_metrics'] = required_metrics
        data['summary']['excluded_manual'] = len(pending_manual_checks)
        data['summary']['excluded_manual_rules'] = _manual_rule_briefs(pending_manual_checks)
        data['excluded_manual_count'] = len(pending_manual_checks)
        data['selected_check_types'] = selected_check_types
        try:
            record = create_push_record(
                filename=_dvp_display_filename(safe_name),
                local_project_id=local_project_id,
                dry_run=rdmp_params['dry_run'],
                summary=data['summary'],
                results=data['results'],
            )
            data['push_record_id'] = record['id']
        except Exception as store_exc:
            print(f'[warn] 保存推送结果失败: {store_exc}')
        msg = '试运行完成' if rdmp_params['dry_run'] else '推送完成'
        data['form_mapping'] = form_mapping
        return jsonify({'code': 0, 'message': msg, 'data': data})
    except Exception as exc:
        return jsonify({'code': 500, 'message': f'推送失败: {exc}'}), 500
    finally:
        if delete_after and Path(save_path).exists():
            Path(save_path).unlink()


@app.route('/api/dvp/push-stream', methods=['POST'])
def push_dvp_stream():
    """SSE 流式推送：解析进度 + 逐条推送进度 + 完成结果。"""
    try:
        rdmp_params = _rdmp_params_from_request()
        selected_check_types = _selected_build_check_types()
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400

    try:
        save_path, delete_after, safe_name, local_project_id, project = _resolve_dvp_input()
    except ValueError as exc:
        return jsonify({'code': 400, 'message': str(exc)}), 400

    ext = os.path.splitext(safe_name)[1].lower()
    if ext not in ('.xlsx', '.xls'):
        return jsonify({'code': 400, 'message': '仅支持 .xlsx / .xls 文件'}), 400

    if request.files.get('file') and request.files['file'].filename and not Path(save_path).exists():
        request.files['file'].save(save_path)

    def generate():
        try:
            from services.dvp_parser import read_dvp_rows, _fallback_classify
            from dataclasses import asdict as _asdict

            # 阶段1：解析 Excel
            rows = read_dvp_rows(save_path)
            total = len(rows)
            yield f"data: {json.dumps({'type': 'total', 'total': total, 'phase': 'classify'}, ensure_ascii=False)}\n\n"

            if total == 0:
                yield f"data: {json.dumps({'type': 'error', 'message': '空文件'}, ensure_ascii=False)}\n\n"
                return

            # 阶段2：分批分类
            batch_size = 10
            all_parsed_checks = []
            classification_source = 'local'
            classification_error = '已使用本地确定性规则模板解析；未覆盖的复杂写法已标记为需人工完善。'

            for start in range(0, total, batch_size):
                batch = rows[start:start + batch_size]
                batch_results = [_fallback_classify(r) for r in batch]

                all_parsed_checks.extend(batch_results)
                completed = len(all_parsed_checks)
                yield f"data: {json.dumps({'type': 'progress', 'completed': completed, 'total': total, 'phase': 'classify'}, ensure_ascii=False)}\n\n"

            # 试运行/推送不再重新等待外部 AI；仅使用已验证的本地模板结果。
            classification_error = '已使用本地确定性规则模板解析；复杂写法已标记为需人工完善。'

            # 阶段3：生成规则
            parsed_checks_dicts = [_asdict(p) for p in all_parsed_checks]
            parsed_checks_dicts, form_mapping = _attach_form_oids(parsed_checks_dicts, project)
            scoped_checks = _filter_checks_by_type(parsed_checks_dicts, selected_check_types)
            executable_checks, pending_manual_checks = _next_step_checks(scoped_checks)
            rules = generate_rules(executable_checks)

            # 阶段4：逐条推送
            push_total = len(executable_checks)
            yield f"data: {json.dumps({'type': 'total', 'total': push_total, 'phase': 'push'}, ensure_ascii=False)}\n\n"

            from services.rdmp_rule_pusher import push_dvp_to_rdmp
            progress_queue = Queue()
            outcome = {}

            def on_push_progress(completed, t, result):
                progress_queue.put({
                    'event_type': 'progress',
                    'completed': completed,
                    'total': t,
                    'seq': result.seq,
                    'rule_oid': result.rule_oid,
                    'rule_name': result.rule_name,
                    'check_type': result.check_type,
                    'status': result.status,
                    'message': result.message,
                })

            def on_push_status(stage, message, item):
                progress_queue.put({
                    'event_type': 'status',
                    'stage': stage,
                    'message': message,
                    'item': item,
                })

            def run_push():
                try:
                    outcome['data'] = push_dvp_to_rdmp(
                        executable_checks,
                        rules,
                        base_url=rdmp_params['base_url'],
                        token=rdmp_params['token'],
                        project_id=rdmp_params['project_id'],
                        version_id=rdmp_params['version_id'],
                        snapshot_id=rdmp_params['snapshot_id'],
                        dry_run=rdmp_params['dry_run'],
                        on_progress=on_push_progress,
                        on_status=on_push_status,
                        selector_hints=_load_push_selector_hints(project, rdmp_params),
                    )
                except Exception as exc:
                    outcome['error'] = exc
                    outcome['traceback'] = traceback.format_exc()
                finally:
                    progress_queue.put(None)

            Thread(target=run_push, daemon=True).start()
            pushed_count = 0
            while True:
                try:
                    item = progress_queue.get(timeout=10)
                except Empty:
                    # 防止网关/浏览器将长耗时 RDMP 请求误判为连接中断。
                    yield f"data: {json.dumps({'type': 'status', 'phase': 'push', 'stage': 'waiting', 'completed': pushed_count, 'total': push_total, 'message': '仍在等待 RDMP 响应；单条请求最长等待 20 秒。'}, ensure_ascii=False)}\n\n"
                    continue
                if item is None:
                    break
                if item.get('event_type') == 'status':
                    yield f"data: {json.dumps({'type': 'status', 'phase': 'push', **item}, ensure_ascii=False)}\n\n"
                    continue
                pushed_count = item['completed']
                yield f"data: {json.dumps({'type': 'progress', 'completed': pushed_count, 'total': item['total'], 'phase': 'push', 'item': item}, ensure_ascii=False)}\n\n"

            if outcome.get('error'):
                raise outcome['error']
            data = outcome['data']
            required_metrics = summarize_required_rules(scoped_checks, rules, data['results'])
            data['required_metrics'] = required_metrics
            data['summary']['required_metrics'] = required_metrics
            data['summary']['excluded_manual'] = len(pending_manual_checks)
            data['summary']['excluded_manual_rules'] = _manual_rule_briefs(pending_manual_checks)
            data['excluded_manual_count'] = len(pending_manual_checks)
            data['selected_check_types'] = selected_check_types
            try:
                record = create_push_record(
                    filename=_dvp_display_filename(safe_name),
                    local_project_id=local_project_id,
                    dry_run=rdmp_params['dry_run'],
                    summary=data['summary'],
                    results=data['results'],
                )
                data['push_record_id'] = record['id']
            except Exception as store_exc:
                print(f'[warn] 保存推送结果失败: {store_exc}')

            data['form_mapping'] = form_mapping
            yield f"data: {json.dumps({'type': 'done', 'data': data, 'dry_run': rdmp_params['dry_run']}, ensure_ascii=False)}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc), 'traceback': traceback.format_exc()}, ensure_ascii=False)}\n\n"
        finally:
            if delete_after and Path(save_path).exists():
                Path(save_path).unlink()

    return Response(stream_with_context(generate()), mimetype='text/event-stream')


@app.route('/api/dvp/push-history', methods=['GET'])
def push_history():
    project_id = (request.args.get('project_id') or '').strip() or None
    if not project_id:
        return jsonify({'code': 400, 'message': '请选择项目后读取记录'}), 400
    records = list_push_records(project_id, limit=20)
    for record in records:
        record['created_at'] = format_beijing_time(record['created_at'])
    return jsonify({'code': 0, 'data': records})


@app.route('/api/dvp/push-history/<record_id>', methods=['GET'])
def push_history_detail(record_id):
    project_id = (request.args.get('project_id') or '').strip()
    if not project_id:
        return jsonify({'code': 400, 'message': '请选择项目后读取记录'}), 400
    record = get_push_record(record_id)
    if not record or record.get('local_project_id') != project_id:
        return jsonify({'code': 404, 'message': '推送记录不存在'}), 404
    record['created_at'] = format_beijing_time(record['created_at'])
    return jsonify({'code': 0, 'data': record})


@app.route('/api/dvp/push-history/<record_id>', methods=['DELETE'])
def delete_push_history(record_id):
    project_id = (request.args.get('project_id') or '').strip()
    if not project_id:
        return jsonify({'code': 400, 'message': '请选择项目后删除记录'}), 400
    if not delete_push_record(record_id, local_project_id=project_id):
        return jsonify({'code': 404, 'message': '当前项目中记录不存在'}), 404
    return jsonify({'code': 0, 'message': '推送与试运行记录已删除'})


@app.route('/api/dvp/history', methods=['GET'])
def build_history():
    project_id = (request.args.get('project_id') or '').strip()
    if not project_id:
        return jsonify({'code': 400, 'message': '请选择项目后读取记录'}), 400
    try:
        records = BuildRecord.objects(project_id=project_id).limit(20) if project_id else BuildRecord.objects().limit(20)
        data = [{
            'id': str(r.id),
            'project_id': r.project_id,
            'filename': r.filename,
            'total_rows': r.total_rows,
            'type_stats': r.type_stats,
            'required_metrics': r.required_metrics or {},
            'rule_count': len(r.rules),
            'created_at': format_beijing_time(r.created_at),
        } for r in records]
        return jsonify({'code': 0, 'data': data})
    except Exception as exc:
        print(f'[warn] MongoDB 读取历史失败，降级到 JSON: {exc}')
        try:
            data = list_build_records(limit=20, project_id=project_id or None)
            for item in data:
                item['created_at'] = format_beijing_time(item['created_at'])
            return jsonify({'code': 0, 'data': data})
        except Exception as json_exc:
            return jsonify({'code': 0, 'data': [], 'message': f'历史记录不可用: {json_exc}'})


@app.route('/api/dvp/history/<record_id>', methods=['GET'])
def build_history_detail(record_id):
    project_id = (request.args.get('project_id') or '').strip()
    if not project_id:
        return jsonify({'code': 400, 'message': '请选择项目后读取记录'}), 400
    try:
        record = BuildRecord.objects.get(id=record_id)
        if record.project_id != project_id:
            return jsonify({'code': 404, 'message': '当前项目中记录不存在'}), 404
        rules = [{
            'rule_oid': r.rule_oid,
            'rule_name': r.rule_name,
            'rule_desc': r.rule_desc,
            'check_type': r.check_type,
            'check_type_label': r.check_type_label,
            'readable_rule': r.readable_rule,
            'logic_expression': r.logic_expression,
            'query_desc': r.query_desc,
            'needs_manual': r.needs_manual,
            'manual_reason': r.manual_reason,
            'detail': r.detail,
        } for r in record.rules]
        return jsonify({
            'code': 0,
            'data': {
                'id': str(record.id),
                'project_id': record.project_id,
                'filename': record.filename,
                'total_rows': record.total_rows,
                'type_stats': record.type_stats,
                'required_metrics': record.required_metrics or {},
                'created_at': format_beijing_time(record.created_at),
                'rules': rules,
            },
        })
    except Exception as exc:
        print(f'[warn] MongoDB 读取历史详情失败({record_id})，降级到 JSON: {exc}')
        try:
            record = get_build_record(record_id)
            if not record or record.get('project_id') != project_id:
                return jsonify({'code': 404, 'message': '记录不存在'}), 404
            return jsonify({
                'code': 0,
                'data': {
                    'id': record['id'],
                    'project_id': record['project_id'],
                    'filename': record['filename'],
                    'total_rows': record['total_rows'],
                    'type_stats': record['type_stats'],
                    'required_metrics': record.get('required_metrics', {}),
                    'created_at': format_beijing_time(record['created_at']),
                    'rules': record.get('rules', []),
                },
            })
        except Exception:
            return jsonify({'code': 404, 'message': '记录不存在'}), 404


@app.route('/api/dvp/history/<record_id>', methods=['DELETE'])
def delete_build_history(record_id):
    project_id = (request.args.get('project_id') or '').strip()
    if not project_id:
        return jsonify({'code': 400, 'message': '请选择项目后删除记录'}), 400
    try:
        record = BuildRecord.objects.get(id=record_id)
        if record.project_id != project_id:
            return jsonify({'code': 404, 'message': '当前项目中记录不存在'}), 404
        record.delete()
        return jsonify({'code': 0, 'message': '构建记录已删除'})
    except Exception as exc:
        print(f'[warn] MongoDB 删除历史失败({record_id})，降级到 JSON: {exc}')
        try:
            if delete_build_record(record_id, project_id=project_id):
                return jsonify({'code': 0, 'message': '构建记录已删除'})
            return jsonify({'code': 404, 'message': '记录不存在'}), 404
        except Exception:
            return jsonify({'code': 404, 'message': '记录不存在'}), 404


# ---------- 问题上报 / 反馈 ----------
@app.route('/api/feedback', methods=['POST'])
def create_feedback_api():
    # 支持 multipart（含截图附件）或 JSON 两种提交方式
    if request.content_type and request.content_type.startswith('multipart/form-data'):
        form = request.form
        title = (form.get('title') or '').strip()
        description = (form.get('description') or '').strip()
        type_ = form.get('type') or 'bug'
        severity = form.get('severity') or 'medium'
        steps = form.get('steps') or ''
        environment = form.get('environment') or ''
        contact = form.get('contact') or ''
        source_page = form.get('source_page') or ''
        feedback_id = uuid.uuid4().hex[:12]
        attachments = []
        for f in request.files.getlist('screenshots'):
            if f and f.filename:
                data = f.read()
                if data:
                    attachments.append(save_attachment_file(feedback_id, f.filename, data))
    else:
        data = request.get_json(silent=True) or {}
        title = (data.get('title') or '').strip()
        description = (data.get('description') or '').strip()
        type_ = data.get('type') or 'bug'
        severity = data.get('severity') or 'medium'
        steps = data.get('steps') or ''
        environment = data.get('environment') or ''
        contact = data.get('contact') or ''
        source_page = data.get('source_page') or ''
        feedback_id = None
        attachments = data.get('attachments') or []

    if not title:
        return jsonify({'code': 400, 'message': '请填写问题标题'}), 400
    if not description:
        return jsonify({'code': 400, 'message': '请填写问题描述'}), 400

    record = create_feedback(
        feedback_id=feedback_id,
        title=title,
        description=description,
        type=type_,
        severity=severity,
        steps=steps,
        environment=environment,
        contact=contact,
        source_page=source_page,
        attachments=attachments,
    )
    return jsonify({'code': 0, 'message': '已提交，感谢反馈', 'data': record})


@app.route('/api/feedback', methods=['GET'])
def list_feedback_api():
    type_ = request.args.get('type') or None
    status = request.args.get('status') or None
    keyword = request.args.get('keyword') or None
    try:
        page = int(request.args.get('page', 1) or 1)
        size = int(request.args.get('size', 20) or 20)
    except (TypeError, ValueError):
        page, size = 1, 20
    result = list_feedback(type=type_, status=status, keyword=keyword, page=page, size=size)
    return jsonify({'code': 0, 'data': result})


@app.route('/api/feedback/<feedback_id>', methods=['GET'])
def get_feedback_api(feedback_id):
    item = get_feedback(feedback_id)
    if not item:
        return jsonify({'code': 404, 'message': '记录不存在'}), 404
    return jsonify({'code': 0, 'data': item})


@app.route('/api/feedback/<feedback_id>', methods=['PUT'])
def update_feedback_api(feedback_id):
    data = request.get_json(silent=True) or {}
    item = update_feedback(feedback_id, **data)
    if not item:
        return jsonify({'code': 404, 'message': '记录不存在'}), 404
    return jsonify({'code': 0, 'message': '已更新', 'data': item})


@app.route('/api/feedback/<feedback_id>', methods=['DELETE'])
def delete_feedback_api(feedback_id):
    ok = delete_feedback(feedback_id)
    if not ok:
        return jsonify({'code': 404, 'message': '记录不存在'}), 404
    return jsonify({'code': 0, 'message': '已删除'})


@app.route('/api/feedback/attachments/<filename>', methods=['GET'])
def feedback_attachment_api(filename):
    if not filename or '..' in filename or '/' in filename or '\\' in filename:
        return jsonify({'code': 400, 'message': '非法文件名'}), 400
    path = ATTACH_DIR / filename
    if not path.exists() or not path.is_file():
        return jsonify({'code': 404, 'message': '附件不存在'}), 404
    return send_file(path)


# ---- 生产模式：托管前端构建产物（Vue SPA） ----
_FRONTEND_DIST = Path(__file__).resolve().parent.parent / 'frontend' / 'dist'


@app.route('/assets/<path:filename>')
def frontend_assets(filename):
    file = _FRONTEND_DIST / 'assets' / filename
    if file.exists():
        return send_file(str(file))
    return jsonify({'error': 'Not found'}), 404


@app.route('/', defaults={'path': ''})
@app.route('/<path:path>')
def frontend_spa(path):
    # 不拦截 API 路径
    if path.startswith('api/'):
        return jsonify({'error': 'Not found'}), 404
    index = _FRONTEND_DIST / 'index.html'
    if index.exists():
        return send_file(str(index))
    return jsonify({'message': '前端未构建，仅 API 模式运行', 'docs': '/api/health'}), 200


if __name__ == '__main__':
    port = int(os.getenv('API_PORT', 59288))
    debug = os.getenv('FLASK_DEBUG', 'false').lower() in ('1', 'true')
    app.run(host='0.0.0.0', port=port, debug=debug)
