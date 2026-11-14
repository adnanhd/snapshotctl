# snapshotctl

Incremental snapshots of a directory tree with [rsync](https://rsync.samba.org/): files unchanged since the latest snapshot are hard links to it.

## Commands

| Command | Does |
|---------|------|
| `initialise [-n] [<path>]` | Make a directory a backup source: write its `.myrsyncbackup`, create its storage. `init` is an alias. |
| `create [-n] [--force-full]` | Copy the source into a new snapshot and print its record. |
| `list [--older N] [--newer N] [--first N] [--last N]` | Print one record per snapshot, oldest first: `id<TAB>date<TAB>size`. |
| `delete [-n]` | Delete the snapshots whose ids begin the lines on standard input. |
| `restore [-n] [--to <dir>] [--delete] [--exclude <pat>] <id> [<path>...]` | Copy a snapshot, or paths in it, back into the source or `<dir>`; `--delete` removes only what the newest snapshot holds unchanged, and never an excluded path. |
| `diff <id> [<id2>]` | Print one record per changed path, `path<TAB>added\|removed\|modified`, from `<id>` to `<id2>` or to the live source. |
| `check` | Print one record per problem found in the snapshots. |

Selecting and acting are separate: `list` prints records, `delete` reads them.

```bash
snapshotctl list --older 30 | snapshotctl delete -n   # what would go
snapshotctl list --older 30 | snapshotctl delete
snapshotctl restore --to /tmp/old "$(snapshotctl list --last 1 | cut -f1)" notes.txt
```

Standard output carries records only, one per line, tab-separated, id first; messages and summaries go to standard error, and an empty answer prints nothing. Every command that writes takes `-n`, which reports what it would do and writes nothing. A write's log goes to `${XDG_STATE_HOME:-~/.local/state}/snapshotctl/<repository>.log`.

`create` keeps a snapshot that misses files rsync could not read or that vanished (rsync status 23 or 24): rsync names them on standard error and in the log, and `create` ends with status 0. Only an rsync error discards the copy. `restore` brings back everything a snapshot holds; `restore --delete` deletes nothing excluded, then or now, nor anything in an excluded directory, and nothing the newest snapshot does not hold unchanged. A file rsync failed to read part way is left out, never kept zero-filled.

A path in a record writes a backslash, tab or newline as `\\`, `\t` or `\n`.

`man snapshotctl` documents every command and option, and `man 5 snapshotctl.myrsyncbackup` the configuration file.

## Configuration

`.myrsyncbackup` in the backed-up directory, written by `initialise`:

```bash
SOURCE_DIR="./"
BACKUP_DIR="/path/to/rsync/backups"
# Optional: EXCLUDES=(".cache" "node_modules" "*.log")
```

Without `EXCLUDES`, `.cache`, `tmp` and `__pycache__` are left out. `initialise` puts the storage under `RSYNC_BACKUP_ROOT` (default `~/.rsync_backups`).

## Installation

```bash
git clone --recurse-submodules git@github.com:adnanhd/snapshotctl.git
cd snapshotctl
make install                  # PREFIX=~/.local by default
make PREFIX=/usr DESTDIR=pkg install
make uninstall
make list-old                 # the files the old hlinkctl install left, one per line
make uninstall-old            # remove them
```

| Component | Installed to |
|-----------|--------------|
| `snapshotctl` | `PREFIX/bin/` |
| command modules and `lib/common.sh` | `PREFIX/lib/snapshotctl/` |
| completions | `PREFIX/share/bash-completion/completions/`, `PREFIX/share/fish/vendor_completions.d/`, `PREFIX/share/zsh/site-functions/` |
| manual pages | `PREFIX/share/man/man1/`, `PREFIX/share/man/man5/` |

`make install` writes `LIBDIR` into the installed script, so `BINDIR` and `LIBDIR` can be set apart; a copy that `make install` did not write finds its modules in the source tree (`libexec/snapshotctl/`, `lib/`) or under `PREFIX/lib/snapshotctl/`. `lib/` is the submodule [backuplib](https://github.com/adnanhd/backuplib).

The section-1 page and the three completions are generated from the source by `scripts/gen-docs.py`, which reads the dispatcher, `libexec/` and `lib/` and never runs the tool; rerun it after changing a command or an option. The prose of the page is in `man/snapshotctl.1.in`; the section-5 page is written by hand.

## Tests

```bash
make test
```

runs the pytest and Hypothesis suite in `tests/`: every run gets a scratch HOME, state directory, backup root and source tree under `$TMPDIR`. It checks that `delete` reads back unchanged what `list` prints, that `-n` writes nothing for every write command and option, that `delete` with no input does nothing, and that `list` prints records only.

## License

This project is licensed under the MIT License.
