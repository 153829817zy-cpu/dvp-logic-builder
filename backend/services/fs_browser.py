import os
from pathlib import Path

IGNORE_NAMES = {'.DS_Store', '.git', '.dvp-project', 'Thumbs.db'}


def get_roots() -> list[dict]:
    home = str(Path.home())
    roots = [{'name': '用户目录', 'path': home}]
    for name in ('Desktop', 'Documents', 'Downloads'):
        p = Path.home() / name
        if p.is_dir():
            roots.append({'name': name, 'path': str(p)})
    _ws_env = os.getenv('DVP_WORKSPACE_PATH', '')
    if _ws_env:
        workspace = Path(_ws_env)
        if workspace.is_dir():
            roots.append({'name': 'DVP工具目录', 'path': str(workspace)})
    return roots


def is_dir_empty(path: str) -> tuple[bool, str]:
    p = Path(path).expanduser().resolve()
    if not p.exists():
        return True, ''
    if not p.is_dir():
        return False, '路径不是文件夹'
    entries = [x for x in p.iterdir() if x.name not in IGNORE_NAMES]
    if entries:
        return False, f'文件夹非空（含 {len(entries)} 项），请选择空目录'
    return True, ''


def list_directories(path: str, search: str = '') -> dict:
    p = Path(path).expanduser().resolve()
    home = Path.home().resolve()
    if not str(p).startswith(str(home)):
        raise ValueError('仅允许浏览用户主目录下的路径')

    if not p.exists():
        raise FileNotFoundError('路径不存在')
    if not p.is_dir():
        raise NotADirectoryError('不是文件夹')

    keyword = (search or '').strip().lower()
    dirs = []
    try:
        for entry in sorted(p.iterdir(), key=lambda x: x.name.lower()):
            if entry.name in IGNORE_NAMES or entry.name.startswith('.'):
                continue
            if not entry.is_dir():
                continue
            if keyword and keyword not in entry.name.lower():
                continue
            child_count = sum(1 for c in entry.iterdir() if c.name not in IGNORE_NAMES)
            dirs.append({
                'name': entry.name,
                'path': str(entry),
                'empty': child_count == 0,
                'child_count': child_count,
            })
    except PermissionError:
        raise PermissionError('无权限读取该目录')

    parent = str(p.parent) if p != home else None
    return {
        'current': str(p),
        'parent': parent if parent and str(Path(parent).resolve()).startswith(str(home)) else None,
        'directories': dirs,
    }
