import json
from pathlib import Path
from typing import Any, Optional

from services.rdmp_client import RdmpClient, RdmpApiError
from services.rdmp_id_utils import as_rdmp_id, id_equals


def _save_json(path: Path, data: Any):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _paginate_all(fetch_page, extract_results, max_pages: int = 200) -> list:
    page_no = 1
    page_size = 100
    all_results = []
    while page_no <= max_pages:
        resp = fetch_page(page_no, page_size)
        data = resp.get('data') or {}
        results = extract_results(data)
        if not results:
            break
        all_results.extend(results)
        page_count = data.get('pageCount') or 1
        if page_no >= page_count:
            break
        page_no += 1
    return all_results


class RdmpProjectSync:
    def __init__(self, base_url: str, token: str):
        self.client = RdmpClient(base_url, token)

    def fetch_project_basic(self, project_id: int) -> dict:
        return self.client.get_project_basic(project_id)

    def fetch_versions(self, project_id: int) -> list:
        return _paginate_all(
            lambda p, s: self.client.list_versions(project_id, p, s),
            lambda d: d.get('results') or [],
        )

    def fetch_version_detail(self, version_id: int) -> dict:
        return self.client.get_version_detail(version_id)

    def fetch_snapshots(self, version_id: int) -> list:
        return self.client.list_snapshots(version_id)

    def resolve_context(
        self,
        project_id: int,
        version_id: Optional[int],
        snapshot_id: Optional[int],
    ) -> tuple[int, int, dict]:
        versions = self.fetch_versions(project_id)
        if not versions:
            raise RdmpApiError('该项目没有可用 CRF 版本')

        version = None
        requested_version_id = version_id
        if version_id is not None:
            version = next((v for v in versions if id_equals(v.get('id'), version_id)), None)
            if not version:
                version = versions[0]
        else:
            version = versions[0]

        vid = as_rdmp_id(version.get('id'))
        if vid is None:
            raise RdmpApiError('版本 ID 无效')

        snapshots = self.fetch_snapshots(vid)
        if not snapshots:
            raise RdmpApiError('该版本没有可用快照')

        snapshot = None
        requested_snapshot_id = snapshot_id
        if snapshot_id is not None:
            snapshot = next(
                (s for s in snapshots if id_equals(s.get('snapshotId'), snapshot_id)),
                None,
            )
            if not snapshot:
                snapshot = None
                for s in snapshots:
                    if s.get('snapshotStatus') in (0, '0', 'DRAFT', 'WORKSPACE'):
                        snapshot = s
                        break
                snapshot = snapshot or snapshots[0]
        else:
            for s in snapshots:
                if s.get('snapshotStatus') in (0, '0', 'DRAFT', 'WORKSPACE'):
                    snapshot = s
                    break
            snapshot = snapshot or snapshots[0]

        sid = as_rdmp_id(snapshot.get('snapshotId'))
        if sid is None:
            raise RdmpApiError('快照 ID 无效')

        ctx = {
            'version': version,
            'snapshot': snapshot,
            'versions': versions,
            'snapshots': snapshots,
        }
        if requested_version_id is not None and not id_equals(requested_version_id, vid):
            ctx['version_fallback'] = {
                'requested': str(requested_version_id),
                'resolved': str(vid),
            }
        if requested_snapshot_id is not None and not id_equals(requested_snapshot_id, sid):
            ctx['snapshot_fallback'] = {
                'requested': str(requested_snapshot_id),
                'resolved': str(sid),
            }
        return vid, sid, ctx

    def sync_to_directory(
        self,
        rdmp_dir: Path,
        *,
        project_id: int,
        version_id: Optional[int] = None,
        snapshot_id: Optional[int] = None,
        on_progress=None,
    ) -> dict:
        steps = []

        def report(percent: int, message: str, step: str, status: str = 'running'):
            steps.append({'step': step, 'message': message, 'status': status})
            if on_progress:
                on_progress(percent, message, steps)

        report(5, '获取 RDMP 项目信息…', 'project_basic')
        basic = self.fetch_project_basic(project_id)
        _save_json(rdmp_dir / 'project_basic.json', basic)

        report(15, '解析版本与快照…', 'context')
        vid, sid, ctx = self.resolve_context(project_id, version_id, snapshot_id)
        fallback_msg = []
        if ctx.get('version_fallback'):
            fb = ctx['version_fallback']
            fallback_msg.append(f"指定版本 {fb['requested']} 不可用，已改用 {fb['resolved']}")
        if ctx.get('snapshot_fallback'):
            fb = ctx['snapshot_fallback']
            fallback_msg.append(f"指定快照 {fb['requested']} 不可用，已改用 {fb['resolved']}")
        if fallback_msg:
            report(18, '；'.join(fallback_msg), 'context')
        _save_json(rdmp_dir / 'versions.json', ctx['versions'])
        _save_json(rdmp_dir / 'snapshots.json', ctx['snapshots'])
        _save_json(rdmp_dir / 'version_detail.json', self.fetch_version_detail(vid))

        report(25, '下载访视列表…', 'visits')
        visits = self.client.list_visits(project_id=project_id, version_id=vid, snapshot_id=sid)
        _save_json(rdmp_dir / 'visits.json', visits)

        report(35, '下载表单列表…', 'forms')
        forms = _paginate_all(
            lambda p, s: self.client.list_forms(
                project_id=project_id, version_id=vid, snapshot_id=sid, page_no=p, page_size=s,
            ),
            lambda d: d.get('results') or [],
        )
        _save_json(rdmp_dir / 'forms.json', forms)

        report(50, '下载字段组与字段…', 'form_items')
        all_groups = []
        all_items = []
        for idx, form in enumerate(forms):
            form_id = form.get('id')
            if not form_id:
                continue
            groups = _paginate_all(
                lambda p, s, fid=form_id: self.client.list_form_groups(
                    project_id=project_id, version_id=vid, snapshot_id=sid,
                    form_id=fid, page_no=p, page_size=s,
                ),
                lambda d: d.get('results') or [],
            )
            for g in groups:
                g['_form_id'] = form_id
            all_groups.extend(groups)

            items = _paginate_all(
                lambda p, s, fid=form_id: self.client.list_form_items(
                    project_id=project_id, version_id=vid, snapshot_id=sid,
                    form_id=fid, page_no=p, page_size=s,
                ),
                lambda d: d.get('results') or [],
            )
            for it in items:
                it['_form_id'] = form_id
            all_items.extend(items)
            if on_progress and forms:
                pct = 50 + int(25 * (idx + 1) / len(forms))
                on_progress(pct, f'表单 {idx + 1}/{len(forms)}…', steps)

        _save_json(rdmp_dir / 'form_groups.json', all_groups)
        _save_json(rdmp_dir / 'form_items.json', all_items)

        report(78, '下载逻辑规则列表…', 'rules')
        rules = _paginate_all(
            lambda p, s: self.client.list_rules(
                project_id=project_id, snapshot_id=sid, page_no=p, page_size=s,
            ),
            lambda d: d.get('results') or [],
        )
        _save_json(rdmp_dir / 'rules.json', rules)

        report(88, '下载规则引擎函数与符号…', 'rule_engine')
        _save_json(rdmp_dir / 'rule_engine_funcs.json', self.client.get_func_and_variable())
        _save_json(rdmp_dir / 'rule_engine_symbols.json', self.client.get_symbol())

        context = {
            'project_id': project_id,
            'version_id': vid,
            'snapshot_id': sid,
            'form_count': len(forms),
            'rule_count': len(rules),
            'visit_count': len(visits.get('data') or []) if isinstance(visits, dict) else len(visits or []),
        }
        _save_json(rdmp_dir / 'context.json', context)
        report(100, 'RDMP 数据同步完成', 'done', 'done')
        return context
