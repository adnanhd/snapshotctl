# snapshotctl status: one record of the backup source here

show_help() {
    cat <<'HELP'
Usage:
  snapshotctl status

Print one record of the backup source of the current directory: the
source, its storage, the number of snapshots, the number and date of the
newest, and the bytes the storage takes, a file that snapshots share
counted once. With no source here it says so on standard error and exits
with status 1. snapshotctl with no command prints it before the help.
HELP
    exit 0
}

run() {
    local entries count number="" date="" size=0
    reject_options status "$@"
    enter_repo SOURCE_DIR BACKUP_DIR
    entries=$(snapshot_entries)
    count=$(grep -c . <<<"$entries" || true)
    if [ "$count" -gt 0 ]; then
        IFS=$'\t' read -r number date _ < <(tail -n 1 <<<"$entries")
    fi
    if [ -d "$BACKUP_DIR" ]; then
        size=$(du -s -b -- "$BACKUP_DIR" 2>/dev/null | cut -f1) || true
    fi
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$(escaped "$(realpath -m -- "$SOURCE_DIR")")" "$(escaped "$BACKUP_DIR")" \
        "$count" "$number" "$date" "$size"
}
