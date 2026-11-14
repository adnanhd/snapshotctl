# snapshotctl delete: delete the snapshots named on standard input

run() {
    local id
    parse_dry_run delete "$@"
    read_ids
    [ ${#IDS[@]} -gt 0 ] || return 0
    enter_repo BACKUP_DIR
    require_snapshot "${IDS[@]}"
    if [ "$DRY_RUN" = true ]; then
        for id in "${IDS[@]}"; do
            say "would delete snapshot $id"
        done
        return 0
    fi
    open_log
    for id in "${IDS[@]}"; do
        rm -rf "${BACKUP_DIR:?}/data/$id"
        say "deleted snapshot $id"
    done
    relink_latest
}

# relink_latest: point data/latest at the newest snapshot left, or remove it
relink_latest() {
    local latest="$BACKUP_DIR/data/latest" newest
    [ ! -d "$latest" ] || return 0
    newest=$(snapshot_dates | tail -n 1 | cut -f1)
    if [ -n "$newest" ]; then
        ln -sfn "$BACKUP_DIR/data/$newest" "$latest"
    else
        rm -f "$latest"
    fi
}
