# snapshotctl

Keep numbered snapshots of a directory on a local disk with [rsync](https://rsync.samba.org/).

`snapshotctl` copies a directory into a new numbered snapshot, in which the files unchanged since the newest one are
hard links to it, so that each snapshot is complete and costs only what changed. It lists, compares, restores and
deletes the snapshots, and its systemd unit takes one each time the directory changes.

## Install

```sh
git clone --recurse-submodules <url> snapshotctl && cd snapshotctl
make install                            # into ~/.local
make install PREFIX=/usr DESTDIR=pkg    # into a package
```

`make install` puts the command in `PREFIX/bin`, its modules and `lib/common.sh` in `PREFIX/lib/snapshotctl`, the
bash, fish and zsh completions under `PREFIX/share`, the man pages `snapshotctl(1)` and `snapshotctl(5)`, and the
systemd user unit `snapshotctl-watch@.service` in `PREFIX/share/systemd/user`.

It needs bash, rsync and flock; `watch` also needs `inotifywait`, of inotify-tools. Run from the checkout,
`snapshotctl` uses `libexec/snapshotctl/` and `lib/` next to it. `lib` is the backuplib submodule.

## Usage

```sh
snapshotctl init                                 # make the current directory a backup source
snapshotctl create -m "before the upgrade"       # a new snapshot, with a comment
snapshotctl create --expires 30d                 # one that list --expired names after 30 days
snapshotctl status                               # the source, its storage, how many, how big
snapshotctl list --human-readable                # each snapshot: number, date, size, files, freed, comment
snapshotctl diff 4                               # the paths changed since snapshot 4
snapshotctl restore --to /tmp/old 4 notes.txt    # one file of snapshot 4, into /tmp/old
snapshotctl -C ~/notes check                     # the problems found in another source
```

Every command that writes takes `-n` and then only reports what it would do. `list` prints one tab-separated record
per snapshot, its number first, and `delete` reads the numbers back from stdin:

```sh
snapshotctl list --older 30 | snapshotctl delete -n       # what would go; drop -n to delete
snapshotctl list --except-last 10 | snapshotctl delete    # keep the newest 10
snapshotctl list --surplus | snapshotctl delete           # keep the newest KEEP
snapshotctl list --expired | snapshotctl delete           # the ones past their --expires date
```

## Commands

| Command | What it does |
| --- | --- |
| `init [-n] [PATH]` | Make PATH, or the current directory, a backup source: write its `.snapshotctl` and create its storage |
| `status [--human-readable]` | One record of the source here: source, storage, number of snapshots, number and date of the newest, bytes the storage takes |
| `watch` | Print a record each time changes that the ignore file leaves in settle: time, count, last path; writes nothing and runs until stopped |
| `create [-n] [-m TEXT] [--expires WHEN] [--force-full] [--if-changed] [--human-readable]` | Copy the source into a new snapshot and print its record |
| `list [FILTER...] [--human-readable]` | One record per snapshot, oldest first: number, date, size, files, the size deleting it frees, comment |
| `list --cached` | The number and date of each snapshot, from the cache, reading no snapshot |
| `list config` | The config, data, state and cache directories, `HUMAN_READABLE` and the source's keys, each with where it came from |
| `delete [-n] [ID...]` | Delete the snapshots named, or else those whose ids begin the lines on stdin |
| `restore [-n] [--to DIR] [--delete] [--exclude PAT] ID [PATH...]` | Copy a snapshot, or paths in it, back into the source, or into DIR |
| `diff ID [ID2]` | One record per path that differs from snapshot ID to ID2, or to the live source: the path, then `added`, `removed` or `modified` |
| `check` | One record per problem: an unreadable snapshot, broken symbolic links, what an interrupted create or delete left, a missing or broken `latest` |

`snapshotctl -h` lists every command and option in the layout of `systemctl --help`, `snapshotctl COMMAND -h` one
command's arguments and options, and `man snapshotctl` and `man 5 snapshotctl` have the details.

Without a command, `snapshotctl` prints the status of the source here, then the help. `-C DIR` runs in DIR, and
`initialise` is an alias of `init`. `-V` prints the version, the commit and its date, the commit ending in `-dirty`
when a tracked file differs; an installed copy prints what `make install` stamped into it.

## Snapshots

A snapshot's id is its number, 1, 2, 3 and so on, and a number is never given out again. A command also takes the
snapshot's directory name, `N_YYYY-MM-DD_HHMMSS`, as its id.

`create` copies into a hidden `data/.partial-*` directory first and hard-links the files unchanged since
`data/latest`, unless `--force-full`. It then snapshots the nearest backup source in a parent directory too.

With `--if-changed`, `create` makes no snapshot, and writes nothing, when no file was added, removed or changed in
size or time since the newest.

`--expires WHEN` takes `Nd`, N days from today, or a date `YYYY-MM-DD`; `list --expired` names the snapshot once
that date has passed. Without `--expires` a snapshot never expires.

The `list` filters select in this order: `--expired`, `--surplus`, `--older N` and `--newer N` (days), then
`--first N` and `--last N`, then `--except-last N`. `list --cached` reads the cache that every command reading the
storage keeps, and the completions offer its numbers.

`restore` copies what the snapshot holds, but no `.snapshotctl`. With `--delete` it also deletes what the snapshot
lacks, when the newest snapshot holds it unchanged, and never what the ignore patterns match.

## Ignore file

`.snapshotctlignore` beside `.snapshotctl` lists what `create` and `diff` leave out, one pattern a line, read as
`.gitignore` is read. A `!` line lets back in what an earlier line left out:

```sh
# .snapshotctlignore that keeps only the .org files
*
!*/
!*.org
```

Without the file, `.cache`, `tmp` and `__pycache__` are left out. `create` records the patterns with the snapshot,
for `restore --delete`; `restore` itself does not apply them.

## Snapshots on change

`snapshotctl-watch@NAME.service` snapshots the source whose `.snapshotctl` is in `$XDG_CONFIG_HOME/snapshotctl/NAME/`,
its `SOURCE_DIR` naming what to back up. It runs `create --if-changed` at its start and on each record of `watch`,
each time followed by `list --surplus | delete`.

```sh
systemctl --user enable --now snapshotctl-watch@notes
journalctl --user -u snapshotctl-watch@notes
```

The unit runs at the lowest CPU and disk priority, ends when a step fails, and starts again 30 seconds later.

## Storage

The storage of a source is `$RSYNC_BACKUP_ROOT/<name>/`, `<name>` being the source's path with its first `/` left out
and the others written `__`, as `srv__data__papers` for `/srv/data/papers`:

| Path | Holds |
| --- | --- |
| `data/N_YYYY-MM-DD_HHMMSS/` | Snapshot N |
| `data/latest` | A link to the newest snapshot |
| `sequence` | The last number given |
| `comments/`, `expires/` | The `-m` comment and the `--expires` date of each snapshot |
| `excludes/` | The patterns each `create` left out, for `restore --delete` |

Each writing command logs what it did to `<state directory>/<name>.log`, readable by you only. `list --cached`
prints `<cache directory>/<name>.tsv`, which the run that read the snapshots last writes, under the lock
`.<name>.tsv.lock` beside it.

## Runs at once

Runs may overlap, and give what the same runs give one after another. A run that has to wait for another
says `snapshotctl: waiting for PATH` on stderr. Creates take their numbers one at a time, under the lock of
`sequence`, which `create -n` reads shared. Under the same lock a create shows its snapshot, its comment,
expiry and excludes written before, and a delete hides one, each pointing `data/latest` at the newest.

A delete locks the directory of each snapshot it removes; `restore` and `diff` lock the snapshots they read,
shared, and `create` and `restore --delete` the newest, so that a snapshot is not removed while it is read. A
delete that waited for another of the same snapshot finds it gone and says `no such snapshot`, as it would
after that delete.

`list`, `status` and `check` read the snapshots under the shared lock of `sequence`, so that none shows or goes
meanwhile. The copy a create makes and the snapshot a delete removes stay locked while that run lasts: these
readers leave them out, `check` reporting only what an interrupted run left, and a file is then a snapshot's own
when no other directory of `data/` holds it.

`restore` writes its target alone, under a lock in the state directory named by the target's path, which
`create` takes shared for the source it reads, and `diff`, `create -n` and `restore -n` too once a run has made
it. Of two inits of one source at once, the second waits for the first and finds its `.snapshotctl`.

## Configuration

`init` writes `.snapshotctl` into the source, a bash file that every other command reads from the nearest directory
at or above the current one. `snapshotctl list config` prints the four directories and, in a source, its keys, each
with `env`, `xdg`, `default`, `source` or `unset`.

```sh
SOURCE_DIR=./
BACKUP_DIR=/srv/backup/rsync/srv__data__papers
KEEP=20
DEBOUNCE=10
HOLD_LOCK=/tmp/sync.lock
```

| Key | Effect |
| --- | --- |
| `SOURCE_DIR` | What `create` copies, `diff` compares and `restore` restores into, relative to the file; `init` sets `./` |
| `BACKUP_DIR` | The storage, `$RSYNC_BACKUP_ROOT/<name>` as `init` sets it |
| `KEEP` | `list --surplus` names all but the newest KEEP snapshots; unset, none |
| `DEBOUNCE` | `watch` prints its record DEBOUNCE seconds after the last change; unset or 0, one per change |
| `HOLD_LOCK` | `create` reads the source under a shared lock on this file, for a writer that locks it while it writes |

`RSYNC_BACKUP_ROOT` is taken from the environment, else from the file `config` in the config directory, else it is
the data directory. That file may also set `HUMAN_READABLE=false`, which keeps the sizes of `status`, `list` and
`create` in bytes on a terminal; by default a terminal shows them in IEC units, as `du -h` writes them, and
`--human-readable` shows them so in a pipe too. A line of `.snapshotctl` that sets any other variable, or a key other
than these two in `config`, ends the run with status 3 and names the nearest key.

| Directory | Variable | Default |
| --- | --- | --- |
| config | `SNAPSHOTCTL_CONFIG_DIR`, else `$XDG_CONFIG_HOME/snapshotctl` | `~/.config/snapshotctl` |
| data | `SNAPSHOTCTL_DATA_DIR`, else `$XDG_DATA_HOME/snapshotctl` | `~/.local/share/snapshotctl` |
| state | `SNAPSHOTCTL_STATE_DIR`, else `$XDG_STATE_HOME/snapshotctl` | `~/.local/state/snapshotctl` |
| cache | `SNAPSHOTCTL_CACHE_DIR`, else `$SDMR_CACHE_HOME/snapshotctl`, else `$XDG_CACHE_HOME/snapshotctl` | `~/.cache/snapshotctl` |

## Exit status

`0` on success, also when there was nothing to do. `1` on an error: no backup source, a refused restore, a partial
delete, or a problem `check` found other than broken links. An id that names no snapshot, or a path a snapshot
lacks, is named on stderr with the nearest one, the others still act, and the status is `1`.

`2` on a usage error, such as a misspelt command, option or `list` word, a missing value or id, or ids given and
piped in together; the message names the nearest spelling. `3` when a key of `.snapshotctl` or `config` is missing,
unknown or wrong.

Any other status is rsync's. In `create`, rsync's warnings 23 (files it could not read) and 24 (files that vanished)
keep the snapshot without those files, which rsync names, and the status is `0`.

## Development

```sh
make test                              # python3 -m pytest tests, with Hypothesis
make docs                              # write the man pages, site/snapshotctl/index.html and the completions
python3 scripts/gen-docs.py --check    # print where the docs and the code disagree, and write nothing
```

Every test runs with its own `HOME`, state, backup root and source tree under `$TMPDIR`. The tests check that
`delete` reads back what `list` prints, that `-n` writes nothing, that stdout carries records only, that numbers are
given once, and that the help and completions match the code.

`-h` comes from the `COMMANDS`, `OPTIONS` and `ARGUMENTS` tables of the dispatcher. `make docs` runs
`scripts/gen-docs.py`, which writes `man/snapshotctl.1` and the HTML page `site/snapshotctl/index.html` with pandoc
from the source and `docs/snapshotctl.rst`, which holds each command's text.

It writes `man/snapshotctl.5` from `docs/snapshotctl.5.rst`, and a pandoc warning ends the run. The zsh completion
and `docs/snapshotctl.5.rst` are written by hand.

The completions come from the tables too: the last field of an `ARGUMENTS` row names what the operand completes
from, the records of `list --cached` or directories.

## License

MIT.
