# snapshotctl list: one record per snapshot, oldest first

show_help() {
    cat <<'HELP'
Usage:
  snapshotctl list [--older N] [--newer N] [--first N] [--last N]

Print one record per snapshot, oldest first: its number, its date as
YYYY-MM-DD HH:MM:SS, and its size in bytes, the files it shares with other
snapshots counted in full. A snapshot not numbered yet shows the number
the next create or delete gives it.

Options:
  --older N  Only the snapshots older than N days.
  --newer N  Only the snapshots newer than N days.
  --first N  Then only the oldest N of those.
  --last N   Then only the newest N of those.
HELP
    exit 0
}

run() {
    parse_select_options "$@"
    enter_repo BACKUP_DIR
    snapshot_entries | select_records | with_sizes
}
