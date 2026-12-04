# snapshotctl

Numbered snapshots of a directory with [rsync](https://rsync.samba.org/), on a local disk: files unchanged since the newest snapshot are hard links to it, so each snapshot is complete and costs only what changed. The shared shell code is the `lib` submodule, [backuplib](https://github.com/adnanhd/backuplib).

## Install

```bash
git clone --recurse-submodules git@github.com:adnanhd/snapshotctl.git
cd snapshotctl
make install        # into ~/.local; PREFIX=/usr DESTDIR=pkg for a package
make test           # pytest and Hypothesis, in scratch directories
```

`make install` puts the command in `PREFIX/bin`, its modules and `lib/common.sh` in `PREFIX/lib/snapshotctl`, the bash, fish and zsh completions under `PREFIX/share` and the manual pages `snapshotctl(1)` and `snapshotctl(5)`. Run from the checkout, `snapshotctl` uses `libexec/snapshotctl/` and `lib/` next to it.

## Commands

```
snapshotctl [-C <dir>] <command> [<options>]

init [-n] [<path>]
create [-n] [-m <text>] [--force-full] [--if-changed]
status
list [--human-readable] [--older N] [--newer N] [--first N] [--last N] [--except-last N]
delete [-n] [<id>...]
restore [-n] [--to <dir>] [--delete] [--exclude <pat>] <id> [<path>...]
diff <id> [<id2>]
check
```

`initialise` is an alias of `init`. Snapshots are numbered and a number is never given out again. `list` prints one tab-separated record per snapshot (number, date, size, files, the size deleting it frees, comment), and `delete` takes ids as arguments or reads them from stdin. `create` copies into a hidden `data/.partial-*` directory first, hard-links unchanged files to `data/latest` unless `--force-full`, and then also snapshots the nearest source in a parent directory; with `--if-changed` it makes no snapshot, and writes nothing, when no file was added, removed or changed in size or time since the newest. `list --except-last N | delete` keeps the newest N snapshots. `check` prints one record per problem found. Without a command, `snapshotctl` prints the status of the source here and the help. `-n` reports and writes nothing.

## Configuration

`init` writes `.snapshotctl` into the source, a bash file the other commands source from the nearest directory at or above the current one: `SOURCE_DIR` and `BACKUP_DIR`, which is `$RSYNC_BACKUP_ROOT/<path as a name>` and holds the snapshots in `data/`. `RSYNC_BACKUP_ROOT` defaults to the value the file `config` in the config directory sets, else to the data directory. The config, data and state directories are `SNAPSHOTCTL_CONFIG_DIR`, `SNAPSHOTCTL_DATA_DIR` and `SNAPSHOTCTL_STATE_DIR`, else `$XDG_CONFIG_HOME/snapshotctl`, `$XDG_DATA_HOME/snapshotctl` and `$XDG_STATE_HOME/snapshotctl`, else `~/.config/snapshotctl`, `~/.local/share/snapshotctl` and `~/.local/state/snapshotctl`; `snapshotctl list config` prints each with `env`, `xdg` or `default`.

`.snapshotctlignore` beside it lists what `create` and `diff` leave out, one gitignore-style pattern a line, a `!` line letting back in what an earlier line left out (`*`, `!*/`, `!*.org` keep only the `.org` files); without it `.cache`, `tmp` and `__pycache__` are left out. `restore --delete` deletes nothing these patterns match. Logs go to the state directory.

## Examples

```bash
snapshotctl init && snapshotctl create                # back up the current directory
snapshotctl status                                    # where it goes, how many, how big
snapshotctl diff 4                                    # what changed since snapshot 4
snapshotctl restore --to /tmp/old 4 notes.txt         # one file from snapshot 4
snapshotctl list --older 30 | snapshotctl delete -n   # what would go; drop -n to delete
```

`snapshotctl --help` fits one screen, `snapshotctl <command> --help` covers one command, and `man snapshotctl` and `man 5 snapshotctl` cover the rest. `scripts/gen-docs.py` writes `man/snapshotctl.1` from the source and `man/snapshotctl.1.in`; the completions and `man/snapshotctl.5` are written by hand.

## Tests

`make test` runs `python3 -m pytest tests`: every run gets its own `HOME`, state, backup root and source tree under `$TMPDIR`. The tests check that `delete` reads back what `list` prints, that `-n` writes nothing, that stdout carries records only, that numbers are given once, and that the help and completions match the code.

## On this machine

The checkout is `~/src/misc/backup/snapshotctl`, installed with `make install` into `~/.local`. The user units `org-snapshot.service` and `org-snapshot.timer` run it every 30 seconds on `~/org/mode.d`: the configuration is `~/.config/snapshotctl/org-mode.d/` (`SOURCE_DIR=~/org/mode.d`, an ignore file that keeps the `.org` files out of dot directories), the snapshots are in `~/.rsync_backups/home__adhd__org__mode.d/`, `create --if-changed` runs under a shared `flock` on `/tmp/org-sync-pulled.lock`, and `list --except-last 20 | delete` keeps 20. `~/.config/snapshotctl/config` sets `RSYNC_BACKUP_ROOT=/data/backup/rsync`, the root `init` uses for a new source.

## License

MIT.
