# snapshotctl delete: delete the snapshots named on standard input

run() {
    local id data
    local -a failed=()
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
    data="$BACKUP_DIR/data"
    # A snapshot leaves the listing at once by its rename; what cannot be
    # removed afterwards stays as data/.deleting-ID, which check reports.
    for id in "${IDS[@]}"; do
        if mv -T -- "$data/$id" "$data/.deleting-$id" && remove_tree "$data/.deleting-$id"; then
            rm -f -- "$BACKUP_DIR/excludes/$id"
            say "deleted snapshot $id"
        else
            failed+=("$id")
            say "could not delete all of snapshot $id"
        fi
    done
    relink_latest
    [ ${#failed[@]} -eq 0 ] || die "not deleted in full: ${failed[*]}"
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
