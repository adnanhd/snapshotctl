# snapshotctl diff: the paths that differ from a snapshot to another, or to the live source

show_help() {
    help_print diff
    exit 0
}

run() {
    local -a ids=()
    while [ $# -gt 0 ]; do
        case "$1" in
            -h|--help) show_help ;;
            -*) die "diff: unknown option '$1'" $EXIT_INVALID_ARGS ;;
            *) ids+=("$1") ;;
        esac
        shift
    done
    [ ${#ids[@]} -ge 1 ] && [ ${#ids[@]} -le 2 ] ||
        die "diff takes one or two snapshot ids." $EXIT_INVALID_ARGS
    enter_repo SOURCE_DIR BACKUP_DIR
    require_snapshot "${ids[@]}" || exit 1
    # no restore writes the source while it is compared
    [ ${#ids[@]} -eq 2 ] || hold_tree "$SOURCE_DIR" read
    hold_snapshot "${NAMES[0]}" "${GIVEN[0]}"
    [ ${#NAMES[@]} -eq 1 ] || hold_snapshot "${NAMES[1]}" "${GIVEN[1]}"
    if [ ${#ids[@]} -eq 2 ]; then
        # one snapshot named twice compares with itself
        compare_trees "$BACKUP_DIR/data/${NAMES[0]}" "$BACKUP_DIR/data/${NAMES[1]:-${NAMES[0]}}"
    else
        build_exclude_params rsync
        compare_trees "$BACKUP_DIR/data/${NAMES[0]}" "$SOURCE_DIR" "${EXCLUDE_PARAMS[@]}"
    fi
}
