# Home Assistant Configuration Editor


A lightweight Home Assistant add-on that provides a simple text editor for configuration files with YAML and JSON syntax highlighting, entity autocomplete, and Home Assistant config validation after saving.

## Features

- **Lightweight CodeMirror 6 editor** (~1MB, 10x smaller than Monaco)
- **YAML and JSON syntax highlighting** with real-time validation
- **Home Assistant config validation** after save using the same config check API as Developer Tools
- **Entity autocomplete** (substring matching from live HA API)
- **VS Code-style file tree** with expand/collapse and indentation guides
- **Rainbow indentation** for YAML structure visualization
- **Dark/light theme** with automatic system preference detection
- **Optional Prettier formatting** for YAML and JSON when saving
- **State persistence** - remembers last opened file
- **Tree browser** with folder navigation
- **Auto-backup** on every save (creates `.backup` files)
- **Multi-architecture support** (amd64, aarch64)
- **Ingress support** - runs securely within Home Assistant

## Installation

1. In Home Assistant, go to **Settings → Add-ons → Add-on Store**
2. Click the **three dots menu** (top right) → **Repositories**
3. Add this repository URL: `https://github.com/roman-pinchuk/conf-edit-ha`
4. Find "Configuration Editor" in the add-on store and click **Install**
5. Start the add-on
6. Access via the sidebar panel "Config Editor"

The Home Assistant add-on is accessed through Ingress; it does not publish a
host port. Open it from the Home Assistant sidebar rather than connecting
directly to port 8099.

## Configuration

Visual settings are available immediately from the gear button in the editor. Use it to change the theme, indentation guides, guide opacity, font size, line wrapping, and rainbow brackets.

Enable **Format YAML and JSON on save** in the appearance settings to apply Prettier formatting before saving. It is disabled by default.

## Usage

1. Open the add-on from the Home Assistant sidebar
2. Select a YAML, JSON, Python, or shell file from the file browser
3. Edit the file with syntax highlighting
4. Type to get entity autocomplete suggestions
5. Click "Save" to save changes (creates automatic backup)
6. Review the Home Assistant validation result in the status bar
7. If validation fails, click or tap the status bar to expand the full error details

## Tech Stack

- Backend: Python + Flask
- Frontend: TypeScript + CodeMirror 6 + Vite
- Container: ~50MB total size

## Security

- File access is restricted to the Home Assistant configuration directory
- The add-on accepts web requests only from the Home Assistant Ingress proxy
- Automatic backups created before each save
- No external dependencies or internet access required

> [!CAUTION]
> The editor only supports relative symlinks that resolve within the Home Assistant
> configuration directory. Absolute, broken, and out-of-directory symlinks are
> hidden from the file tree and cannot be opened or saved through the editor.

## Support

For issues and feature requests, visit: [GitHub Issues](https://github.com/roman-pinchuk/conf-edit-ha/issues)

## License

This project is licensed under the [MIT License](LICENSE.md).
