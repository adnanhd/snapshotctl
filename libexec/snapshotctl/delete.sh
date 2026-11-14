# snapshotctl delete: delete the snapshots named as arguments or on standard input

show_help() {
    cat <<'HELP'
Usage:
  snapshotctl delete [-n] [<id>...]

Delete the snapshots the ids name, each by its number or its full name.
Without ids as arguments it reads them on standard input, the first field
of every line, as list prints them, and does nothing without input. Ids
as arguments while input is piped in, or none and a terminal as input,
end it with status 2. Snapshots named by versions before numbers get
their numbers first.

Options:
  -n, --dry-run  Report what would be renamed and deleted and change nothing.
HELP
    exit 0
}

run() {
    local i data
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
    require_snapshot "${IDS[@]}"
    if [ "$DRY_RUN" = true ]; then
        number_snapshots
        for i in "${NUMBERS[@]}"; do
            say "would delete snapshot $i"
        done
        return 0
    fi
    open_log
    lock_sequence
    number_snapshots
    unlock_sequence
    require_snapshot "${NUMBERS[@]}"
    data="$BACKUP_DIR/data"
    # A snapshot leaves the listing at once by its rename; what cannot be
    # removed afterwards stays as data/.deleting-NAME, which check reports.
    for i in "${!NAMES[@]}"; do
        if mv -T -- "$data/${NAMES[i]}" "$data/.deleting-${NAMES[i]}" && remove_tree "$data/.deleting-${NAMES[i]}"; then
            rm -f -- "$BACKUP_DIR/excludes/${NAMES[i]}"
            say "deleted snapshot ${NUMBERS[i]}"
        else
            failed+=("${NUMBERS[i]}")
            say "could not delete all of snapshot ${NUMBERS[i]}"
        fi
    done
    relink_latest
    [ ${#failed[@]} -eq 0 ] || die "not deleted in full: ${failed[*]}"
}
