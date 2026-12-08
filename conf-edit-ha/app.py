#!/usr/bin/env python3
"""
Lightweight Configuration Editor for Home Assistant
Flask backend with API endpoints for file operations and HA entity discovery
"""

from flask import Flask, jsonify, request, send_from_directory, send_file
import requests
import ctypes
import errno
import os
import platform
import shutil
import secrets
import stat
import ipaddress
import logging
import json
from pathlib import Path
from datetime import datetime

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = Flask(__name__, static_folder='static', static_url_path='')

# Configuration
HA_URL = 'http://supervisor/core/api'
TOKEN = os.getenv('SUPERVISOR_TOKEN', '')
PORT = 8099

# Determine config directory
possible_config_dirs = [
    os.getenv('CONFIG_DIR'),  # explicit override
    '/config',                # standard HA add-on path
    '/homeassistant'          # alternative path
]
CONFIG_DIR = next((d for d in possible_config_dirs if d and Path(d).exists()), '/config')
OPTIONS_FILE = Path('/data/options.json')

DEFAULT_SETTINGS = {
    'theme': 'auto',
    'indent_style': 'spaces',
    'indent_opacity': 100,
}
SUPPORTED_FILE_EXTENSIONS = {'.yaml', '.yml', '.json', '.py', '.sh'}
INGRESS_ONLY = os.getenv('INGRESS_ONLY', '').lower() == 'true'
INGRESS_PROXY_IP = '172.30.32.2'
OPENAT2_SYSCALL = {'x86_64': 437, 'aarch64': 437}
RESOLVE_NO_MAGICLINKS = 0x02
RESOLVE_BENEATH = 0x08

# Ensure we have the token
if not TOKEN:
    logger.warning("SUPERVISOR_TOKEN not found in environment")


@app.before_request
def restrict_to_ingress():
    """Only allow the Supervisor proxy to reach the add-on web interface."""
    if not INGRESS_ONLY or request.remote_addr == INGRESS_PROXY_IP:
        return None

    if request.path == '/health':
        try:
            if ipaddress.ip_address(request.remote_addr).is_loopback:
                return None
        except (TypeError, ValueError):
            pass

    return jsonify({'error': 'Access denied'}), 403


class OpenHow(ctypes.Structure):
    """Linux openat2 argument layout."""
    _fields_ = [
        ('flags', ctypes.c_uint64),
        ('mode', ctypes.c_uint64),
        ('resolve', ctypes.c_uint64),
    ]


def open_beneath(root_fd, filename, flags=os.O_PATH | os.O_CLOEXEC):
    """Open a path while the kernel confines resolution beneath root_fd."""
    syscall_number = OPENAT2_SYSCALL.get(platform.machine())
    if platform.system() != 'Linux' or syscall_number is None:
        raise OSError(errno.ENOSYS, 'Confined file lookup is unavailable')

    syscall = ctypes.CDLL(None, use_errno=True).syscall
    syscall.restype = ctypes.c_long
    how = OpenHow(flags, 0, RESOLVE_BENEATH | RESOLVE_NO_MAGICLINKS)
    fd = syscall(
        syscall_number, root_fd, os.fsencode(filename),
        ctypes.byref(how), ctypes.sizeof(how))
    if fd < 0:
        error = ctypes.get_errno()
        if error in (errno.EXDEV, errno.ELOOP):
            raise PermissionError('Path escapes the config directory or uses an unsupported symlink')
        raise OSError(error, os.strerror(error))

    return fd


def resolve_beneath(root_fd, filename):
    """Get the canonical path from a kernel-confined lookup."""
    fd = open_beneath(root_fd, filename)
    try:
        return Path(os.readlink(f'/proc/self/fd/{fd}'))
    finally:
        os.close(fd)


def resolve_config_file(filename, allow_create=False):
    """Resolve a requested file and ensure it is within the config directory."""
    requested_path = Path(filename)
    if '\x00' in filename or requested_path.is_absolute():
        raise PermissionError('Invalid file path')

    config_root = Path(CONFIG_DIR).resolve()
    root_fd = os.open(config_root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            resolved = resolve_beneath(root_fd, filename)
        except FileNotFoundError:
            if not allow_create or not requested_path.name:
                raise
            parent = resolve_beneath(root_fd, str(requested_path.parent))
            resolved = parent / requested_path.name
    finally:
        os.close(root_fd)

    try:
        relative_path = resolved.relative_to(config_root)
    except ValueError as e:
        raise PermissionError('File path is outside the config directory') from e

    if not relative_path.parts:
        raise PermissionError('A file path is required')

    if resolved.suffix.lower() not in SUPPORTED_FILE_EXTENSIONS:
        raise PermissionError('Unsupported file type')

    return config_root, resolved, relative_path


def open_config_parent(config_root, relative_path):
    """Open the parent directory beneath config_root without following symlinks."""
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory_fd = os.open('/', directory_flags)

    try:
        for directory in (*Path(config_root).parts[1:], *relative_path.parts[:-1]):
            next_fd = os.open(directory, directory_flags, dir_fd=directory_fd)
            os.close(directory_fd)
            directory_fd = next_fd
        return directory_fd
    except Exception:
        os.close(directory_fd)
        raise


def create_backup(config_root, resolved):
    """Atomically back up a file using paths anchored to an open config directory."""
    relative_path = resolved.relative_to(config_root)
    directory_fd = open_config_parent(config_root, relative_path)
    temporary_name = None

    try:
        source_name = relative_path.parts[-1]
        source_fd = os.open(
            source_name,
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
            dir_fd=directory_fd)
        with os.fdopen(source_fd, 'rb') as source_file:
            source_stat = os.fstat(source_file.fileno())
            if not stat.S_ISREG(source_stat.st_mode):
                raise OSError('Backup source is not a regular file')

            for _ in range(10):
                candidate = f'.{source_name}.backup-{secrets.token_hex(8)}'
                try:
                    temporary_fd = os.open(
                        candidate,
                        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                        0o600,
                        dir_fd=directory_fd)
                    temporary_name = candidate
                    break
                except FileExistsError:
                    continue
            else:
                raise OSError('Could not allocate a temporary backup file')

            with os.fdopen(temporary_fd, 'wb') as backup_file:
                shutil.copyfileobj(source_file, backup_file)
                os.fchmod(backup_file.fileno(), stat.S_IMODE(source_stat.st_mode))
                os.utime(
                    backup_file.fileno(),
                    ns=(source_stat.st_atime_ns, source_stat.st_mtime_ns))

        backup_name = f'{source_name}.backup'
        os.replace(
            temporary_name,
            backup_name,
            src_dir_fd=directory_fd,
            dst_dir_fd=directory_fd)
        temporary_name = None
        logger.info("Created backup: %s", resolved.with_name(backup_name))
    finally:
        if temporary_name is not None:
            try:
                os.unlink(temporary_name, dir_fd=directory_fd)
            except OSError as e:
                logger.warning("Failed to remove temporary backup: %s", e)
        os.close(directory_fd)


@app.route('/')
def index():
    """Serve the main HTML file"""
    return send_file('static/index.html')


@app.route('/assets/<path:filename>')
def serve_assets(filename):
    """Serve static assets"""
    return send_from_directory('static/assets', filename)


@app.route('/health')
def health():
    """Health check endpoint"""
    return jsonify({'status': 'ok'}), 200


@app.route('/api/settings')
def get_settings():
    """Return validated editor settings from Home Assistant add-on options."""
    settings = DEFAULT_SETTINGS.copy()

    try:
        with OPTIONS_FILE.open(encoding='utf-8') as options_file:
            options = json.load(options_file)

        theme = options.get('theme')
        if theme in ('auto', 'light', 'dark'):
            settings['theme'] = theme

        indent_style = options.get('indent_style')
        if indent_style in ('spaces', 'lines'):
            settings['indent_style'] = indent_style
        elif indent_style == 'dotted':
            settings['indent_style'] = 'lines'

        opacity = options.get('indent_opacity')
        if isinstance(opacity, int) and not isinstance(opacity, bool):
            settings['indent_opacity'] = max(0, min(100, opacity))
    except (OSError, json.JSONDecodeError, AttributeError):
        logger.info("Using default editor settings")

    return jsonify(settings), 200


@app.route('/api/entities')
def get_entities():
    """Fetch all entities from Home Assistant"""
    try:
        if not TOKEN:
            logger.warning("SUPERVISOR_TOKEN is not set - cannot fetch entities")
            return jsonify([]), 200

        headers = {'Authorization': f'Bearer {TOKEN}'}
        response = requests.get(f'{HA_URL}/states', headers=headers, timeout=10)
        response.raise_for_status()

        states = response.json()

        # Return simplified entity list
        entities = [
            {
                'entity_id': state['entity_id'],
                'friendly_name': state.get('attributes', {}).get('friendly_name', state['entity_id']),
                'domain': state['entity_id'].split('.')[0],
                'state': state['state']
            }
            for state in states
        ]

        logger.info("Loaded %d entities for autocomplete", len(entities))
        return jsonify(entities), 200

    except requests.exceptions.RequestException as e:
        logger.error("Error fetching entities: %s", e)
        # Return empty list when HA is not available
        return jsonify([]), 200


@app.route('/api/services')
def get_services():
    """Fetch all services from Home Assistant"""
    try:
        headers = {'Authorization': f'Bearer {TOKEN}'}
        response = requests.get(f'{HA_URL}/services', headers=headers, timeout=10)
        response.raise_for_status()

        return jsonify(response.json()), 200

    except requests.exceptions.RequestException as e:
        logger.error("Error fetching services: %s", e)
        # Return empty dict when HA is not available
        return jsonify({}), 200


@app.route('/api/validate', methods=['POST'])
def validate_config():
    """Run Home Assistant's config validation check"""
    if not TOKEN:
        logger.warning("SUPERVISOR_TOKEN is not set - cannot validate config")
        return jsonify({
            'result': 'unavailable',
            'errors': 'Home Assistant supervisor token is not configured'
        }), 503

    try:
        headers = {
            'Authorization': f'Bearer {TOKEN}',
            'Content-Type': 'application/json'
        }
        response = requests.post(
            f'{HA_URL}/config/core/check_config',
            headers=headers,
            json={},
            timeout=60
        )
        response.raise_for_status()

        result = response.json()
        return jsonify({
            'result': result.get('result', 'unknown'),
            'errors': result.get('errors')
        }), 200

    except ValueError as e:
        logger.error("Invalid config validation response: %s", e)
        return jsonify({
            'result': 'unavailable',
            'errors': 'Home Assistant returned an invalid validation response'
        }), 502
    except requests.exceptions.RequestException as e:
        logger.error("Error validating config: %s", e)
        return jsonify({
            'result': 'unavailable',
            'errors': 'Could not check Home Assistant config'
        }), 502


def build_file_tree(root_path, current_path=None):
    """Build a tree of supported files without following unsafe symlinks."""
    config_root = Path(root_path).resolve()
    root_fd = os.open(config_root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    current_fd = root_fd

    try:
        if current_path is not None:
            relative_current = Path(current_path).relative_to(root_path)
            current_fd = open_beneath(
                root_fd,
                str(relative_current),
                os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)

        current_stat = os.fstat(current_fd)
        ancestors = {(current_stat.st_dev, current_stat.st_ino)}
        return _build_file_tree(root_fd, current_fd, Path('.'), ancestors)
    except PermissionError:
        return []
    finally:
        if current_fd != root_fd:
            os.close(current_fd)
        os.close(root_fd)


def _build_file_tree(root_fd, directory_fd, relative_directory, ancestors):
    """Build one directory level using descriptors opened beneath root_fd."""
    nodes = []
    try:
        with os.scandir(os.dup(directory_fd)) as entries:
            entry_names = sorted(
                (entry.name for entry in entries),
                key=lambda name: name)
    except OSError:
        return nodes

    for name in entry_names:
        if name in {'.git', '__pycache__', 'node_modules'}:
            continue

        relative_path = relative_directory / name
        try:
            entry_fd = open_beneath(root_fd, str(relative_path))
        except (OSError, PermissionError):
            # Absolute, broken, escaping, or looping symlinks are not editable.
            continue

        try:
            entry_stat = os.fstat(entry_fd)
            display_path = str(relative_path)
            if stat.S_ISDIR(entry_stat.st_mode):
                identity = (entry_stat.st_dev, entry_stat.st_ino)
                if identity in ancestors:
                    children = []
                else:
                    directory_fd = open_beneath(
                        root_fd,
                        str(relative_path),
                        os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
                    try:
                        children = _build_file_tree(
                            root_fd,
                            directory_fd,
                            relative_path,
                            ancestors | {identity})
                    finally:
                        os.close(directory_fd)
                nodes.append({
                    'name': name,
                    'path': display_path,
                    'type': 'directory',
                    'children': children,
                })
            elif (stat.S_ISREG(entry_stat.st_mode)
                  and Path(name).suffix.lower() in SUPPORTED_FILE_EXTENSIONS):
                nodes.append({
                    'name': name,
                    'path': display_path,
                    'type': 'file',
                    'size': entry_stat.st_size,
                    'modified': datetime.fromtimestamp(entry_stat.st_mtime).isoformat(),
                })
        finally:
            os.close(entry_fd)

    return sorted(nodes, key=lambda node: (
        node['type'] != 'directory', node['name']))


@app.route('/api/files')
def list_files():
    """List supported text files in the config directory as a tree structure"""
    try:
        config_path = Path(CONFIG_DIR)

        if not config_path.exists():
            return jsonify({'error': 'Config directory not found'}), 404

        tree = build_file_tree(config_path)
        return jsonify(tree), 200

    except PermissionError as e:
        logger.error("Permission denied listing files: %s", e)
        return jsonify({'error': 'Permission denied'}), 403
    except OSError as e:
        logger.error("Error listing files: %s", e)
        return jsonify({'error': 'Failed to list files'}), 500


@app.route('/api/files/<path:filename>')
def read_file(filename):
    """Read the content of a specific file"""
    try:
        config_root, _, relative_path = resolve_config_file(filename)
        directory_fd = open_config_parent(config_root, relative_path)
        try:
            file_fd = os.open(
                relative_path.parts[-1],
                os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                dir_fd=directory_fd)
            with os.fdopen(file_fd, 'r', encoding='utf-8') as file_handle:
                file_stat = os.fstat(file_handle.fileno())
                if not stat.S_ISREG(file_stat.st_mode):
                    return jsonify({'error': 'File is not a regular file'}), 400
                content = file_handle.read()
        finally:
            os.close(directory_fd)

        return jsonify({
            'filename': filename,
            'content': content,
            'size': file_stat.st_size,
            'modified': datetime.fromtimestamp(file_stat.st_mtime).isoformat()
        }), 200

    except PermissionError:
        logger.warning("Path validation failed or access denied for: %s", filename)
        return jsonify({
            'error': 'Access denied; symlinks must be relative and stay inside the config directory'
        }), 403
    except FileNotFoundError:
        return jsonify({'error': 'File not found'}), 404
    except UnicodeDecodeError:
        return jsonify({'error': 'File is not a text file'}), 400
    except OSError as e:
        logger.error("Error reading file %s: %s", filename, e)
        return jsonify({'error': 'Failed to read file'}), 500


@app.route('/api/files/<path:filename>', methods=['PUT'])
def write_file(filename):
    """Write content to a specific file (creates backup first)"""
    try:
        config_root, resolved, relative_path = resolve_config_file(
            filename, allow_create=True)

        # Get content from request
        data = request.get_json()
        if not data or 'content' not in data:
            return jsonify({'error': 'No content provided'}), 400

        content = data['content']
        if not isinstance(content, str):
            return jsonify({'error': 'Content must be text'}), 400

        directory_fd = open_config_parent(config_root, relative_path)
        try:
            target_name = relative_path.parts[-1]
            try:
                target_stat = os.stat(
                    target_name,
                    dir_fd=directory_fd,
                    follow_symlinks=False)
            except FileNotFoundError:
                target_exists = False
            else:
                target_exists = stat.S_ISREG(target_stat.st_mode)
                if not target_exists:
                    return jsonify({'error': 'Not a regular file'}), 400

            if target_exists:
                try:
                    create_backup(config_root, resolved)
                except (OSError, IOError, ValueError) as e:
                    logger.warning("Failed to create backup for %s: %s", filename, e)
                    # Continue without backup

            file_fd = os.open(
                target_name,
                os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                0o666,
                dir_fd=directory_fd)
            with os.fdopen(file_fd, 'w', encoding='utf-8') as file_handle:
                if not stat.S_ISREG(os.fstat(file_handle.fileno()).st_mode):
                    return jsonify({'error': 'Not a regular file'}), 400
                file_handle.truncate(0)
                file_handle.write(content)
                file_handle.flush()
                file_stat = os.fstat(file_handle.fileno())
        finally:
            os.close(directory_fd)

        logger.info("Saved file: %s", resolved)

        return jsonify({
            'success': True,
            'filename': filename,
            'size': file_stat.st_size
        }), 200

    except PermissionError:
        logger.error("Permission denied writing to file %s", filename)
        return jsonify({
            'error': 'Access denied; symlinks must be relative and stay inside the config directory'
        }), 403
    except (OSError, IOError) as e:
        logger.error("Error writing file %s: %s", filename, e)
        return jsonify({'error': 'Failed to write file'}), 500


@app.errorhandler(404)
def not_found(_e):
    """Handle 404 errors by serving index.html (for SPA routing)"""
    return send_file('static/index.html')


if __name__ == '__main__':
    logger.info("Starting Configuration Editor on port %d", PORT)
    logger.info("Config directory: %s", CONFIG_DIR)
    logger.info("Token configured: %s", 'Yes' if TOKEN else 'No')

    app.run(
        host='::',
        port=PORT,
        debug=False
    )
