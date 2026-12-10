# Changelog

All notable changes to the Configuration Editor project are documented in this file.

### Features
- feat: support editing JSON files with syntax highlighting and validation
- feat: optionally format YAML and JSON with Prettier when saving

## [1.8.1] - 2026-12-10

### Features
- feat: publish prereleases from main only

### Bug Fixes
- fix: close file tree scan descriptors
- fix(ci): ensure stable promotion workflow runs
- fix: use stable tag as first prerelease baseline
- fix: preserve verified OCI indexes on promotion
- fix: pin stable promotion to verified image digests

### Maintenance
- chore: release 1.8.0 [skip ci]

### Other
- Replace configuration image in README
- docs: add private vulnerability reporting link
- ci: replace release PAT with metadata PR
- refactor: simplify release workflow
- ci: harden stable and beta release publishing

## [1.8.0] - 2026-12-08

### Features
- feat: add opt-in Home Assistant beta channel

### Bug Fixes
- fix: use channel-specific release changelog baseline
- fix: persist beta repository metadata
- fix: hide unsupported config symlinks from file tree
- fix: confine config path resolution in the kernel
- fix: anchor config file reads and writes
- fix: anchor backup writes to config directory
- fix: secure ingress and backup writes

### Maintenance
- chore: refresh frontend and backend dependencies
- chore: upgrade add-on to Python 3.14
- chore: release 1.7.2 [skip ci]

### Other
- docs: clarify config symlink support
- ci: use Node 26 and reuse frontend artifact
- ci: use native arm runner for backend tests

## [1.7.2] - 2026-11-06

### Bug Fixes
- fix: accept legacy dotted indent setting (#33)

### Maintenance
- chore: release 1.7.1 [skip ci]


## [1.7.1] - 2026-11-06

### Maintenance
- chore: release 1.7.0 [skip ci]

### Other
- Align Configuration Editor with current app configuration (#32)

## [1.7.0] - 2026-11-06

### Features
- feat: add JSON support and optional formatting

### Bug Fixes
- fix: show hidden configuration folders (#31)

### Maintenance
- chore(deps-dev): bump vite in /conf-edit-ha/frontend (#29)
- chore(deps-dev): bump source-map-js in /conf-edit-ha/frontend (#28)
- chore: release 1.6.3 [skip ci]


## [1.6.3] - 2026-07-30

### Bug Fixes
- fix: validate complete YAML documents

### Maintenance
- chore: release 1.6.2 [skip ci]
- chore(deps-dev): bump postcss in /conf-edit-ha/frontend

## [1.6.2] - 2026-07-29

### Features
- feat: support editing Python and shell files

### Maintenance
- chore: release 1.6.1 [skip ci]
- chore: release 1.6.0 [skip ci]


## [1.6.1] - 2026-07-21

### Features
- feat: align appearance settings with home assistant
- feat: add editor appearance settings

### Bug Fixes
- fix: refresh indentation guides on settings change
- fix: render indentation guides as lines

### Other
- refactor: clean up appearance theme integration

## [1.6.0] - 2026-07-20

### Features
- feat: configure indentation guide display

### Maintenance
- chore: release 1.5.9 [skip ci]


## [1.5.9] - 2026-06-19

### Maintenance
- chore: release 1.5.8 [skip ci]

### Other
- Refactor README to include icon in title and remove unnecessary badges

## [1.5.8] - 2026-06-19

### Maintenance
- chore: release 1.5.7 [skip ci]

### Other
- Refactor README to simplify badge layout and improve readability
- Refactor README to improve badge layout and readability
- Enhance README with image and security details

## [1.5.7] - 2026-06-18

### Maintenance
- chore: copy changelog to add-on folder for Home Assistant UI
- chore: release 1.5.6 [skip ci]


## [1.5.6] - 2026-06-18

### Other
- ci: use ADMIN_PAT to bypass branch protection during release

## [1.5.2] - 2026-06-01

### Added
- **Real-time Client Validation**: The editor now actively validates YAML syntax and Home Assistant entity IDs as you type, instantly blocking the Save action to prevent breaking your configuration.
- **Restore Valid State**: Added a convenient "Restore Valid State" button to the validation error panel that instantly reverts the editor content to the last known fully valid state, making it easy to recover from configuration mistakes.

## [1.1.5] - 2026-01-24

### Fixed
- **File Tree DOM Fragment Issue**: Fixed file tree folder duplication by improving DOM element extraction
  - Root cause: `tempDiv.firstChild` was including text nodes (whitespace) that interfered with DOM structure
  - Solution: Changed to `tempDiv.firstElementChild` to only extract element nodes
  - Prevents text node contamination and ensures clean DOM insertion during folder toggle
  - Maintains proper tree structure without duplicate elements

### Technical Details
- Updated `updateDirectoryToggle()` function to use `firstElementChild` instead of `firstChild`
- Ensures only HTML elements (not text nodes) are inserted into the file tree DOM
- Improves reliability of incremental directory updates without full re-render

---

## [1.1.4] - 2026-01-24

### Fixed
- **File Tree Folder Duplication**: Fixed folders in file tree duplicating when expanded multiple times
  - Root cause: Unreliable check for existing children elements during tree updates
  - Solution: Always remove existing children before re-adding them during folder toggle
  - Improved DOM fragment insertion to extract and place individual child elements correctly
  - Ensures clean state with exactly one set of children on every toggle

### Technical Details
- Simplified `updateDirectoryToggle()` logic to unconditionally remove children first
- Improved fragment insertion by extracting child elements individually instead of inserting wrapper div
- Prevents DOM duplication issues and ensures predictable tree behavior

---

## [1.1.3] - 2026-01-23

### Fixed
- **iOS Theme Switching - Improved Reliability**: Further improved editor theme switching on Home Assistant iOS app
  - Added DOM MutationObserver to detect actual `.dark` class changes on HTML element
  - Listens for Home Assistant Ingress `theme-update` messages (official HA protocol)
  - More robust detection when events don't fire or fire at unexpected times
  
### Added
- Window message listener for HA Ingress theme-update events
  - Aligns with how Home Assistant communicates theme changes to Ingress add-ons
  - Provides immediate notification when global theme changes
  
- DOM MutationObserver for class attribute monitoring
  - Watches for actual `.dark` class changes rather than relying on events
  - Tracks observed state to prevent duplicate updates
  - Works even when event handlers don't fire properly

### Technical Details
- Implements official HA Ingress communication pattern for theme updates
- Mutation observer provides fallback detection for WebView edge cases
- Syncs observer state with DOM state in `applyTheme()` function

---

## [1.1.2] - 2026-01-23

### Fixed
- **iOS Theme Switching Race Condition**: Fixed editor theme not updating when toggling theme in Home Assistant iOS app
  - Root cause: Editor was recalculating theme state after toggle, potentially getting stale value
  - Solution: Editor now uses theme value from event detail to eliminate race condition
  - Specifically addresses WebView timing issues where event handler runs before theme state settles
- Improved localStorage reliability with verification and retry mechanism
  - Added try/catch error handling for iOS Safari localStorage issues
  - Implements write verification and automatic retry for failed saves
  - Graceful fallback if localStorage is unavailable

### Changed
- Removed debug console logs for cleaner browser console output
- Reduced JavaScript bundle size by ~700 bytes
- Updated `updateTheme()` function to accept optional `isDarkMode` parameter for better WebView compatibility

### Technical Details
- Event handler now extracts `dark` value from `CustomEvent.detail` instead of calling `isDark()` again
- Added optional parameter to `updateTheme(isDarkMode?: boolean)` for direct value passing
- Prevents race conditions by using pre-calculated theme value from event dispatcher

---

## [1.1.1] - 2026-01-23

### Fixed
- **iOS Theme Switching**: Fixed theme not updating when switching system theme in Home Assistant iOS app
  - Added visibility change listener to detect theme switches when app returns to foreground
  - Added periodic theme check (every 5 seconds) for iOS Safari/WebView compatibility
  - iOS WebView may not reliably trigger media query change events
  - Theme now updates within 5 seconds or immediately when app becomes visible
- Improved theme detection logging with `[Theme]` prefixed console messages

### Technical Details
- Added `checkAndApplyTheme()` helper function for iOS compatibility
- Only performs periodic checks when in 'auto' mode to minimize overhead
- Prevents unnecessary DOM updates by comparing theme state before applying changes

---

## [1.1.0] - 2026-01-23

### Added
- **Mobile Editor Toolbar** - New responsive toolbar for mobile/tablet devices (≤768px viewport)
  - Undo button (↺) - Undo changes with Ctrl+Z
  - Redo button (↻) - Redo changes with Ctrl+Shift+Z
  - Indent button (→|) - Increase indentation with Tab
  - Dedent button (|←) - Decrease indentation with Shift+Tab
- Icon-only 32px buttons with minimal VS Code-inspired design
- Smart button state detection based on CodeMirror undo/redo history
- Full keyboard accessibility with Tab navigation and keyboard shortcuts
- Proper ARIA labels for screen reader support
- Touch-friendly targets meeting WCAG AA accessibility standards
- Responsive design with breakpoints for tablets (768px) and small phones (480px)

### Fixed
- **Critical**: Fixed button click detection - removed CSS `pointer-events: none` that was blocking clicks
- **Fixed**: Undo/Redo state detection now uses CodeMirror's `undoDepth`/`redoDepth` API instead of unreliable history object
- **Fixed**: Replaced HTML `disabled` attribute with CSS-based opacity styling (browsers prevent clicks on disabled buttons!)
- **Fixed**: Added null checks for toolbar button DOM element retrieval to prevent runtime errors
- **Fixed**: Button width inconsistency - all buttons now have consistent 32px width

### Changed
- Toolbar buttons now use CSS opacity (0.4 for disabled, 1.0 for enabled) instead of HTML `disabled` attribute
- Simplified icon design from complex bracket patterns to clean arrow-bracket notation
- Removed fancy glassmorphism effects (gradients, blur, shadows) for better performance and minimal design
- Switched to VS Code minimalist aesthetic for toolbar styling
- Button styling now uses transparent background with subtle hover effects

### Technical Details
- Uses CodeMirror 6 `undoDepth()` and `redoDepth()` for accurate history state
- CSS-based disabled state management instead of HTML attributes
- Keyboard shortcuts fully functional: Ctrl+Z, Ctrl+Shift+Z, Tab, Shift+Tab
- All buttons have tooltips with keyboard hints
- Responsive CSS media queries at 768px and 480px breakpoints

### Browser Compatibility
- ✅ Chrome/Chromium
- ✅ Firefox
- ✅ Safari
- ✅ Edge
- ✅ Mobile browsers (iOS Safari, Chrome Mobile)
- ✅ Touch and keyboard input fully supported

### Accessibility
- WCAG AA compliant
- Proper ARIA labels on all buttons
- Keyboard navigation with Tab/Shift+Tab
- Screen reader support
- Visible focus indicators
- Sufficient color contrast

---

## [1.0.25] - 2026-01-22

### Added
- Initial public release
- YAML file editor with syntax highlighting
- Entity autocomplete from Home Assistant
- CodeMirror 6 integration
- Rainbow bracket and indentation guides
- YAML linting with error detection
- Light/dark theme support
- Responsive design
- Save file functionality
- File browser sidebar
- Mobile menu toggle

### Features
- Keyboard shortcuts (Ctrl+S to save, Ctrl+Z/Ctrl+Y for undo/redo via keyboard)
- File tree navigation
- Entity autocomplete
- YAML syntax validation
- Status bar with file info
- localStorage persistence

---

## Commit History (v1.0.25...v1.1.0)

### Featured Commits
- `ee99820` - feat: add mobile editor toolbar with undo/redo and indent controls
- `8c43326` - fix: enable undo/redo button clicks by removing HTML disabled attribute
- `e81ef1d` - fix: add null checks for mobile toolbar buttons
- `84a65fb` - refactor: simplify icons to cleaner arrow-bracket style
- `7f038b3` - refactor: update indent/dedent icons to modern bracket style
- `b7e012c` - refactor: simplify toolbar to icon-only design
- `3f8af16` - refactor: redesign mobile toolbar with VS Code minimalist style
- `194f0d3` - Fix mobile toolbar button width inconsistency and improve label handling
- `6e46415` - style: redesign mobile toolbar with modern fancy styling
- `45f806b` - feat: add mobile editor toolbar with undo/redo and indentation buttons

---

## Version Numbering

This project follows [Semantic Versioning](https://semver.org/):
- **MAJOR**: Breaking changes
- **MINOR**: New features (backwards compatible)
- **PATCH**: Bug fixes (backwards compatible)

Format: `MAJOR.MINOR.PATCH` (e.g., `1.1.0`)

---

## How to Upgrade

### Home Assistant Users
1. Go to Settings → Add-ons
2. Find "Configuration Editor"
3. Click the three-dot menu → "Check for updates"
4. Click "Update" if available

### Docker Users
```bash
docker pull ghcr.io/roman-pinchuk/conf-edit-ha:latest
docker stop conf-edit-ha
docker rm conf-edit-ha
docker run -d --name conf-edit-ha -p 8099:8099 ghcr.io/roman-pinchuk/conf-edit-ha:latest
```

---

## Known Issues
None at this time.

## Future Roadmap
- Additional toolbar buttons (search, format, etc.)
- Customizable keyboard shortcuts
- Settings panel for user preferences
- Export/import configurations
- Advanced YAML validation

---

## Contributing
Found a bug or have a feature request? Please open an issue on [GitHub](https://github.com/roman-pinchuk/conf-edit-ha/issues).

## License
See LICENSE file for details.
