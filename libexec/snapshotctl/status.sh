# snapshotctl status: one record of the backup source here

show_help() {
    help_print status
    exit 0
}

run() {
    local entries count number="" date="" size=0
    human_option status "$@"
    units rsync "$HUMAN_FLAG"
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
        "$count" "$number" "$date" "$size" | in_units 6
}
