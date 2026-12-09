# snapshotctl restore: copy a snapshot, or paths in it, back

show_help() {
    help_print restore
    exit 0
}

run() {
    local id="" target="" DRY_RUN=false delete=false path snapshot status=0
    local -a paths=() options=() sources=() near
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
            -h|--help) show_help ;;
            -*) die "restore: unknown option '$1'" $EXIT_INVALID_ARGS ;;
            *) if [ -z "$id" ]; then id="$1"; else paths+=("$1"); fi ;;
        esac
        shift
    done
    [ -n "$id" ] || die "restore needs a snapshot id." $EXIT_INVALID_ARGS
    # the configuration and ignore files stay as they are, so that a restore
    # never turns the source back to the settings it had when the snapshot was made
    options=(--exclude="$CONFIG" --exclude="$IGNORE" "${options[@]}")
    enter_repo SOURCE_DIR BACKUP_DIR
    require_snapshot "$id" || exit 1
    target="${target:-$(realpath -m -- "$SOURCE_DIR")}"
    # one restore writes the target at a time, and no create or diff reads it meanwhile
    if [ "$DRY_RUN" = true ]; then hold_tree "$target" read; else hold_tree "$target"; fi
    hold_snapshot "${NAMES[0]}" "$id"
    snapshot="$BACKUP_DIR/data/${NAMES[0]}"
    sources=("$snapshot/")
    if [ ${#paths[@]} -gt 0 ]; then
        sources=()
        options+=(--relative)
        for path in "${paths[@]}"; do
            [[ "/$path/" != */../* ]] || die "'$path' is outside the snapshot." $EXIT_INVALID_ARGS
            path="${path#/}"
            path="${path#./}"
            # a path the snapshot lacks is said and the others are restored
            if [ -e "$snapshot/$path" ] || [ -L "$snapshot/$path" ]; then
                sources+=("$snapshot/./$path")
            else
                mapfile -t near < <(siblings "$snapshot" "${path%/}")
                echo "$PROG: snapshot ${NUMBERS[0]} has no $path$(spelling_hint "${path%/}" ${near[@]+"${near[@]}"})" >&2
                status=1
            fi
        done
        [ ${#sources[@]} -gt 0 ] || return "$status"
    fi
    if [ "$delete" = true ]; then
        protect_excluded
        refuse_unbacked_deletions
        options+=(--delete)
    fi
    if [ "$DRY_RUN" = true ]; then
        say "would restore snapshot ${NUMBERS[0]} into $target"
        rsync --dry-run --archive --itemize-changes "${options[@]}" "${sources[@]}" "$target/" >&2
        return "$status"
    fi
    open_log
    mkdir -p "$target"
    rsync --archive --log-file="$LOG_FILE" "${options[@]}" "${sources[@]}" "$target/"
    say "restored snapshot ${NUMBERS[0]} into $target"
    return "$status"
}

# siblings SNAPSHOT PATH: the paths in SNAPSHOT next to PATH, one a line
siblings() {
    local parent prefix=""
    parent=$(dirname -- "$2")
    [ "$parent" = . ] || prefix="$parent/"
    [ -d "$1/$parent" ] || return 0
    find "$1/$parent" -mindepth 1 -maxdepth 1 -printf '%f\n' | PREFIX="$prefix" awk '{ print ENVIRON["PREFIX"] $0 }'
}

# protect_excluded: keep rsync --delete off the paths left out of the
# snapshot, as create recorded them, and off those the ignore file leaves out now,
# with what is in them; a protect rule, unlike an exclude, still restores
# what the snapshot holds. A ! line takes nothing out of the protection,
# so that what an earlier line such as * matches stays protected.
protect_excluded() {
    local pattern record="$BACKUP_DIR/excludes/${NAMES[0]}"
    local -a patterns=()
    if [ -f "$record" ]; then
        mapfile -d '' -t patterns <"$record"
    fi
    build_exclude_params rsync
    for pattern in "${patterns[@]}" "${EXCLUDE_PATTERNS[@]}"; do
        [[ "$pattern" != '!'* ]] || continue
        options+=(--filter="P $pattern" --filter="P ${pattern%/}/**")
    done
}

# refuse_unbacked_deletions: die when rsync --delete, with the rules restore
# uses, would remove from the target a path that the newest snapshot does
# not hold as it is, which no snapshot could then bring back; the newest
# stays locked until the run ends
refuse_unbacked_deletions() {
    local deleted path raw
    local -a unbacked=()
    [ -d "$target" ] || return 0
    deleted=$(rsync_records --archive --delete "${options[@]}" "${sources[@]}" "$target/" |
        LC_ALL=C awk -F '\t' '$2 == "removed" { print $1 }')
    hold_latest
    while IFS= read -r path; do
        [ -n "$path" ] || continue
        printf -v raw '%b' "$path"
        [ -n "$NEWEST" ] && held_unchanged "$target" "$NEWEST" "$raw" || unbacked+=("$path")
    done <<<"$deleted"
    [ ${#unbacked[@]} -eq 0 ] ||
        die "restore --delete would remove what the newest snapshot does not hold; create a snapshot first:"$'\n'"$(printf '%s\n' "${unbacked[@]}")"
}

# held_unchanged LIVE KEPT PATH: whether KEPT/PATH is what LIVE/PATH is,
# no symbolic link followed: no directory on the way to PATH is a link on
# either side, both are of one type, and links have one target and files
# one content
held_unchanged() {
    local type
    no_link_above "$1" "$3" && no_link_above "$2" "$3" || return 1
    type=$(stat -c %F -- "$1/$3") || return 1
    [ "$(stat -c %F -- "$2/$3" 2>/dev/null)" = "$type" ] || return 1
    case "$type" in
        "symbolic link") [ "$(readlink -- "$1/$3"; echo .)" = "$(readlink -- "$2/$3"; echo .)" ] ;;
        "regular file"|"regular empty file") cmp -s -- "$1/$3" "$2/$3" ;;
    esac
}

# no_link_above BASE PATH: whether no directory between BASE and PATH is a symbolic link
no_link_above() {
    local prefix="" rest="$2"
    while [[ "$rest" == */* ]]; do
        prefix+="${rest%%/*}"
        [ ! -L "$1/$prefix" ] || return 1
        prefix+=/
        rest="${rest#*/}"
    done
}
