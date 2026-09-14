import shutil
import tempfile
import threading
from pathlib import Path

from services.knowledge_base import KNOWLEDGE_BASE
from services.project_store import (
    get_learning_source_dir,
    list_projects,
    load_manifest,
    resolve_project_path,
    save_manifest,
    save_progress,
    update_project_status,
)
from services.rdmp_client import RdmpApiError
from services.rdmp_sync import RdmpProjectSync

_running_inits: set[str] = set()


def _clear_dir_contents(path: Path):
    if not path.exists():
        return
    for item in path.iterdir():
        if item.is_dir():
            shutil.rmtree(item)
        else:
            item.unlink()


def _replace_reinit_cache(root: Path, stage_root: Path):
    """在完整暂存同步成功后，再替换项目学习资料和 RDMP 缓存。

    重新初始化是一次读外部 RDMP、写本地缓存的长任务。旧实现会在鉴权前清空
    ``learning/`` 与 ``rdmp/``；Token 失效、网络超时或 RDMP 异常时，用户就会
    同时失去上一次可用缓存。这里以目录级事务保留旧数据，任一步替换失败时恢复。
    """
    cache_names = ('learning', 'rdmp')
    backup_root = Path(tempfile.mkdtemp(prefix='.reinit-backup-', dir=root))
    moved_old: list[str] = []
    moved_new: list[str] = []
    try:
        for name in cache_names:
            current = root / name
            if current.exists():
                current.rename(backup_root / name)
                moved_old.append(name)
        for name in cache_names:
            staged = stage_root / name
            if not staged.exists():
                raise RuntimeError(f'重新初始化暂存结果缺少 {name}/')
            staged.rename(root / name)
            moved_new.append(name)
    except Exception:
        # 当前目录中可能已有部分新缓存，先移走；再按原状恢复旧缓存。
        for name in moved_new:
            current = root / name
            if current.exists():
                shutil.rmtree(current)
        for name in moved_old:
            previous = backup_root / name
            if previous.exists():
                previous.rename(root / name)
        raise
    finally:
        shutil.rmtree(backup_root, ignore_errors=True)


def _copy_learning_materials(local_path: str):
    learning_dir = Path(local_path) / 'learning'
    learning_dir.mkdir(parents=True, exist_ok=True)

    source = get_learning_source_dir()
    if source.is_dir():
        for item in source.iterdir():
            if item.is_file():
                shutil.copy2(item, learning_dir / item.name)

    import json
    with open(learning_dir / 'knowledge_summary.json', 'w', encoding='utf-8') as f:
        json.dump(KNOWLEDGE_BASE, f, ensure_ascii=False, indent=2)


def _set_cursor_workspace(local_path: str):
    try:
        from services.cursor_agent_service import set_workspace_cwd
        set_workspace_cwd(local_path)
    except Exception as exc:
        print(f'[warn] 更新 Cursor workspace 失败: {exc}')


def reset_stuck_initializing():
    """进程重启后将卡在 initializing 的项目重置为 failed，避免永久卡死。"""
    try:
        projects = list_projects()
    except Exception:
        return
    for project in projects:
        if project.get('init_status') != 'initializing':
            continue
        project_id = project.get('id')
        if not project_id:
            continue
        try:
            from services.project_store import get_project
            update_project_status(project_id, 'failed', error='服务重启导致初始化中断，请重新初始化')
            raw = get_project(project_id)
            if not raw:
                continue
            local_path = resolve_project_path(raw)
            manifest = load_manifest(local_path)
            manifest['init_status'] = 'failed'
            manifest['init_error'] = '服务重启导致初始化中断，请重新初始化'
            save_manifest(local_path, manifest)
            save_progress(local_path, {
                'status': 'failed',
                'percent': 0,
                'message': '服务重启导致初始化中断，请重新初始化',
                'steps': [{'step': 'error', 'message': '服务重启导致初始化中断，请重新初始化', 'status': 'failed'}],
            })
        except Exception:
            pass


def run_project_init(project_id: str, *, reinit: bool = False):
    from services.project_store import get_project

    if project_id in _running_inits:
        return

    project = get_project(project_id)
    if not project:
        return

    _running_inits.add(project_id)
    local_path = resolve_project_path(project)
    stage_root: Path | None = None

    def progress(percent, message, steps):
        save_progress(local_path, {
            'status': 'running',
            'percent': percent,
            'message': message,
            'steps': steps,
            'reinit': reinit,
        })

    try:
        update_project_status(project_id, 'initializing')
        progress(2, '重新初始化…' if reinit else '创建项目目录…', [])

        root = Path(local_path)
        (root / 'dvp').mkdir(parents=True, exist_ok=True)

        if reinit:
            # 不触碰现有缓存；先在同一磁盘的暂存目录同步成功，后续再原子替换。
            stage_root = Path(tempfile.mkdtemp(prefix='.reinit-stage-', dir=root))
        else:
            for sub in ('learning', 'rdmp', 'dvp'):
                (root / sub).mkdir(parents=True, exist_ok=True)

        write_root = stage_root if reinit else root

        progress(8, '复制学习资料…', [{'step': 'learning', 'message': '复制学习资料', 'status': 'running'}])
        _copy_learning_materials(str(write_root))

        manifest = load_manifest(local_path)
        rdmp_cfg = manifest.get('rdmp', {})

        # 优先使用 account_config 中的最新 token（手动登录/自动登录后更新），
        # manifest 中的 token 可能已过期
        from models.account_config_store import get_effective_rdmp_token, get_effective_rdmp_base_url
        token = get_effective_rdmp_token()
        if not token:
            token = rdmp_cfg.get('token') or ''
        if not token:
            from config import RDMP_TOKEN
            token = RDMP_TOKEN
        if not token:
            raise RdmpApiError('缺少 RDMP Token，请先在系统设置中获取')

        base_url = rdmp_cfg.get('base_url') or get_effective_rdmp_base_url()
        sync = RdmpProjectSync(base_url, token)

        ctx = sync.sync_to_directory(
            write_root / 'rdmp',
            local_project_id=project_id,
            project_id=rdmp_cfg['project_id'],
            version_id=rdmp_cfg.get('version_id'),
            snapshot_id=rdmp_cfg.get('snapshot_id'),
            on_progress=progress,
        )

        if reinit:
            _replace_reinit_cache(root, write_root)

        manifest['rdmp']['version_id'] = ctx['version_id']
        manifest['rdmp']['snapshot_id'] = ctx['snapshot_id']
        manifest['rdmp']['token'] = token
        manifest['rdmp']['base_url'] = base_url
        manifest['init_status'] = 'ready'
        manifest['rdmp_context'] = ctx
        manifest.pop('init_error', None)
        save_manifest(local_path, manifest)

        _set_cursor_workspace(local_path)

        done_msg = '项目重新初始化完成' if reinit else '项目初始化完成'
        save_progress(local_path, {
            'status': 'done',
            'percent': 100,
            'message': done_msg,
            'reinit': reinit,
            'steps': [
                {'step': 'learning', 'message': '学习资料已就绪', 'status': 'done'},
                {'step': 'rdmp', 'message': f'已同步 {ctx.get("form_count", 0)} 个表单、{ctx.get("rule_count", 0)} 条规则', 'status': 'done'},
                {'step': 'workspace', 'message': 'Cursor SDK 工作路径已设置', 'status': 'done'},
                {'step': 'dvp', 'message': 'DVP 文件已保留' if reinit else 'DVP 目录已就绪', 'status': 'done'},
            ],
        })
        update_project_status(
            project_id,
            'ready',
            rdmp_version_id=ctx['version_id'],
            rdmp_snapshot_id=ctx['snapshot_id'],
        )
    except Exception as exc:
        save_progress(local_path, {
            'status': 'failed',
            'percent': 0,
            'message': str(exc),
            'reinit': reinit,
            'steps': [{'step': 'error', 'message': str(exc), 'status': 'failed'}],
        })
        update_project_status(project_id, 'failed', error=str(exc))
        try:
            manifest = load_manifest(local_path)
            manifest['init_status'] = 'failed'
            manifest['init_error'] = str(exc)
            save_manifest(local_path, manifest)
        except Exception:
            pass
    finally:
        if stage_root is not None:
            shutil.rmtree(stage_root, ignore_errors=True)
        _running_inits.discard(project_id)


def start_project_init_async(project_id: str, *, reinit: bool = False):
    t = threading.Thread(target=run_project_init, args=(project_id,), kwargs={'reinit': reinit}, daemon=True)
    t.start()
    return t
