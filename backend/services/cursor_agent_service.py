import json
import os
import re
import sys
import time as _time_mod
from datetime import datetime
from typing import Any, Optional

# ---- Windows 兼容性补丁 ----
# Cursor SDK 的 _bridge._read_discovery 使用 selectors.DefaultSelector() 注册
# 子进程 stderr 文件描述符，但 Windows 的 select() 只支持 socket，
# 导致 WinError 10038。这里替换为基于轮询的 selector。
if sys.platform == 'win32':
    import selectors as _selectors

    class _PollSelector(_selectors.BaseSelector):
        """Windows 下用 sleep+非阻塞读替代 select()，避免 WinError 10038。"""

        def __init__(self):
            self._fds = {}

        def register(self, fileobj, events, data=None):
            key = _selectors.SelectorKey(fileobj, fileobj if isinstance(fileobj, int) else fileobj.fileno(),
                                         events, data)
            self._fds[key.fd] = key
            return key

        def unregister(self, fileobj):
            fd = fileobj if isinstance(fileobj, int) else fileobj.fileno()
            return self._fds.pop(fd, None)

        def select(self, timeout=None):
            if timeout and timeout > 0:
                _time_mod.sleep(timeout)
            return []

        def get_map(self):
            return self._fds

        def close(self):
            self._fds.clear()

    _selectors.DefaultSelector = _PollSelector

from cursor_sdk import Agent, AgentOptions, Cursor, CursorAgentError, LocalAgentOptions

from config import BASE_DIR
from utils.time_format import format_beijing_time
from models.agent_config import AgentConfig, ChatMessageEmbedded, ChatSession, TokenUsageLog
from models.agent_config_store import DEFAULT_CLASSIFICATION_PROMPT, DEFAULT_CHAT_SYSTEM_PROMPT, FileAgentConfig, mirror_agent_config_to_file, resolve_cursor_api_key

CHECK_TYPE_LABELS = {
    'REQUIRED': '必填核查',
    'CONDITIONAL_REQUIRED': '条件必填核查',
    'COMPARISON': '比较/范围核查',
    'CUSTOM': '自定义逻辑核查',
}


class CursorNotConfiguredError(Exception):
    pass


def get_agent_config():
    return AgentConfig.get_singleton()


def set_workspace_cwd(path: str):
    """由项目初始化自动设置 Cursor 工作目录，不在超级管理中配置。"""
    cfg = get_agent_config()
    path = (path or '').strip()
    if not path:
        return cfg
    if isinstance(cfg, FileAgentConfig):
        cfg.workspace_cwd = path
        cfg.updated_at = datetime.utcnow()
        cfg.save()
        return cfg
    cfg.workspace_cwd = path
    cfg.updated_at = datetime.utcnow()
    cfg.save()
    return cfg


def save_agent_config(data: dict):
    cfg = get_agent_config()
    if isinstance(cfg, FileAgentConfig):
        if data.get('cursor_api_key'):
            cfg.cursor_api_key = data['cursor_api_key'].strip()
        if 'default_model' in data:
            cfg.default_model = data['default_model']
        if 'enabled_models' in data:
            cfg.enabled_models = data['enabled_models']
        cfg.updated_at = datetime.utcnow()
        cfg.save()
        return cfg

    if data.get('cursor_api_key'):
        cfg.cursor_api_key = data['cursor_api_key'].strip()
    if 'default_model' in data:
        cfg.default_model = data['default_model']
    if 'enabled_models' in data:
        cfg.enabled_models = data['enabled_models']
    cfg.updated_at = datetime.utcnow()
    cfg.save()
    mirror_agent_config_to_file(cfg)
    return cfg


def _resolve_api_key(cfg: AgentConfig) -> str:
    key = resolve_cursor_api_key(cfg)
    if not key:
        raise CursorNotConfiguredError('请先在超级管理中配置 Cursor API Key')
    return key


def _resolve_model(cfg: AgentConfig, model: Optional[str] = None) -> str:
    return model or cfg.default_model or 'composer-2.5'


def _resolve_cwd(cfg: AgentConfig) -> str:
    cwd = (getattr(cfg, 'workspace_cwd', None) or '').strip()
    if cwd and os.path.isdir(cwd):
        return cwd
    return os.getcwd()


def list_available_models() -> list[dict]:
    cfg = get_agent_config()
    api_key = _resolve_api_key(cfg)
    try:
        models = Cursor.models.list(api_key=api_key)
        return [
            {
                'id': m.id,
                'name': getattr(m, 'name', m.id),
                'is_default': m.id == cfg.default_model,
            }
            for m in models
        ]
    except Exception:
        return [{'id': m, 'name': m, 'is_default': m == cfg.default_model}
                for m in (cfg.enabled_models or ['composer-2.5'])]


def _estimate_tokens(prompt: str, response: str) -> int:
    return max(1, (len(prompt) + len(response)) // 4)


def _log_usage(
    *,
    operation: str,
    model: str,
    prompt: str,
    response: str,
    run_id: str = '',
    agent_id: str = '',
    status: str = 'success',
    error_message: str = '',
) -> dict:
    estimated = _estimate_tokens(prompt, response)
    log_entry = {
        'operation': operation,
        'model': model,
        'prompt_chars': len(prompt),
        'response_chars': len(response),
        'estimated_tokens': estimated,
        'run_id': run_id or '',
        'agent_id': agent_id or '',
        'status': status,
        'error_message': error_message,
        'created_at': datetime.utcnow().isoformat(),
    }
    try:
        TokenUsageLog(**log_entry).save()
    except Exception:
        usage_file = BASE_DIR / 'data' / 'token_usage.jsonl'
        usage_file.parent.mkdir(exist_ok=True)
        with open(usage_file, 'a', encoding='utf-8') as f:
            f.write(json.dumps(log_entry, ensure_ascii=False) + '\n')
    return {
        'estimated_tokens': estimated,
        'prompt_chars': len(prompt),
        'response_chars': len(response),
    }


def _run_prompt(prompt: str, *, operation: str, model: Optional[str] = None, system: str = '') -> dict:
    cfg = get_agent_config()
    api_key = _resolve_api_key(cfg)
    model_id = _resolve_model(cfg, model)
    cwd = _resolve_cwd(cfg)

    full_prompt = f'{system}\n\n{prompt}'.strip() if system else prompt

    max_retries = 2
    last_exc = None
    for attempt in range(1, max_retries + 1):
        try:
            with Agent.create(
                model=model_id,
                api_key=api_key,
                local=LocalAgentOptions(cwd=cwd),
            ) as agent:
                run = agent.send(full_prompt)
                run_result = run.wait()
                text = run.text() or ''

            usage = _log_usage(
                operation=operation,
                model=model_id,
                prompt=full_prompt,
                response=text,
                run_id=getattr(run_result, 'run_id', '') or '',
            )
            return {'text': text, 'usage': usage, 'model': model_id}
        except CursorAgentError as exc:
            last_exc = exc
            _log_usage(
                operation=operation,
                model=model_id,
                prompt=full_prompt,
                response='',
                status='error',
                error_message=str(exc),
            )
            if attempt < max_retries:
                import time as _time
                _time.sleep(1 * attempt)
                continue
            raise RuntimeError(f'Cursor Agent 启动失败: {exc}') from exc
        except OSError as exc:
            # Windows WinError 10038: socket 已关闭，重试
            last_exc = exc
            _log_usage(
                operation=operation,
                model=model_id,
                prompt=full_prompt,
                response='',
                status='error',
                error_message=f'OS Error: {exc}',
            )
            if attempt < max_retries:
                import time as _time
                _time.sleep(1 * attempt)
                continue
            raise RuntimeError(f'Cursor Agent 网络错误（Windows socket）: {exc}') from exc

    raise RuntimeError(f'Cursor Agent 运行失败（已重试 {max_retries} 次）: {last_exc}')


def _extract_json_array(text: str) -> list:
    text = text.strip()
    try:
        data = json.loads(text)
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and 'results' in data:
            return data['results']
    except json.JSONDecodeError:
        pass

    match = re.search(r'\[[\s\S]*\]', text)
    if match:
        return json.loads(match.group())
    raise ValueError('无法解析 Cursor 返回的 JSON')


def classify_rows_with_cursor(rows) -> list:
    from services.dvp_parser import DvpRow, ParsedCheck, _normalize_seq, _regex_extract_from_desc
    if not rows:
        return []

    cfg = get_agent_config()
    system = DEFAULT_CLASSIFICATION_PROMPT

    payload = [
        {
            'seq': _normalize_seq(row.seq, i + 1),
            'visit': row.visit,
            'form_name': row.form_name,
            'field_label': row.field_label,
            'query_desc': row.query_desc,
        }
        for i, row in enumerate(rows)
    ]
    prompt = f'请对以下 DVP 核查条目进行分类：\n{json.dumps(payload, ensure_ascii=False, indent=2)}'

    resp = _run_prompt(prompt, operation='classify', system=system)
    items = _extract_json_array(resp['text'])

    by_seq: dict[str, dict] = {}
    for i, it in enumerate(items):
        seq_key = str(_normalize_seq(it.get('seq'), i + 1))
        by_seq[seq_key] = it
        by_seq[str(i + 1)] = it

    results: list[ParsedCheck] = []

    for i, row in enumerate(rows):
        seq = _normalize_seq(row.seq, i + 1)
        base = {
            'dvp_row': {
                'seq': seq,
                'check_id': row.check_id,
                'visit': row.visit,
                'form_name': row.form_name,
                'field_label': row.field_label,
                'query_desc': row.query_desc,
                'check_method': row.check_method,
                'row_index': row.row_index,
            }
        }
        item = by_seq.get(str(seq)) or (items[i] if i < len(items) and len(items) == len(rows) else None)

        if not item:
            results.append(ParsedCheck(
                check_type='CUSTOM',
                check_type_label='自定义逻辑核查',
                target_field='',
                needs_manual=True,
                manual_reason='Cursor 未返回该条分类结果，无法从质疑描述解析表达式字段',
                confidence='low',
                **base,
            ))
            continue

        check_type = str(item.get('check_type', 'CUSTOM')).upper()
        if check_type not in CHECK_TYPE_LABELS:
            check_type = 'CUSTOM'

        target_field = item.get('target_field') or ''
        condition_field = item.get('condition_field') or ''
        condition_value = item.get('condition_value') or ''
        needs_manual = bool(item.get('needs_manual', check_type in ('COMPARISON', 'CUSTOM')))
        manual_reason = item.get('manual_reason') or ''
        confidence = item.get('confidence') or 'medium'
        target_from_fallback = False

        # 兜底抽取：Cursor 未产出目标字段时，先从质疑描述正则抽取；
        # 仍为空的 REQUIRED 条目退化为核查变量标签（该列即被核查的 RDMP 字段，必填目标=它）。
        if not target_field and row.query_desc:
            rx = _regex_extract_from_desc(row.query_desc)
            if rx and rx.get('target_field'):
                target_field = rx['target_field']
                target_from_fallback = True
                if check_type == 'CONDITIONAL_REQUIRED':
                    condition_field = condition_field or rx.get('condition_field', '')
                    condition_value = condition_value or rx.get('condition_value', '')
        if not target_field and check_type == 'REQUIRED' and row.field_label:
            target_field = row.field_label
            target_from_fallback = True

        # 兜底已定位目标字段 → 可自动生成表达式（不再强制人工）
        if target_from_fallback and target_field:
            if check_type == 'REQUIRED' or (condition_field and condition_value):
                needs_manual = False
                manual_reason = ''
                confidence = 'low'
            else:
                needs_manual = True
                manual_reason = '目标字段已定位，但条件字段/条件值需人工确认'

        if check_type == 'REQUIRED' and not target_field:
            needs_manual = True
            manual_reason = manual_reason or '无法从质疑描述解析目标字段'
        if check_type == 'CONDITIONAL_REQUIRED' and (not target_field or not condition_field or not condition_value):
            needs_manual = True
            manual_reason = manual_reason or '无法从质疑描述完整解析目标字段、条件字段或条件值'

        results.append(ParsedCheck(
            check_type=check_type,
            check_type_label=item.get('check_type_label') or CHECK_TYPE_LABELS[check_type],
            target_field=target_field,
            condition_field=condition_field,
            condition_value=condition_value,
            needs_manual=needs_manual,
            manual_reason=manual_reason,
            confidence=confidence,
            **base,
        ))

    return results


def chat_test(*, message: str, model: Optional[str] = None, session_id: Optional[str] = None) -> dict:
    cfg = get_agent_config()
    api_key = _resolve_api_key(cfg)
    model_id = _resolve_model(cfg, model)
    cwd = _resolve_cwd(cfg)
    system = DEFAULT_CHAT_SYSTEM_PROMPT

    session = None
    if session_id:
        try:
            session = ChatSession.objects.get(id=session_id)
        except Exception:
            session = None
    prompt = f'[系统指令]\n{system}\n\n[用户]\n{message}' if system else message

    if session and session.agent_id:
        try:
            with Agent.resume(
                session.agent_id,
                AgentOptions(api_key=api_key),
            ) as agent:
                run = agent.send(prompt)
                reply = run.text()
                usage = _log_usage(
                    operation='chat',
                    model=model_id,
                    prompt=prompt,
                    response=reply,
                    agent_id=session.agent_id,
                    run_id=getattr(run.wait(), 'run_id', '') if hasattr(run, 'wait') else '',
                )
                _append_session_message(session, 'user', message)
                _append_session_message(session, 'assistant', reply)
                return {
                    'reply': reply,
                    'session_id': str(session.id),
                    'agent_id': session.agent_id,
                    'usage': usage,
                    'model': model_id,
                }
        except Exception:
            session = None

    with Agent.create(
        model=model_id,
        api_key=api_key,
        local=LocalAgentOptions(cwd=cwd),
    ) as agent:
        run = agent.send(prompt)
        reply = run.text()
        run_result = run.wait()
        usage = _log_usage(
            operation='chat_test' if not session_id else 'chat',
            model=model_id,
            prompt=prompt,
            response=reply,
            agent_id=agent.agent_id,
            run_id=getattr(run_result, 'run_id', '') or '',
        )

        if session:
            session.agent_id = agent.agent_id
            _append_session_message(session, 'user', message)
            _append_session_message(session, 'assistant', reply)
            sid = str(session.id)
        else:
            new_session = ChatSession(
                agent_id=agent.agent_id,
                title=message[:30],
                model=model_id,
                messages=[
                    ChatMessageEmbedded(role='user', content=message),
                    ChatMessageEmbedded(role='assistant', content=reply),
                ],
            )
            new_session.save()
            sid = str(new_session.id)

        return {
            'reply': reply,
            'session_id': sid,
            'agent_id': agent.agent_id,
            'usage': usage,
            'model': model_id,
        }


def _append_session_message(session: ChatSession, role: str, content: str):
    session.messages.append(ChatMessageEmbedded(role=role, content=content))
    from datetime import datetime
    session.updated_at = datetime.utcnow()
    session.save()


def _log_field(log, key: str, default=None):
    if isinstance(log, dict):
        return log.get(key, default)
    return getattr(log, key, default)


def get_token_stats() -> dict:
    logs = []
    try:
        logs = list(TokenUsageLog.objects())
    except Exception:
        usage_file = BASE_DIR / 'data' / 'token_usage.jsonl'
        if usage_file.exists():
            with open(usage_file, encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line:
                        logs.append(json.loads(line))
    total_requests = len(logs)
    total_tokens = sum(_log_field(l, 'estimated_tokens', 0) or 0 for l in logs)
    total_prompt = sum(_log_field(l, 'prompt_chars', 0) or 0 for l in logs)
    total_response = sum(_log_field(l, 'response_chars', 0) or 0 for l in logs)

    by_model: dict[str, dict] = {}
    by_operation: dict[str, dict] = {}
    for log in logs:
        model = _log_field(log, 'model') or 'unknown'
        op = _log_field(log, 'operation') or 'unknown'
        tokens = _log_field(log, 'estimated_tokens', 0) or 0
        by_model.setdefault(model, {'count': 0, 'tokens': 0})
        by_model[model]['count'] += 1
        by_model[model]['tokens'] += tokens
        by_operation.setdefault(op, {'count': 0, 'tokens': 0})
        by_operation[op]['count'] += 1
        by_operation[op]['tokens'] += tokens

    recent = []
    for l in logs[-20:][::-1]:
        created_at = _log_field(l, 'created_at')
        if hasattr(created_at, 'isoformat'):
            created_at = created_at.isoformat()
        recent.append({
            'operation': _log_field(l, 'operation', ''),
            'model': _log_field(l, 'model', ''),
            'estimated_tokens': _log_field(l, 'estimated_tokens', 0) or 0,
            'status': _log_field(l, 'status', ''),
            'created_at': format_beijing_time(created_at),
        })

    return {
        'total_requests': total_requests,
        'total_estimated_tokens': total_tokens,
        'total_prompt_chars': total_prompt,
        'total_response_chars': total_response,
        'by_model': by_model,
        'by_operation': by_operation,
        'recent_logs': recent,
        'note': 'Token 为字符数/4 估算值，实际计费以 Cursor 控制台为准',
    }
