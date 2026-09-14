import json
from pathlib import Path
from typing import Any, Optional

from services.rdmp_client import RdmpClient, RdmpApiError
from services.rdmp_id_utils import as_rdmp_id, id_equals
from services.rdmp_rule_detail_parser import build_coverage_report, parse_rule_detail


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

    @staticmethod
    def _snapshot_is_final(snapshot: dict) -> bool:
        """仅识别 RDMP 明确标识为发布/部署的快照。

        规则画像的数据口径不能把工作区或草稿当成“最终快照”。不同 RDMP
        环境的状态字段名称并不完全一致，因此只接受布尔发布标识或包含明确
        发布/部署语义的状态文本；未知数值状态不猜测其含义。
        """
        if snapshot.get('isPublished') is True or snapshot.get('isDeployed') is True:
            return True
        status_text = ' '.join(str(snapshot.get(key) or '') for key in (
            'snapshotStatus', 'status', 'snapshotStatusName', 'statusName',
            'publishStatus', 'releaseStatus',
        )).upper()
        return any(keyword in status_text for keyword in (
            'PUBLISHED', 'PUBLISH', 'DEPLOYED', 'DEPLOY', 'RELEASED', 'FINAL',
            '已发布', '发布', '已部署', '部署', '定稿',
        ))

    @staticmethod
    def _snapshot_is_workspace(snapshot: dict) -> bool:
        status_text = ' '.join(str(snapshot.get(key) or '') for key in (
            'snapshotStatus', 'status', 'snapshotStatusName', 'statusName',
        )).upper()
        return snapshot.get('snapshotStatus') in (0, '0') or any(keyword in status_text for keyword in (
            'DRAFT', 'WORKSPACE', '草稿', '工作区',
        ))

    @staticmethod
    def _latest(rows: list[dict], id_key: str) -> dict:
        """按 RDMP 的更新时间/创建时间/数值 ID 选最终一项，不依赖接口返回顺序。"""
        def key(row: dict):
            raw_id = as_rdmp_id(row.get(id_key))
            time_value = str(next((row.get(name) for name in (
                'updatedAt', 'updateTime', 'updatedTime', 'createdAt', 'createTime', 'createdTime',
            ) if row.get(name) not in (None, '')), ''))
            return time_value, raw_id if raw_id is not None else -1
        return max(rows, key=key)

    def _resolve_published_context(self, versions: list[dict], requested_version_id, requested_snapshot_id):
        """寻找最后一个存在最终发布/部署快照的版本及其最后快照。"""
        candidates = list(versions)
        if requested_version_id is not None:
            requested = next((row for row in versions if id_equals(row.get('id'), requested_version_id)), None)
            # 显式版本只是一种偏好；若其没有最终快照，仍应按画像口径寻找最后定稿版本。
            if requested:
                candidates = [requested] + [row for row in versions if row is not requested]
        resolved = []
        for version in candidates:
            vid = as_rdmp_id(version.get('id'))
            if vid is None:
                continue
            snapshots = self.fetch_snapshots(vid)
            final_snapshots = [row for row in snapshots if self._snapshot_is_final(row)]
            if not final_snapshots:
                continue
            requested_snapshot = next(
                (row for row in final_snapshots if requested_snapshot_id is not None and id_equals(row.get('snapshotId'), requested_snapshot_id)),
                None,
            )
            resolved.append((version, snapshots, requested_snapshot or self._latest(final_snapshots, 'snapshotId')))
        if not resolved:
            raise RdmpApiError('未找到明确标识为已发布或已部署的最终快照，规则画像不会使用草稿快照')
        # 明确指定的版本优先；否则以版本更新时间/ID 确定最后定稿版本。
        if requested_version_id is not None:
            preferred = next((item for item in resolved if id_equals(item[0].get('id'), requested_version_id)), None)
            if preferred:
                return preferred
        latest = self._latest(
            [{'version': v, 'snapshots': s, 'snapshot': p, 'id': v.get('id')} for v, s, p in resolved],
            'id',
        )
        return latest['version'], latest['snapshots'], latest['snapshot']

    def resolve_context(
        self,
        project_id: int,
        version_id: Optional[int],
        snapshot_id: Optional[int],
        *,
        snapshot_policy: str = 'workspace',
    ) -> tuple[int, int, dict]:
        if snapshot_policy not in ('workspace', 'published'):
            raise ValueError(f'未知快照选择策略: {snapshot_policy}')
        versions = self.fetch_versions(project_id)
        if not versions:
            raise RdmpApiError('该项目没有可用 CRF 版本')

        requested_version_id = version_id
        requested_snapshot_id = snapshot_id
        if snapshot_policy == 'published':
            version, snapshots, snapshot = self._resolve_published_context(
                versions, requested_version_id, requested_snapshot_id,
            )
        else:
            version = None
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
            if snapshot_id is not None:
                snapshot = next((s for s in snapshots if id_equals(s.get('snapshotId'), snapshot_id)), None)
            if not snapshot:
                workspace = [s for s in snapshots if self._snapshot_is_workspace(s)]
                snapshot = self._latest(workspace, 'snapshotId') if workspace else self._latest(snapshots, 'snapshotId')

        vid = as_rdmp_id(version.get('id'))
        if vid is None:
            raise RdmpApiError('版本 ID 无效')

        sid = as_rdmp_id(snapshot.get('snapshotId'))
        if sid is None:
            raise RdmpApiError('快照 ID 无效')

        ctx = {
            'version': version,
            'snapshot': snapshot,
            'versions': versions,
            'snapshots': snapshots,
            'snapshot_policy': snapshot_policy,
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
        local_project_id: Optional[str] = None,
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

        report(82, f'下载 {len(rules)} 条规则详情…', 'rule_details')
        rule_details = []
        rule_detail_errors = []
        for index, rule in enumerate(rules, start=1):
            rule_id = as_rdmp_id(rule.get('id') or rule.get('ruleId'))
            if rule_id is None:
                rule_detail_errors.append({
                    'id': rule.get('id') or rule.get('ruleId'),
                    'oid': rule.get('oid') or rule.get('ruleOid'),
                    'error': '规则列表未返回有效规则 ID',
                })
                continue
            try:
                detail = self.client.get_rule_detail(rule_id)
                if not isinstance(detail, dict):
                    raise RdmpApiError('规则详情格式无效')
                detail.setdefault('_list_rule_id', str(rule_id))
                rule_details.append(detail)
            except Exception as exc:
                rule_detail_errors.append({
                    'id': str(rule_id),
                    'oid': rule.get('oid') or rule.get('ruleOid'),
                    'error': str(exc),
                })
            if on_progress and (index == len(rules) or index % 10 == 0):
                pct = 82 + int(10 * index / max(len(rules), 1))
                on_progress(pct, f'规则详情 {index}/{len(rules)}…', steps)

        parsed_rule_details = [parse_rule_detail(item) for item in rule_details]
        coverage_report = build_coverage_report(parsed_rule_details, len(rules))
        coverage_report['detail_failed_count'] = len(rule_detail_errors)

        _save_json(rdmp_dir / 'rule_details.json', rule_details)
        _save_json(rdmp_dir / 'rule_details_parsed.json', parsed_rule_details)
        _save_json(rdmp_dir / 'rule_details_coverage.json', coverage_report)
        _save_json(rdmp_dir / 'rule_detail_errors.json', rule_detail_errors)

        mongo_rule_state = None
        if local_project_id:
            try:
                from models.rdmp_rule_cache_store import save_rule_refresh

                listed_rules = {
                    str(item.get('id') or item.get('ruleId')): item
                    for item in rules if item.get('id') or item.get('ruleId')
                }
                mongo_rows = []
                for detail, parsed in zip(rule_details, parsed_rule_details):
                    rule_id = str(detail.get('id') or detail.get('ruleId') or detail.get('_list_rule_id'))
                    listed = listed_rules.get(rule_id, {})
                    mongo_rows.append({
                        'rule_id': rule_id,
                        'rule_oid': listed.get('oid') or listed.get('ruleOid') or detail.get('oid') or detail.get('ruleOid'),
                        'rule_name': listed.get('name') or listed.get('ruleName') or detail.get('name') or detail.get('ruleName'),
                        'list_data': listed,
                        'detail_data': detail,
                        'parsed_content': parsed,
                    })
                mongo_rule_state = save_rule_refresh(
                    local_project_id, project_id, vid, sid, mongo_rows, rule_detail_errors,
                )
                report(92, f"规则详情已保存至 MongoDB（{len(mongo_rows)} 条）", 'rule_cache')
            except Exception as exc:
                mongo_rule_state = {'error': str(exc)}
                report(92, f'规则详情写入 MongoDB 失败：{exc}', 'rule_cache', 'failed')

        report(93, '下载规则引擎函数与符号…', 'rule_engine')
        _save_json(rdmp_dir / 'rule_engine_funcs.json', self.client.get_func_and_variable())
        _save_json(rdmp_dir / 'rule_engine_symbols.json', self.client.get_symbol())

        context = {
            'project_id': project_id,
            'version_id': vid,
            'snapshot_id': sid,
            'form_count': len(forms),
            'rule_count': len(rules),
            'rule_detail_count': len(rule_details),
            'rule_detail_failed_count': len(rule_detail_errors),
            'mongo_rule_cache': mongo_rule_state,
            'visit_count': len(visits.get('data') or []) if isinstance(visits, dict) else len(visits or []),
        }
        _save_json(rdmp_dir / 'context.json', context)
        # 结构画像只从刚同步的 RDMP 缓存提取事实，不参与网络请求或修改线上配置。
        # 它为后续 DVP 规则的访视—表单约束、重复作用域判断提供可追溯证据。
        from services.project_structure_profile import write_project_structure_profile
        write_project_structure_profile(str(rdmp_dir.parent))
        report(100, 'RDMP 数据同步完成', 'done', 'done')
        return context
