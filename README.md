# snapshotctl

Numbered snapshots of a directory with [rsync](https://rsync.samba.org/), on a local disk: files unchanged since the newest snapshot are hard links to it, so each snapshot is complete and costs only what changed. The shared shell code is the `lib` submodule, backuplib.

## Install

```bash
git clone --recurse-submodules <repository url> snapshotctl
cd snapshotctl
make install        # into ~/.local; PREFIX=/usr DESTDIR=pkg for a package
make test           # pytest and Hypothesis, in scratch directories
```

`make install` puts the command in `PREFIX/bin`, its modules and `lib/common.sh` in `PREFIX/lib/snapshotctl`, the bash, fish and zsh completions under `PREFIX/share`, the manual pages `snapshotctl(1)` and `snapshotctl(5)`, and the systemd user unit `snapshotctl-watch@.service` in `PREFIX/share/systemd/user`. Run from the checkout, `snapshotctl` uses `libexec/snapshotctl/` and `lib/` next to it.

## Commands

```
snapshotctl [-C <dir>] <command> [<options>]

init [-n] [<path>]
create [-n] [-m <text>] [--force-full] [--if-changed]
status
watch
list [--human-readable] [--expired] [--surplus] [--older N] [--newer N] [--first N] [--last N] [--except-last N] [--cached]
delete [-n] [<id>...]
restore [-n] [--to <dir>] [--delete] [--exclude <pat>] <id> [<path>...]
diff <id> [<id2>]
check
```

`initialise` is an alias of `init`. Snapshots are numbered and a number is never given out again. `list` prints one tab-separated record per snapshot (number, date, size, files, the size deleting it frees, comment), and `delete` takes ids as arguments or reads them from stdin. `create` copies into a hidden `data/.partial-*` directory first, hard-links unchanged files to `data/latest` unless `--force-full`, and then also snapshots the nearest source in a parent directory; with `--if-changed` it makes no snapshot, and writes nothing, when no file was added, removed or changed in size or time since the newest. `list --except-last N | delete` keeps the newest N snapshots, and `list --surplus | delete` the newest `KEEP`. `watch` waits for changes to the source, the ones the ignore file leaves out aside, and prints one record each time they settle, `DEBOUNCE` seconds after the last; it writes nothing. `check` prints one record per problem found. Without a command, `snapshotctl` prints the status of the source here and the help. `-n` reports and writes nothing. `-V` prints the version, the commit and its date, the commit ending in `-dirty` when a tracked file differs; an installed copy prints what `make install` stamped into it.

A misspelt command, option or `list` word ends the run with status 2 and names the nearest spelling. An id that names no snapshot, or a path a snapshot lacks, is said on stderr with the nearest snapshot or path, the others still act, and the status is 1. `list --cached` prints the number and date of each snapshot from the cache that every command reading the storage keeps, and reads no snapshot; the completions offer these numbers.

## Configuration

`init` writes `.snapshotctl` into the source, a bash file the other commands source from the nearest directory at or above the current one: `SOURCE_DIR` and `BACKUP_DIR`, which is `$RSYNC_BACKUP_ROOT/<path as a name>` and holds the snapshots in `data/`. `RSYNC_BACKUP_ROOT` defaults to the value the file `config` in the config directory sets, else to the data directory. The config, data, state and cache directories are `SNAPSHOTCTL_CONFIG_DIR`, `SNAPSHOTCTL_DATA_DIR`, `SNAPSHOTCTL_STATE_DIR` and `SNAPSHOTCTL_CACHE_DIR`, else `$XDG_CONFIG_HOME/snapshotctl`, `$XDG_DATA_HOME/snapshotctl`, `$XDG_STATE_HOME/snapshotctl` and `$XDG_CACHE_HOME/snapshotctl`, else `~/.config/snapshotctl`, `~/.local/share/snapshotctl`, `~/.local/state/snapshotctl` and `~/.cache/snapshotctl`; `snapshotctl list config` prints each with `env`, `xdg` or `default`. A line of `.snapshotctl` that sets any other variable than the keys named here, or a key other than `RSYNC_BACKUP_ROOT` in `config`, ends the run with status 3 and names the nearest key.

`KEEP`, `DEBOUNCE` and `HOLD_LOCK` there turn on a feature each: `list --surplus` names all but the newest `KEEP` snapshots, `watch` waits `DEBOUNCE` seconds for changes to settle, and `create` reads the source under a shared lock on the file `HOLD_LOCK`, for a writer that locks it while it writes. Unset, none of them does anything; `list config` prints them in a source.

`.snapshotctlignore` beside it lists what `create` and `diff` leave out, one gitignore-style pattern a line, a `!` line letting back in what an earlier line left out (`*`, `!*/`, `!*.org` keep only the `.org` files); without it `.cache`, `tmp` and `__pycache__` are left out. `restore --delete` deletes nothing these patterns match. Logs go to the state directory.

## Snapshots on change

`snapshotctl-watch@NAME.service` watches the source `$XDG_CONFIG_HOME/snapshotctl/NAME`, a directory holding a `.snapshotctl` whose `SOURCE_DIR` names what to back up. It makes a snapshot at its start and on each record of `watch`, with `create --if-changed`, then runs `list --surplus | delete`:

```bash
systemctl --user enable --now snapshotctl-watch@notes
journalctl --user -u snapshotctl-watch@notes
```

## Examples

```bash
snapshotctl init && snapshotctl create                # back up the current directory
snapshotctl status                                    # where it goes, how many, how big
snapshotctl diff 4                                    # what changed since snapshot 4
snapshotctl restore --to /tmp/old 4 notes.txt         # one file from snapshot 4
snapshotctl list --older 30 | snapshotctl delete -n   # what would go; drop -n to delete
```

`snapshotctl --help` lists every command and option in the layout of `systemctl --help`, `snapshotctl <command> --help` lists one command's arguments and options in the same layout, and `man snapshotctl` and `man 5 snapshotctl` cover the rest. Both helps come from the `COMMANDS`, `OPTIONS` and `ARGUMENTS` tables of the dispatcher. `make docs` runs `scripts/gen-docs.py`, which writes `man/snapshotctl.1` and the HTML page `site/snapshotctl/index.html` with pandoc from the source and `docs/snapshotctl.rst`, which holds each command's text, `man/snapshotctl.5` from `docs/snapshotctl.5.rst`, and the bash and fish completions from the tables, where the last field of an `ARGUMENTS` row names what the operand completes from: the records of `list --cached`, or directories; the zsh completion and `docs/snapshotctl.5.rst` are written by hand.

## Tests

`make test` runs `python3 -m pytest tests`: every run gets its own `HOME`, state, backup root and source tree under `$TMPDIR`. The tests check that `delete` reads back what `list` prints, that `-n` writes nothing, that stdout carries records only, that numbers are given once, and that the help and completions match the code.

## License

MIT.
