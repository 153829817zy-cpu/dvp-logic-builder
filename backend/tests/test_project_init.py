import tempfile
import unittest
from pathlib import Path

from services.project_init import _replace_reinit_cache


class ProjectInitCacheTransactionTests(unittest.TestCase):
    def test_reinit_replaces_only_completed_staged_caches(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'project'
            stage = root / '.reinit-stage-test'
            for base, content in (
                (root / 'learning', 'old-learning'),
                (root / 'rdmp', 'old-rdmp'),
                (stage / 'learning', 'new-learning'),
                (stage / 'rdmp', 'new-rdmp'),
            ):
                base.mkdir(parents=True, exist_ok=True)
                (base / 'marker.txt').write_text(content, encoding='utf-8')

            _replace_reinit_cache(root, stage)

            self.assertEqual((root / 'learning' / 'marker.txt').read_text(encoding='utf-8'), 'new-learning')
            self.assertEqual((root / 'rdmp' / 'marker.txt').read_text(encoding='utf-8'), 'new-rdmp')

    def test_reinit_keeps_previous_caches_when_stage_is_incomplete(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'project'
            stage = root / '.reinit-stage-test'
            for base, content in (
                (root / 'learning', 'old-learning'),
                (root / 'rdmp', 'old-rdmp'),
                (stage / 'learning', 'new-learning'),
            ):
                base.mkdir(parents=True, exist_ok=True)
                (base / 'marker.txt').write_text(content, encoding='utf-8')

            with self.assertRaisesRegex(RuntimeError, '缺少 rdmp'):
                _replace_reinit_cache(root, stage)

            self.assertEqual((root / 'learning' / 'marker.txt').read_text(encoding='utf-8'), 'old-learning')
            self.assertEqual((root / 'rdmp' / 'marker.txt').read_text(encoding='utf-8'), 'old-rdmp')
