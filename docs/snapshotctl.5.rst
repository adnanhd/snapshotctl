:title: SNAPSHOTCTL
:section: 5
:date: 2026-12-04
:footer: snapshotctl
:header: File Formats

.. The source of man/snapshotctl.5, written by hand from lib/common.sh (require_config, check_keys,
   build_exclude_params) and libexec/snapshotctl/*.sh; keep it in step with them.

NAME
====

.snapshotctl, .snapshotctlignore, snapshotctl-watch\@.service - backup source configuration, ignore file and watch
unit for snapshotctl

SYNOPSIS
========

| *<directory>/.snapshotctl*
| *<directory>/.snapshotctlignore*
| *snapshotctl-watch\@<name>.service*

DESCRIPTION
===========

**snapshotctl init** writes *.snapshotctl* into the directory it is to back up. Every other command of
**snapshotctl**\ (1) finds the nearest one in the current directory or its parents, changes into the directory that
holds it, and reads it with the shell's **source** builtin: the file is a bash script, run with the user's rights. A
line that sets a variable other than the ones below ends the command with status 3 and names the nearest of them.

These variables are read:

**BACKUP_DIR**
   Where the snapshots are kept, in *data/*. Required by every command but **init**, which sets it to
   *$RSYNC_BACKUP_ROOT/<name>*.

**SOURCE_DIR**
   What **create** copies, **diff** compares and **restore** restores into, relative to the directory of the file.
   Required by those three; **init** sets it to **./**.

**KEEP**
   How many of the newest snapshots **list --surplus** leaves out, a whole number from 1; unset, it keeps them all.

**DEBOUNCE**
   The seconds without a change after which **watch** prints its record; unset or 0, it prints one per change.

**HOLD_LOCK**
   A file, relative to the directory of this one, that **create** takes a shared lock on, waiting for it, while it
   reads the source, so that it never copies files a writer holding the lock alone has half written; the file is
   made if missing; unset, no lock is taken.

When no directory at or above the current one holds the file, the command ends with status 1; a file that leaves a
required variable empty, or gives one of the last three a value it cannot take, ends it with status 3. **init**
writes every value quoted for the shell (**printf %q**), so that a **$**, a backquote or a space in a path stays part
of it.

IGNORE FILE
===========

*.snapshotctlignore* beside *.snapshotctl* lists what **create** and **diff** leave out, one pattern a line, read as
**gitignore**\ (5) reads it: a blank line or one starting with **#** is skipped; a name with no **/** matches at any
depth; a pattern with a **/** at the start or inside matches from the source's top; a line starting with **!** lets
back in what an earlier line left out, though not from a directory left out, and with such a line a directory that
holds nothing let back in is left out too.

Without the file the patterns are **.cache**, **tmp** and
**\_\_pycache\_\_**. **create** records them with the snapshot, and **restore --delete** deletes nothing they match,
today's or the recorded ones, nor anything in a directory they match; a **!** line does not narrow this.

**restore** itself does not apply them, but brings back what the snapshot holds and leaves both files as they are.

WATCH UNIT
==========

The systemd user unit *snapshotctl-watch\@<name>.service* snapshots the source whose *.snapshotctl* is in
*$XDG_CONFIG_HOME/snapshotctl/<name>/*, with **create --if-changed** at its start and on each record **watch**
prints, each time followed by **list --surplus \| delete**. It runs at the lowest CPU and disk priority, ends when a
step fails, and starts again 30 seconds later.

::

   systemctl --user enable --now snapshotctl-watch@notes
   journalctl --user -u snapshotctl-watch@notes

EXAMPLES
========

::

   # Backup repository configuration for /srv/data/papers
   SOURCE_DIR=./
   BACKUP_DIR=/srv/backup/rsync/srv__data__papers
   KEEP=20
   DEBOUNCE=10
   HOLD_LOCK=/tmp/sync.lock

::

   # .snapshotctlignore
   .cache
   node_modules
   *.log
   /build/

::

   # .snapshotctlignore that keeps the .org files out of dot directories
   *
   !*/
   !*.org
   .*

SEE ALSO
========

**snapshotctl**\ (1), **rsync**\ (1)
