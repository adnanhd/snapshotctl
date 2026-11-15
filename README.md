# snapshotctl

Numbered snapshots of a directory with [rsync](https://rsync.samba.org/), on a local disk: files unchanged since the newest snapshot are hard links to it, so each snapshot is complete and costs only what changed.

## Install

```bash
git clone --recurse-submodules git@github.com:adnanhd/snapshotctl.git
cd snapshotctl
make install        # into ~/.local; PREFIX=/usr DESTDIR=pkg for a package
make test           # pytest and Hypothesis, in scratch directories
```

`make install` puts the command, its modules, bash, fish and zsh completions and the manual pages under `PREFIX`; `make list-old` names what the old hlinkctl install left.

## Examples

```bash
snapshotctl init && snapshotctl create                # back up the current directory
snapshotctl status                                    # where it goes, how many, how big
snapshotctl diff 4                                    # what changed since snapshot 4
snapshotctl restore --to /tmp/old 4 notes.txt         # one file from snapshot 4
snapshotctl list --older 30 | snapshotctl delete -n   # what would go; drop -n to delete
```

`snapshotctl --help` fits one screen, `snapshotctl <command> --help` covers one command, and `man snapshotctl` and `man 5 snapshotctl.myrsyncbackup` cover the rest.

## License

MIT.
