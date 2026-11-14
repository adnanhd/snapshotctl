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
    [ ! -e "$partial" ] || die "$partial is left from an earlier create; check reports it."
    if [ "$FORCE_FULL" = false ] && [ -d "$data/latest" ]; then
        link_dest=(--link-dest="$data/latest")
    fi
    build_exclude_params rsync
    if [ "$DRY_RUN" = true ]; then
        say "would create snapshot $id of $REPO_ROOT"
        rsync --dry-run --archive --itemize-changes "${link_dest[@]}" "${EXCLUDE_PARAMS[@]}" \
            "$SOURCE_DIR/" "$data/$id" >&2 || status=$?
    else
        # The copy is hidden until rsync has finished with it. Status 23
        # (files it could not read) and 24 (files that vanished) are
        # warnings: the snapshot is kept, and rsync names those files on
        # stderr and in the log.
        open_log
        mkdir -p "$data"
        rsync --archive --partial --log-file="$LOG_FILE" "${link_dest[@]}" "${EXCLUDE_PARAMS[@]}" \
            "$SOURCE_DIR/" "$partial" || status=$?
        if [ "$status" -eq 0 ] || [ "$status" -eq 23 ] || [ "$status" -eq 24 ]; then
            record_excludes "$id"
            mv -T -- "$partial" "$data/$id"
            ln -sfn "$data/$id" "$data/latest"
            [ "$status" -eq 0 ] ||
                say "snapshot $id of $REPO_ROOT lacks the files rsync named above (rsync status $status)"
            say "created snapshot $id of $REPO_ROOT"
            printf '%s\t%s\n' "$id" "${id/_/T}" | with_sizes
        else
            remove_tree "$partial" || say "could not remove all of $partial"
        fi
    fi
    case "$status" in 23|24) status=0 ;; esac
    [ "$status" -eq 0 ] || say "snapshot $id of $REPO_ROOT failed (rsync status $status), so none is kept"
    create_in_parent "$@" || parent=$?
    [ "$status" -eq 0 ] || return "$status"
    return "$parent"
}

# record_excludes ID: keep the patterns left out of snapshot ID in
# BACKUP_DIR/excludes/ID, NUL-separated, for restore --delete to protect
record_excludes() {
    mkdir -p "$BACKUP_DIR/excludes"
    : >"$BACKUP_DIR/excludes/$1"
    if [ ${#EXCLUDE_PATTERNS[@]} -gt 0 ]; then
        printf '%s\0' "${EXCLUDE_PATTERNS[@]}" >"$BACKUP_DIR/excludes/$1"
    fi
}
