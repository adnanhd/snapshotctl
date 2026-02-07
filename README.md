# snapctl

A command-line tool for managing incremental backups using [rsync](https://rsync.samba.org/) with hard-link-based snapshots.

## Features

- Initialize a backup repository (creates a `.myrsyncbackup` file)
- Take incremental snapshot backups using rsync with hard-linking
- Prune snapshots (interactive or option-based: `--last`, `--first`, `--older`, `--newer`, `--all`)
- Restore snapshots with optional `--delete` and `--exclude` flags
- Compare snapshots (diff) including live state comparison
- Check snapshot integrity (broken symlinks, readability)
- View logs and list snapshots

## Repository Structure

```
snapctl/
├── snapctl                    # Main script
├── lib/                       # Shared libraries (git submodule)
│   ├── common.sh
│   └── prune.sh
├── libexec/snapctl/           # Command modules
│   ├── init.sh
│   ├── snapshot.sh
│   ├── prune.sh
│   ├── restore.sh
│   ├── check.sh
│   ├── diff.sh
│   ├── size.sh
│   ├── log.sh
│   └── list.sh
├── completions/
│   ├── bash/snapctl.bash
│   └── fish/snapctl.fish
├── Makefile
└── README.md
```

## Installation

```bash
git clone --recurse-submodules <repo-url>
cd snapctl
make install
```

### Custom Install Location

```bash
make PREFIX=/usr/local install
```

### What Gets Installed

| Component | Default Location |
|-----------|------------------|
| Script (`snapctl`) | `~/.local/bin/` |
| Libraries (`lib/*.sh`) | `~/.local/lib/snapctl/` |
| Command modules (`libexec/`) | `~/.local/libexec/snapctl/` |
| Bash completions | `~/.local/share/bash-completion/completions/` |
| Fish completions | `~/.config/fish/completions/` |

### Uninstall

```bash
make uninstall
```

## Usage

```bash
# Initialize a backup repository
snapctl init /path/to/your/project

# Create a snapshot
snapctl snapshot [--dry-run] [--force-full]

# Prune old snapshots
snapctl prune                 # Interactive mode
snapctl prune --last 3        # Remove newest 3
snapctl prune --first 3       # Remove oldest 3
snapctl prune --older 30      # Remove older than 30 days
snapctl prune --newer 7       # Remove newer than 7 days
snapctl prune --all           # Remove all

# Restore a snapshot
snapctl restore                           # Interactive selection
snapctl restore 2024-01-15_10:30:00       # Specific snapshot
snapctl restore --delete                  # Delete files not in snapshot (dangerous!)
snapctl restore --exclude=.git            # Exclude patterns

# Compare snapshots
snapctl diff                  # Press Enter for current state vs snapshot

# Other commands
snapctl check                 # Verify snapshot integrity
snapctl size                  # Show snapshot size
snapctl log                   # View backup logs
snapctl list                  # List all snapshots
```

## Configuration

Configuration is stored in `.myrsyncbackup` in your project root:

```bash
SOURCE_DIR="./"
BACKUP_DIR="/path/to/rsync/backups"
# Optional: EXCLUDES=(".cache" "node_modules" "*.log")
```

### Default Excludes

By default, the following are excluded:
- `.cache`
- `tmp`
- `__pycache__`

Override by defining an `EXCLUDES` array in your config file.

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `RSYNC_BACKUP_ROOT` | `~/.rsync_backups` | Root directory for rsync snapshots |

## License

This project is licensed under the [MIT License](LICENSE).
