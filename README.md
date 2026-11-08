# hlinkctl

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
hlinkctl/
├── hlinkctl                    # Main script
├── lib/                       # Shared libraries (git submodule)
│   ├── common.sh
│   └── prune.sh
├── libexec/hlinkctl/           # Command modules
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
│   ├── bash/hlinkctl.bash
│   └── fish/hlinkctl.fish
├── Makefile
└── README.md
```

## Installation

```bash
git clone --recurse-submodules git@github.com:adnanhd/hlinkctl.git
cd hlinkctl
make install
```

### Custom Install Location

```bash
make PREFIX=/usr/local install
```

### What Gets Installed

| Component | Default Location |
|-----------|------------------|
| Script (`hlinkctl`) | `~/.local/bin/` |
| Libraries (`lib/*.sh`) | `~/.local/lib/hlinkctl/` |
| Command modules (`libexec/`) | `~/.local/libexec/hlinkctl/` |
| Bash completions | `~/.local/share/bash-completion/completions/` |
| Fish completions | `~/.config/fish/completions/` |
| Zsh completions | `~/.local/share/zsh/site-functions/` |
| Manual pages | `~/.local/share/man/man1/`, `~/.local/share/man/man5/` |

### Manual Pages and Zsh Completion

`man hlinkctl` documents every command and option, and `man 5 hlinkctl.myrsyncbackup` the configuration file. man-db finds `~/.local/share/man` from `~/.local/bin` on `PATH`. Zsh has `/usr/local/share/zsh/site-functions` on its default `fpath`; for `~/.local`, add `fpath=(~/.local/share/zsh/site-functions $fpath)` before `compinit`.

The section-1 pages and the zsh completion are generated from the source by `scripts/gen-docs.py`, which reads the dispatcher, `libexec/` and `lib/` and never runs the tools; it also prints where the hand-written bash and fish completions disagree with the code. Rerun it after changing a command or an option:

```bash
python3 scripts/gen-docs.py
```

The prose of each page is in `man/<command>.1.in`; the section-5 pages are written by hand.

### Uninstall

```bash
make uninstall
```

## Usage

```bash
# Initialize a backup repository
hlinkctl init /path/to/your/project

# Create a snapshot
hlinkctl snapshot [--dry-run] [--force-full]

# Prune old snapshots
hlinkctl prune                 # Interactive mode
hlinkctl prune --last 3        # Remove newest 3
hlinkctl prune --first 3       # Remove oldest 3
hlinkctl prune --older 30      # Remove older than 30 days
hlinkctl prune --newer 7       # Remove newer than 7 days
hlinkctl prune --all           # Remove all

# Restore a snapshot into the repository root (where .myrsyncbackup is)
hlinkctl restore                           # Interactive selection
hlinkctl restore 2024-01-15_10:30:00       # Specific snapshot
hlinkctl restore --delete                  # Delete files not in snapshot (dangerous!)
hlinkctl restore --exclude=.git            # Exclude patterns

# Compare snapshots
hlinkctl diff                  # Press Enter for current state vs snapshot

# Other commands
hlinkctl check                 # Verify snapshot integrity
hlinkctl size                  # Show snapshot size
hlinkctl log                   # View backup logs
hlinkctl list                  # List all snapshots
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
