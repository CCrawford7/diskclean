#!/usr/bin/env python3
"""
Disk Space Optimizer - Interactive TUI for finding cleanup candidates
Scans the filesystem and identifies files/directories that may be good for deletion.

Cross-platform support: Linux, macOS, Windows
"""

import os
import sys
import platform
import subprocess
import shutil
import re
from pathlib import Path
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Callable
from enum import Enum
import threading
import time
import stat
import json

# Platform detection
PLATFORM = platform.system().lower()  # 'linux', 'darwin' (macOS), 'windows'
IS_LINUX = PLATFORM == 'linux'
IS_MACOS = PLATFORM == 'darwin'
IS_WINDOWS = PLATFORM == 'windows'

# Handle curses import (Windows needs windows-curses package)
try:
    import curses
except ImportError:
    if IS_WINDOWS:
        print("Windows requires 'windows-curses' package.")
        print("Install with: pip install windows-curses")
        sys.exit(1)
    raise

# pwd module is Unix-only
if not IS_WINDOWS:
    import pwd

# Config file paths (platform-specific)
if IS_WINDOWS:
    CONFIG_DIR = os.path.join(os.environ.get('APPDATA', ''), 'diskclean')
elif IS_MACOS:
    CONFIG_DIR = os.path.expanduser("~/Library/Application Support/diskclean")
else:  # Linux
    CONFIG_DIR = os.path.expanduser("~/.config/disk_cleaner")

IGNORE_FILE = os.path.join(CONFIG_DIR, "ignore.json")
SETTINGS_FILE = os.path.join(CONFIG_DIR, "settings.json")

# ============================================================================
# Theme System
# ============================================================================

# Theme definitions: each theme maps color pair numbers to (foreground, background)
# Color pair usage:
#   1 = Primary/Green (sizes, success)
#   2 = Secondary/Yellow (warnings, paths)
#   3 = Danger/Red (errors, delete)
#   4 = Info/Cyan (status bar, info)
#   5 = Accent/Magenta (highlights, special)
#   6 = Muted/Gray (disabled, secondary text)
#   7 = Header/Bold (titles)

THEMES = {
    'default': {
        'name': 'Default',
        'colors': {
            # 1=sizes, 2=paths/warnings, 3=danger, 4=status/info, 5=accent
            1: (curses.COLOR_GREEN, -1),
            2: (curses.COLOR_YELLOW, -1),
            3: (curses.COLOR_RED, -1),
            4: (curses.COLOR_CYAN, -1),
            5: (curses.COLOR_MAGENTA, -1),
        }
    },
    'nord': {
        'name': 'Nord',
        'colors': {
            1: (curses.COLOR_CYAN, -1),     # Frost blue for sizes
            2: (curses.COLOR_YELLOW, -1),
            3: (curses.COLOR_RED, -1),
            4: (curses.COLOR_BLUE, -1),     # Nord blue
            5: (curses.COLOR_MAGENTA, -1),
        }
    },
    'dracula': {
        'name': 'Dracula',
        'colors': {
            1: (curses.COLOR_MAGENTA, -1),  # Dracula pink for sizes
            2: (curses.COLOR_YELLOW, -1),
            3: (curses.COLOR_RED, -1),
            4: (curses.COLOR_CYAN, -1),
            5: (curses.COLOR_GREEN, -1),
        }
    },
    'monokai': {
        'name': 'Monokai',
        'colors': {
            1: (curses.COLOR_YELLOW, -1),   # Monokai yellow for sizes
            2: (curses.COLOR_MAGENTA, -1),  # Pink for paths
            3: (curses.COLOR_RED, -1),
            4: (curses.COLOR_BLUE, -1),
            5: (curses.COLOR_GREEN, -1),
        }
    },
    'gruvbox': {
        'name': 'Gruvbox',
        'colors': {
            1: (curses.COLOR_YELLOW, -1),   # Gruvbox orange/yellow
            2: (curses.COLOR_CYAN, -1),     # Aqua for paths
            3: (curses.COLOR_RED, -1),
            4: (curses.COLOR_GREEN, -1),    # Green status
            5: (curses.COLOR_MAGENTA, -1),
        }
    },
    'ocean': {
        'name': 'Ocean',
        'colors': {
            1: (curses.COLOR_CYAN, -1),     # Aqua sizes
            2: (curses.COLOR_BLUE, -1),     # Blue paths
            3: (curses.COLOR_RED, -1),
            4: (curses.COLOR_GREEN, -1),
            5: (curses.COLOR_WHITE, -1),
        }
    },
    'forest': {
        'name': 'Forest',
        'colors': {
            1: (curses.COLOR_GREEN, -1),    # Green sizes
            2: (curses.COLOR_CYAN, -1),     # Teal paths
            3: (curses.COLOR_RED, -1),
            4: (curses.COLOR_YELLOW, -1),   # Yellow status
            5: (curses.COLOR_WHITE, -1),
        }
    },
    'sunset': {
        'name': 'Sunset',
        'colors': {
            1: (curses.COLOR_RED, -1),      # Red/orange sizes
            2: (curses.COLOR_YELLOW, -1),   # Yellow paths
            3: (curses.COLOR_MAGENTA, -1),  # Purple danger
            4: (curses.COLOR_CYAN, -1),
            5: (curses.COLOR_GREEN, -1),
        }
    },
}

THEME_ORDER = ['default', 'nord', 'dracula', 'monokai', 'gruvbox', 'ocean', 'forest', 'sunset']
current_theme = 'default'

def load_settings() -> Dict:
    """Load settings from file."""
    try:
        if os.path.exists(SETTINGS_FILE):
            with open(SETTINGS_FILE, 'r') as f:
                return json.load(f)
    except Exception:
        pass
    return {"theme": "default"}

def save_settings(settings: Dict) -> bool:
    """Save settings to file."""
    try:
        os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
        with open(SETTINGS_FILE, 'w') as f:
            json.dump(settings, f, indent=2)
        return True
    except Exception:
        return False

def apply_theme(theme_id: str = None):
    """Apply a theme's color scheme."""
    global current_theme
    if theme_id is None:
        theme_id = current_theme
    if theme_id not in THEMES:
        theme_id = 'default'
    current_theme = theme_id
    theme = THEMES[theme_id]
    for pair_num, (fg, bg) in theme['colors'].items():
        curses.init_pair(pair_num, fg, bg)

def cycle_theme(forward: bool = True) -> str:
    """Cycle to the next/previous theme and return its name."""
    global current_theme
    idx = THEME_ORDER.index(current_theme) if current_theme in THEME_ORDER else 0
    if forward:
        idx = (idx + 1) % len(THEME_ORDER)
    else:
        idx = (idx - 1) % len(THEME_ORDER)
    current_theme = THEME_ORDER[idx]
    apply_theme(current_theme)
    # Save preference
    settings = load_settings()
    settings['theme'] = current_theme
    save_settings(settings)
    return THEMES[current_theme]['name']

def get_theme_name() -> str:
    """Get current theme display name."""
    return THEMES.get(current_theme, THEMES['default'])['name']

# ============================================================================
# Configuration
# ============================================================================

class Category(Enum):
    NODE_MODULES = "Node Modules"
    PYTHON_CACHE = "Python Cache"
    PACKAGE_CACHES = "Package Manager Caches"
    BUILD_ARTIFACTS = "Build Artifacts"
    SYSTEM_CACHE = "System/User Cache"
    AI_TOOL_CACHES = "AI Tool Caches"
    LOG_FILES = "Log Files"
    TEMP_FILES = "Temporary Files"
    LARGE_MEDIA = "Large Media Files"
    TRASH = "Trash"
    DOCKER = "Docker Resources"
    ORPHANED_PACKAGES = "Orphaned Packages"
    BTRFS_SNAPSHOTS = "BTRFS Snapshots"
    OLD_KERNELS = "Old Kernels"
    # Privacy-focused categories (BleachBit-like)
    BROWSER_CACHE = "Browser Cache"
    BROWSER_HISTORY = "Browser History"
    BROWSER_COOKIES = "Browser Cookies"
    BROWSER_SESSIONS = "Browser Sessions"
    RECENT_DOCS = "Recent Documents"
    CLIPBOARD = "Clipboard Data"
    THUMBNAILS = "Thumbnails"
    MISC = "Miscellaneous"

@dataclass
class CleanupCandidate:
    path: str
    size: int  # in bytes
    category: Category
    description: str
    is_dir: bool = True
    safe_to_delete: bool = True
    selected: bool = False

@dataclass
class ScanResult:
    candidates: List[CleanupCandidate] = field(default_factory=list)
    total_size: int = 0
    scan_complete: bool = False
    current_path: str = ""
    errors: List[str] = field(default_factory=list)
    # Progress tracking
    current_scanner: int = 0
    total_scanners: int = 0
    scanner_name: str = ""

# Directories to skip during scanning (system-critical, platform-specific)
if IS_WINDOWS:
    SKIP_DIRS = {
        'C:\\Windows', 'C:\\Program Files', 'C:\\Program Files (x86)',
        'C:\\ProgramData', 'C:\\$Recycle.Bin', 'C:\\System Volume Information',
        'C:\\Recovery', 'C:\\Boot',
    }
elif IS_MACOS:
    SKIP_DIRS = {
        '/System', '/Library', '/usr', '/bin', '/sbin', '/dev', '/private/var/vm',
        '/Volumes', '/cores', '/private/var/db', '/private/var/folders',
        '/.Spotlight-V100', '/.fseventsd', '/Applications',
    }
else:  # Linux
    SKIP_DIRS = {
        '/proc', '/sys', '/dev', '/run', '/snap', '/boot',
        '/usr/lib', '/usr/bin', '/usr/share', '/usr/include',
        '/lib', '/lib64', '/bin', '/sbin', '/etc',
        '/lost+found', '/mnt', '/media',
    }

# Protected paths that should NEVER be flagged for deletion (platform-specific)
def get_protected_paths(home_dir: str) -> set:
    """Return set of paths that must NEVER be flagged for deletion."""
    # Common paths across all platforms
    common = {
        f"{home_dir}/.ssh",
        f"{home_dir}/.gnupg",
    }

    if IS_WINDOWS:
        return common | {
            os.path.join(home_dir, 'Documents'),
            os.path.join(home_dir, 'Desktop'),
            os.path.join(home_dir, 'AppData', 'Roaming'),
            os.path.join(home_dir, 'AppData', 'Local', 'Microsoft'),
            os.path.join(home_dir, '.ssh'),
        }
    elif IS_MACOS:
        return common | {
            f"{home_dir}/Library/Preferences",
            f"{home_dir}/Library/Keychains",
            f"{home_dir}/Library/Application Support",
            f"{home_dir}/Documents",
            f"{home_dir}/Desktop",
            f"{home_dir}/.zshrc",
            f"{home_dir}/.bash_profile",
        }
    else:  # Linux (including Omarchy)
        return common | {
            # Omarchy system files - CRITICAL
            f"{home_dir}/.local/share/omarchy",
            # User configuration - all of it
            f"{home_dir}/.config",
            # Hyprland (window manager)
            f"{home_dir}/.local/share/hyprland",
            # Neovim / LazyVim
            f"{home_dir}/.local/share/nvim",
            f"{home_dir}/.local/state/nvim",
            # Fonts
            f"{home_dir}/.local/share/fonts",
            # Desktop entries
            f"{home_dir}/.local/share/applications",
            # Icons
            f"{home_dir}/.local/share/icons",
            # Themes
            f"{home_dir}/.local/share/themes",
            f"{home_dir}/.themes",
            # GTK settings
            f"{home_dir}/.local/share/gtk-3.0",
            f"{home_dir}/.local/share/gtk-4.0",
            # Wayland
            f"{home_dir}/.local/share/wayland",
            # XDG portals
            f"{home_dir}/.local/share/xdg-desktop-portal",
            # Keyrings and secrets
            f"{home_dir}/.local/share/keyrings",
            # Shell configuration
            f"{home_dir}/.bashrc",
            f"{home_dir}/.zshrc",
            f"{home_dir}/.profile",
            f"{home_dir}/.bash_profile",
            # Starship prompt
            f"{home_dir}/.config/starship.toml",
            # Audio (PipeWire/PulseAudio)
            f"{home_dir}/.local/state/pipewire",
            f"{home_dir}/.local/state/wireplumber",
            # Systemd user services
            f"{home_dir}/.config/systemd",
            f"{home_dir}/.local/share/systemd",
            # MIME types
            f"{home_dir}/.local/share/mime",
            # DBus
            f"{home_dir}/.local/share/dbus-1",
            # Flatpak (if used)
            f"{home_dir}/.local/share/flatpak",
            # Session data
            f"{home_dir}/.local/state",
        }

# Backwards compatibility alias
get_omarchy_protected_paths = get_protected_paths

# Cache directories that are safe to clean even on Omarchy
# (regenerated automatically, won't break functionality)
SAFE_CACHE_DIRS = {
    'pip', 'npm', 'yarn', 'pnpm', 'cargo', 'go', 'maven', 'gradle',
    'thumbnails', 'fontconfig', 'mesa_shader_cache', 'mesa',
    'chromium', 'google-chrome', 'firefox', 'BraveSoftware',
    'Code', 'code-oss',  # VS Code caches
    'spotify', 'discord',
    'babl', 'gegl-0.4', 'gimp',
    'yarn', 'bower',
}

# Cache directories to NEVER touch on Omarchy (may break things)
OMARCHY_PROTECTED_CACHES = {
    'hyprland', 'Hyprland',
    'nvim',
    'lazygit',
    'rofi', 'wofi', 'fuzzel',
    'waybar',
    'dunst', 'mako',
    'swaylock', 'hyprlock',
    'wlogout',
    'gtk-3.0', 'gtk-4.0',
    'dconf',
    'glib-2.0',
    'wal',  # pywal themes
    'aether',  # Omarchy theme tool
}

# File extensions for media files
MEDIA_EXTENSIONS = {
    '.mp4', '.mkv', '.avi', '.mov', '.wmv', '.flv', '.webm',  # Video
    '.mp3', '.wav', '.flac', '.aac', '.ogg', '.m4a', '.wma',  # Audio
    '.iso', '.img',  # Disk images
}

# Minimum size for media files to be flagged (100MB)
MIN_MEDIA_SIZE = 100 * 1024 * 1024

# ============================================================================
# Utility Functions
# ============================================================================

def format_size(size_bytes: int) -> str:
    """Format bytes to human readable string."""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size_bytes < 1024:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} PB"

def get_dir_size(path: str) -> int:
    """Get total size of a directory."""
    total = 0
    try:
        for entry in os.scandir(path):
            try:
                if entry.is_file(follow_symlinks=False):
                    total += entry.stat(follow_symlinks=False).st_size
                elif entry.is_dir(follow_symlinks=False):
                    total += get_dir_size(entry.path)
            except (PermissionError, OSError):
                pass
    except (PermissionError, OSError):
        pass
    return total

def get_file_size(path: str) -> int:
    """Get size of a file."""
    try:
        return os.path.getsize(path)
    except (PermissionError, OSError):
        return 0

def is_safe_path(path: str) -> bool:
    """Check if path is safe to scan."""
    path = os.path.abspath(path)
    for skip in SKIP_DIRS:
        if path == skip or path.startswith(skip + '/'):
            return False
    return True

def run_command(cmd: List[str]) -> Optional[str]:
    """Run a shell command and return output."""
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return result.stdout.strip() if result.returncode == 0 else None
    except Exception:
        return None

# ============================================================================
# Ignore List Management
# ============================================================================

def load_ignore_list() -> Dict:
    """Load the ignore list from config file."""
    try:
        if os.path.exists(IGNORE_FILE):
            with open(IGNORE_FILE, 'r') as f:
                return json.load(f)
    except Exception:
        pass
    return {"ignored_paths": [], "ignored_patterns": []}

def save_ignore_list(ignore_data: Dict) -> bool:
    """Save the ignore list to config file."""
    try:
        os.makedirs(os.path.dirname(IGNORE_FILE), exist_ok=True)
        with open(IGNORE_FILE, 'w') as f:
            json.dump(ignore_data, f, indent=2)
        return True
    except Exception:
        return False

def add_to_ignore_list(path: str) -> bool:
    """Add a path to the ignore list."""
    ignore_data = load_ignore_list()
    if path not in ignore_data["ignored_paths"]:
        ignore_data["ignored_paths"].append(path)
        return save_ignore_list(ignore_data)
    return True

def remove_from_ignore_list(path: str) -> bool:
    """Remove a path from the ignore list."""
    ignore_data = load_ignore_list()
    if path in ignore_data["ignored_paths"]:
        ignore_data["ignored_paths"].remove(path)
        return save_ignore_list(ignore_data)
    return True

def is_ignored(path: str, ignore_data: Dict) -> bool:
    """Check if a path is in the ignore list."""
    path = os.path.abspath(path)
    # Check exact match
    if path in ignore_data.get("ignored_paths", []):
        return True
    # Check if path is inside an ignored directory
    for ignored in ignore_data.get("ignored_paths", []):
        if path.startswith(ignored + '/'):
            return True
    # Check patterns (glob-style)
    for pattern in ignore_data.get("ignored_patterns", []):
        if pattern in path:
            return True
    return False

# ============================================================================
# Scanners
# ============================================================================

class DiskScanner:
    def __init__(self, root_path: str = '/'):
        self.root_path = root_path
        self.result = ScanResult()
        self.scanning = False
        self.home_dir = os.path.expanduser('~')
        # Initialize Omarchy protection
        self.omarchy_protected = get_omarchy_protected_paths(self.home_dir)
        # Load user ignore list
        self.ignore_data = load_ignore_list()

    def is_omarchy_protected(self, path: str) -> bool:
        """Check if a path is protected by Omarchy and should NEVER be flagged."""
        path = os.path.abspath(path)
        # Check exact matches
        if path in self.omarchy_protected:
            return True
        # Check if path is inside a protected directory
        for protected in self.omarchy_protected:
            if path.startswith(protected + '/') or path == protected:
                return True
        return False

    def is_user_ignored(self, path: str) -> bool:
        """Check if a path is in the user's ignore list."""
        return is_ignored(path, self.ignore_data)

    def reload_ignore_list(self):
        """Reload the ignore list from disk."""
        self.ignore_data = load_ignore_list()

    def scan_all(self, progress_callback: Optional[Callable] = None):
        """Run all scanners."""
        self.scanning = True
        self.result = ScanResult()

        # Cross-platform scanners (work on all platforms)
        scanners = [
            (self._scan_node_modules, "Node Modules"),
            (self._scan_python_cache, "Python Cache"),
            (self._scan_build_artifacts, "Build Artifacts"),
            (self._scan_ai_tool_caches, "AI Tool Caches"),
            (self._scan_large_media, "Large Media"),
            (self._scan_browser_data, "Browser Data"),
        ]

        # Platform-specific scanners
        if IS_LINUX:
            scanners.extend([
                (self._scan_btrfs_snapshots, "BTRFS Snapshots"),
                (self._scan_package_caches, "Package Caches"),
                (self._scan_system_cache, "System Cache"),
                (self._scan_log_files, "Log Files"),
                (self._scan_temp_files, "Temp Files"),
                (self._scan_trash, "Trash"),
                (self._scan_docker, "Docker"),
                (self._scan_orphaned_packages, "Orphaned Packages"),
                (self._scan_recent_documents, "Recent Documents"),
                (self._scan_thumbnails, "Thumbnails"),
            ])
        elif IS_MACOS:
            scanners.extend([
                (self._scan_macos_caches, "macOS Caches"),
                (self._scan_system_cache, "System Cache"),
                (self._scan_log_files, "Log Files"),
                (self._scan_trash, "Trash"),
                (self._scan_docker, "Docker"),
                (self._scan_homebrew_cache, "Homebrew Cache"),
                (self._scan_xcode_derived_data, "Xcode Derived Data"),
            ])
        elif IS_WINDOWS:
            scanners.extend([
                (self._scan_windows_temp, "Windows Temp"),
                (self._scan_windows_cache, "Windows Cache"),
                (self._scan_recycle_bin, "Recycle Bin"),
                (self._scan_windows_logs, "Windows Logs"),
            ])

        self.result.total_scanners = len(scanners)

        for i, (scanner, name) in enumerate(scanners):
            if not self.scanning:
                break
            self.result.current_scanner = i + 1
            self.result.scanner_name = name
            try:
                scanner(progress_callback)
            except Exception as e:
                self.result.errors.append(f"{name}: {str(e)}")

        # Sort by size descending
        self.result.candidates.sort(key=lambda x: x.size, reverse=True)
        self.result.total_size = sum(c.size for c in self.result.candidates)
        self.result.scan_complete = True
        self.scanning = False

    def stop_scan(self):
        """Stop the current scan."""
        self.scanning = False

    def _add_candidate(self, path: str, category: Category, description: str,
                       is_dir: bool = True, safe: bool = True):
        """Add a cleanup candidate."""
        try:
            # OMARCHY PROTECTION: Never flag protected paths
            if self.is_omarchy_protected(path):
                return

            # USER IGNORE LIST: Skip user-ignored paths
            if self.is_user_ignored(path):
                return

            if is_dir:
                size = get_dir_size(path)
            else:
                size = get_file_size(path)

            if size > 0:  # Only add if has size
                self.result.candidates.append(CleanupCandidate(
                    path=path,
                    size=size,
                    category=category,
                    description=description,
                    is_dir=is_dir,
                    safe_to_delete=safe,
                ))
        except Exception:
            pass

    def _walk_safe(self, path: str, progress_callback: Optional[Callable] = None):
        """Walk directory tree safely, skipping system dirs and Omarchy protected paths."""
        try:
            for entry in os.scandir(path):
                if not self.scanning:
                    return
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        full_path = entry.path
                        # Skip system dirs and Omarchy protected paths
                        if is_safe_path(full_path) and not self.is_omarchy_protected(full_path):
                            if progress_callback:
                                progress_callback(full_path)
                            yield entry
                            yield from self._walk_safe(full_path, progress_callback)
                    else:
                        # Also check files against protection
                        if not self.is_omarchy_protected(entry.path):
                            yield entry
                except (PermissionError, OSError):
                    continue
        except (PermissionError, OSError):
            pass

    def _scan_node_modules(self, progress_callback: Optional[Callable] = None):
        """Find node_modules directories."""
        self.result.current_path = "Scanning for node_modules..."

        # Scan common locations
        search_paths = [self.home_dir, '/var', '/opt', '/srv']

        for search_path in search_paths:
            if not os.path.exists(search_path) or not is_safe_path(search_path):
                continue

            for entry in self._walk_safe(search_path, progress_callback):
                if entry.is_dir() and entry.name == 'node_modules':
                    self._add_candidate(
                        entry.path,
                        Category.NODE_MODULES,
                        f"npm packages in {os.path.dirname(entry.path)}"
                    )

    def _scan_python_cache(self, progress_callback: Optional[Callable] = None):
        """Find Python cache directories."""
        self.result.current_path = "Scanning for Python cache..."

        search_paths = [self.home_dir, '/var', '/opt', '/srv']

        for search_path in search_paths:
            if not os.path.exists(search_path) or not is_safe_path(search_path):
                continue

            for entry in self._walk_safe(search_path, progress_callback):
                if entry.is_dir() and entry.name in ('__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache'):
                    self._add_candidate(
                        entry.path,
                        Category.PYTHON_CACHE,
                        f"Python cache: {entry.name}"
                    )
                elif entry.is_dir() and entry.name.endswith('.egg-info'):
                    self._add_candidate(
                        entry.path,
                        Category.PYTHON_CACHE,
                        "Python egg-info"
                    )

    def _scan_package_caches(self, progress_callback: Optional[Callable] = None):
        """Find package manager caches."""
        self.result.current_path = "Scanning package manager caches..."

        cache_locations = [
            # npm/pnpm/yarn
            (f"{self.home_dir}/.npm", "npm cache"),
            (f"{self.home_dir}/.pnpm-store", "pnpm store"),
            (f"{self.home_dir}/.yarn/cache", "yarn cache"),
            (f"{self.home_dir}/.cache/yarn", "yarn cache"),
            # pip
            (f"{self.home_dir}/.cache/pip", "pip cache"),
            (f"{self.home_dir}/.local/share/pip", "pip data"),
            # cargo (Rust)
            (f"{self.home_dir}/.cargo/registry", "cargo registry"),
            (f"{self.home_dir}/.cargo/git", "cargo git cache"),
            # go
            (f"{self.home_dir}/go/pkg/mod/cache", "go module cache"),
            # maven
            (f"{self.home_dir}/.m2/repository", "maven repository"),
            # gradle
            (f"{self.home_dir}/.gradle/caches", "gradle caches"),
            # composer (PHP)
            (f"{self.home_dir}/.composer/cache", "composer cache"),
            # nuget (.NET)
            (f"{self.home_dir}/.nuget/packages", "nuget packages"),
            # pacman
            ("/var/cache/pacman/pkg", "pacman package cache"),
        ]

        for path, desc in cache_locations:
            if os.path.exists(path):
                safe = not path.startswith('/var/cache/pacman')
                self._add_candidate(path, Category.PACKAGE_CACHES, desc, safe=safe)

    def _scan_build_artifacts(self, progress_callback: Optional[Callable] = None):
        """Find build artifact directories."""
        self.result.current_path = "Scanning for build artifacts..."

        build_dirs = {'target', 'dist', 'build', '.next', '.nuxt', '.output',
                      'out', '.parcel-cache', '.turbo', '.vite'}

        search_paths = [self.home_dir, '/var', '/opt', '/srv']

        for search_path in search_paths:
            if not os.path.exists(search_path) or not is_safe_path(search_path):
                continue

            for entry in self._walk_safe(search_path, progress_callback):
                if entry.is_dir() and entry.name in build_dirs:
                    # Skip if it's a standard system build dir
                    parent = os.path.dirname(entry.path)
                    if '/usr/' not in entry.path and '/lib/' not in entry.path:
                        self._add_candidate(
                            entry.path,
                            Category.BUILD_ARTIFACTS,
                            f"Build output: {entry.name}"
                        )

    def _scan_system_cache(self, progress_callback: Optional[Callable] = None):
        """Find system and user cache directories."""
        self.result.current_path = "Scanning system caches..."

        # User cache - ONLY flag caches that are safe for Omarchy
        user_cache = f"{self.home_dir}/.cache"
        if os.path.exists(user_cache):
            try:
                for entry in os.scandir(user_cache):
                    if entry.is_dir():
                        # OMARCHY PROTECTION: Skip protected caches
                        if entry.name in OMARCHY_PROTECTED_CACHES:
                            continue

                        # Only flag if it's a known safe cache OR if it's large and not protected
                        is_safe_cache = entry.name in SAFE_CACHE_DIRS
                        size = get_dir_size(entry.path)

                        if size > 10 * 1024 * 1024:  # > 10MB
                            if is_safe_cache:
                                self._add_candidate(
                                    entry.path,
                                    Category.SYSTEM_CACHE,
                                    f"User cache: {entry.name}"
                                )
                            else:
                                # Unknown cache - flag as caution
                                self._add_candidate(
                                    entry.path,
                                    Category.SYSTEM_CACHE,
                                    f"User cache: {entry.name} (review before deleting)",
                                    safe=False
                                )
            except PermissionError:
                pass

        # Thumbnail cache (always safe)
        thumb_cache = f"{self.home_dir}/.thumbnails"
        if os.path.exists(thumb_cache):
            self._add_candidate(thumb_cache, Category.SYSTEM_CACHE, "Thumbnail cache")

        thumb_cache2 = f"{self.home_dir}/.cache/thumbnails"
        if os.path.exists(thumb_cache2):
            self._add_candidate(thumb_cache2, Category.SYSTEM_CACHE, "Thumbnail cache")

    def _scan_ai_tool_caches(self, progress_callback: Optional[Callable] = None):
        """Find AI tool caches (Claude, Gemini, Copilot, etc.)."""
        self.result.current_path = "Scanning AI tool caches..."

        # AI tool cache locations - these can grow large with conversation history and models
        ai_caches = [
            # Claude
            (f"{self.home_dir}/.claude", "Claude CLI cache/config"),
            (f"{self.home_dir}/.cache/claude", "Claude cache"),
            # Gemini
            (f"{self.home_dir}/.gemini", "Gemini CLI cache"),
            (f"{self.home_dir}/.cache/gemini", "Gemini cache"),
            # OpenAI / ChatGPT
            (f"{self.home_dir}/.openai", "OpenAI cache"),
            (f"{self.home_dir}/.cache/openai", "OpenAI cache"),
            # GitHub Copilot
            (f"{self.home_dir}/.config/github-copilot", "GitHub Copilot config"),
            (f"{self.home_dir}/.cache/github-copilot", "GitHub Copilot cache"),
            # Codex
            (f"{self.home_dir}/.codex", "Codex cache"),
            # Ollama (local models can be HUGE)
            (f"{self.home_dir}/.ollama", "Ollama models (can be very large!)"),
            # LM Studio
            (f"{self.home_dir}/.lmstudio", "LM Studio models"),
            (f"{self.home_dir}/.cache/lm-studio", "LM Studio cache"),
            # Cursor AI
            (f"{self.home_dir}/.cursor", "Cursor AI cache"),
            (f"{self.home_dir}/.config/Cursor", "Cursor AI config"),
            # Continue.dev
            (f"{self.home_dir}/.continue", "Continue.dev cache"),
            # Codeium
            (f"{self.home_dir}/.codeium", "Codeium cache"),
            # Tabnine
            (f"{self.home_dir}/.tabnine", "Tabnine cache"),
            # Amazon CodeWhisperer
            (f"{self.home_dir}/.aws/codewhisperer", "CodeWhisperer cache"),
            # Hugging Face
            (f"{self.home_dir}/.cache/huggingface", "Hugging Face models/cache"),
        ]

        for path, desc in ai_caches:
            if os.path.exists(path):
                size = get_dir_size(path)
                # Flag if > 50MB (AI caches can legitimately be large)
                if size > 50 * 1024 * 1024:
                    # Ollama and HuggingFace models can be huge and intentional
                    is_model_storage = any(x in path for x in ['.ollama', '.lmstudio', 'huggingface'])
                    if is_model_storage:
                        self._add_candidate(
                            path,
                            Category.AI_TOOL_CACHES,
                            f"{desc} - {format_size(size)} (review before deleting)",
                            safe=False
                        )
                    else:
                        self._add_candidate(
                            path,
                            Category.AI_TOOL_CACHES,
                            f"{desc} - {format_size(size)}"
                        )

    def _scan_log_files(self, progress_callback: Optional[Callable] = None):
        """Find log files."""
        self.result.current_path = "Scanning for log files..."

        log_locations = [
            "/var/log",
            f"{self.home_dir}/.local/share",
        ]

        for log_path in log_locations:
            if not os.path.exists(log_path):
                continue

            try:
                for root, dirs, files in os.walk(log_path):
                    if not self.scanning:
                        return

                    # OMARCHY PROTECTION: Skip protected directories
                    if self.is_omarchy_protected(root):
                        dirs[:] = []  # Don't descend into subdirs
                        continue

                    # Remove protected subdirs from traversal
                    dirs[:] = [d for d in dirs if not self.is_omarchy_protected(os.path.join(root, d))]

                    for f in files:
                        if f.endswith('.log') or f.endswith('.log.old') or '.log.' in f:
                            full_path = os.path.join(root, f)
                            # Double-check protection
                            if self.is_omarchy_protected(full_path):
                                continue
                            size = get_file_size(full_path)
                            if size > 10 * 1024 * 1024:  # > 10MB
                                safe = not full_path.startswith('/var/log')
                                self._add_candidate(
                                    full_path,
                                    Category.LOG_FILES,
                                    f"Log file ({format_size(size)})",
                                    is_dir=False,
                                    safe=safe
                                )
            except PermissionError:
                pass

        # Journal logs
        journal_size = run_command(['journalctl', '--disk-usage'])
        if journal_size and 'Archived and active journals' in journal_size:
            # Extract size - this is informational
            self.result.candidates.append(CleanupCandidate(
                path="/var/log/journal",
                size=0,  # Will show as info
                category=Category.LOG_FILES,
                description=f"Systemd journal ({journal_size.split(':')[-1].strip()}). Use 'sudo journalctl --vacuum-size=100M' to clean",
                is_dir=True,
                safe_to_delete=False,
            ))

    def _scan_temp_files(self, progress_callback: Optional[Callable] = None):
        """Find temporary files."""
        self.result.current_path = "Scanning for temp files..."

        temp_locations = [
            "/tmp",
            "/var/tmp",
            f"{self.home_dir}/.local/share/recently-used.xbel",
        ]

        for temp_path in temp_locations:
            if os.path.exists(temp_path):
                if os.path.isdir(temp_path):
                    size = get_dir_size(temp_path)
                    if size > 100 * 1024 * 1024:  # > 100MB
                        self._add_candidate(
                            temp_path,
                            Category.TEMP_FILES,
                            f"Temp directory",
                            safe=False  # Be careful with /tmp
                        )

    def _scan_large_media(self, progress_callback: Optional[Callable] = None):
        """Find large media files."""
        self.result.current_path = "Scanning for large media files..."

        search_paths = [
            self.home_dir,
            '/var',
            '/opt',
        ]

        for search_path in search_paths:
            if not os.path.exists(search_path) or not is_safe_path(search_path):
                continue

            for entry in self._walk_safe(search_path, progress_callback):
                if entry.is_file():
                    ext = os.path.splitext(entry.name)[1].lower()
                    if ext in MEDIA_EXTENSIONS:
                        try:
                            size = entry.stat().st_size
                            if size >= MIN_MEDIA_SIZE:
                                self._add_candidate(
                                    entry.path,
                                    Category.LARGE_MEDIA,
                                    f"Media file: {ext}",
                                    is_dir=False
                                )
                        except (PermissionError, OSError):
                            pass

    def _scan_trash(self, progress_callback: Optional[Callable] = None):
        """Find trash directories."""
        self.result.current_path = "Scanning trash..."

        trash_locations = [
            f"{self.home_dir}/.local/share/Trash",
            f"{self.home_dir}/.Trash",
        ]

        for trash_path in trash_locations:
            if os.path.exists(trash_path):
                self._add_candidate(trash_path, Category.TRASH, "Trash folder")

    def _scan_docker(self, progress_callback: Optional[Callable] = None):
        """Check Docker resource usage."""
        self.result.current_path = "Checking Docker..."

        # Check if docker is available
        docker_info = run_command(['docker', 'system', 'df'])
        if docker_info:
            # Add informational entry
            self.result.candidates.append(CleanupCandidate(
                path="docker system",
                size=0,
                category=Category.DOCKER,
                description="Run 'docker system prune -a' to clean unused images/containers. Use 'docker system df' to see usage.",
                is_dir=False,
                safe_to_delete=False,
            ))

    def _scan_orphaned_packages(self, progress_callback: Optional[Callable] = None):
        """Find orphaned packages (Arch Linux)."""
        self.result.current_path = "Checking for orphaned packages..."

        orphans = run_command(['pacman', '-Qtdq'])
        if orphans:
            orphan_list = orphans.strip().split('\n')
            if orphan_list and orphan_list[0]:
                self.result.candidates.append(CleanupCandidate(
                    path="orphaned packages",
                    size=0,
                    category=Category.ORPHANED_PACKAGES,
                    description=f"{len(orphan_list)} orphaned packages. Run 'sudo pacman -Rns $(pacman -Qtdq)' to remove.",
                    is_dir=False,
                    safe_to_delete=False,
                ))

    def _scan_btrfs_snapshots(self, progress_callback: Optional[Callable] = None):
        """Find BTRFS snapshots - often the biggest space hog on BTRFS systems."""
        self.result.current_path = "Checking for BTRFS snapshots..."

        # Check if root is BTRFS
        fs_type = run_command(['df', '-T', '/'])
        if not fs_type or 'btrfs' not in fs_type.lower():
            return  # Not BTRFS, skip

        # Get list of subvolumes (try without sudo first to avoid password prompt in TUI)
        subvol_output = run_command(['btrfs', 'subvolume', 'list', '/'])
        if not subvol_output:
            # Can't get subvolume list without elevated privileges
            self.result.candidates.append(CleanupCandidate(
                path="btrfs info",
                size=0,
                category=Category.BTRFS_SNAPSHOTS,
                description="BTRFS detected. Run 'sudo btrfs subvolume list /' in terminal to check for snapshots.",
                is_dir=False,
                safe_to_delete=False,
            ))
            return

        # Parse subvolumes and find snapshots
        snapshots = []
        for line in subvol_output.strip().split('\n'):
            if not line:
                continue
            # Format: ID 256 gen 12345 top level 5 path @.broken
            parts = line.split()
            if len(parts) >= 9:
                path = parts[-1]  # Last part is the path
                subvol_id = parts[1] if len(parts) > 1 else "?"

                # Identify snapshots by common patterns
                is_snapshot = any([
                    'snapshot' in path.lower(),
                    '.snapshots' in path,
                    '@.broken' in path,  # Omarchy broken snapshots
                    path.startswith('@') and '/' in path and 'snapshot' in path,
                ])

                if is_snapshot:
                    snapshots.append({
                        'id': subvol_id,
                        'path': path,
                    })

        if snapshots:
            # Group by base subvolume
            snapshot_groups = {}
            for snap in snapshots:
                # Extract base path (e.g., "@home" from "@home/.snapshots/3/snapshot")
                base = snap['path'].split('/.snapshots')[0] if '/.snapshots' in snap['path'] else snap['path'].split('/')[0]
                if base not in snapshot_groups:
                    snapshot_groups[base] = []
                snapshot_groups[base].append(snap)

            # Add summary entry
            total_snapshots = len(snapshots)
            groups_desc = ", ".join([f"{k}: {len(v)}" for k, v in snapshot_groups.items()])

            self.result.candidates.append(CleanupCandidate(
                path="btrfs snapshots",
                size=0,  # Can't easily determine size without mounting
                category=Category.BTRFS_SNAPSHOTS,
                description=f"{total_snapshots} snapshots found ({groups_desc}). These can hold GB of 'deleted' data!",
                is_dir=False,
                safe_to_delete=False,
            ))

            # Add detailed instructions
            self.result.candidates.append(CleanupCandidate(
                path="btrfs cleanup instructions",
                size=0,
                category=Category.BTRFS_SNAPSHOTS,
                description="To delete: sudo mount -o subvolid=5 /dev/mapper/root /mnt && sudo btrfs subvolume delete /mnt/<path>",
                is_dir=False,
                safe_to_delete=False,
            ))

            # List individual snapshots that can be cleaned
            for snap in snapshots:
                # Determine if this looks like an old/broken snapshot
                is_broken = '@.broken' in snap['path']
                desc = f"Snapshot: {snap['path']} (ID: {snap['id']})"
                if is_broken:
                    desc += " [from failed boot - safe to delete]"

                self.result.candidates.append(CleanupCandidate(
                    path=f"snapshot:{snap['path']}",
                    size=0,
                    category=Category.BTRFS_SNAPSHOTS,
                    description=desc,
                    is_dir=True,
                    safe_to_delete=False,  # Requires manual sudo commands
                ))

        # Also check BTRFS filesystem usage (without sudo to avoid password prompt)
        usage_output = run_command(['btrfs', 'filesystem', 'usage', '/'])

        if usage_output:
            # Look for "Free (estimated):" line
            for line in usage_output.split('\n'):
                if 'Free (estimated)' in line and '0.00' in line:
                    self.result.candidates.append(CleanupCandidate(
                        path="btrfs critical",
                        size=0,
                        category=Category.BTRFS_SNAPSHOTS,
                        description="WARNING: BTRFS shows 0 bytes free! Snapshots likely holding deleted data. Delete old snapshots ASAP!",
                        is_dir=False,
                        safe_to_delete=False,
                    ))
                    break

    def _scan_browser_data(self, progress_callback: Optional[Callable] = None):
        """Scan browser caches, cookies, history, and sessions (BleachBit-like)."""
        self.result.current_path = "Scanning browser data..."

        # Build browser profile paths based on platform
        if IS_WINDOWS:
            local_app = os.path.join(self.home_dir, 'AppData', 'Local')
            roaming_app = os.path.join(self.home_dir, 'AppData', 'Roaming')
            chromium_profiles = [os.path.join(local_app, 'Chromium', 'User Data')]
            chrome_profiles = [os.path.join(local_app, 'Google', 'Chrome', 'User Data')]
            brave_profiles = [os.path.join(local_app, 'BraveSoftware', 'Brave-Browser', 'User Data')]
            firefox_profiles = [os.path.join(roaming_app, 'Mozilla', 'Firefox', 'Profiles')]
            vivaldi_profiles = [os.path.join(local_app, 'Vivaldi', 'User Data')]
            opera_profiles = [os.path.join(roaming_app, 'Opera Software', 'Opera Stable')]
            edge_profiles = [os.path.join(local_app, 'Microsoft', 'Edge', 'User Data')]
        elif IS_MACOS:
            app_support = f"{self.home_dir}/Library/Application Support"
            chromium_profiles = [f"{app_support}/Chromium"]
            chrome_profiles = [f"{app_support}/Google/Chrome"]
            brave_profiles = [f"{app_support}/BraveSoftware/Brave-Browser"]
            firefox_profiles = [f"{self.home_dir}/Library/Application Support/Firefox/Profiles"]
            vivaldi_profiles = [f"{app_support}/Vivaldi"]
            opera_profiles = [f"{app_support}/com.operasoftware.Opera"]
            edge_profiles = [f"{app_support}/Microsoft Edge"]
        else:  # Linux
            chromium_profiles = [f"{self.home_dir}/.config/chromium"]
            chrome_profiles = [f"{self.home_dir}/.config/google-chrome"]
            brave_profiles = [f"{self.home_dir}/.config/BraveSoftware/Brave-Browser"]
            firefox_profiles = [f"{self.home_dir}/.mozilla/firefox"]
            vivaldi_profiles = [f"{self.home_dir}/.config/vivaldi"]
            opera_profiles = [f"{self.home_dir}/.config/opera"]
            edge_profiles = [f"{self.home_dir}/.config/microsoft-edge"]

        # Browser profiles and their data locations
        browsers = {
            'chromium': {
                'name': 'Chromium',
                'profiles': chromium_profiles,
                'cache': ['Cache', 'Code Cache', 'GPUCache', 'ShaderCache', 'Service Worker/CacheStorage'],
                'history': ['History', 'History-journal'],
                'cookies': ['Cookies', 'Cookies-journal'],
                'sessions': ['Sessions', 'Current Session', 'Current Tabs', 'Last Session', 'Last Tabs'],
            },
            'chrome': {
                'name': 'Google Chrome',
                'profiles': chrome_profiles,
                'cache': ['Cache', 'Code Cache', 'GPUCache', 'ShaderCache', 'Service Worker/CacheStorage'],
                'history': ['History', 'History-journal'],
                'cookies': ['Cookies', 'Cookies-journal'],
                'sessions': ['Sessions', 'Current Session', 'Current Tabs', 'Last Session', 'Last Tabs'],
            },
            'brave': {
                'name': 'Brave',
                'profiles': brave_profiles,
                'cache': ['Cache', 'Code Cache', 'GPUCache', 'ShaderCache', 'Service Worker/CacheStorage'],
                'history': ['History', 'History-journal'],
                'cookies': ['Cookies', 'Cookies-journal'],
                'sessions': ['Sessions', 'Current Session', 'Current Tabs', 'Last Session', 'Last Tabs'],
            },
            'firefox': {
                'name': 'Firefox',
                'profiles': firefox_profiles,
                'cache': ['cache2'],
                'history': ['places.sqlite', 'places.sqlite-wal'],
                'cookies': ['cookies.sqlite', 'cookies.sqlite-wal'],
                'sessions': ['sessionstore.jsonlz4', 'sessionstore-backups'],
            },
            'vivaldi': {
                'name': 'Vivaldi',
                'profiles': vivaldi_profiles,
                'cache': ['Cache', 'Code Cache', 'GPUCache', 'ShaderCache'],
                'history': ['History', 'History-journal'],
                'cookies': ['Cookies', 'Cookies-journal'],
                'sessions': ['Sessions', 'Current Session', 'Current Tabs'],
            },
            'opera': {
                'name': 'Opera',
                'profiles': opera_profiles,
                'cache': ['Cache', 'Code Cache', 'GPUCache', 'ShaderCache'],
                'history': ['History', 'History-journal'],
                'cookies': ['Cookies', 'Cookies-journal'],
                'sessions': ['Sessions', 'Current Session', 'Current Tabs'],
            },
            'edge': {
                'name': 'Microsoft Edge',
                'profiles': edge_profiles,
                'cache': ['Cache', 'Code Cache', 'GPUCache', 'ShaderCache'],
                'history': ['History', 'History-journal'],
                'cookies': ['Cookies', 'Cookies-journal'],
                'sessions': ['Sessions', 'Current Session', 'Current Tabs'],
            },
        }

        for browser_id, browser in browsers.items():
            for profile_base in browser['profiles']:
                if not os.path.exists(profile_base):
                    continue

                # Find all profile directories (Default, Profile 1, etc. for Chromium-based)
                profile_dirs = []
                if 'firefox' in browser_id:
                    # Firefox uses random profile names
                    try:
                        for entry in os.scandir(profile_base):
                            if entry.is_dir() and '.default' in entry.name:
                                profile_dirs.append(entry.path)
                    except (PermissionError, OSError):
                        pass
                else:
                    # Chromium-based browsers
                    profile_dirs.append(profile_base)  # Default profile
                    try:
                        for entry in os.scandir(profile_base):
                            if entry.is_dir() and (entry.name == 'Default' or entry.name.startswith('Profile ')):
                                profile_dirs.append(entry.path)
                    except (PermissionError, OSError):
                        pass

                for profile_dir in profile_dirs:
                    # Cache
                    for cache_name in browser['cache']:
                        cache_path = os.path.join(profile_dir, cache_name)
                        if os.path.exists(cache_path):
                            self._add_candidate(
                                cache_path,
                                Category.BROWSER_CACHE,
                                f"{browser['name']} cache",
                                is_dir=os.path.isdir(cache_path)
                            )

                    # History (marked as privacy concern)
                    for hist_name in browser['history']:
                        hist_path = os.path.join(profile_dir, hist_name)
                        if os.path.exists(hist_path):
                            size = get_file_size(hist_path) if os.path.isfile(hist_path) else get_dir_size(hist_path)
                            if size > 1024 * 1024:  # > 1MB
                                self._add_candidate(
                                    hist_path,
                                    Category.BROWSER_HISTORY,
                                    f"{browser['name']} browsing history [PRIVACY]",
                                    is_dir=os.path.isdir(hist_path),
                                    safe=False
                                )

                    # Cookies (marked as privacy concern)
                    for cookie_name in browser['cookies']:
                        cookie_path = os.path.join(profile_dir, cookie_name)
                        if os.path.exists(cookie_path):
                            size = get_file_size(cookie_path) if os.path.isfile(cookie_path) else get_dir_size(cookie_path)
                            if size > 100 * 1024:  # > 100KB
                                self._add_candidate(
                                    cookie_path,
                                    Category.BROWSER_COOKIES,
                                    f"{browser['name']} cookies [PRIVACY]",
                                    is_dir=os.path.isdir(cookie_path),
                                    safe=False
                                )

                    # Sessions
                    for sess_name in browser['sessions']:
                        sess_path = os.path.join(profile_dir, sess_name)
                        if os.path.exists(sess_path):
                            size = get_file_size(sess_path) if os.path.isfile(sess_path) else get_dir_size(sess_path)
                            if size > 100 * 1024:  # > 100KB
                                self._add_candidate(
                                    sess_path,
                                    Category.BROWSER_SESSIONS,
                                    f"{browser['name']} session data",
                                    is_dir=os.path.isdir(sess_path),
                                    safe=False
                                )

        # Also check cache directories for browsers
        browser_cache_dirs = [
            (f"{self.home_dir}/.cache/chromium", "Chromium cache"),
            (f"{self.home_dir}/.cache/google-chrome", "Google Chrome cache"),
            (f"{self.home_dir}/.cache/BraveSoftware", "Brave cache"),
            (f"{self.home_dir}/.cache/mozilla", "Firefox cache"),
            (f"{self.home_dir}/.cache/vivaldi", "Vivaldi cache"),
            (f"{self.home_dir}/.cache/opera", "Opera cache"),
            (f"{self.home_dir}/.cache/microsoft-edge", "Microsoft Edge cache"),
        ]

        for cache_path, desc in browser_cache_dirs:
            if os.path.exists(cache_path):
                self._add_candidate(cache_path, Category.BROWSER_CACHE, desc)

    def _scan_recent_documents(self, progress_callback: Optional[Callable] = None):
        """Scan recent document lists and file access history."""
        self.result.current_path = "Scanning recent documents..."

        recent_locations = [
            # XDG recent files
            (f"{self.home_dir}/.local/share/recently-used.xbel", "Recently used files list [PRIVACY]"),
            # GTK recent files
            (f"{self.home_dir}/.local/share/gtk-3.0/recent", "GTK3 recent files"),
            (f"{self.home_dir}/.local/share/gtk-4.0/recent", "GTK4 recent files"),
            # KDE recent documents
            (f"{self.home_dir}/.local/share/RecentDocuments", "KDE recent documents [PRIVACY]"),
            # Bash history
            (f"{self.home_dir}/.bash_history", "Bash command history [PRIVACY]"),
            # Zsh history
            (f"{self.home_dir}/.zsh_history", "Zsh command history [PRIVACY]"),
            (f"{self.home_dir}/.local/share/zsh/history", "Zsh history [PRIVACY]"),
            # Fish history
            (f"{self.home_dir}/.local/share/fish/fish_history", "Fish command history [PRIVACY]"),
            # Python history
            (f"{self.home_dir}/.python_history", "Python REPL history [PRIVACY]"),
            # Node REPL history
            (f"{self.home_dir}/.node_repl_history", "Node.js REPL history [PRIVACY]"),
            # Less history
            (f"{self.home_dir}/.lesshst", "Less pager history"),
            # Vim info
            (f"{self.home_dir}/.viminfo", "Vim history/registers"),
            # Wget history
            (f"{self.home_dir}/.wget-hsts", "Wget HSTS data"),
        ]

        for path, desc in recent_locations:
            if os.path.exists(path):
                is_dir = os.path.isdir(path)
                size = get_dir_size(path) if is_dir else get_file_size(path)
                if size > 1024:  # > 1KB
                    is_privacy = '[PRIVACY]' in desc
                    self._add_candidate(
                        path,
                        Category.RECENT_DOCS,
                        desc,
                        is_dir=is_dir,
                        safe=not is_privacy
                    )

    def _scan_thumbnails(self, progress_callback: Optional[Callable] = None):
        """Scan thumbnail caches."""
        self.result.current_path = "Scanning thumbnails..."

        thumbnail_locations = [
            (f"{self.home_dir}/.thumbnails", "Legacy thumbnail cache"),
            (f"{self.home_dir}/.cache/thumbnails", "XDG thumbnail cache"),
            # GNOME/Nautilus
            (f"{self.home_dir}/.cache/gnome-thumbnail-font", "GNOME font thumbnails"),
            # KDE
            (f"{self.home_dir}/.cache/kio_thumbnail", "KDE thumbnails"),
        ]

        for path, desc in thumbnail_locations:
            if os.path.exists(path):
                self._add_candidate(path, Category.THUMBNAILS, desc)

    # ========================================================================
    # macOS-specific scanners
    # ========================================================================

    def _scan_macos_caches(self, progress_callback: Optional[Callable] = None):
        """Scan macOS-specific cache locations."""
        if not IS_MACOS:
            return

        self.result.current_path = "Scanning macOS caches..."

        cache_locations = [
            (f"{self.home_dir}/Library/Caches", "User library caches"),
            ("/Library/Caches", "System library caches"),
            (f"{self.home_dir}/Library/Logs", "User logs"),
            (f"{self.home_dir}/Library/Application Support/CrashReporter", "Crash reports"),
            (f"{self.home_dir}/Library/Saved Application State", "Saved app states"),
        ]

        for path, desc in cache_locations:
            if os.path.exists(path) and os.path.isdir(path):
                try:
                    for entry in os.scandir(path):
                        if entry.is_dir():
                            if not self.is_omarchy_protected(entry.path):
                                self._add_candidate(entry.path, Category.SYSTEM_CACHE, f"{desc}: {entry.name}")
                except PermissionError:
                    pass

    def _scan_homebrew_cache(self, progress_callback: Optional[Callable] = None):
        """Scan Homebrew cache."""
        if not IS_MACOS:
            return

        self.result.current_path = "Scanning Homebrew cache..."

        brew_cache = os.path.expanduser("~/Library/Caches/Homebrew")
        if os.path.exists(brew_cache):
            self._add_candidate(brew_cache, Category.PACKAGE_CACHES, "Homebrew download cache")

        # Also check for old formula downloads
        brew_downloads = "/usr/local/Homebrew/Library/Taps"
        if os.path.exists(brew_downloads):
            pass  # Just note existence, don't flag taps

    def _scan_xcode_derived_data(self, progress_callback: Optional[Callable] = None):
        """Scan Xcode derived data and archives."""
        if not IS_MACOS:
            return

        self.result.current_path = "Scanning Xcode data..."

        xcode_locations = [
            (f"{self.home_dir}/Library/Developer/Xcode/DerivedData", "Xcode derived data (build cache)"),
            (f"{self.home_dir}/Library/Developer/Xcode/Archives", "Xcode archives"),
            (f"{self.home_dir}/Library/Developer/Xcode/iOS DeviceSupport", "iOS device support"),
            (f"{self.home_dir}/Library/Developer/CoreSimulator/Caches", "Simulator caches"),
        ]

        for path, desc in xcode_locations:
            if os.path.exists(path):
                self._add_candidate(path, Category.BUILD_ARTIFACTS, desc)

    # ========================================================================
    # Windows-specific scanners
    # ========================================================================

    def _scan_windows_temp(self, progress_callback: Optional[Callable] = None):
        """Scan Windows temporary files."""
        if not IS_WINDOWS:
            return

        self.result.current_path = "Scanning Windows temp files..."

        temp_locations = [
            (os.environ.get('TEMP', ''), "User temp folder"),
            (os.environ.get('TMP', ''), "User TMP folder"),
            ("C:\\Windows\\Temp", "System temp folder"),
            (os.path.join(self.home_dir, 'AppData', 'Local', 'Temp'), "Local temp folder"),
        ]

        for path, desc in temp_locations:
            if path and os.path.exists(path) and os.path.isdir(path):
                try:
                    for entry in os.scandir(path):
                        if not self.is_omarchy_protected(entry.path):
                            self._add_candidate(entry.path, Category.TEMP_FILES, f"{desc}: {entry.name}", is_dir=entry.is_dir())
                except PermissionError:
                    pass

    def _scan_windows_cache(self, progress_callback: Optional[Callable] = None):
        """Scan Windows cache locations."""
        if not IS_WINDOWS:
            return

        self.result.current_path = "Scanning Windows caches..."

        cache_locations = [
            (os.path.join(self.home_dir, 'AppData', 'Local', 'Microsoft', 'Windows', 'INetCache'), "Internet cache"),
            (os.path.join(self.home_dir, 'AppData', 'Local', 'Microsoft', 'Windows', 'Explorer'), "Explorer thumbnails"),
            (os.path.join(self.home_dir, 'AppData', 'Local', 'IconCache.db'), "Icon cache"),
            (os.path.join(self.home_dir, 'AppData', 'Local', 'pip', 'cache'), "pip cache"),
            (os.path.join(self.home_dir, 'AppData', 'Local', 'npm-cache'), "npm cache"),
            (os.path.join(self.home_dir, 'AppData', 'Local', 'yarn', 'Cache'), "Yarn cache"),
            (os.path.join(self.home_dir, 'AppData', 'Local', 'pnpm-cache'), "pnpm cache"),
        ]

        for path, desc in cache_locations:
            if os.path.exists(path):
                self._add_candidate(path, Category.SYSTEM_CACHE, desc, is_dir=os.path.isdir(path))

    def _scan_recycle_bin(self, progress_callback: Optional[Callable] = None):
        """Scan Windows Recycle Bin."""
        if not IS_WINDOWS:
            return

        self.result.current_path = "Scanning Recycle Bin..."

        # Windows Recycle Bin is per-drive at $Recycle.Bin
        # But accessing it directly is tricky, so we just flag it exists
        recycle_bin = "C:\\$Recycle.Bin"
        if os.path.exists(recycle_bin):
            self._add_candidate(
                recycle_bin,
                Category.TRASH,
                "Windows Recycle Bin (use 'Empty Recycle Bin' to clear)",
                safe=False
            )

    def _scan_windows_logs(self, progress_callback: Optional[Callable] = None):
        """Scan Windows log files."""
        if not IS_WINDOWS:
            return

        self.result.current_path = "Scanning Windows logs..."

        log_locations = [
            ("C:\\Windows\\Logs", "Windows logs"),
            (os.path.join(self.home_dir, 'AppData', 'Local', 'CrashDumps'), "Crash dumps"),
            (os.path.join(self.home_dir, 'AppData', 'Local', 'Microsoft', 'Windows', 'WER'), "Error reports"),
        ]

        for path, desc in log_locations:
            if os.path.exists(path):
                try:
                    size = self._get_dir_size(path)
                    if size > 10 * 1024 * 1024:  # > 10MB
                        self._add_candidate(path, Category.LOG_FILES, f"{desc} ({format_size(size)})")
                except PermissionError:
                    pass

# ============================================================================
# TUI Interface
# ============================================================================

class DiskCleanerTUI:
    def __init__(self, scanner: DiskScanner, drive_info: dict = None):
        self.scanner = scanner
        self.drive_info = drive_info or {}
        self.selected_idx = 0
        self.scroll_offset = 0
        self.show_details = False
        self.filter_category: Optional[Category] = None
        self.scanning = False
        self.scan_thread: Optional[threading.Thread] = None
        self.message = ""
        self.message_time = 0
        # Tree mode
        self.tree_mode = False
        self.expanded_dirs: set = set()  # Set of expanded directory paths
        self.tree_items: List[Dict] = []  # Flattened tree for display
        # Sorting
        self.sort_by = 'size'  # size, path, category
        self.sort_reverse = True  # True = descending for size, A-Z for path

    def get_filtered_candidates(self) -> List[CleanupCandidate]:
        """Get candidates filtered by category and sorted."""
        if self.filter_category:
            candidates = [c for c in self.scanner.result.candidates
                    if c.category == self.filter_category]
        else:
            candidates = list(self.scanner.result.candidates)

        # Apply sorting
        if self.sort_by == 'size':
            candidates.sort(key=lambda x: x.size, reverse=self.sort_reverse)
        elif self.sort_by == 'path':
            candidates.sort(key=lambda x: x.path.lower(), reverse=not self.sort_reverse)
        elif self.sort_by == 'category':
            candidates.sort(key=lambda x: (x.category.value, -x.size), reverse=not self.sort_reverse)

        return candidates

    def _cycle_sort(self):
        """Cycle through sort options."""
        if self.sort_by == 'size':
            self.sort_by = 'path'
            self.sort_reverse = False  # A-Z
        elif self.sort_by == 'path':
            self.sort_by = 'category'
            self.sort_reverse = False
        else:
            self.sort_by = 'size'
            self.sort_reverse = True  # Largest first
        # Rebuild tree if in tree mode
        if self.tree_mode:
            self._build_tree()

    def _build_tree(self):
        """Build tree structure from candidates, grouped by parent directory."""
        candidates = self.get_filtered_candidates()

        # Group candidates by their parent directory
        dir_contents: Dict[str, List[CleanupCandidate]] = {}
        dir_sizes: Dict[str, int] = {}

        for candidate in candidates:
            path = candidate.path
            # Handle special non-path entries
            if not path.startswith('/') and ':' not in path:
                parent = "[Other]"
            else:
                parent = os.path.dirname(path) if '/' in path else "[Other]"

            if parent not in dir_contents:
                dir_contents[parent] = []
                dir_sizes[parent] = 0
            dir_contents[parent].append(candidate)
            dir_sizes[parent] += candidate.size

        # Sort directories by total size
        sorted_dirs = sorted(dir_contents.keys(), key=lambda d: dir_sizes.get(d, 0), reverse=True)

        # Build flattened tree list
        self.tree_items = []
        for dir_path in sorted_dirs:
            items = dir_contents[dir_path]
            is_expanded = dir_path in self.expanded_dirs
            total_size = dir_sizes[dir_path]

            # Add directory entry
            self.tree_items.append({
                'type': 'dir',
                'path': dir_path,
                'size': total_size,
                'count': len(items),
                'expanded': is_expanded,
            })

            # Add children if expanded
            if is_expanded:
                for item in sorted(items, key=lambda x: x.size, reverse=True):
                    self.tree_items.append({
                        'type': 'item',
                        'candidate': item,
                        'parent': dir_path,
                    })

    def _toggle_tree_mode(self):
        """Toggle between list and tree view."""
        self.tree_mode = not self.tree_mode
        if self.tree_mode:
            self._build_tree()
            self.message = "Tree mode: ON (t to toggle, Space to expand/collapse)"
        else:
            self.message = "Tree mode: OFF"
        self.message_time = time.time()
        self.selected_idx = 0
        self.scroll_offset = 0

    def _toggle_tree_expand(self):
        """Expand or collapse the selected directory in tree mode."""
        if not self.tree_mode or self.selected_idx >= len(self.tree_items):
            return

        item = self.tree_items[self.selected_idx]
        if item['type'] == 'dir':
            dir_path = item['path']
            if dir_path in self.expanded_dirs:
                self.expanded_dirs.remove(dir_path)
            else:
                self.expanded_dirs.add(dir_path)
            self._build_tree()

    def _toggle_tree_item_selection(self):
        """Toggle selection of item(s) in tree mode."""
        if not self.tree_mode or self.selected_idx >= len(self.tree_items):
            return

        item = self.tree_items[self.selected_idx]

        if item['type'] == 'dir':
            # Select/deselect all candidates in this directory
            dir_path = item['path']
            candidates = self.get_filtered_candidates()

            # Find all candidates in this directory
            dir_candidates = []
            for c in candidates:
                parent = os.path.dirname(c.path) if '/' in c.path else "[Other]"
                if parent == dir_path:
                    dir_candidates.append(c)

            # Check if all are currently selected
            all_selected = all(c.selected for c in dir_candidates)

            # Toggle all
            for c in dir_candidates:
                c.selected = not all_selected

            if all_selected:
                self.message = f"Deselected {len(dir_candidates)} items in {os.path.basename(dir_path) or dir_path}"
            else:
                self.message = f"Selected {len(dir_candidates)} items in {os.path.basename(dir_path) or dir_path}"
            self.message_time = time.time()
        else:
            # Toggle individual item
            candidate = item['candidate']
            candidate.selected = not candidate.selected

    def run(self, stdscr):
        """Main TUI loop."""
        curses.curs_set(0)
        curses.use_default_colors()
        apply_theme()  # Use theme system

        stdscr.nodelay(True)
        stdscr.timeout(100)  # Wait up to 100ms for input instead of busy polling

        # Start scan in background
        self.scanning = True
        self.scan_thread = threading.Thread(
            target=self.scanner.scan_all,
            args=(self._scan_progress,)
        )
        self.scan_thread.start()

        last_draw_state = None

        while True:
            try:
                # Count selected items for state tracking
                selected_count = sum(1 for c in self.scanner.result.candidates if c.selected)

                # Only redraw if state changed
                current_state = (
                    self.selected_idx,
                    self.scroll_offset,
                    self.filter_category,
                    len(self.scanner.result.candidates),
                    self.scanner.result.scan_complete,
                    self.message if time.time() - self.message_time < 3 else "",
                    selected_count,  # Track selection changes
                    self.tree_mode,  # Track view mode changes
                    tuple(self.expanded_dirs),  # Track expanded directories
                )

                if current_state != last_draw_state or not self.scanner.result.scan_complete:
                    self._draw(stdscr)
                    last_draw_state = current_state

                key = stdscr.getch()

                if key == ord('q'):
                    self.scanner.stop_scan()
                    break
                elif key == curses.KEY_UP or key == ord('k'):
                    self._move_selection(-1)
                elif key == curses.KEY_DOWN or key == ord('j'):
                    self._move_selection(1)
                elif key == curses.KEY_PPAGE:
                    self._move_selection(-10)
                elif key == curses.KEY_NPAGE:
                    self._move_selection(10)
                elif key == ord(' '):
                    if self.tree_mode:
                        self._toggle_tree_expand()
                    else:
                        self._toggle_selection()
                elif key == ord('s'):
                    if self.tree_mode:
                        self._toggle_tree_item_selection()
                elif key == ord('t'):
                    self._toggle_tree_mode()
                elif key == ord('d'):
                    self._delete_selected(stdscr)
                elif key == ord('D'):
                    self._delete_current(stdscr)
                elif key == ord('f'):
                    self._cycle_filter(forward=True)
                elif key == ord('F'):
                    self._cycle_filter(forward=False)
                elif key == ord('s') and not self.tree_mode:
                    self._cycle_sort()
                    self.message = f"Sort: {self.sort_by.capitalize()}"
                    self.message_time = time.time()
                elif key == ord('r'):
                    self._rescan(stdscr)
                elif key == ord('o'):
                    self._open_in_terminal()
                elif key == ord('i'):
                    self._ignore_current()
                elif key == ord('I'):
                    self._show_ignored(stdscr)
                elif key == ord('T'):
                    theme_name = cycle_theme()
                    self.message = f"Theme: {theme_name}"
                    self.message_time = time.time()
                elif key == ord('?'):
                    self._show_help(stdscr)

            except KeyboardInterrupt:
                self.scanner.stop_scan()
                break

    def _scan_progress(self, path: str):
        """Callback for scan progress."""
        self.scanner.result.current_path = path

    def _draw(self, stdscr):
        """Draw the TUI."""
        stdscr.erase()  # Use erase instead of clear to prevent flickering
        height, width = stdscr.getmaxyx()

        # Header
        header = " Disk Space Optimizer "
        stdscr.attron(curses.A_REVERSE)
        stdscr.addstr(0, 0, header.center(width)[:width-1])
        stdscr.attroff(curses.A_REVERSE)

        # Status line with progress bar during scanning
        if self.scanning and not self.scanner.result.scan_complete:
            result = self.scanner.result
            # Progress info
            progress_pct = (result.current_scanner / result.total_scanners * 100) if result.total_scanners > 0 else 0

            # Draw progress bar
            bar_width = min(30, width - 50)
            filled = int(bar_width * result.current_scanner / result.total_scanners) if result.total_scanners > 0 else 0
            bar = "█" * filled + "░" * (bar_width - filled)

            status = f"[{bar}] {progress_pct:3.0f}% | {result.scanner_name}"
            stdscr.addstr(1, 0, status[:width-1], curses.color_pair(2))

            # Current path on line 2
            path_info = f"  Scanning: {result.current_path}"
            stdscr.addstr(2, 0, path_info[:width-1], curses.color_pair(2))
        else:
            total = format_size(self.scanner.result.total_size)
            selected_size = sum(c.size for c in self.scanner.result.candidates if c.selected)
            drive_size = self.drive_info.get('drive_size', '')
            drive_used = self.drive_info.get('drive_used', '')
            drive_pct = self.drive_info.get('drive_pct', '')

            status = f"Drive: {drive_size}"
            if drive_used:
                status += f" ({drive_used} used, {drive_pct})"
            status += f" | Reclaimable: {total} | Selected: {format_size(selected_size)}"
            if not self.tree_mode:
                sort_indicator = {'size': 'Size↓', 'path': 'Path', 'category': 'Category'}
                status += f" | Sort: {sort_indicator.get(self.sort_by, self.sort_by)}"
            status += f" | Filter: {self.filter_category.value if self.filter_category else 'All'}"
            stdscr.addstr(1, 0, status[:width-1], curses.color_pair(4))

            # Message (only when not scanning)
            if self.message and time.time() - self.message_time < 3:
                stdscr.addstr(2, 0, self.message[:width-1], curses.color_pair(2))

        # Column headers - different for tree mode
        if self.tree_mode:
            header_line = f"{'':3} {'Size':>10}  {'Items':>6}  {'Directory/Item'}"
        else:
            header_line = f"{'Sel':^3} {'Size':>10}  {'Category':<20} {'Path'}"
        stdscr.addstr(3, 0, header_line[:width-1], curses.A_BOLD)
        stdscr.addstr(4, 0, "─" * (width-1))

        list_height = height - 8

        if self.tree_mode:
            # Tree mode rendering
            self._build_tree()  # Refresh tree structure
            items = self.tree_items

            # Adjust scroll offset
            if self.selected_idx < self.scroll_offset:
                self.scroll_offset = self.selected_idx
            elif self.selected_idx >= self.scroll_offset + list_height:
                self.scroll_offset = self.selected_idx - list_height + 1

            for i, idx in enumerate(range(self.scroll_offset,
                                          min(self.scroll_offset + list_height, len(items)))):
                if i >= list_height:
                    break

                item = items[idx]
                is_selected = idx == self.selected_idx
                y = 5 + i

                if y >= height - 3:
                    break

                if item['type'] == 'dir':
                    # Directory entry
                    expand_icon = "▼" if item['expanded'] else "▶"
                    size_str = format_size(item['size']) if item['size'] > 0 else "N/A"
                    count_str = f"{item['count']:>6}"

                    # Truncate path if needed
                    path_width = width - 26
                    dir_path = item['path']
                    if len(dir_path) > path_width:
                        dir_path = "..." + dir_path[-(path_width-3):]

                    line = f" {expand_icon} {size_str:>10}  {count_str}  {dir_path}"

                    if is_selected:
                        stdscr.attron(curses.A_REVERSE)
                        stdscr.addstr(y, 0, line[:width-1].ljust(width-1))
                        stdscr.attroff(curses.A_REVERSE)
                    else:
                        stdscr.addstr(y, 0, line[:width-1], curses.color_pair(4) | curses.A_BOLD)
                else:
                    # Child item (candidate)
                    candidate = item['candidate']
                    sel_mark = "[X]" if candidate.selected else "[ ]"
                    size_str = format_size(candidate.size) if candidate.size > 0 else "N/A"

                    # Get just the filename/dirname
                    name = os.path.basename(candidate.path) or candidate.path
                    path_width = width - 30
                    if len(name) > path_width:
                        name = "..." + name[-(path_width-3):]

                    line = f"   {sel_mark} {size_str:>10}        └─ {name}"

                    # Category color
                    cat_color = curses.color_pair(4)
                    if candidate.category in (Category.NODE_MODULES, Category.PACKAGE_CACHES):
                        cat_color = curses.color_pair(1)
                    elif candidate.category in (Category.LARGE_MEDIA, Category.TRASH):
                        cat_color = curses.color_pair(3)
                    elif candidate.category == Category.BUILD_ARTIFACTS:
                        cat_color = curses.color_pair(5)

                    if is_selected:
                        stdscr.attron(curses.A_REVERSE)
                        stdscr.addstr(y, 0, line[:width-1].ljust(width-1))
                        stdscr.attroff(curses.A_REVERSE)
                    else:
                        stdscr.addstr(y, 0, line[:width-1], cat_color)

            # Details for selected item in tree mode
            detail_y = height - 2
            if items and self.selected_idx < len(items):
                item = items[self.selected_idx]
                if item['type'] == 'dir':
                    desc = f"  Directory with {item['count']} cleanup candidates totaling {format_size(item['size'])}"
                else:
                    candidate = item['candidate']
                    desc = f"  {candidate.description}"
                    if not candidate.safe_to_delete:
                        desc += " [CAUTION]"
                stdscr.addstr(detail_y, 0, desc[:width-1], curses.color_pair(2))
        else:
            # Flat list mode rendering (original)
            candidates = self.get_filtered_candidates()

            # Adjust scroll offset
            if self.selected_idx < self.scroll_offset:
                self.scroll_offset = self.selected_idx
            elif self.selected_idx >= self.scroll_offset + list_height:
                self.scroll_offset = self.selected_idx - list_height + 1

            for i, idx in enumerate(range(self.scroll_offset,
                                           min(self.scroll_offset + list_height, len(candidates)))):
                if i >= list_height:
                    break

                candidate = candidates[idx]
                is_selected = idx == self.selected_idx

                # Selection marker
                sel_mark = "[X]" if candidate.selected else "[ ]"

                # Size
                size_str = format_size(candidate.size) if candidate.size > 0 else "N/A"

                # Category color
                cat_color = curses.color_pair(4)
                if candidate.category in (Category.NODE_MODULES, Category.PACKAGE_CACHES):
                    cat_color = curses.color_pair(1)
                elif candidate.category in (Category.LARGE_MEDIA, Category.TRASH):
                    cat_color = curses.color_pair(3)
                elif candidate.category == Category.BUILD_ARTIFACTS:
                    cat_color = curses.color_pair(5)

                # Path (truncate if needed)
                path_width = width - 38
                path = candidate.path
                if len(path) > path_width:
                    path = "..." + path[-(path_width-3):]

                line = f"{sel_mark:^3} {size_str:>10}  {candidate.category.value:<20} {path}"

                y = 5 + i
                if y < height - 3:
                    if is_selected:
                        stdscr.attron(curses.A_REVERSE)
                        stdscr.addstr(y, 0, line[:width-1].ljust(width-1))
                        stdscr.attroff(curses.A_REVERSE)
                    else:
                        stdscr.addstr(y, 0, line[:width-1])

            # Details for selected item
            if candidates and self.selected_idx < len(candidates):
                candidate = candidates[self.selected_idx]
                detail_y = height - 2
                desc = f"  {candidate.description}"
                if not candidate.safe_to_delete:
                    desc += " [CAUTION]"
                stdscr.addstr(detail_y, 0, desc[:width-1], curses.color_pair(2))

        # Footer - different for tree mode
        if self.tree_mode:
            footer = " q:Quit  Space:Expand  s:Select  d:Delete  i:Ignore  t:List  f/F:Filter  ?:Help "
        else:
            footer = " q:Quit  Space:Select  d:Delete  i:Ignore  t:Tree  f/F:Filter  ?:Help "
        stdscr.attron(curses.A_REVERSE)
        stdscr.addstr(height-1, 0, footer.center(width)[:width-1])
        stdscr.attroff(curses.A_REVERSE)

        stdscr.refresh()

    def _move_selection(self, delta: int):
        """Move selection up or down."""
        if self.tree_mode:
            if self.tree_items:
                self.selected_idx = max(0, min(len(self.tree_items) - 1, self.selected_idx + delta))
        else:
            candidates = self.get_filtered_candidates()
            if candidates:
                self.selected_idx = max(0, min(len(candidates) - 1, self.selected_idx + delta))

    def _toggle_selection(self):
        """Toggle selection of current item."""
        candidates = self.get_filtered_candidates()
        if candidates and self.selected_idx < len(candidates):
            candidates[self.selected_idx].selected = not candidates[self.selected_idx].selected

    def _delete_selected(self, stdscr):
        """Delete all selected items."""
        selected = [c for c in self.scanner.result.candidates if c.selected and c.safe_to_delete]
        if not selected:
            self.message = "No safe items selected for deletion"
            self.message_time = time.time()
            return

        # Confirm
        stdscr.nodelay(False)
        total_size = sum(c.size for c in selected)
        stdscr.addstr(2, 0, f"Delete {len(selected)} items ({format_size(total_size)})? (y/N) ".ljust(stdscr.getmaxyx()[1]-1))
        stdscr.refresh()

        key = stdscr.getch()
        stdscr.nodelay(True)

        if key != ord('y') and key != ord('Y'):
            self.message = "Deletion cancelled"
            self.message_time = time.time()
            return

        deleted = 0
        for candidate in selected:
            try:
                if candidate.is_dir:
                    shutil.rmtree(candidate.path)
                else:
                    os.remove(candidate.path)
                self.scanner.result.candidates.remove(candidate)
                deleted += 1
            except Exception as e:
                self.message = f"Error: {str(e)}"
                self.message_time = time.time()

        self.message = f"Deleted {deleted} items"
        self.message_time = time.time()
        self.scanner.result.total_size = sum(c.size for c in self.scanner.result.candidates)

    def _delete_current(self, stdscr):
        """Delete current item."""
        candidates = self.get_filtered_candidates()
        if not candidates or self.selected_idx >= len(candidates):
            return

        candidate = candidates[self.selected_idx]

        # Confirm
        stdscr.nodelay(False)
        prompt = f"Delete {candidate.path}? ({format_size(candidate.size)}) (y/N) "
        stdscr.addstr(2, 0, prompt[:stdscr.getmaxyx()[1]-1].ljust(stdscr.getmaxyx()[1]-1))
        stdscr.refresh()

        key = stdscr.getch()
        stdscr.nodelay(True)

        if key != ord('y') and key != ord('Y'):
            self.message = "Deletion cancelled"
            self.message_time = time.time()
            return

        try:
            if candidate.is_dir:
                shutil.rmtree(candidate.path)
            else:
                os.remove(candidate.path)
            self.scanner.result.candidates.remove(candidate)
            self.message = f"Deleted: {candidate.path}"
            self.scanner.result.total_size = sum(c.size for c in self.scanner.result.candidates)
        except Exception as e:
            self.message = f"Error: {str(e)}"
        self.message_time = time.time()

    def _cycle_filter(self, forward: bool = True):
        """Cycle through category filters (f=forward, F=backward)."""
        categories = [None] + list(Category)
        if self.filter_category is None:
            current_idx = 0
        else:
            current_idx = categories.index(self.filter_category)

        if forward:
            self.filter_category = categories[(current_idx + 1) % len(categories)]
        else:
            self.filter_category = categories[(current_idx - 1) % len(categories)]

        self.selected_idx = 0
        self.scroll_offset = 0

    def _rescan(self, stdscr):
        """Trigger a rescan."""
        if self.scanning:
            return
        self.scanning = True
        self.scan_thread = threading.Thread(
            target=self.scanner.scan_all,
            args=(self._scan_progress,)
        )
        self.scan_thread.start()

    def _open_in_terminal(self):
        """Open current item's directory in file manager or show path."""
        candidates = self.get_filtered_candidates()
        if candidates and self.selected_idx < len(candidates):
            path = candidates[self.selected_idx].path
            if os.path.isfile(path):
                path = os.path.dirname(path)
            self.message = f"Path: {path}"
            self.message_time = time.time()

    def _ignore_current(self):
        """Add current item to ignore list and remove from results."""
        if self.tree_mode:
            # Tree mode: handle directories and items
            if not self.tree_items or self.selected_idx >= len(self.tree_items):
                return

            item = self.tree_items[self.selected_idx]

            if item['type'] == 'dir':
                # Ignore entire directory - add all candidates in this dir to ignore
                dir_path = item['path']
                if dir_path == "[Other]":
                    self.message = "Cannot ignore [Other] category"
                    self.message_time = time.time()
                    return

                if add_to_ignore_list(dir_path):
                    # Remove all candidates in this directory
                    candidates = self.get_filtered_candidates()
                    to_remove = []
                    for c in candidates:
                        parent = os.path.dirname(c.path) if '/' in c.path else "[Other]"
                        if parent == dir_path:
                            to_remove.append(c)
                    for c in to_remove:
                        if c in self.scanner.result.candidates:
                            self.scanner.result.candidates.remove(c)

                    self.scanner.reload_ignore_list()
                    self._build_tree()
                    self.message = f"Ignored directory: {os.path.basename(dir_path) or dir_path}"
                    # Adjust selection
                    if self.selected_idx >= len(self.tree_items):
                        self.selected_idx = max(0, len(self.tree_items) - 1)
                else:
                    self.message = "Failed to add to ignore list"
                self.message_time = time.time()
            else:
                # Individual item
                candidate = item['candidate']
                path = candidate.path

                if add_to_ignore_list(path):
                    self.scanner.result.candidates.remove(candidate)
                    self.scanner.reload_ignore_list()
                    self._build_tree()
                    self.message = f"Ignored: {os.path.basename(path)}"
                    if self.selected_idx >= len(self.tree_items):
                        self.selected_idx = max(0, len(self.tree_items) - 1)
                else:
                    self.message = "Failed to add to ignore list"
                self.message_time = time.time()
        else:
            # Flat list mode (original)
            candidates = self.get_filtered_candidates()
            if not candidates or self.selected_idx >= len(candidates):
                return

            candidate = candidates[self.selected_idx]
            path = candidate.path

            if add_to_ignore_list(path):
                # Remove from current results
                self.scanner.result.candidates.remove(candidate)
                self.scanner.reload_ignore_list()
                self.message = f"Ignored: {os.path.basename(path)}"
                # Adjust selection if needed
                if self.selected_idx >= len(self.get_filtered_candidates()):
                    self.selected_idx = max(0, len(self.get_filtered_candidates()) - 1)
            else:
                self.message = "Failed to add to ignore list"
            self.message_time = time.time()

    def _show_ignored(self, stdscr):
        """Show and manage ignored paths."""
        stdscr.clear()
        stdscr.nodelay(False)

        ignore_data = load_ignore_list()
        ignored_paths = ignore_data.get("ignored_paths", [])

        selected = 0
        while True:
            stdscr.erase()
            height, width = stdscr.getmaxyx()

            stdscr.addstr(0, 0, " IGNORED PATHS ".center(width), curses.A_REVERSE)
            stdscr.addstr(1, 0, f"Total: {len(ignored_paths)} paths")
            stdscr.addstr(2, 0, "─" * (width - 1))

            if not ignored_paths:
                stdscr.addstr(4, 2, "No ignored paths. Press 'i' in main view to ignore items.")
            else:
                for i, path in enumerate(ignored_paths[:height-6]):
                    y = 3 + i
                    if y >= height - 3:
                        break
                    display_path = path if len(path) < width - 4 else "..." + path[-(width-7):]
                    if i == selected:
                        stdscr.addstr(y, 0, f"  {display_path}".ljust(width-1), curses.A_REVERSE)
                    else:
                        stdscr.addstr(y, 2, display_path)

            stdscr.addstr(height-2, 0, "─" * (width - 1))
            stdscr.addstr(height-1, 0, " j/k:Navigate  x:Remove from ignore  q:Back ".center(width), curses.A_REVERSE)
            stdscr.refresh()

            key = stdscr.getch()
            if key == ord('q') or key == 27:  # q or ESC
                break
            elif key == ord('j') or key == curses.KEY_DOWN:
                selected = min(selected + 1, len(ignored_paths) - 1)
            elif key == ord('k') or key == curses.KEY_UP:
                selected = max(selected - 1, 0)
            elif key == ord('x') and ignored_paths:
                # Remove from ignore list
                path_to_remove = ignored_paths[selected]
                if remove_from_ignore_list(path_to_remove):
                    ignored_paths.remove(path_to_remove)
                    self.scanner.reload_ignore_list()
                    selected = min(selected, len(ignored_paths) - 1)

        stdscr.nodelay(True)

    def _show_help(self, stdscr):
        """Show help screen with scrolling support."""
        stdscr.nodelay(False)
        stdscr.timeout(-1)  # Block indefinitely for input

        help_text = """DISK SPACE OPTIMIZER - HELP
═══════════════════════════════════════

NAVIGATION:
  ↑/k, ↓/j     Move selection up/down
  PgUp/PgDn    Move 10 items up/down

VIEW MODES:
  t            Toggle between list and tree view

LIST MODE (default):
  Space        Toggle selection of current item

TREE MODE:
  Space        Expand/collapse directory
  s            Select items (directory = all children)

ACTIONS:
  d            Delete all selected items (safe only)
  D            Delete current item (with confirmation)
  i            Ignore current item (or directory in tree mode)
  I            View/manage ignored paths
  f            Cycle category filter forward
  F            Cycle category filter backward
  s            Cycle sort (Size/Path/Category) - list mode only
  r            Rescan filesystem
  o            Show full path of current item

OTHER:
  T            Cycle color themes
  q            Quit
  ?            Show this help

TREE MODE FEATURES:
- Groups candidates by parent directory
- Shows total size and item count per directory
- Select entire directories with 's' key
- Ignore entire directories with 'i' key
- Expand/collapse with Space to see children

IGNORE LIST:
- Press 'i' to add items to ignore list
- Ignored paths saved to ~/.config/disk_cleaner/ignore.json
- Press 'I' to view/remove ignored paths

BTRFS SNAPSHOTS:
- Detected automatically on BTRFS filesystems
- Often the #1 cause of "disk full" issues
- Requires manual deletion (commands shown in description)

NOTES:
- Items marked [CAUTION] require manual intervention
- Omarchy system paths are automatically protected
- Always review before deleting!"""

        lines = help_text.split('\n')
        scroll_offset = 0

        while True:
            stdscr.erase()
            height, width = stdscr.getmaxyx()

            # Header
            stdscr.attron(curses.A_REVERSE)
            stdscr.addstr(0, 0, " HELP ".center(width)[:width-1])
            stdscr.attroff(curses.A_REVERSE)

            # Content area
            content_height = height - 3
            visible_lines = lines[scroll_offset:scroll_offset + content_height]

            for i, line in enumerate(visible_lines):
                if i + 1 < height - 1:
                    stdscr.addstr(i + 1, 0, line[:width-1])

            # Scroll indicator
            if len(lines) > content_height:
                scroll_info = f" [{scroll_offset + 1}-{min(scroll_offset + content_height, len(lines))}/{len(lines)}] "
                stdscr.addstr(height - 2, 0, "─" * (width - 1))
                stdscr.addstr(height - 2, width - len(scroll_info) - 2, scroll_info)

            # Footer
            footer = " j/k:Scroll  q/Esc/Enter:Back "
            stdscr.attron(curses.A_REVERSE)
            stdscr.addstr(height - 1, 0, footer.center(width)[:width-1])
            stdscr.attroff(curses.A_REVERSE)

            stdscr.refresh()

            key = stdscr.getch()
            if key == ord('q') or key == 27 or key == 10 or key == 13:  # q, Esc, Enter
                break
            elif key == ord('j') or key == curses.KEY_DOWN:
                if scroll_offset < len(lines) - content_height:
                    scroll_offset += 1
            elif key == ord('k') or key == curses.KEY_UP:
                if scroll_offset > 0:
                    scroll_offset -= 1
            elif key == curses.KEY_NPAGE:
                scroll_offset = min(scroll_offset + 10, max(0, len(lines) - content_height))
            elif key == curses.KEY_PPAGE:
                scroll_offset = max(0, scroll_offset - 10)

        stdscr.nodelay(True)
        stdscr.timeout(100)

# ============================================================================
# Disk Explorer (ncdu-like)
# ============================================================================

@dataclass
class DirEntry:
    """Directory entry for disk explorer."""
    path: str
    name: str
    size: int
    is_dir: bool
    children: List['DirEntry'] = field(default_factory=list)
    expanded: bool = False
    parent: Optional['DirEntry'] = None

class DiskExplorer:
    """Interactive disk usage explorer (ncdu-like)."""

    def __init__(self, root_path: str = '/'):
        self.root_path = root_path
        self.current_dir = root_path
        self.entries: List[DirEntry] = []
        self.selected_idx = 0
        self.scroll_offset = 0
        self.scanning = False
        self.message = ""
        self.message_time = 0
        self.nav_stack: List[str] = []  # Navigation history
        self.size_cache: Dict[str, int] = {}

    def scan_directory(self, path: str, depth: int = 0) -> List[DirEntry]:
        """Scan a directory and return list of entries sorted by size."""
        entries = []
        try:
            with os.scandir(path) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue

                        if entry.is_dir(follow_symlinks=False):
                            # Get directory size (cached)
                            if entry.path in self.size_cache:
                                size = self.size_cache[entry.path]
                            else:
                                size = get_dir_size(entry.path)
                                self.size_cache[entry.path] = size

                            entries.append(DirEntry(
                                path=entry.path,
                                name=entry.name,
                                size=size,
                                is_dir=True,
                            ))
                        else:
                            size = entry.stat(follow_symlinks=False).st_size
                            entries.append(DirEntry(
                                path=entry.path,
                                name=entry.name,
                                size=size,
                                is_dir=False,
                            ))
                    except (PermissionError, OSError):
                        pass
        except (PermissionError, OSError):
            pass

        # Sort by size descending
        entries.sort(key=lambda x: x.size, reverse=True)
        return entries

    def run(self, stdscr):
        """Main explorer loop."""
        curses.curs_set(0)
        curses.use_default_colors()
        apply_theme()  # Use theme system

        stdscr.nodelay(False)

        # Initial scan
        self.entries = self.scan_directory(self.current_dir)

        while True:
            self._draw(stdscr)

            key = stdscr.getch()

            if key == ord('q'):
                break
            elif key == curses.KEY_UP or key == ord('k'):
                self._move_selection(-1)
            elif key == curses.KEY_DOWN or key == ord('j'):
                self._move_selection(1)
            elif key == curses.KEY_PPAGE:
                self._move_selection(-10)
            elif key == curses.KEY_NPAGE:
                self._move_selection(10)
            elif key == 10 or key == 13 or key == curses.KEY_RIGHT or key == ord('l'):
                self._enter_directory()
            elif key == curses.KEY_LEFT or key == ord('h') or key == ord('-'):
                self._go_up()
            elif key == ord('r'):
                self._refresh()
            elif key == ord('d'):
                self._delete_current(stdscr)
            elif key == ord('g'):
                self._goto_root()
            elif key == ord('T'):
                theme_name = cycle_theme()
                self.message = f"Theme: {theme_name}"
                self.message_time = time.time()
            elif key == ord('?'):
                self._show_help(stdscr)

    def _draw(self, stdscr):
        """Draw the explorer UI."""
        stdscr.erase()
        height, width = stdscr.getmaxyx()

        # Header
        header = " Disk Explorer (ncdu-like) "
        stdscr.attron(curses.A_REVERSE)
        stdscr.addstr(0, 0, header.center(width)[:width-1])
        stdscr.attroff(curses.A_REVERSE)

        # Current directory
        dir_display = self.current_dir
        if len(dir_display) > width - 4:
            dir_display = "..." + dir_display[-(width-7):]
        stdscr.addstr(1, 0, f"  {dir_display}", curses.color_pair(4))

        # Total size of current directory
        total_size = sum(e.size for e in self.entries)
        stdscr.addstr(2, 0, f"  Total: {format_size(total_size)} ({len(self.entries)} items)")

        # Column headers
        header_line = f"{'Size':>12}  {'%':>5}  {'Name'}"
        stdscr.addstr(3, 0, header_line[:width-1], curses.A_BOLD)
        stdscr.addstr(4, 0, "─" * (width-1))

        # List entries
        list_height = height - 8

        # Adjust scroll
        if self.selected_idx < self.scroll_offset:
            self.scroll_offset = self.selected_idx
        elif self.selected_idx >= self.scroll_offset + list_height:
            self.scroll_offset = self.selected_idx - list_height + 1

        for i, idx in enumerate(range(self.scroll_offset,
                                      min(self.scroll_offset + list_height, len(self.entries)))):
            if i >= list_height:
                break

            entry = self.entries[idx]
            is_selected = idx == self.selected_idx
            y = 5 + i

            if y >= height - 3:
                break

            # Size
            size_str = format_size(entry.size)

            # Percentage
            pct = (entry.size / total_size * 100) if total_size > 0 else 0
            pct_str = f"{pct:5.1f}%"

            # Bar visualization
            bar_width = 10
            filled = int(bar_width * pct / 100)
            bar = "█" * filled + "░" * (bar_width - filled)

            # Name with directory indicator
            name = entry.name
            if entry.is_dir:
                name = f"/{name}"
            name_width = width - 35
            if len(name) > name_width:
                name = name[:name_width-3] + "..."

            line = f"{size_str:>12}  [{bar}] {pct_str}  {name}"

            # Color based on type
            if entry.is_dir:
                color = curses.color_pair(4) | curses.A_BOLD
            else:
                color = 0

            if is_selected:
                stdscr.attron(curses.A_REVERSE)
                stdscr.addstr(y, 0, line[:width-1].ljust(width-1))
                stdscr.attroff(curses.A_REVERSE)
            else:
                stdscr.addstr(y, 0, line[:width-1], color)

        # Message
        if self.message and time.time() - self.message_time < 3:
            stdscr.addstr(height - 2, 0, f"  {self.message}"[:width-1], curses.color_pair(2))

        # Footer
        footer = " j/k:Nav  Enter/l:Open  h/-:Back  d:Delete  r:Refresh  g:Root  q:Quit  ?:Help "
        stdscr.attron(curses.A_REVERSE)
        stdscr.addstr(height - 1, 0, footer.center(width)[:width-1])
        stdscr.attroff(curses.A_REVERSE)

        stdscr.refresh()

    def _move_selection(self, delta: int):
        """Move selection."""
        if self.entries:
            self.selected_idx = max(0, min(len(self.entries) - 1, self.selected_idx + delta))

    def _enter_directory(self):
        """Enter selected directory."""
        if not self.entries or self.selected_idx >= len(self.entries):
            return

        entry = self.entries[self.selected_idx]
        if not entry.is_dir:
            self.message = "Not a directory"
            self.message_time = time.time()
            return

        self.nav_stack.append(self.current_dir)
        self.current_dir = entry.path
        self.entries = self.scan_directory(self.current_dir)
        self.selected_idx = 0
        self.scroll_offset = 0

    def _go_up(self):
        """Go to parent directory."""
        if self.nav_stack:
            self.current_dir = self.nav_stack.pop()
        else:
            parent = os.path.dirname(self.current_dir)
            if parent and parent != self.current_dir:
                self.current_dir = parent
            else:
                self.message = "Already at root"
                self.message_time = time.time()
                return

        self.entries = self.scan_directory(self.current_dir)
        self.selected_idx = 0
        self.scroll_offset = 0

    def _refresh(self):
        """Refresh current directory."""
        self.size_cache.clear()
        self.entries = self.scan_directory(self.current_dir)
        self.message = "Refreshed"
        self.message_time = time.time()

    def _goto_root(self):
        """Go to root path."""
        self.nav_stack.clear()
        self.current_dir = self.root_path
        self.entries = self.scan_directory(self.current_dir)
        self.selected_idx = 0
        self.scroll_offset = 0

    def _delete_current(self, stdscr):
        """Delete selected item."""
        if not self.entries or self.selected_idx >= len(self.entries):
            return

        entry = self.entries[self.selected_idx]

        # Confirm
        stdscr.addstr(stdscr.getmaxyx()[0] - 2, 0,
                      f"Delete {entry.name}? ({format_size(entry.size)}) [y/N] ".ljust(stdscr.getmaxyx()[1]-1))
        stdscr.refresh()

        key = stdscr.getch()
        if key != ord('y') and key != ord('Y'):
            self.message = "Cancelled"
            self.message_time = time.time()
            return

        try:
            if entry.is_dir:
                shutil.rmtree(entry.path)
            else:
                os.remove(entry.path)
            self.entries.remove(entry)
            self.message = f"Deleted: {entry.name}"
            if self.selected_idx >= len(self.entries):
                self.selected_idx = max(0, len(self.entries) - 1)
        except Exception as e:
            self.message = f"Error: {str(e)}"
        self.message_time = time.time()

    def _show_help(self, stdscr):
        """Show help screen."""
        help_text = """DISK EXPLORER HELP
═══════════════════════════════════════

NAVIGATION:
  ↑/k, ↓/j         Move up/down
  PgUp/PgDn        Move 10 items
  Enter/l/→        Enter directory
  h/-/←            Go to parent directory
  g                Go to root

ACTIONS:
  d                Delete selected item
  r                Refresh (rescan current directory)

OTHER:
  T                Cycle color themes
  q                Quit to main menu
  ?                Show this help

DISPLAY:
- Size shown with percentage of parent
- Visual bar shows relative size
- Directories shown with leading /
- Sorted by size (largest first)

Press any key to close..."""

        stdscr.erase()
        height, width = stdscr.getmaxyx()

        lines = help_text.split('\n')
        for i, line in enumerate(lines):
            if i < height - 1:
                stdscr.addstr(i, 0, line[:width-1])

        stdscr.refresh()
        stdscr.getch()

# ============================================================================
# System Monitor (Stacer-like)
# ============================================================================

class SystemMonitor:
    """System monitoring view (Stacer-like)."""

    def __init__(self):
        self.selected_tab = 0
        # Tabs vary by platform (Services/Startup are Linux-specific)
        if IS_LINUX:
            self.tabs = ['Overview', 'Processes', 'Services', 'Startup']
        else:
            self.tabs = ['Overview', 'Processes']
        self.process_list: List[Dict] = []
        self.service_list: List[Dict] = []
        self.startup_list: List[Dict] = []
        self.selected_idx = 0
        self.scroll_offset = 0
        self.sort_by = 'cpu'  # cpu, mem, pid
        self.sort_reverse = True
        self.message = ""
        self.message_time = 0

    def _get_system_info(self) -> Dict:
        """Get system overview information."""
        info = {
            'hostname': '',
            'kernel': '',
            'uptime': '',
            'cpu_usage': 0.0,
            'mem_total': 0,
            'mem_used': 0,
            'mem_pct': 0.0,
            'swap_total': 0,
            'swap_used': 0,
            'disk_info': [],
        }

        # Hostname (cross-platform)
        try:
            if IS_WINDOWS:
                info['hostname'] = os.environ.get('COMPUTERNAME', platform.node())
            else:
                info['hostname'] = os.uname().nodename
        except:
            info['hostname'] = platform.node()

        # Kernel/OS version (cross-platform)
        try:
            if IS_WINDOWS:
                info['kernel'] = f"Windows {platform.release()}"
            elif IS_MACOS:
                info['kernel'] = f"macOS {platform.mac_ver()[0]}"
            else:
                info['kernel'] = os.uname().release
        except:
            info['kernel'] = platform.platform()

        # Uptime (cross-platform)
        try:
            if IS_LINUX:
                with open('/proc/uptime', 'r') as f:
                    uptime_seconds = float(f.read().split()[0])
            elif IS_MACOS:
                result = subprocess.run(['sysctl', '-n', 'kern.boottime'], capture_output=True, text=True, timeout=5)
                # Parse: { sec = 1234567890, usec = 0 }
                import re
                match = re.search(r'sec\s*=\s*(\d+)', result.stdout)
                if match:
                    boot_time = int(match.group(1))
                    uptime_seconds = time.time() - boot_time
                else:
                    uptime_seconds = 0
            elif IS_WINDOWS:
                # Windows uptime via wmic
                result = subprocess.run(['wmic', 'os', 'get', 'lastbootuptime'], capture_output=True, text=True, timeout=5)
                # This is complex to parse, just show "N/A" for now
                uptime_seconds = 0
            else:
                uptime_seconds = 0

            if uptime_seconds > 0:
                days = int(uptime_seconds // 86400)
                hours = int((uptime_seconds % 86400) // 3600)
                mins = int((uptime_seconds % 3600) // 60)
                info['uptime'] = f"{days}d {hours}h {mins}m"
        except:
            pass

        # CPU usage (cross-platform)
        try:
            if IS_LINUX:
                with open('/proc/stat', 'r') as f:
                    cpu_line = f.readline()
                    fields = cpu_line.split()[1:]
                    idle = float(fields[3])
                    total = sum(float(x) for x in fields[:7])
                    info['cpu_usage'] = 100.0 * (1.0 - idle / total) if total > 0 else 0
            elif IS_MACOS:
                result = subprocess.run(['top', '-l', '1', '-n', '0'], capture_output=True, text=True, timeout=5)
                for line in result.stdout.split('\n'):
                    if 'CPU usage' in line:
                        # Parse: CPU usage: 5.0% user, 10.0% sys, 85.0% idle
                        import re
                        match = re.search(r'(\d+\.?\d*)% idle', line)
                        if match:
                            info['cpu_usage'] = 100.0 - float(match.group(1))
                        break
            elif IS_WINDOWS:
                result = subprocess.run(['wmic', 'cpu', 'get', 'loadpercentage'], capture_output=True, text=True, timeout=5)
                for line in result.stdout.strip().split('\n')[1:]:
                    if line.strip().isdigit():
                        info['cpu_usage'] = float(line.strip())
                        break
        except:
            pass

        # Memory (cross-platform)
        try:
            if IS_LINUX:
                with open('/proc/meminfo', 'r') as f:
                    meminfo = {}
                    for line in f:
                        parts = line.split(':')
                        if len(parts) == 2:
                            key = parts[0].strip()
                            val = parts[1].strip().split()[0]
                            meminfo[key] = int(val) * 1024  # Convert KB to bytes

                    info['mem_total'] = meminfo.get('MemTotal', 0)
                    mem_free = meminfo.get('MemFree', 0)
                    mem_buffers = meminfo.get('Buffers', 0)
                    mem_cached = meminfo.get('Cached', 0)
                    info['mem_used'] = info['mem_total'] - mem_free - mem_buffers - mem_cached
                    info['mem_pct'] = (info['mem_used'] / info['mem_total'] * 100) if info['mem_total'] > 0 else 0

                    info['swap_total'] = meminfo.get('SwapTotal', 0)
                    info['swap_used'] = info['swap_total'] - meminfo.get('SwapFree', 0)
            elif IS_MACOS:
                # Use vm_stat for memory
                result = subprocess.run(['vm_stat'], capture_output=True, text=True, timeout=5)
                page_size = 4096  # Default page size
                stats = {}
                for line in result.stdout.split('\n'):
                    if ':' in line:
                        key, val = line.split(':')
                        val = val.strip().rstrip('.')
                        if val.isdigit():
                            stats[key.strip()] = int(val)

                pages_free = stats.get('Pages free', 0)
                pages_active = stats.get('Pages active', 0)
                pages_inactive = stats.get('Pages inactive', 0)
                pages_wired = stats.get('Pages wired down', 0)

                # Get total from sysctl
                result = subprocess.run(['sysctl', '-n', 'hw.memsize'], capture_output=True, text=True, timeout=5)
                info['mem_total'] = int(result.stdout.strip()) if result.stdout.strip().isdigit() else 0
                info['mem_used'] = (pages_active + pages_wired) * page_size
                info['mem_pct'] = (info['mem_used'] / info['mem_total'] * 100) if info['mem_total'] > 0 else 0
            elif IS_WINDOWS:
                result = subprocess.run(['wmic', 'OS', 'get', 'TotalVisibleMemorySize,FreePhysicalMemory'],
                                       capture_output=True, text=True, timeout=5)
                lines = [l for l in result.stdout.strip().split('\n') if l.strip()]
                if len(lines) >= 2:
                    parts = lines[1].split()
                    if len(parts) >= 2:
                        info['mem_total'] = int(parts[1]) * 1024 if parts[1].isdigit() else 0
                        mem_free = int(parts[0]) * 1024 if parts[0].isdigit() else 0
                        info['mem_used'] = info['mem_total'] - mem_free
                        info['mem_pct'] = (info['mem_used'] / info['mem_total'] * 100) if info['mem_total'] > 0 else 0
        except:
            pass

        # Disk info (cross-platform)
        try:
            if IS_WINDOWS:
                result = subprocess.run(['wmic', 'logicaldisk', 'get', 'caption,freespace,size'],
                                       capture_output=True, text=True, timeout=5)
                for line in result.stdout.strip().split('\n')[1:]:
                    parts = line.split()
                    if len(parts) >= 3 and parts[0].endswith(':'):
                        try:
                            size = int(parts[2])
                            free = int(parts[1])
                            used = size - free
                            pct = int((used / size) * 100) if size > 0 else 0
                            info['disk_info'].append({
                                'mount': parts[0],
                                'size': format_size(size),
                                'used': format_size(used),
                                'pct': pct,
                            })
                        except (ValueError, IndexError):
                            pass
            else:
                result = subprocess.run(['df', '-h'], capture_output=True, text=True, timeout=5)
                for line in result.stdout.strip().split('\n')[1:]:
                    parts = line.split()
                    if len(parts) >= 6 and parts[5].startswith('/'):
                        info['disk_info'].append({
                            'mount': parts[5],
                            'size': parts[1],
                            'used': parts[2],
                            'avail': parts[3],
                            'pct': parts[4],
                        })
        except:
            pass

        return info

    def _get_processes(self) -> List[Dict]:
        """Get list of running processes (cross-platform)."""
        processes = []
        try:
            if IS_WINDOWS:
                # Use wmic on Windows
                result = subprocess.run(
                    ['wmic', 'process', 'get', 'processid,name,workingsetsize', '/format:csv'],
                    capture_output=True, text=True, timeout=10
                )
                for line in result.stdout.strip().split('\n')[2:52]:  # Skip headers, top 50
                    parts = line.strip().split(',')
                    if len(parts) >= 4:
                        try:
                            processes.append({
                                'user': 'N/A',
                                'pid': parts[2],
                                'cpu': 0.0,  # wmic doesn't easily give CPU %
                                'mem': float(parts[3]) / 1024 / 1024 if parts[3].isdigit() else 0,  # Convert to MB percentage
                                'command': parts[1][:50],
                            })
                        except (ValueError, IndexError):
                            pass
            elif IS_MACOS:
                result = subprocess.run(
                    ['ps', 'aux'],
                    capture_output=True, text=True, timeout=5
                )
                for line in result.stdout.strip().split('\n')[1:51]:
                    parts = line.split(None, 10)
                    if len(parts) >= 11:
                        processes.append({
                            'user': parts[0],
                            'pid': parts[1],
                            'cpu': float(parts[2]),
                            'mem': float(parts[3]),
                            'command': parts[10][:50],
                        })
            else:  # Linux
                result = subprocess.run(
                    ['ps', 'aux', '--sort=-%cpu'],
                    capture_output=True, text=True, timeout=5
                )
                for line in result.stdout.strip().split('\n')[1:51]:  # Top 50
                    parts = line.split(None, 10)
                    if len(parts) >= 11:
                        processes.append({
                            'user': parts[0],
                            'pid': parts[1],
                            'cpu': float(parts[2]),
                            'mem': float(parts[3]),
                            'command': parts[10][:50],
                        })
        except:
            pass
        return processes

    def _get_services(self) -> List[Dict]:
        """Get list of systemd services."""
        services = []
        try:
            result = subprocess.run(
                ['systemctl', 'list-units', '--type=service', '--no-pager', '--plain'],
                capture_output=True, text=True, timeout=10
            )
            for line in result.stdout.strip().split('\n')[1:]:
                parts = line.split(None, 4)
                if len(parts) >= 4:
                    services.append({
                        'name': parts[0].replace('.service', ''),
                        'load': parts[1],
                        'active': parts[2],
                        'sub': parts[3],
                        'description': parts[4] if len(parts) > 4 else '',
                    })
        except:
            pass
        return services

    def _get_startup_apps(self) -> List[Dict]:
        """Get list of startup applications."""
        startup = []
        home = os.path.expanduser('~')

        # User autostart
        autostart_dirs = [
            f"{home}/.config/autostart",
            "/etc/xdg/autostart",
        ]

        for autostart_dir in autostart_dirs:
            if not os.path.exists(autostart_dir):
                continue

            try:
                for entry in os.scandir(autostart_dir):
                    if entry.is_file() and entry.name.endswith('.desktop'):
                        name = entry.name.replace('.desktop', '')
                        enabled = True
                        comment = ""

                        # Parse desktop file
                        try:
                            with open(entry.path, 'r') as f:
                                for line in f:
                                    if line.startswith('Name='):
                                        name = line.split('=', 1)[1].strip()
                                    elif line.startswith('Comment='):
                                        comment = line.split('=', 1)[1].strip()
                                    elif line.startswith('Hidden=true'):
                                        enabled = False
                                    elif line.startswith('X-GNOME-Autostart-enabled=false'):
                                        enabled = False
                        except:
                            pass

                        startup.append({
                            'name': name,
                            'enabled': enabled,
                            'path': entry.path,
                            'comment': comment[:40],
                        })
            except:
                pass

        # Systemd user units
        user_units = f"{home}/.config/systemd/user"
        if os.path.exists(user_units):
            try:
                result = subprocess.run(
                    ['systemctl', '--user', 'list-unit-files', '--type=service', '--no-pager', '--plain'],
                    capture_output=True, text=True, timeout=5
                )
                for line in result.stdout.strip().split('\n')[1:]:
                    parts = line.split()
                    if len(parts) >= 2:
                        startup.append({
                            'name': parts[0].replace('.service', '') + ' (systemd)',
                            'enabled': parts[1] == 'enabled',
                            'path': 'systemd user unit',
                            'comment': '',
                        })
            except:
                pass

        return startup

    def run(self, stdscr):
        """Main monitor loop."""
        curses.curs_set(0)
        curses.use_default_colors()
        apply_theme()  # Use theme system

        stdscr.nodelay(True)
        stdscr.timeout(1000)  # Refresh every second

        while True:
            self._draw(stdscr)

            key = stdscr.getch()

            if key == ord('q'):
                break
            elif key == ord('1'):
                self.selected_tab = 0
                self.selected_idx = 0
            elif key == ord('2'):
                self.selected_tab = 1
                self.process_list = self._get_processes()
                self.selected_idx = 0
            elif key == ord('3'):
                self.selected_tab = 2
                self.service_list = self._get_services()
                self.selected_idx = 0
            elif key == ord('4'):
                self.selected_tab = 3
                self.startup_list = self._get_startup_apps()
                self.selected_idx = 0
            elif key == curses.KEY_UP or key == ord('k'):
                self.selected_idx = max(0, self.selected_idx - 1)
            elif key == curses.KEY_DOWN or key == ord('j'):
                self._move_down()
            elif key == curses.KEY_PPAGE:
                self.selected_idx = max(0, self.selected_idx - 10)
            elif key == curses.KEY_NPAGE:
                self._move_down(10)
            elif key == ord('r'):
                self._refresh_current_tab()
            elif key == ord('K') and self.selected_tab == 1:
                self._kill_process(stdscr)
            elif key == ord('s') and self.selected_tab == 1:
                self._cycle_sort()
            elif key == ord('T'):
                cycle_theme()
            elif key == ord('?'):
                self._show_help(stdscr)

    def _move_down(self, delta: int = 1):
        """Move selection down."""
        max_idx = 0
        if self.selected_tab == 1:
            max_idx = len(self.process_list) - 1
        elif self.selected_tab == 2:
            max_idx = len(self.service_list) - 1
        elif self.selected_tab == 3:
            max_idx = len(self.startup_list) - 1

        self.selected_idx = min(max_idx, self.selected_idx + delta)

    def _draw(self, stdscr):
        """Draw the monitor UI."""
        stdscr.erase()
        height, width = stdscr.getmaxyx()

        # Header
        header = " System Monitor (Stacer-like) "
        stdscr.attron(curses.A_REVERSE)
        stdscr.addstr(0, 0, header.center(width)[:width-1])
        stdscr.attroff(curses.A_REVERSE)

        # Tabs
        tab_y = 1
        tab_x = 2
        for i, tab in enumerate(self.tabs):
            label = f" {i+1}:{tab} "
            if i == self.selected_tab:
                stdscr.addstr(tab_y, tab_x, label, curses.A_REVERSE | curses.A_BOLD)
            else:
                stdscr.addstr(tab_y, tab_x, label)
            tab_x += len(label) + 1

        stdscr.addstr(2, 0, "─" * (width-1))

        # Content based on tab
        if self.selected_tab == 0:
            self._draw_overview(stdscr, 3, height, width)
        elif self.selected_tab == 1:
            self._draw_processes(stdscr, 3, height, width)
        elif self.selected_tab == 2:
            self._draw_services(stdscr, 3, height, width)
        elif self.selected_tab == 3:
            self._draw_startup(stdscr, 3, height, width)

        # Message
        if self.message and time.time() - self.message_time < 3:
            stdscr.addstr(height - 2, 0, f"  {self.message}"[:width-1], curses.color_pair(2))

        # Footer
        if self.selected_tab == 1:
            footer = " 1-4:Tabs  j/k:Nav  K:Kill  s:Sort  r:Refresh  q:Quit  ?:Help "
        else:
            footer = " 1-4:Tabs  j/k:Nav  r:Refresh  q:Quit  ?:Help "
        stdscr.attron(curses.A_REVERSE)
        stdscr.addstr(height - 1, 0, footer.center(width)[:width-1])
        stdscr.attroff(curses.A_REVERSE)

        stdscr.refresh()

    def _draw_overview(self, stdscr, start_y: int, height: int, width: int):
        """Draw system overview."""
        info = self._get_system_info()
        y = start_y

        # System info
        stdscr.addstr(y, 2, f"Hostname: {info['hostname']}", curses.A_BOLD)
        y += 1
        stdscr.addstr(y, 2, f"Kernel:   {info['kernel']}")
        y += 1
        stdscr.addstr(y, 2, f"Uptime:   {info['uptime']}")
        y += 2

        # CPU
        cpu_bar_width = 30
        cpu_filled = int(cpu_bar_width * info['cpu_usage'] / 100)
        cpu_bar = "█" * cpu_filled + "░" * (cpu_bar_width - cpu_filled)
        cpu_color = curses.color_pair(1) if info['cpu_usage'] < 70 else (
            curses.color_pair(2) if info['cpu_usage'] < 90 else curses.color_pair(3))
        stdscr.addstr(y, 2, "CPU:      ", curses.A_BOLD)
        stdscr.addstr(y, 12, f"[{cpu_bar}] {info['cpu_usage']:.1f}%", cpu_color)
        y += 1

        # Memory
        mem_bar_width = 30
        mem_filled = int(mem_bar_width * info['mem_pct'] / 100)
        mem_bar = "█" * mem_filled + "░" * (mem_bar_width - mem_filled)
        mem_color = curses.color_pair(1) if info['mem_pct'] < 70 else (
            curses.color_pair(2) if info['mem_pct'] < 90 else curses.color_pair(3))
        stdscr.addstr(y, 2, "Memory:   ", curses.A_BOLD)
        stdscr.addstr(y, 12, f"[{mem_bar}] {info['mem_pct']:.1f}% ({format_size(info['mem_used'])}/{format_size(info['mem_total'])})", mem_color)
        y += 1

        # Swap
        if info['swap_total'] > 0:
            swap_pct = info['swap_used'] / info['swap_total'] * 100
            swap_bar_width = 30
            swap_filled = int(swap_bar_width * swap_pct / 100)
            swap_bar = "█" * swap_filled + "░" * (swap_bar_width - swap_filled)
            stdscr.addstr(y, 2, "Swap:     ", curses.A_BOLD)
            stdscr.addstr(y, 12, f"[{swap_bar}] {swap_pct:.1f}% ({format_size(info['swap_used'])}/{format_size(info['swap_total'])})")
        y += 2

        # Disks
        stdscr.addstr(y, 2, "DISK USAGE:", curses.A_BOLD)
        y += 1

        for disk in info['disk_info'][:5]:  # Show top 5 mounts
            if y >= height - 3:
                break
            pct_val = int(disk['pct'].rstrip('%')) if disk['pct'].endswith('%') else 0
            disk_bar_width = 20
            disk_filled = int(disk_bar_width * pct_val / 100)
            disk_bar = "█" * disk_filled + "░" * (disk_bar_width - disk_filled)
            disk_color = curses.color_pair(1) if pct_val < 70 else (
                curses.color_pair(2) if pct_val < 90 else curses.color_pair(3))

            mount_display = disk['mount'][:20].ljust(20)
            stdscr.addstr(y, 4, f"{mount_display} [{disk_bar}] {disk['pct']:>4} ({disk['used']}/{disk['size']})", disk_color)
            y += 1

    def _draw_processes(self, stdscr, start_y: int, height: int, width: int):
        """Draw process list."""
        if not self.process_list:
            self.process_list = self._get_processes()

        # Sort indicator
        sort_label = f"Sort: {self.sort_by.upper()} {'↓' if self.sort_reverse else '↑'}"
        stdscr.addstr(start_y, 2, sort_label, curses.color_pair(4))

        # Headers
        header = f"{'PID':>7}  {'CPU%':>6}  {'MEM%':>6}  {'USER':<10}  {'COMMAND'}"
        stdscr.addstr(start_y + 1, 0, header[:width-1], curses.A_BOLD)

        list_height = height - start_y - 5

        # Adjust scroll
        if self.selected_idx < self.scroll_offset:
            self.scroll_offset = self.selected_idx
        elif self.selected_idx >= self.scroll_offset + list_height:
            self.scroll_offset = self.selected_idx - list_height + 1

        for i, idx in enumerate(range(self.scroll_offset,
                                      min(self.scroll_offset + list_height, len(self.process_list)))):
            if i >= list_height:
                break

            proc = self.process_list[idx]
            y = start_y + 2 + i
            is_selected = idx == self.selected_idx

            line = f"{proc['pid']:>7}  {proc['cpu']:>6.1f}  {proc['mem']:>6.1f}  {proc['user']:<10}  {proc['command']}"

            if is_selected:
                stdscr.attron(curses.A_REVERSE)
                stdscr.addstr(y, 0, line[:width-1].ljust(width-1))
                stdscr.attroff(curses.A_REVERSE)
            else:
                color = curses.color_pair(3) if proc['cpu'] > 50 else 0
                stdscr.addstr(y, 0, line[:width-1], color)

    def _draw_services(self, stdscr, start_y: int, height: int, width: int):
        """Draw services list."""
        if not self.service_list:
            self.service_list = self._get_services()

        header = f"{'STATUS':<10}  {'NAME':<30}  {'DESCRIPTION'}"
        stdscr.addstr(start_y, 0, header[:width-1], curses.A_BOLD)

        list_height = height - start_y - 4

        for i, idx in enumerate(range(self.scroll_offset,
                                      min(self.scroll_offset + list_height, len(self.service_list)))):
            if i >= list_height:
                break

            svc = self.service_list[idx]
            y = start_y + 1 + i
            is_selected = idx == self.selected_idx

            status = svc['active']
            status_color = curses.color_pair(1) if status == 'active' else curses.color_pair(3)

            line = f"{status:<10}  {svc['name']:<30}  {svc['description']}"

            if is_selected:
                stdscr.attron(curses.A_REVERSE)
                stdscr.addstr(y, 0, line[:width-1].ljust(width-1))
                stdscr.attroff(curses.A_REVERSE)
            else:
                stdscr.addstr(y, 0, line[:width-1], status_color)

    def _draw_startup(self, stdscr, start_y: int, height: int, width: int):
        """Draw startup applications."""
        if not self.startup_list:
            self.startup_list = self._get_startup_apps()

        header = f"{'ENABLED':<9}  {'NAME':<30}  {'COMMENT'}"
        stdscr.addstr(start_y, 0, header[:width-1], curses.A_BOLD)

        list_height = height - start_y - 4

        for i, idx in enumerate(range(self.scroll_offset,
                                      min(self.scroll_offset + list_height, len(self.startup_list)))):
            if i >= list_height:
                break

            app = self.startup_list[idx]
            y = start_y + 1 + i
            is_selected = idx == self.selected_idx

            enabled = "✓" if app['enabled'] else "✗"
            color = curses.color_pair(1) if app['enabled'] else curses.color_pair(3)

            line = f"{enabled:<9}  {app['name']:<30}  {app['comment']}"

            if is_selected:
                stdscr.attron(curses.A_REVERSE)
                stdscr.addstr(y, 0, line[:width-1].ljust(width-1))
                stdscr.attroff(curses.A_REVERSE)
            else:
                stdscr.addstr(y, 0, line[:width-1], color)

    def _refresh_current_tab(self):
        """Refresh current tab data."""
        if self.selected_tab == 1:
            self.process_list = self._get_processes()
        elif self.selected_tab == 2:
            self.service_list = self._get_services()
        elif self.selected_tab == 3:
            self.startup_list = self._get_startup_apps()
        self.message = "Refreshed"
        self.message_time = time.time()

    def _cycle_sort(self):
        """Cycle through sort options for processes."""
        if self.sort_by == 'cpu':
            self.sort_by = 'mem'
        elif self.sort_by == 'mem':
            self.sort_by = 'pid'
        else:
            self.sort_by = 'cpu'

        # Re-sort
        if self.sort_by == 'cpu':
            self.process_list.sort(key=lambda x: x['cpu'], reverse=True)
        elif self.sort_by == 'mem':
            self.process_list.sort(key=lambda x: x['mem'], reverse=True)
        else:
            self.process_list.sort(key=lambda x: int(x['pid']))

    def _kill_process(self, stdscr):
        """Kill selected process."""
        if not self.process_list or self.selected_idx >= len(self.process_list):
            return

        proc = self.process_list[self.selected_idx]
        height = stdscr.getmaxyx()[0]
        width = stdscr.getmaxyx()[1]

        stdscr.addstr(height - 2, 0, f"Kill process {proc['pid']} ({proc['command'][:20]})? [y/N] ".ljust(width-1))
        stdscr.refresh()

        stdscr.nodelay(False)
        key = stdscr.getch()
        stdscr.nodelay(True)
        stdscr.timeout(1000)

        if key != ord('y') and key != ord('Y'):
            self.message = "Cancelled"
            self.message_time = time.time()
            return

        try:
            os.kill(int(proc['pid']), 15)  # SIGTERM
            self.message = f"Sent SIGTERM to {proc['pid']}"
            time.sleep(0.5)
            self.process_list = self._get_processes()
        except Exception as e:
            self.message = f"Error: {str(e)}"
        self.message_time = time.time()

    def _show_help(self, stdscr):
        """Show help screen."""
        help_text = """SYSTEM MONITOR HELP
═══════════════════════════════════════

TABS:
  1            Overview (CPU, Memory, Disk)
  2            Processes
  3            Services (systemd)
  4            Startup Applications

NAVIGATION:
  ↑/k, ↓/j     Move up/down
  PgUp/PgDn    Move 10 items

PROCESSES TAB:
  K            Kill selected process (SIGTERM)
  s            Cycle sort (CPU/MEM/PID)

GENERAL:
  r            Refresh current tab
  T            Cycle color themes
  q            Quit to main menu
  ?            Show this help

Press any key to close..."""

        stdscr.erase()
        height, width = stdscr.getmaxyx()

        lines = help_text.split('\n')
        for i, line in enumerate(lines):
            if i < height - 1:
                stdscr.addstr(i, 0, line[:width-1])

        stdscr.nodelay(False)
        stdscr.refresh()
        stdscr.getch()
        stdscr.nodelay(True)
        stdscr.timeout(1000)

# ============================================================================
# ASCII Art Logo
# ============================================================================

LOGO = """
 ####   ###   ####  #   #   #### #     ####   ##   #   #
 #   #   #   #      #  #   #     #     #     #  #  ##  #
 #   #   #    ###   ###    #     #     ###   ####  # # #
 #   #   #       #  #  #   #     #     #     #  #  #  ##
 ####   ###  ####   #   #   #### ####  ####  #  #  #   #
"""

# ============================================================================
# Welcome Screen & Drive Selection
# ============================================================================

def get_available_drives() -> List[Dict]:
    """Get list of available drives/partitions."""
    drives = []
    try:
        result = subprocess.run(['lsblk', '-o', 'NAME,SIZE,MOUNTPOINT,FSTYPE', '-J'],
                                capture_output=True, text=True, timeout=10)
        if result.returncode == 0:
            import json
            data = json.loads(result.stdout)
            for device in data.get('blockdevices', []):
                _collect_mountpoints(device, drives)
    except Exception:
        pass

    # Fallback: parse df output
    if not drives:
        try:
            result = subprocess.run(['df', '-h'], capture_output=True, text=True, timeout=10)
            for line in result.stdout.strip().split('\n')[1:]:
                parts = line.split()
                if len(parts) >= 6 and parts[5].startswith('/'):
                    drives.append({
                        'name': parts[0],
                        'size': parts[1],
                        'used': parts[2],
                        'avail': parts[3],
                        'use_pct': parts[4],
                        'mountpoint': parts[5],
                    })
        except Exception:
            pass

    # Always include root if nothing found
    if not drives:
        drives.append({'mountpoint': '/', 'name': 'root', 'size': 'unknown'})

    return drives

def _collect_mountpoints(device: Dict, drives: List[Dict]):
    """Recursively collect mountpoints from lsblk output."""
    if device.get('mountpoint') and device.get('fstype'):
        drives.append({
            'name': device.get('name', ''),
            'size': device.get('size', ''),
            'mountpoint': device.get('mountpoint', ''),
            'fstype': device.get('fstype', ''),
        })
    for child in device.get('children', []):
        _collect_mountpoints(child, drives)

def show_welcome_screen(stdscr) -> Optional[Dict]:
    """Show welcome screen with logo and mode/drive selection. Returns dict with mode and path, or None to quit."""
    global current_theme
    curses.curs_set(0)
    curses.use_default_colors()

    # Load and apply saved theme
    settings = load_settings()
    current_theme = settings.get('theme', 'default')
    apply_theme(current_theme)

    # Make input blocking
    stdscr.nodelay(False)
    stdscr.timeout(-1)

    # Available modes
    modes = [
        {'id': 'cleaner', 'name': '🧹 Disk Cleaner', 'desc': 'Find and delete cleanup candidates (caches, build artifacts, etc.)'},
        {'id': 'explorer', 'name': '📂 Disk Explorer', 'desc': 'Navigate filesystem and see what takes space (ncdu-like)'},
        {'id': 'monitor', 'name': '📊 System Monitor', 'desc': 'Monitor CPU, memory, processes, services (Stacer-like)'},
    ]

    drives = get_available_drives()
    mode_idx = 0
    drive_idx = 0
    selection_stage = 'mode'  # 'mode' or 'drive'

    # Find root drive and select it by default
    for i, drive in enumerate(drives):
        if drive.get('mountpoint') == '/':
            drive_idx = i
            break

    while True:
        stdscr.erase()
        height, width = stdscr.getmaxyx()

        # Draw logo (centered, scaled down if needed)
        logo_lines = LOGO.strip().split('\n')
        logo_start_y = 1
        for i, line in enumerate(logo_lines):
            if logo_start_y + i >= height - 16:
                break
            # Center and truncate if needed
            if len(line) > width - 2:
                line = line[:width-2]
            x = max(0, (width - len(line)) // 2)
            try:
                stdscr.addstr(logo_start_y + i, x, line, curses.color_pair(3))
            except curses.error:
                pass

        # Subtitle
        subtitle_y = logo_start_y + len(logo_lines) + 1
        subtitle = "Interactive Disk Space Analyzer & Cleaner"
        if subtitle_y < height - 12:
            stdscr.addstr(subtitle_y, max(0, (width - len(subtitle)) // 2), subtitle, curses.A_BOLD)

        # Theme indicator
        theme_y = subtitle_y + 1
        theme_text = f"Theme: {get_theme_name()}"
        if theme_y < height - 10:
            stdscr.addstr(theme_y, max(0, (width - len(theme_text)) // 2), theme_text, curses.color_pair(5))

        content_y = theme_y + 2

        if selection_stage == 'mode':
            # Mode selection
            if content_y < height - 8:
                stdscr.addstr(content_y, 2, "Select mode:", curses.A_BOLD)

            for i, mode in enumerate(modes):
                y = content_y + 2 + i * 2
                if y >= height - 3:
                    break

                if i == mode_idx:
                    stdscr.attron(curses.A_REVERSE)
                    stdscr.addstr(y, 4, f" {mode['name']} ".ljust(width - 8)[:width-8])
                    stdscr.attroff(curses.A_REVERSE)
                    stdscr.addstr(y + 1, 6, mode['desc'][:width-10], curses.color_pair(2))
                else:
                    stdscr.addstr(y, 4, f"  {mode['name']}")

            footer = " j/k:Select  Enter:Choose  T:Theme  q:Quit "
        else:
            # Drive selection (only for cleaner and explorer)
            if content_y < height - 8:
                mode_name = modes[mode_idx]['name']
                stdscr.addstr(content_y, 2, f"Mode: {mode_name}", curses.color_pair(4))
                stdscr.addstr(content_y + 1, 2, "Select drive to scan:", curses.A_BOLD)

            for i, drive in enumerate(drives):
                y = content_y + 3 + i
                if y >= height - 2:
                    break

                mp = drive.get('mountpoint', '?')
                name = drive.get('name', '')
                size = drive.get('size', '')
                use_pct = drive.get('use_pct', '')

                if use_pct:
                    label = f"{mp} ({name}) - {size}, {use_pct} used"
                else:
                    label = f"{mp} ({name}) - {size}"

                if i == drive_idx:
                    stdscr.attron(curses.A_REVERSE)
                    stdscr.addstr(y, 4, f" {label} ".ljust(width - 8)[:width-8])
                    stdscr.attroff(curses.A_REVERSE)
                else:
                    stdscr.addstr(y, 4, f"  {label}")

            footer = " j/k:Select  Enter:Start  T:Theme  Backspace:Back  q:Quit "

        # Footer
        stdscr.attron(curses.A_REVERSE)
        stdscr.addstr(height - 1, 0, footer.center(width)[:width-1])
        stdscr.attroff(curses.A_REVERSE)

        stdscr.refresh()

        key = stdscr.getch()
        if key == ord('q') or key == 27:
            return None
        elif key == ord('j') or key == curses.KEY_DOWN:
            if selection_stage == 'mode':
                mode_idx = min(mode_idx + 1, len(modes) - 1)
            else:
                drive_idx = min(drive_idx + 1, len(drives) - 1)
        elif key == ord('k') or key == curses.KEY_UP:
            if selection_stage == 'mode':
                mode_idx = max(mode_idx - 1, 0)
            else:
                drive_idx = max(drive_idx - 1, 0)
        elif key == 10 or key == 13:  # Enter
            if selection_stage == 'mode':
                selected_mode = modes[mode_idx]['id']
                if selected_mode == 'monitor':
                    # System monitor doesn't need drive selection
                    return {'mode': 'monitor', 'path': '/'}
                else:
                    selection_stage = 'drive'
            else:
                drive = drives[drive_idx]
                return {
                    'mode': modes[mode_idx]['id'],
                    'path': drive.get('mountpoint', '/'),
                    'drive_size': drive.get('size', '?'),
                    'drive_name': drive.get('name', ''),
                    'drive_used': drive.get('used', ''),
                    'drive_pct': drive.get('use_pct', ''),
                }
        elif key == curses.KEY_BACKSPACE or key == 127 or key == 8:
            if selection_stage == 'drive':
                selection_stage = 'mode'
        elif key == ord('T') or key == ord('t'):
            cycle_theme()

# ============================================================================
# Main
# ============================================================================

def main():
    selection = None

    def run_app(stdscr):
        nonlocal selection

        while True:
            selection = show_welcome_screen(stdscr)
            if selection is None:
                return

            mode = selection.get('mode', 'cleaner')
            path = selection.get('path', '/')

            if mode == 'cleaner':
                scanner = DiskScanner(path)
                tui = DiskCleanerTUI(scanner, selection)
                tui.run(stdscr)
            elif mode == 'explorer':
                explorer = DiskExplorer(path)
                explorer.run(stdscr)
            elif mode == 'monitor':
                monitor = SystemMonitor()
                monitor.run(stdscr)

            # After exiting a mode, return to welcome screen (loop continues)

    try:
        curses.wrapper(run_app)
    except Exception as e:
        print(f"Error: {e}")
        return 1

    print("\nDone!")
    return 0

if __name__ == '__main__':
    sys.exit(main())
