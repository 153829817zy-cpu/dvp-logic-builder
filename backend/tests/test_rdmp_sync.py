import unittest

from services.rdmp_client import RdmpApiError
from services.rdmp_sync import RdmpProjectSync


class SnapshotSelectionTests(unittest.TestCase):
    def setUp(self):
        self.resolver = RdmpProjectSync('http://example.test', 'token')
        self.resolver.fetch_versions = lambda project_id: [
            {'id': '1', 'updatedAt': '2026-01-01T00:00:00Z'},
            {'id': '2', 'updatedAt': '2026-02-01T00:00:00Z'},
        ]
        self.snapshots = {
            1: [
                {'snapshotId': '101', 'snapshotStatus': 'PUBLISHED', 'updatedAt': '2026-01-01T00:00:00Z'},
                {'snapshotId': '102', 'snapshotStatus': 'DRAFT', 'updatedAt': '2026-01-02T00:00:00Z'},
            ],
            2: [
                {'snapshotId': '201', 'snapshotStatus': 'DEPLOYED', 'updatedAt': '2026-02-01T00:00:00Z'},
                {'snapshotId': '202', 'snapshotStatus': 'WORKSPACE', 'updatedAt': '2026-02-02T00:00:00Z'},
            ],
        }
        self.resolver.fetch_snapshots = lambda version_id: self.snapshots[version_id]

    def test_profile_uses_latest_published_version_not_newer_workspace(self):
        version_id, snapshot_id, context = self.resolver.resolve_context(
            9, None, None, snapshot_policy='published',
        )
        self.assertEqual((version_id, snapshot_id), (2, 201))
        self.assertEqual(context['snapshot_policy'], 'published')

    def test_workspace_policy_keeps_latest_workspace_for_rule_building(self):
        version_id, snapshot_id, _ = self.resolver.resolve_context(9, 2, None)
        self.assertEqual((version_id, snapshot_id), (2, 202))

    def test_profile_never_silently_falls_back_to_draft(self):
        self.resolver.fetch_snapshots = lambda version_id: [
            {'snapshotId': '301', 'snapshotStatus': 'DRAFT'},
        ]
        with self.assertRaisesRegex(RdmpApiError, '不会使用草稿快照'):
            self.resolver.resolve_context(9, None, None, snapshot_policy='published')
