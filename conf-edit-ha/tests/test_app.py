import os
import sys
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app
from app import build_file_tree


class BuildFileTreeTests(unittest.TestCase):
    def test_repeated_tree_builds_do_not_leak_file_descriptors(self):
        fd_directory = Path('/proc/self/fd')
        if not fd_directory.is_dir():
            self.skipTest('Open file descriptor counts require /proc/self/fd')

        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            for index in range(5):
                directory = root / f'directory-{index}'
                directory.mkdir()
                (directory / 'configuration.yaml').write_text(
                    'enabled: true', encoding='utf-8')

            before = len(os.listdir(fd_directory))
            for _ in range(10):
                build_file_tree(root)

            self.assertEqual(len(os.listdir(fd_directory)), before)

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

    def test_shows_only_supported_symlinks_and_stops_directory_cycles(self):
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / 'config'
            root.mkdir()
            real_dir = root / 'real'
            real_dir.mkdir()
            (real_dir / 'inside.yaml').write_text('inside: true', encoding='utf-8')
            (root / 'relative-file.yaml').symlink_to('real/inside.yaml')
            (root / 'absolute-file.yaml').symlink_to(real_dir / 'inside.yaml')
            (root / 'broken-file.yaml').symlink_to('missing.yaml')
            (root / 'relative-dir').symlink_to('real', target_is_directory=True)
            (root / 'absolute-dir').symlink_to(real_dir, target_is_directory=True)
            (root / 'outside-dir').symlink_to(
                Path(temp_dir) / 'outside', target_is_directory=True)
            (real_dir / 'parent-loop').symlink_to('..', target_is_directory=True)
            Path(temp_dir, 'outside').mkdir()
            (Path(temp_dir) / 'outside' / 'secret.yaml').write_text(
                'secret: true', encoding='utf-8')

            tree = build_file_tree(root)
            top_level_names = {node['name'] for node in tree}
            relative_dir = next(node for node in tree if node['name'] == 'relative-dir')
            real_node = next(node for node in tree if node['name'] == 'real')
            parent_loop = next(
                node for node in real_node['children'] if node['name'] == 'parent-loop')

            self.assertIn('relative-file.yaml', top_level_names)
            self.assertIn('relative-dir', top_level_names)
            self.assertNotIn('absolute-file.yaml', top_level_names)
            self.assertNotIn('absolute-dir', top_level_names)
            self.assertNotIn('broken-file.yaml', top_level_names)
            self.assertNotIn('outside-dir', top_level_names)
            self.assertEqual(
                [node['name'] for node in relative_dir['children']],
                ['parent-loop', 'inside.yaml'])
            self.assertEqual(parent_loop['children'], [])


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

    def test_read_normalizes_line_endings_and_reports_disk_size(self):
        with TemporaryDirectory() as temp_dir:
            contents = b'first: true\r\nsecond: false\r\n'
            (Path(temp_dir) / 'configuration.yaml').write_bytes(contents)

            with patch.object(app, 'CONFIG_DIR', temp_dir):
                response = self.client.get('/api/files/configuration.yaml')

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json['content'], 'first: true\nsecond: false\n')
            self.assertEqual(response.json['size'], len(contents))

    def test_save_reports_flushed_byte_size_when_replacing_content(self):
        with TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / 'configuration.yaml'
            source.write_text('description: previous longer value\n', encoding='utf-8')
            content = 'name: café\n'

            with patch.object(app, 'CONFIG_DIR', temp_dir):
                response = self.client.put(
                    '/api/files/configuration.yaml', json={'content': content})

            self.assertEqual(response.status_code, 200)
            self.assertEqual(source.read_bytes(), content.encode('utf-8'))
            self.assertEqual(response.json['size'], source.stat().st_size)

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

    def test_read_and_write_allow_symlinks_that_resolve_inside_config(self):
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / 'configuration.yaml'
            source.write_text('before: true', encoding='utf-8')
            alias = root / 'alias.yaml'
            alias.symlink_to(source.name)

            with patch.object(app, 'CONFIG_DIR', temp_dir):
                read_response = self.client.get('/api/files/alias.yaml')
                write_response = self.client.put(
                    '/api/files/alias.yaml',
                    json={'content': 'after: true'})

            self.assertEqual(read_response.status_code, 200)
            self.assertEqual(read_response.json['content'], 'before: true')
            self.assertEqual(write_response.status_code, 200)
            self.assertTrue(alias.is_symlink())
            self.assertEqual(source.read_text(encoding='utf-8'), 'after: true')

    def test_read_and_write_reject_absolute_symlinks_inside_config(self):
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / 'configuration.yaml'
            source.write_text('before: true', encoding='utf-8')
            (root / 'alias.yaml').symlink_to(source)

            with patch.object(app, 'CONFIG_DIR', temp_dir):
                read_response = self.client.get('/api/files/alias.yaml')
                write_response = self.client.put(
                    '/api/files/alias.yaml', json={'content': 'after: true'})

            self.assertEqual(read_response.status_code, 403)
            self.assertEqual(write_response.status_code, 403)
            self.assertEqual(source.read_text(encoding='utf-8'), 'before: true')

    def test_save_creates_file_through_relative_directory_symlink(self):
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / 'nested').mkdir()
            (root / 'alias').symlink_to('nested', target_is_directory=True)

            with patch.object(app, 'CONFIG_DIR', temp_dir):
                response = self.client.put(
                    '/api/files/alias/new.yaml', json={'content': 'new: true'})

            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                (root / 'nested' / 'new.yaml').read_text(encoding='utf-8'),
                'new: true')

    def test_read_and_write_reject_symlinks_that_resolve_outside_config(self):
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / 'config'
            root.mkdir()
            outside = Path(temp_dir) / 'outside.yaml'
            outside.write_text('private: true', encoding='utf-8')
            link = root / 'outside.yaml'
            link.symlink_to('../outside.yaml')

            with patch.object(app, 'CONFIG_DIR', str(root)):
                read_response = self.client.get('/api/files/outside.yaml')
                write_response = self.client.put(
                    '/api/files/outside.yaml',
                    json={'content': 'overwritten: true'})

            self.assertEqual(read_response.status_code, 403)
            self.assertEqual(write_response.status_code, 403)
            self.assertEqual(outside.read_text(encoding='utf-8'), 'private: true')

    def test_read_and_write_reject_symlink_loops(self):
        with TemporaryDirectory() as temp_dir:
            (Path(temp_dir) / 'loop.yaml').symlink_to('loop.yaml')

            with patch.object(app, 'CONFIG_DIR', temp_dir):
                read_response = self.client.get('/api/files/loop.yaml')
                write_response = self.client.put(
                    '/api/files/loop.yaml', json={'content': 'new: true'})

            self.assertEqual(read_response.status_code, 403)
            self.assertEqual(write_response.status_code, 403)

    def test_resolve_config_file_rejects_parent_traversal(self):
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / 'config'
            root.mkdir()

            with patch.object(app, 'CONFIG_DIR', str(root)):
                with self.assertRaises(PermissionError):
                    app.resolve_config_file('../outside.yaml')

    def test_read_rejects_parent_directory_replaced_with_external_symlink(self):
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / 'config'
            root.mkdir()
            nested = root / 'nested'
            nested.mkdir()
            (nested / 'configuration.yaml').write_text('inside: true', encoding='utf-8')
            outside = Path(temp_dir) / 'outside'
            outside.mkdir()
            (outside / 'configuration.yaml').write_text('private: true', encoding='utf-8')

            open_config_parent = app.open_config_parent

            def replace_directory_then_open(config_root, relative_path):
                nested.rename(root / 'moved')
                nested.symlink_to(outside, target_is_directory=True)
                return open_config_parent(config_root, relative_path)

            with patch.object(app, 'CONFIG_DIR', str(root)), \
                    patch.object(
                        app, 'open_config_parent',
                        side_effect=replace_directory_then_open):
                response = self.client.get('/api/files/nested/configuration.yaml')

            self.assertNotEqual(response.status_code, 200)
            self.assertNotIn('private: true', response.get_data(as_text=True))

    def test_write_rejects_target_replaced_with_external_symlink(self):
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / 'config'
            root.mkdir()
            target = root / 'configuration.yaml'
            target.write_text('inside: true', encoding='utf-8')
            outside = Path(temp_dir) / 'outside.yaml'
            outside.write_text('private: true', encoding='utf-8')

            def replace_target_after_backup_check(_config_root, _resolved):
                target.unlink()
                target.symlink_to(outside)

            with patch.object(app, 'CONFIG_DIR', str(root)), \
                    patch.object(
                        app, 'create_backup',
                        side_effect=replace_target_after_backup_check):
                response = self.client.put(
                    '/api/files/configuration.yaml',
                    json={'content': 'overwritten: true'})

            self.assertNotEqual(response.status_code, 200)
            self.assertEqual(outside.read_text(encoding='utf-8'), 'private: true')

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
