# snapshotctl restore: copy a snapshot, or paths in it, back

run() {
    local id="" target="" DRY_RUN=false delete=false path snapshot
    local -a paths=() options=() sources=()
    while [ $# -gt 0 ]; do
        case "$1" in
            -n|--dry-run) DRY_RUN=true ;;
            --to)
                [ $# -gt 1 ] || die "--to needs a directory." $EXIT_INVALID_ARGS
                target=$(realpath -m -- "$2")
                shift
                ;;
            --delete) delete=true ;;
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
    if [ "$delete" = true ]; then
        protect_excluded
        refuse_unbacked_deletions
        options+=(--delete)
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

# protect_excluded: keep rsync --delete off the paths left out of the
# snapshot, as create recorded them, and off those EXCLUDES leaves out now;
# a protect rule, unlike an exclude, still restores what the snapshot holds
protect_excluded() {
    local pattern record="$BACKUP_DIR/excludes/$id"
    local -a patterns=()
    if [ -f "$record" ]; then
        mapfile -d '' -t patterns <"$record"
    fi
    build_exclude_params rsync
    for pattern in "${patterns[@]}" "${EXCLUDE_PATTERNS[@]}"; do
        options+=(--filter="P $pattern")
    done
}

# refuse_unbacked_deletions: die when rsync --delete would remove from the
# target a path that the newest snapshot does not hold unchanged, which no
# snapshot could then bring back; the records are compared byte by byte
refuse_unbacked_deletions() {
    local deleted unbacked
    [ -d "$target" ] || return 0
    deleted=$(rsync_records --archive --delete "${options[@]}" "${sources[@]}" "$target/" |
        LC_ALL=C awk -F '\t' '$2 == "removed" { print $1 }')
    [ -n "$deleted" ] || return 0
    unbacked=$(compare_trees "$BACKUP_DIR/data/latest" "$target" "${EXCLUDE_PARAMS[@]}" |
        LC_ALL=C awk -F '\t' 'NR == FNR { deleted[$0]; next } $2 != "removed" && ($1 in deleted) { print $1 }' \
            <(printf '%s\n' "$deleted") -)
    [ -z "$unbacked" ] ||
        die "restore --delete would remove what the newest snapshot does not hold; create a snapshot first:"$'\n'"$unbacked"
}
