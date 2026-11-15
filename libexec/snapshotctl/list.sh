# snapshotctl list: one record per snapshot, oldest first

show_help() {
    cat <<'HELP'
Usage:
  snapshotctl list [--older N] [--newer N] [--first N] [--last N]

Print one record per snapshot, oldest first: number, date, size in bytes.
The age options select first, then --first and --last.

Options:
  --older N  Only the snapshots older than N days.
  --newer N  Only the snapshots newer than N days.
  --first N  Then only the oldest N.
  --last N   Then only the newest N.
HELP
    exit 0
}

run() {
    parse_select_options "$@"
    enter_repo BACKUP_DIR
    snapshot_entries | select_records | with_sizes
}
