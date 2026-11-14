# snapshotctl list: one record per snapshot, oldest first

run() {
    parse_select_options "$@"
    enter_repo BACKUP_DIR
    snapshot_dates | select_records | with_sizes
}
