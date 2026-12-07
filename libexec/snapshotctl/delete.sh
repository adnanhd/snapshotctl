# snapshotctl delete: delete the snapshots named as arguments or on standard input

show_help() {
    help_print delete
    exit 0
}

run() {
    local i data moved status=0
    local -a ids=() failed=()
    DRY_RUN=false
    while [ $# -gt 0 ]; do
        case "$1" in
            -n|--dry-run) DRY_RUN=true ;;
            -h|--help) show_help ;;
            -*) die "delete: unknown option '$1'" $EXIT_INVALID_ARGS ;;
            *) ids+=("$1") ;;
        esac
        shift
    done
    read_ids "${ids[@]}"
    [ ${#IDS[@]} -gt 0 ] || return 0
    enter_repo BACKUP_DIR
    # an id that names no snapshot is said and the others are deleted
    require_snapshot "${IDS[@]}" || status=1
    if [ "$DRY_RUN" = true ]; then
        for i in "${NUMBERS[@]}"; do
            say "would delete snapshot $i"
        done
        return "$status"
    fi
    [ ${#NAMES[@]} -gt 0 ] || return "$status"
    open_log
    data="$BACKUP_DIR/data"
    # A snapshot leaves the listing at once by its rename, data/latest moving
    # on with it under the sequence lock; what cannot be removed afterwards
    # stays as data/.deleting-NAME, which check reports.
    for i in "${!NAMES[@]}"; do
        lock_sequence
        moved=false
        if mv -T -- "$data/${NAMES[i]}" "$data/.deleting-${NAMES[i]}"; then
            moved=true
            relink_latest
        fi
        unlock_sequence
        if [ "$moved" = true ] && remove_tree "$data/.deleting-${NAMES[i]}"; then
            rm -f -- "$BACKUP_DIR/excludes/${NAMES[i]}" "$BACKUP_DIR/comments/${NAMES[i]}" "$BACKUP_DIR/expires/${NAMES[i]}"
            say "deleted snapshot ${NUMBERS[i]}"
        else
            failed+=("${NUMBERS[i]}")
            say "could not delete all of snapshot ${NUMBERS[i]}"
        fi
    done
    # the cache of the completions loses the deleted snapshots
    snapshot_entries >/dev/null
    [ ${#failed[@]} -eq 0 ] || die "not deleted in full: ${failed[*]}"
    return "$status"
}
