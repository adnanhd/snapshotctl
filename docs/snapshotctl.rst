:title: SNAPSHOTCTL
:section: 1
:date: 2026-12-04
:footer: snapshotctl
:header: User Commands

.. The source of man/snapshotctl.1 and site/snapshotctl/index.html: scripts/gen-docs.py fills in the marked parts
   from the dispatcher, libexec/snapshotctl/*.sh and lib/*.sh, reading them only.

NAME
====

snapshotctl - numbered rsync snapshots of a directory, unchanged files hard-linked

SYNOPSIS
========

.. SYNOPSIS: make docs puts it here from the dispatcher

DESCRIPTION
===========

**snapshotctl** keeps numbered snapshots of a directory on a local disk. **init** makes the directory a backup
source; **create** copies it into a new snapshot; **list**, **diff** and **restore** show what the snapshots hold and bring it back; **delete** removes the
snapshots you name; and **watch** prints a record each time the source's files have changed, for the unit of
**snapshotctl**\ (5). A snapshot's id is its number, 1, 2, 3 and so on, never given twice. Records go to standard
output, one per line with tab-separated fields, and messages to standard error. Every command that writes takes
**-n** to only report what it would do. Run it in the backed-up directory or below it, or name that with **-C**.

EXAMPLES
========

::

   snapshotctl init && snapshotctl create
   snapshotctl restore --to /tmp/old 4 notes.txt
   snapshotctl list --older 30 | snapshotctl delete -n
   snapshotctl list --surplus | snapshotctl delete

COMMANDS
========

.. Each "command NAME" line below is where make docs puts the heading of NAME from the dispatcher; the text under it,
   up to the next such line, is NAME's.

.. command init

Make PATH, or the current directory, a backup source: write its .snapshotctl and create its storage under
$RSYNC_BACKUP_ROOT. initialise is an alias.

**-n**, **--dry-run**
   Report what would be written and write nothing.

.. command status

Print one record of the source here: source, storage, number of snapshots, number and date of the newest, and the
bytes the storage takes; --human-readable prints them in IEC units in a pipe too.

.. command watch

Print a record each time changes the ignore file leaves in settle, DEBOUNCE seconds after the last or at once with
DEBOUNCE unset: time, count, last path. Writes nothing; runs until stopped.

.. command create

Copy the source into a new snapshot, files unchanged since the newest being hard links to it, and print its record. A
backup source in a parent directory is then snapshotted too. A HOLD_LOCK file is locked shared meanwhile.

**-n**, **--dry-run**
   List on standard error what would be copied.

**-m**, **--message** TEXT
   Keep TEXT with the snapshot as its comment.

**--expires** WHEN
   Mark the snapshot safe to delete after WHEN: Nd, N days from today, or a date YYYY-MM-DD; without --expires a
   snapshot never expires.

**--force-full**
   Copy every file instead of hard-linking unchanged ones.

**--if-changed**
   Make none, and write nothing, when no file was added, removed or changed in size or time since the newest.

**--human-readable**
   Sizes in IEC units in a pipe too, as 822G.

.. command list

One record per snapshot, oldest first: number, date, size, files, the size deleting it frees, and its
comment. --expired, --surplus and the age options select, then --first, --last, then --except-last. Piped into
delete, --except-last N keeps the newest N, --surplus the newest KEEP, and --expired removes the expired ones.
config prints the directories, HUMAN_READABLE and the source keys, each with its origin.

**--human-readable**
   Sizes in IEC units in a pipe too, as 822G.

**--expired**
   Only the snapshots whose create --expires date has passed.

**--surplus**
   All but the newest KEEP; none with KEEP unset.

**--older** N
   Only the snapshots older than N days.

**--newer** N
   Only the snapshots newer than N days.

**--first** N
   Then only the oldest N.

**--last** N
   Then only the newest N.

**--except-last** N
   Then all but the newest N.

**--cached**
   Only number and date, from the cache.

.. command delete

Delete the snapshots given by number or name, or else those whose ids begin the lines on standard input, as list
prints them. Ids and piped input together are refused.

**-n**, **--dry-run**
   Report what would be deleted and delete nothing.

.. command restore

Copy snapshot ID, or the given paths in it, back into the source, but no .snapshotctl file.

**-n**, **--dry-run**
   Report what would be copied and write nothing.

**--to** DIR
   Restore into DIR instead.

**--delete**
   Also delete what the snapshot lacks, when the newest snapshot holds it unchanged.

**--exclude** PAT
   Leave out files matching PAT.

.. command diff

Print one record per path that differs from snapshot ID to ID2, or to the live source: the path, then added, removed
or modified. Files are compared by content.

.. command check

Print one record per problem: an unreadable snapshot, broken symbolic links, what an interrupted create or delete
left, a missing or broken latest link. Exits with status 1 on all but the links.

COMMON OPTIONS
==============

.. COMMON OPTIONS: make docs puts them here from the dispatcher

EXIT STATUS
===========

**0**
   Success, also when there was nothing to do.

**1**
   An error: no backup source, an unknown id or path while the others act, a refused restore, a partial delete, or
   an error check found.

**2**
   A wrong invocation: an unknown command or option, a missing value or id, or ids given and piped in together.

**3**
   A key of *.snapshotctl* or *<config dir>/config* is missing, unknown or wrong; an unknown key is named with the
   nearest.

Any other status is rsync's. In **create**, rsync's warnings 23 (files it could not read) and 24 (files that
vanished) keep the snapshot without those files, which rsync names, and the status is 0.

ENVIRONMENT
===========

**RSYNC_BACKUP_ROOT**, **SNAPSHOTCTL\_**\ {\ **CONFIG**,\ **DATA**,\ **STATE**,\ **CACHE**\ }\_DIR
   The storage root, else that of *<config dir>/config*, else the data dir; the directories, else
   *$XDG\_\*\_HOME/snapshotctl*.
   For the cache directory, *$SDMR_CACHE_HOME/snapshotctl* comes before the XDG one when **SDMR_CACHE_HOME**, the base
   of every SDM&R tool's cache folder, is an absolute path; **list config** gives it the origin sdmr.
   The keys of that file are listed by **list config** and on the Configuration page of the documentation.

FILES
=====

*.snapshotctl*
   The configuration in a backup source; see **snapshotctl**\ (5).

*$RSYNC_BACKUP_ROOT/<name>/*
   The storage of a source: *data/<N>\_<YYYY-MM-DD\_HHMMSS>* per snapshot, *data/latest* to the newest, *sequence*
   with the last number given, and in *excludes/* the patterns each create left out, for **restore --delete**.
   *<name>* is the path, its first **/** left out and the others written **\_\_**.

*<state directory>/<name>.log*
   What every writing command did, readable by you only.

*<cache directory>/<name>.tsv*
   The numbers and dates **list --cached** prints.

SEE ALSO
========

**snapshotctl**\ (5), **rsync**\ (1), **archivectl**\ (1)
