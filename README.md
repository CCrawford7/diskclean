# DiskClean

A fast, interactive TUI-based disk space analyzer, cleaner, and system monitor. Combines the functionality of **ncdu**, **BleachBit**, and **Stacer** in a single tool.

**Cross-platform** - works on Linux, macOS, and Windows.
**Zero dependencies** - uses only Python standard library (+ `windows-curses` on Windows).

![License](https://img.shields.io/badge/license-MIT-blue.svg)
![Python](https://img.shields.io/badge/python-3.8+-green.svg)
![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-lightgrey.svg)

## Three Powerful Modes

### 🧹 Disk Cleaner
Identifies 20+ categories of cleanup candidates including dev artifacts, browser data, and privacy-sensitive files.

### 📂 Disk Explorer (ncdu-like)
Navigate your filesystem interactively and see what's taking space. Drill down into directories, view sizes with visual bars.

### 📊 System Monitor (Stacer-like)
Monitor CPU, memory, disk usage, running processes, systemd services, and startup applications.

## Features

| Feature | Description |
|---------|-------------|
| **Smart Scanning** | Identifies 20+ categories of cleanup candidates |
| **Disk Explorer** | Navigate filesystem like ncdu with size visualization |
| **System Monitor** | CPU/memory/disk monitoring + process manager |
| **Privacy Cleaning** | Browser cache, cookies, history, command history |
| **Tree View** | Group candidates by directory for batch operations |
| **Interactive TUI** | Navigate, select, and delete with keyboard shortcuts |
| **Ignore List** | Permanently exclude paths you want to keep |
| **Safe by Default** | System-critical paths are protected automatically |
| **Omarchy Support** | Special protections for Omarchy Linux users |
| **No Root Required** | Scans what your user can access |

### Categories Scanned (Disk Cleaner)

**Development:**
- **Node Modules** - `node_modules` directories
- **Python Cache** - `__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`
- **Package Manager Caches** - npm, pnpm, yarn, pip, cargo, go, maven, gradle, composer, pacman
- **Build Artifacts** - `target/`, `dist/`, `build/`, `.next/`, `.nuxt/`, `.parcel-cache`
- **AI Tool Caches** - Claude, Gemini, Copilot, Ollama, Cursor, Codeium, Hugging Face, etc.

**System:**
- **BTRFS Snapshots** - Detects old snapshots holding "deleted" data (often the #1 space hog!)
- **System/User Cache** - `~/.cache/*` (safe directories only)
- **Log Files** - Large logs in `/var/log` and `~/.local/share`
- **Temporary Files** - `/tmp`, `/var/tmp`
- **Trash** - `~/.local/share/Trash`
- **Docker Resources** - Hints for `docker system prune`
- **Orphaned Packages** - Arch Linux orphaned packages
- **Thumbnails** - XDG and legacy thumbnail caches

**Privacy (BleachBit-like):**
- **Browser Cache** - Chrome, Firefox, Brave, Vivaldi, Opera, Edge
- **Browser History** - Browsing history databases
- **Browser Cookies** - Cookie databases
- **Browser Sessions** - Saved session data
- **Recent Documents** - Recently used file lists
- **Command History** - Bash, Zsh, Fish, Python REPL history

**Media:**
- **Large Media Files** - Video, audio, ISOs > 100MB

### BTRFS Snapshot Detection

If you're on BTRFS (like Omarchy), DiskClean automatically:
- Detects if root filesystem is BTRFS
- Lists all snapshots (`@home/.snapshots/*`, `@.broken`, etc.)
- Warns if BTRFS reports 0 bytes free (snapshots holding deleted data)
- Provides exact commands to clean up old snapshots

This was the #1 cause of "disk full" issues in real-world testing - deleted files don't free space until their snapshots are removed.

## Installation

### From PyPI (Recommended)

```bash
# Linux / macOS
pip install diskclean

# Or use pipx for isolated install
pipx install diskclean

# Windows (includes windows-curses)
pip install diskclean[windows]
```

### Quick Install from Source

**Linux / macOS:**
```bash
git clone https://github.com/yourusername/diskclean.git
cd diskclean

chmod +x disk_cleaner.py
mkdir -p ~/.local/bin
ln -sf "$(pwd)/disk_cleaner.py" ~/.local/bin/diskclean

# Add to PATH (if not already)
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc  # or ~/.zshrc
source ~/.bashrc
```

**Windows:**
```powershell
git clone https://github.com/yourusername/diskclean.git
cd diskclean

pip install windows-curses
python disk_cleaner.py
```

### Homebrew (macOS)

```bash
brew install diskclean  # coming soon
```

### Arch Linux / AUR

```bash
yay -S diskclean  # coming soon
```

## Usage

```bash
diskclean
```

### Keyboard Shortcuts

**Disk Cleaner:**
| Key | Action |
|-----|--------|
| `j` / `↓` | Move down |
| `k` / `↑` | Move up |
| `PgUp` / `PgDn` | Move 10 items |
| `Space` | Toggle selection (list) / Expand/collapse (tree) |
| `t` | Toggle tree view |
| `s` | Select items in tree mode |
| `d` | Delete all selected items |
| `D` | Delete current item |
| `i` | Ignore current item (persistent) |
| `I` | View/manage ignored paths |
| `f` / `F` | Cycle category filter forward/backward |
| `r` | Rescan filesystem |
| `o` | Show full path |
| `?` | Help |
| `q` | Quit to menu |

**Disk Explorer:**
| Key | Action |
|-----|--------|
| `j` / `k` | Navigate up/down |
| `Enter` / `l` | Enter directory |
| `h` / `-` | Go to parent |
| `g` | Go to root |
| `d` | Delete selected |
| `r` | Refresh |
| `q` | Quit to menu |

**System Monitor:**
| Key | Action |
|-----|--------|
| `1-4` | Switch tabs (Overview/Processes/Services/Startup) |
| `j` / `k` | Navigate |
| `K` | Kill process (Processes tab) |
| `s` | Cycle sort (Processes tab) |
| `r` | Refresh |
| `q` | Quit to menu |

### Ignore List

Press `i` on any item to add it to your ignore list. Ignored paths:
- Are saved to `~/.config/disk_cleaner/ignore.json`
- Persist across sessions
- Won't appear in future scans

Press `I` to view and manage ignored paths (press `x` to un-ignore).

## Comparison to Similar Tools

| Feature | DiskClean | ncdu | BleachBit | Stacer |
|---------|-----------|------|-----------|--------|
| **Interface** | TUI | TUI | GUI | GUI |
| **Dependencies** | None (stdlib) | C library | GTK | Qt |
| **Disk usage exploration** | ✅ Yes | ✅ Yes | No | No |
| **System monitoring** | ✅ Yes | No | No | ✅ Yes |
| **Process management** | ✅ Yes | No | No | ✅ Yes |
| **Privacy cleaning** | ✅ Yes | No | ✅ Yes | Partial |
| **Browser data cleaning** | ✅ Yes | No | ✅ Yes | Partial |
| **BTRFS snapshot detection** | ✅ Yes | No | No | No |
| **AI tool cache detection** | ✅ Yes | No | No | No |
| **Dev-focused categories** | ✅ Yes | No | Partial | Partial |
| **node_modules detection** | ✅ Yes | No | No | No |
| **Package cache detection** | ✅ Yes (11+) | No | Yes | Yes |
| **Build artifact detection** | ✅ Yes | No | No | No |
| **Tree view** | ✅ Yes | ✅ Yes | No | No |
| **Persistent ignore list** | ✅ Yes | No | No | No |
| **Category filtering** | ✅ Yes | No | Yes | Yes |
| **Batch selection** | ✅ Yes | No | No | Yes |
| **Cross-platform** | ✅ Linux/Mac/Win | Linux/Mac/Win | Linux/Win | Linux |
| **Price** | Free | Free | Free | Free |

### When to Use What

**DiskClean now covers all three use cases in one tool:**

- **🧹 Disk Cleaner mode** - Clean up dev artifacts, caches, browser data, privacy-sensitive files
- **📂 Disk Explorer mode** - Navigate and explore disk usage interactively (like ncdu)
- **📊 System Monitor mode** - Monitor CPU, memory, processes, services (like Stacer)

**Still prefer the alternatives?**
- **[ncdu](https://dev.yorhel.nl/ncdu)** - Cross-platform, more mature disk explorer
- **[BleachBit](https://www.bleachbit.org/)** - More privacy cleaning categories, GUI interface
- **[Stacer](https://github.com/oguzhaninan/Stacer)** - Polished GUI, more system monitoring features

## Packaging for Distribution

### PyPI (pip/pipx)

1. Create `pyproject.toml`:

```toml
[build-system]
requires = ["setuptools>=61.0"]
build-backend = "setuptools.build_meta"

[project]
name = "diskclean"
version = "1.0.0"
description = "Interactive TUI disk space analyzer and cleaner"
readme = "README.md"
license = {text = "MIT"}
requires-python = ">=3.8"
classifiers = [
    "Environment :: Console :: Curses",
    "Operating System :: POSIX :: Linux",
    "Topic :: System :: Systems Administration",
]

[project.scripts]
diskclean = "disk_cleaner:main"
```

2. Build and upload:

```bash
pip install build twine
python -m build
twine upload dist/*
```

### Arch Linux (AUR)

Create a `PKGBUILD`:

```bash
# Maintainer: Your Name <your@email.com>
pkgname=diskclean
pkgver=1.0.0
pkgrel=1
pkgdesc="Interactive TUI disk space analyzer and cleaner"
arch=('any')
url="https://github.com/yourusername/diskclean"
license=('MIT')
depends=('python>=3.8')
source=("$pkgname-$pkgver.tar.gz::$url/archive/v$pkgver.tar.gz")
sha256sums=('SKIP')

package() {
    cd "$srcdir/$pkgname-$pkgver"
    install -Dm755 disk_cleaner.py "$pkgdir/usr/bin/diskclean"
    install -Dm644 README.md "$pkgdir/usr/share/doc/$pkgname/README.md"
}
```

Submit to AUR:
```bash
makepkg --printsrcinfo > .SRCINFO
git clone ssh://aur@aur.archlinux.org/diskclean.git
# Copy PKGBUILD and .SRCINFO, commit and push
```

### Other Distributions

- **Debian/Ubuntu**: Create a `.deb` package with `dpkg-deb` or use `stdeb`
- **Fedora/RHEL**: Create an RPM with `rpmbuild`
- **Nix**: Add to nixpkgs or create a flake
- **Flatpak/Snap**: Possible but overkill for a CLI tool

## Configuration

Config file: `~/.config/disk_cleaner/ignore.json`

```json
{
  "ignored_paths": [
    "/home/user/important-project/node_modules",
    "/home/user/keep-this-cache"
  ],
  "ignored_patterns": []
}
```

## Safety

### Protected by Default

The following are **never** flagged for deletion:

- System directories (`/proc`, `/sys`, `/dev`, `/usr`, `/etc`, `/boot`)
- User config (`~/.config`)
- SSH keys (`~/.ssh`)
- GPG keys (`~/.gnupg`)
- Omarchy system files (`~/.local/share/omarchy`)

### Caution Items

Items marked `[CAUTION]` require manual intervention:

- **BTRFS Snapshots** - First find your root device, then mount and delete:
  ```bash
  # Find your BTRFS root device
  mount | grep " / "

  # Mount top-level (adjust device if different)
  sudo mount -o subvolid=5 /dev/mapper/root /mnt

  # List snapshots to review
  ls -la /mnt/@.broken/.snapshots/
  ls -la /mnt/@home/.snapshots/

  # Delete old ones
  sudo btrfs subvolume delete /mnt/@.broken/.snapshots/X/snapshot

  # Cleanup
  sudo umount /mnt
  ```
- `/var/cache/pacman/pkg` - Use `sudo pacman -Sc` instead
- `/var/log/journal` - Use `sudo journalctl --vacuum-size=100M`
- Docker resources - Use `docker system prune -a`

## Contributing

Contributions welcome! Areas of interest:

- [ ] Additional package manager cache detection
- [ ] Duplicate file detection
- [ ] Export report to file
- [ ] Color themes
- [ ] Remote server scanning (SSH)

## License

MIT License - See [LICENSE](LICENSE) for details.

## Origin Story

This tool was born from a real crisis: a 110GB drive filled to 0 bytes free, crashing Hyprland, browsers, and terminal apps. After multiple rounds of cache cleaning that barely helped, the culprit was discovered: **BTRFS snapshots**.

20 snapshots were silently holding onto gigabytes of "deleted" data. Cache cleaning freed ~12GB, but deleting old snapshots freed the rest. No other disk cleaner detected this.

DiskClean was built to catch this exact scenario - and all the other dev-specific space hogs that accumulate on a developer's Linux workstation.

## Credits

Built for the Linux community. Special thanks to:
- [ncdu](https://dev.yorhel.nl/ncdu) for TUI inspiration
- [Omarchy](https://omarchy.com) for the Arch Linux distribution

---

**Found this useful?** Star the repo and share with fellow developers!
