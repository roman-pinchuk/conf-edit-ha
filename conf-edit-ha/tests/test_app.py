import sys
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app
from app import build_file_tree


class BuildFileTreeTests(unittest.TestCase):
    def test_includes_hidden_directories_and_supported_files(self):
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            hidden_dir = root / '..include'
            hidden_dir.mkdir()
            (hidden_dir / '.secrets.yaml').write_text('secret: value', encoding='utf-8')
            (hidden_dir / 'notes.txt').write_text('not supported', encoding='utf-8')

            tree = build_file_tree(root)

            self.assertEqual(len(tree), 1)
            self.assertEqual(tree[0]['name'], '..include')
            self.assertEqual(tree[0]['type'], 'directory')
            self.assertEqual(tree[0]['children'][0]['name'], '.secrets.yaml')

    def test_skips_ignored_directories(self):
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            for directory_name in ('.git', '__pycache__', 'node_modules'):
                directory = root / directory_name
                directory.mkdir()
                (directory / 'ignored.yaml').write_text('ignored: true', encoding='utf-8')

            tree = build_file_tree(root)

            self.assertEqual(tree, [])


class SecurityBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()

    def test_ingress_only_rejects_non_supervisor_requests(self):
        with patch.object(app, 'INGRESS_ONLY', True):
            response = self.client.get('/', environ_base={'REMOTE_ADDR': '192.168.1.10'})

        self.assertEqual(response.status_code, 403)

    def test_ingress_only_allows_supervisor_and_health_requests(self):
        with patch.object(app, 'INGRESS_ONLY', True):
            ingress_response = self.client.get(
                '/', environ_base={'REMOTE_ADDR': app.INGRESS_PROXY_IP})
            loopback_health_response = self.client.get(
                '/health', environ_base={'REMOTE_ADDR': '127.0.0.1'})
            external_health_response = self.client.get(
                '/health', environ_base={'REMOTE_ADDR': '192.168.1.10'})

        self.assertEqual(ingress_response.status_code, 200)
        self.assertEqual(loopback_health_response.status_code, 200)
        self.assertEqual(external_health_response.status_code, 403)
        ingress_response.close()

    def test_save_replaces_backup_symlink_without_following_it(self):
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / 'configuration.yaml'
            source.write_text('before: true', encoding='utf-8')
            outside_target = root / 'outside.yaml'
            outside_target.write_text('untouched: true', encoding='utf-8')
            backup = Path(f'{source}.backup')
            backup.symlink_to(outside_target)

            with patch.object(app, 'CONFIG_DIR', temp_dir):
                response = self.client.put(
                    '/api/files/configuration.yaml',
                    json={'content': 'after: true'})

            self.assertEqual(response.status_code, 200)
            self.assertFalse(backup.is_symlink())
            self.assertEqual(backup.read_text(encoding='utf-8'), 'before: true')
            self.assertEqual(outside_target.read_text(encoding='utf-8'), 'untouched: true')
            self.assertEqual(source.read_text(encoding='utf-8'), 'after: true')

    def test_save_continues_when_backup_creation_fails(self):
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / 'configuration.yaml'
            source.write_text('before: true', encoding='utf-8')

            with patch.object(app, 'CONFIG_DIR', temp_dir), \
                    patch.object(app, 'create_backup', side_effect=OSError('backup failed')):
                response = self.client.put(
                    '/api/files/configuration.yaml',
                    json={'content': 'after: true'})

            self.assertEqual(response.status_code, 200)
            self.assertEqual(source.read_text(encoding='utf-8'), 'after: true')

    def test_save_continues_when_backup_cleanup_fails(self):
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / 'configuration.yaml'
            source.write_text('before: true', encoding='utf-8')

            with patch.object(app, 'CONFIG_DIR', temp_dir), \
                    patch.object(app.os, 'replace', side_effect=OSError('replace failed')), \
                    patch.object(app.os, 'unlink', side_effect=OSError('cleanup failed')):
                response = self.client.put(
                    '/api/files/configuration.yaml',
                    json={'content': 'after: true'})

            self.assertEqual(response.status_code, 200)
            self.assertEqual(source.read_text(encoding='utf-8'), 'after: true')


if __name__ == '__main__':
    unittest.main()
