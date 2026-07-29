import json
import shutil
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from config import BASE_DIR
from utils.time_format import format_beijing_time

INDEX_FILE = BASE_DIR / 'data' / 'projects_index.json'
PROJECTS_TMP_DIR = BASE_DIR / 'tmp'
LEARNING_SOURCE = BASE_DIR.parent / '自动创建逻辑需求文件'
_FILE_LOCK = threading.Lock()


def _load_index() -> list:
    if INDEX_FILE.exists():
        with open(INDEX_FILE, encoding='utf-8') as f:
            return json.load(f)
    return []


def _save_index(items: list):
    INDEX_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(INDEX_FILE, 'w', encoding='utf-8') as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


def default_project_path(project_id: str) -> Path:
    return (PROJECTS_TMP_DIR / project_id).resolve()


def resolve_project_path(project: dict) -> str:
    """项目工作目录：新项目位于 backend/tmp/{id}，兼容旧数据中的 local_path。"""
    project_id = project.get('id')
    legacy = (project.get('local_path') or '').strip()
    if legacy:
        return str(Path(legacy).expanduser().resolve())
    if not project_id:
        raise ValueError('项目 ID 无效')
    return str(default_project_path(project_id))


def project_meta_dir(local_path: str) -> Path:
    return Path(local_path).expanduser().resolve() / '.dvp-project'


def manifest_path(local_path: str) -> Path:
    return project_meta_dir(local_path) / 'manifest.json'


def progress_path(local_path: str) -> Path:
    return project_meta_dir(local_path) / 'init_progress.json'


def load_manifest(local_path: str) -> dict:
    mp = manifest_path(local_path)
    if not mp.exists():
        raise FileNotFoundError('项目 manifest 不存在')
    with open(mp, encoding='utf-8') as f:
        return json.load(f)


def save_manifest(local_path: str, data: dict):
    meta = project_meta_dir(local_path)
    meta.mkdir(parents=True, exist_ok=True)
    data['updated_at'] = datetime.utcnow().isoformat()
    with open(manifest_path(local_path), 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def save_progress(local_path: str, progress: dict):
    meta = project_meta_dir(local_path)
    meta.mkdir(parents=True, exist_ok=True)
    progress['updated_at'] = datetime.utcnow().isoformat()
    with open(progress_path(local_path), 'w', encoding='utf-8') as f:
        json.dump(progress, f, ensure_ascii=False, indent=2)


def load_progress(local_path: str) -> dict:
    pp = progress_path(local_path)
    if not pp.exists():
        return {'status': 'pending', 'percent': 0, 'message': '等待初始化', 'steps': []}
    with open(pp, encoding='utf-8') as f:
        return json.load(f)


def sanitize_project_for_api(project: dict, *, include_manifest: bool = False) -> dict:
    if not project:
        return project
    data = {k: v for k, v in project.items() if k not in ('local_path', 'manifest', 'progress')}
    if include_manifest and project.get('manifest'):
        manifest = dict(project['manifest'])
        manifest.pop('local_path', None)
        manifest.pop('paths', None)
        data['manifest'] = manifest
    if include_manifest and project.get('progress'):
        data['progress'] = project['progress']
    for key in ('created_at', 'updated_at'):
        if key in data and data[key]:
            data[key] = format_beijing_time(data[key])
    return data


def list_projects() -> list[dict]:
    with _FILE_LOCK:
        return [sanitize_project_for_api(p) for p in _load_index()]


def get_project(project_id: str) -> Optional[dict]:
    with _FILE_LOCK:
        for p in _load_index():
            if p.get('id') == project_id:
                return p
    return None


def get_project_public(project_id: str) -> Optional[dict]:
    project = get_project(project_id)
    if not project:
        return None
    return sanitize_project_for_api(project, include_manifest=True)


def create_project_record(
    *,
    name: str,
    rdmp_base_url: str,
    rdmp_token: str,
    rdmp_project_id: int,
    rdmp_project_name: str,
    rdmp_version_id: Optional[int] = None,
    rdmp_snapshot_id: Optional[int] = None,
) -> dict:
    project_id = uuid.uuid4().hex[:12]
    local_path = str(default_project_path(project_id))
    path = Path(local_path)
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)

    manifest = {
        'id': project_id,
        'name': name,
        'local_path': local_path,
        'rdmp': {
            'base_url': rdmp_base_url,
            'token': rdmp_token,
            'project_id': rdmp_project_id,
            'project_name': rdmp_project_name,
            'version_id': rdmp_version_id,
            'snapshot_id': rdmp_snapshot_id,
        },
        'init_status': 'initializing',
        'created_at': datetime.utcnow().isoformat(),
        'updated_at': datetime.utcnow().isoformat(),
        'paths': {
            'learning': str(path / 'learning'),
            'rdmp': str(path / 'rdmp'),
            'dvp': str(path / 'dvp'),
            'workspace': local_path,
        },
    }
    save_manifest(local_path, manifest)
    save_progress(local_path, {
        'status': 'running',
        'percent': 0,
        'message': '准备初始化…',
        'steps': [],
    })

    record = {
        'id': project_id,
        'name': name,
        'local_path': local_path,
        'rdmp_project_id': rdmp_project_id,
        'rdmp_project_name': rdmp_project_name,
        'rdmp_version_id': rdmp_version_id,
        'rdmp_snapshot_id': rdmp_snapshot_id,
        'init_status': 'initializing',
        'created_at': manifest['created_at'],
    }
    with _FILE_LOCK:
        items = _load_index()
        items.insert(0, record)
        _save_index(items)
    return sanitize_project_for_api(record)


def update_project_status(project_id: str, init_status: str, **extra):
    with _FILE_LOCK:
        items = _load_index()
        for p in items:
            if p.get('id') == project_id:
                p['init_status'] = init_status
                p.update(extra)
                p['updated_at'] = datetime.utcnow().isoformat()
                try:
                    local_path = resolve_project_path(p)
                    manifest = load_manifest(local_path)
                    manifest['init_status'] = init_status
                    manifest.update({k: v for k, v in extra.items() if k in ('rdmp_version_id', 'rdmp_snapshot_id')})
                    if 'rdmp_version_id' in extra:
                        manifest['rdmp']['version_id'] = extra['rdmp_version_id']
                    if 'rdmp_snapshot_id' in extra:
                        manifest['rdmp']['snapshot_id'] = extra['rdmp_snapshot_id']
                    save_manifest(local_path, manifest)
                except Exception:
                    pass
                break
        _save_index(items)


def get_learning_source_dir() -> Path:
    return LEARNING_SOURCE


def dvp_dir(project: dict) -> Path:
    d = Path(resolve_project_path(project)) / 'dvp'
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_dvp_files(project: dict) -> list[dict]:
    d = dvp_dir(project)
    files = []
    for item in sorted(d.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if not item.is_file():
            continue
        if item.name.startswith('.'):
            continue
        stat = item.stat()
        files.append({
            'name': item.name,
            'size': stat.st_size,
            'modified_at': format_beijing_time(stat.st_mtime),
        })
    return files


def resolve_dvp_file_path(project: dict, filename: str) -> Path:
    if not filename or '..' in filename or '/' in filename or '\\' in filename:
        raise ValueError('文件名无效')
    d = dvp_dir(project)
    target = (d / filename).resolve()
    if not str(target).startswith(str(d.resolve())):
        raise ValueError('非法路径')
    if not target.exists() or not target.is_file():
        raise FileNotFoundError('文件不存在')
    return target


def delete_dvp_file(project: dict, filename: str) -> bool:
    resolve_dvp_file_path(project, filename).unlink()
    return True


def delete_project(project_id: str) -> bool:
    with _FILE_LOCK:
        items = _load_index()
        project = next((p for p in items if p.get('id') == project_id), None)
        if not project:
            return False

        if project.get('init_status') == 'initializing':
            raise ValueError('项目正在初始化中，请稍后再删除')

        try:
            local_path = Path(resolve_project_path(project))
            if local_path.exists():
                shutil.rmtree(local_path)
        except Exception:
            pass

        _save_index([p for p in items if p.get('id') != project_id])
    return True
