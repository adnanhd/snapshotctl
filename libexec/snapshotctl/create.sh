# snapshotctl create: copy the source into a new snapshot

run() {
    local DRY_RUN=false FORCE_FULL=false arg data id partial status=0 parent=0
    local -a link_dest=()
    for arg in "$@"; do
        case "$arg" in
            -n|--dry-run) DRY_RUN=true ;;
            --force-full) FORCE_FULL=true ;;
            -h|--help) usage 0 ;;
            *) die "create: unknown argument '$arg'" $EXIT_INVALID_ARGS ;;
        esac
    done
    enter_repo SOURCE_DIR BACKUP_DIR
    data="$BACKUP_DIR/data"
    id=$(date '+%Y-%m-%d_%H:%M:%S')
    partial="$data/.partial-$id"
    [ ! -e "$data/$id" ] || die "snapshot $id exists already."
    if [ "$FORCE_FULL" = false ] && [ -d "$data/latest" ]; then
        link_dest=(--link-dest="$data/latest")
    fi
    build_exclude_params rsync
    if [ "$DRY_RUN" = true ]; then
        say "would create snapshot $id of $REPO_ROOT"
        rsync --dry-run --archive --itemize-changes "${link_dest[@]}" "${EXCLUDE_PARAMS[@]}" \
            "$SOURCE_DIR/" "$data/$id" >&2 || status=$?
    else
        # The copy is hidden until rsync has finished it: rsync status 24
        # only says that files vanished from the source meanwhile.
        open_log
        mkdir -p "$data"
        rsync --archive --partial --log-file="$LOG_FILE" "${link_dest[@]}" "${EXCLUDE_PARAMS[@]}" \
            "$SOURCE_DIR/" "$partial" || status=$?
        if [ "$status" -eq 0 ] || [ "$status" -eq 24 ]; then
            mv -T -- "$partial" "$data/$id"
            ln -sfn "$data/$id" "$data/latest"
            [ "$status" -eq 0 ] || say "files vanished from $REPO_ROOT while snapshot $id was copied"
            say "created snapshot $id of $REPO_ROOT"
            printf '%s\t%s\n' "$id" "${id/_/T}" | with_sizes
        else
            remove_tree "$partial" || say "could not remove all of $partial"
        fi
    fi
    [ "$status" -ne 24 ] || status=0
    [ "$status" -eq 0 ] || say "snapshot $id of $REPO_ROOT is incomplete (rsync status $status), so none is kept"
    create_in_parent "$@" || parent=$?
    [ "$status" -eq 0 ] || return "$status"
    return "$parent"
}
