# snapshotctl create: copy the source into a new snapshot

run() {
    local DRY_RUN=false FORCE_FULL=false arg data id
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
    [ ! -e "$data/$id" ] || die "snapshot $id exists already."
    if [ "$FORCE_FULL" = false ] && [ -d "$data/latest" ]; then
        link_dest=(--link-dest="$data/latest")
    fi
    build_exclude_params rsync
    if [ "$DRY_RUN" = true ]; then
        say "would create snapshot $id of $REPO_ROOT"
        rsync --dry-run --archive --itemize-changes "${link_dest[@]}" "${EXCLUDE_PARAMS[@]}" \
            "$SOURCE_DIR/" "$data/$id" >&2
    else
        open_log
        mkdir -p "$data"
        rsync --archive --partial --log-file="$LOG_FILE" "${link_dest[@]}" "${EXCLUDE_PARAMS[@]}" \
            "$SOURCE_DIR/" "$data/$id"
        ln -sfn "$data/$id" "$data/latest"
        say "created snapshot $id of $REPO_ROOT"
        printf '%s\t%s\n' "$id" "${id/_/T}" | with_sizes
    fi
    create_in_parent "$@"
}
