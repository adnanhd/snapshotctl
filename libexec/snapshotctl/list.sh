# snapshotctl list: one record per snapshot, oldest first

show_help() {
    cat <<'HELP'
Usage:
  snapshotctl list [--human-readable] [--older N] [--newer N] [--first N] [--last N] [--except-last N]

One record per snapshot, oldest first: number, date, size, files, the size
deleting it frees, and its comment. Age options select, then --first,
--last, then --except-last: list --except-last N | delete keeps the newest N.

Options:
  --human-readable  Sizes in K, M, G, T instead of bytes.
  --older N  Only the snapshots older than N days.
  --newer N  Only the snapshots newer than N days.
  --first N  Then only the oldest N.
  --last N   Then only the newest N.
  --except-last N  Then all but the newest N.
HELP
    exit 0
}

run() {
    parse_select_options "$@"
    enter_repo BACKUP_DIR
    snapshot_entries | select_records | with_sizes
}
