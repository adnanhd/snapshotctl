# snapshotctl

Incremental snapshots of a directory tree with [rsync](https://rsync.samba.org/): files unchanged since the latest snapshot are hard links to it.

## Commands

| Command | Does |
|---------|------|
| `init [-n] [<path>]` | Make a directory a backup source: write its `.myrsyncbackup`, create its storage. `initialise` is an alias. |
| `create [-n] [--force-full]` | Copy the source into a new snapshot and print its record. |
| `status` | Print one record of the source here: source, storage, number of snapshots, number and date of the newest, size of the storage. |
| `list [--older N] [--newer N] [--first N] [--last N]` | Print one record per snapshot, oldest first: `number<TAB>date<TAB>size`. |
| `delete [-n] [<id>...]` | Delete the snapshots named as arguments, or else those whose ids begin the lines on standard input. |
| `restore [-n] [--to <dir>] [--delete] [--exclude <pat>] <id> [<path>...]` | Copy a snapshot, or paths in it, back into the source or `<dir>`; `--delete` removes only what the newest snapshot holds unchanged, and never an excluded path. |
| `diff <id> [<id2>]` | Print one record per changed path, `path<TAB>added\|removed\|modified`, from `<id>` to `<id2>` or to the live source. |
| `check` | Print one record per problem found in the snapshots. |

`snapshotctl -C <dir> <command>` runs as if started in `<dir>`. `snapshotctl` alone prints `status` and the help, one screen; `snapshotctl <command> --help` prints the help of one command.

A snapshot's id is its number: 1, 2, 3 and so on per repository, never given twice, also after a delete. It is part of the snapshot's directory name, `data/<N>_<YYYY-MM-DD_HHMMSS>`, and a command takes that full name too. Snapshots named by earlier versions, `YYYY-MM-DD_HH:MM:SS`, get numbers in time order the first time `create` or `delete` runs, which renames them and says so; with `-n` they only report it.

Selecting and acting are separate: `list` prints records, `delete` reads them, or takes numbers as arguments.

```bash
snapshotctl init && snapshotctl create
snapshotctl list --older 30 | snapshotctl delete -n   # what would go
snapshotctl list --older 30 | snapshotctl delete
snapshotctl delete 4
snapshotctl restore --to /tmp/old "$(snapshotctl list --last 1 | cut -f1)" notes.txt
```

Standard output carries records only, one per line, tab-separated, id first; messages and summaries go to standard error, and an empty answer prints nothing. Every command that writes takes `-n`, which reports what it would do and writes nothing. A write's log goes to `${XDG_STATE_HOME:-~/.local/state}/snapshotctl/<repository>.log`. Snapshots stay on a local filesystem; for a repository on another host, see archivectl.

`create` keeps a snapshot that misses files rsync could not read or that vanished (rsync status 23 or 24): rsync names them on standard error and in the log, and `create` ends with status 0. Only an rsync error discards the copy. `restore` brings back everything a snapshot holds; `restore --delete` deletes nothing excluded, then or now, nor anything in an excluded directory, and nothing the newest snapshot does not hold unchanged. A file rsync failed to read part way is left out, never kept zero-filled.

A path in a record writes a backslash, tab or newline as `\\`, `\t` or `\n`.

`man snapshotctl` documents every command and option, and `man 5 snapshotctl.myrsyncbackup` the configuration file.

## Configuration

`.myrsyncbackup` in the backed-up directory, written by `init`:

```bash
SOURCE_DIR="./"
BACKUP_DIR="/path/to/rsync/backups"
# Optional: EXCLUDES=(".cache" "node_modules" "*.log")
```

Without `EXCLUDES`, `.cache`, `tmp` and `__pycache__` are left out. `init` puts the storage under `RSYNC_BACKUP_ROOT`: by default `/data/backup/rsync` when `/data` is a mount point, else `~/.rsync_backups`. The storage directory is named after the source's path, the leading `/` dropped and every other `/` written `__`: `/home/adhd/test` is stored in `home__adhd__test`. `%`, a newline, and an `_` at either end of a part of the path or next to another `_` are written `%25`, `%0A` and `%5F`, so that no two sources share a name; a name over 199 bytes is cut to 135 bytes, `~` and the SHA-256 of the path. Storage under the name earlier versions gave, the path with `/` written `%2F`, is found and used as it is.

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

The section-1 page is generated from the source by `scripts/gen-docs.py`, which reads the dispatcher, `libexec/` and `lib/` and never runs the tool; rerun it after changing a command or an option. The prose of the page is in `man/snapshotctl.1.in`; the section-5 page is written by hand. The bash, fish and zsh completions are written by hand: they complete commands and options, directories only after `init`, `-C` and `--to`, nothing after an option that takes a number or a pattern and none after a command that takes no argument, the numbers `snapshotctl list` prints after `restore`, `diff` and `delete`, with their dates in fish and zsh, and after `restore`'s number the paths in that snapshot. `scripts/gen-docs.py --check` checks the bash and fish ones against the code.

## Tests

```bash
make test
```

runs the pytest and Hypothesis suite in `tests/`: every run gets a scratch HOME, state directory, backup root and source tree under `$TMPDIR`. It checks that `delete` reads back unchanged what `list` prints, that `-n` writes nothing for every write command and option, that `delete` with no input does nothing, and that `list` prints records only.

## License

This project is licensed under the MIT License.
