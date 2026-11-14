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
    if [ ! -d "$SOURCE_DIR" ] || [ ! -r "$SOURCE_DIR" ] || [ ! -x "$SOURCE_DIR" ]; then
        [ "$DRY_RUN" = true ] || open_log
        say "$REPO_ROOT has no directory $SOURCE_DIR it can read, so no snapshot is made"
        status=1
    elif [ "$DRY_RUN" = true ]; then
        say "would create snapshot $id of $REPO_ROOT"
        rsync --dry-run --archive --itemize-changes "${link_dest[@]}" "${EXCLUDE_PARAMS[@]}" \
            "$SOURCE_DIR/" "$data/$id" >&2 || status=$?
        case "$status" in 23|24) status=0 ;; esac
    else
        # The copy is hidden until rsync has finished with it. Without
        # --partial rsync leaves out a file it failed to read, instead of a
        # copy with its unread part zero-filled.
        open_log
        mkdir -p "$data"
        rsync --archive --log-file="$LOG_FILE" "${link_dest[@]}" "${EXCLUDE_PARAMS[@]}" \
            "$SOURCE_DIR/" "$partial" || status=$?
        # with status 23 and nothing copied, not even the source could be listed
        if [ -d "$partial" ] && { [ "$status" -eq 0 ] || [ "$status" -eq 24 ] ||
                                  { [ "$status" -eq 23 ] && [ -n "$(ls -A -- "$partial")" ]; }; }; then
            keep_snapshot "$id" "$status"
            status=0
        else
            [ "$status" -ne 0 ] || status=1
            [ ! -e "$partial" ] || remove_tree "$partial" || say "could not remove all of $partial"
            say "snapshot $id of $REPO_ROOT failed (rsync status $status), so none is kept"
        fi
    fi
    create_in_parent "$@" || parent=$?
    [ "$status" -eq 0 ] || return "$status"
    return "$parent"
}

# keep_snapshot ID STATUS: make the copy rsync finished with STATUS, 0, 23
# (files it could not read) or 24 (files that vanished), snapshot ID and the
# latest; rsync named the files it left out on stderr and in the log
keep_snapshot() {
    local data="$BACKUP_DIR/data"
    if [ "$2" -ne 0 ]; then
        # rsync keeps a directory it could not read, empty, with its mode:
        # readable, the snapshot can be listed, restored and deleted
        find "$data/.partial-$1" -type d ! -perm -u=rx -exec chmod u+rx {} \; 2>/dev/null || true
        say "snapshot $1 of $REPO_ROOT lacks the files rsync named above (rsync status $2)"
    fi
    mv -T -- "$data/.partial-$1" "$data/$1"
    ln -sfn "$data/$1" "$data/latest"
    record_excludes "$1"
    say "created snapshot $1 of $REPO_ROOT"
    printf '%s\t%s\n' "$1" "${1/_/T}" | with_sizes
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
