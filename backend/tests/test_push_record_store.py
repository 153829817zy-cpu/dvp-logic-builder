import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from models import push_record_store


class PushRecordStoreTests(unittest.TestCase):
    def test_delete_only_removes_record_from_requested_project(self):
        with tempfile.TemporaryDirectory() as directory:
            store_file = Path(directory) / 'push_records.json'
            with patch.object(push_record_store, 'STORE_FILE', store_file):
                first = push_record_store.create_push_record(
                    filename='first.xlsx',
                    local_project_id='project-a',
                    dry_run=True,
                    summary={},
                    results=[],
                )
                second = push_record_store.create_push_record(
                    filename='second.xlsx',
                    local_project_id='project-b',
                    dry_run=False,
                    summary={},
                    results=[],
                )

                self.assertEqual(
                    datetime.fromisoformat(first['created_at']).tzinfo,
                    timezone.utc,
                )

                self.assertFalse(push_record_store.delete_push_record(first['id'], local_project_id='project-b'))
                self.assertIsNotNone(push_record_store.get_push_record(first['id']))
                self.assertTrue(push_record_store.delete_push_record(first['id'], local_project_id='project-a'))
                self.assertIsNone(push_record_store.get_push_record(first['id']))
                self.assertIsNotNone(push_record_store.get_push_record(second['id']))


if __name__ == '__main__':
    unittest.main()
