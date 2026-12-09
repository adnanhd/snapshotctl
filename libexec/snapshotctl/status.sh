# snapshotctl status: one record of the backup source here

show_help() {
    help_print status
    exit 0
}

run() {
    local entries count number="" date="" size=0 name
    local -a skip=()
    human_option status "$@"
    units rsync "$HUMAN_FLAG"
    enter_repo SOURCE_DIR BACKUP_DIR
    # under the sequence lock no snapshot shows or goes; the size leaves out
    # what a create or a delete still running holds and writes beside it
    lock_sequence shared
    entries=$(snapshot_entries)
    count=$(grep -c . <<<"$entries" || true)
    if [ "$count" -gt 0 ]; then
        IFS=$'\t' read -r number date _ < <(tail -n 1 <<<"$entries")
    fi
    while IFS= read -r name; do
        [ -z "$name" ] || skip+=(--exclude="$name" --exclude="${name#.*-}")
    done < <(live_copies)
    if [ -d "$BACKUP_DIR" ]; then
        size=$(du -s -b "${skip[@]}" -- "$BACKUP_DIR" 2>/dev/null | cut -f1) || true
    fi
    unlock_sequence
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$(escaped "$(realpath -m -- "$SOURCE_DIR")")" "$(escaped "$BACKUP_DIR")" \
        "$count" "$number" "$date" "$size" | in_units 6
}
