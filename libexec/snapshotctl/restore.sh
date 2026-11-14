# snapshotctl restore: copy a snapshot, or paths in it, back

run() {
    local id="" target="" DRY_RUN=false path snapshot
    local -a paths=() options=() sources=()
    while [ $# -gt 0 ]; do
        case "$1" in
            -n|--dry-run) DRY_RUN=true ;;
            --to)
                [ $# -gt 1 ] || die "--to needs a directory." $EXIT_INVALID_ARGS
                target=$(realpath -m -- "$2")
                shift
                ;;
            --delete) options+=(--delete) ;;
            --exclude=*) options+=("$1") ;;
            --exclude)
                [ $# -gt 1 ] || die "--exclude needs a pattern." $EXIT_INVALID_ARGS
                options+=(--exclude="$2")
                shift
                ;;
            -h|--help) usage 0 ;;
            -*) die "restore: unknown option '$1'" $EXIT_INVALID_ARGS ;;
            *) if [ -z "$id" ]; then id="$1"; else paths+=("$1"); fi ;;
        esac
        shift
    done
    [ -n "$id" ] || die "restore needs a snapshot id." $EXIT_INVALID_ARGS
    enter_repo SOURCE_DIR BACKUP_DIR
    require_snapshot "$id"
    target="${target:-$(realpath -m -- "$SOURCE_DIR")}"
    snapshot="$BACKUP_DIR/data/$id"
    sources=("$snapshot/")
    if [ ${#paths[@]} -gt 0 ]; then
        sources=()
        options+=(--relative)
        for path in "${paths[@]}"; do
            [[ "/$path/" != */../* ]] || die "'$path' is outside the snapshot." $EXIT_INVALID_ARGS
            path="${path#/}"
            sources+=("$snapshot/./${path#./}")
        done
    fi
    if [ "$DRY_RUN" = true ]; then
        say "would restore snapshot $id into $target"
        rsync --dry-run --archive --itemize-changes "${options[@]}" "${sources[@]}" "$target/" >&2
        return 0
    fi
    open_log
    mkdir -p "$target"
    rsync --archive --log-file="$LOG_FILE" "${options[@]}" "${sources[@]}" "$target/"
    say "restored snapshot $id into $target"
}
