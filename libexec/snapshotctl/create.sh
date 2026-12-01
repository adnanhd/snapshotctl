# snapshotctl create: copy the source into a new snapshot

# rsync's quick check compares whole seconds unless the window is negative:
# with nanoseconds, a file rewritten at its size within the second of the
# newest snapshot's copy is a change, not a hard link to the old content
EXACT_TIMES=--modify-window=-1

show_help() {
    cat <<'HELP'
Usage:
  snapshotctl create [-n] [-m <text>] [--force-full] [--if-changed]

Copy the source into a new snapshot, files unchanged since the newest
being hard links to it, and print its record. A backup source in a
parent directory is then snapshotted too.

Options:
  -n, --dry-run         List on standard error what would be copied.
  -m, --message <text>  Keep <text> with the snapshot as its comment.
  --force-full          Copy every file instead of hard-linking unchanged ones.
  --if-changed          Make none, and write nothing, when no file was added,
                        removed or changed in size or time since the newest.
HELP
    exit 0
}

run() {
    local DRY_RUN=false FORCE_FULL=false IF_CHANGED=false data name status=0 parent=0
    local -a link_dest=() args=("$@")
    MESSAGE=""
    while [ $# -gt 0 ]; do
        case "$1" in
            -n|--dry-run) DRY_RUN=true ;;
            -m|--message)
                [ $# -gt 1 ] || die "$1 needs a text." $EXIT_INVALID_ARGS
                MESSAGE="$2"
                shift
                ;;
            --force-full) FORCE_FULL=true ;;
            --if-changed) IF_CHANGED=true ;;
            -h|--help) show_help ;;
            *) die "create: unknown argument '$1'" $EXIT_INVALID_ARGS ;;
        esac
        shift
    done
    set -- "${args[@]}"
    enter_repo SOURCE_DIR BACKUP_DIR
    data="$BACKUP_DIR/data"
    build_exclude_params rsync
    if [ ! -d "$SOURCE_DIR" ] || [ ! -r "$SOURCE_DIR" ] || [ ! -x "$SOURCE_DIR" ]; then
        [ "$DRY_RUN" = true ] || open_log
        say "$REPO_ROOT has no directory $SOURCE_DIR it can read, so no snapshot is made"
        status=1
    elif [ "$IF_CHANGED" = true ] && unchanged_since_latest; then
        [ "$DRY_RUN" = false ] || say "nothing changed since the newest snapshot of $REPO_ROOT, so none would be made"
    elif [ "$DRY_RUN" = true ]; then
        next_number
        set_link_dest
        say "would create snapshot $NUMBER of $REPO_ROOT"
        rsync --dry-run --archive "$EXACT_TIMES" --itemize-changes "${link_dest[@]}" "${EXCLUDE_PARAMS[@]}" \
            "$SOURCE_DIR/" "$data/$NUMBER" >&2 || status=$?
        case "$status" in 23|24) status=0 ;; esac
    else
        # The copy, data/.partial-NAME, is hidden until rsync has finished
        # with it. Without --partial rsync leaves out a file it failed to
        # read, instead of a copy with its unread part zero-filled.
        open_log
        mkdir -p "$data"
        lock_sequence
        next_number
        name="${NUMBER}_$(date '+%Y-%m-%d_%H%M%S')"
        printf '%s\n' "$NUMBER" >"$BACKUP_DIR/sequence"
        mkdir -- "$data/.partial-$name"
        unlock_sequence
        set_link_dest
        rsync --archive "$EXACT_TIMES" --log-file="$LOG_FILE" "${link_dest[@]}" "${EXCLUDE_PARAMS[@]}" \
            "$SOURCE_DIR/" "$data/.partial-$name" || status=$?
        # with status 23 and nothing copied, not even the source could be listed
        if [ "$status" -eq 0 ] || [ "$status" -eq 24 ] ||
           { [ "$status" -eq 23 ] && [ -n "$(ls -A -- "$data/.partial-$name")" ]; }; then
            keep_snapshot "$name" "$status"
            status=0
        else
            [ "$status" -ne 0 ] || status=1
            remove_tree "$data/.partial-$name" || say "could not remove all of $data/.partial-$name"
            say "snapshot $NUMBER of $REPO_ROOT failed (rsync status $status), so none is kept"
        fi
    fi
    create_in_parent "$@" || parent=$?
    [ "$status" -eq 0 ] || return "$status"
    return "$parent"
}

# set_link_dest: link_dest, the rsync option that hard-links files
# unchanged since the newest snapshot, data/latest, unless --force-full or
# there is none
set_link_dest() {
    if [ "$FORCE_FULL" = false ] && [ -d "$BACKUP_DIR/data/latest" ]; then
        link_dest=(--link-dest="$BACKUP_DIR/data/latest")
    fi
}

# unchanged_since_latest: whether the newest snapshot, data/latest, holds
# every file of the source with its size and time, and none the source
# lacks, as rsync's quick check sees them; false when there is none or
# the comparison fails
unchanged_since_latest() {
    local changes
    [ -d "$BACKUP_DIR/data/latest" ] || return 1
    changes=$(rsync_records --archive "$EXACT_TIMES" --delete "${EXCLUDE_PARAMS[@]}" \
        "$SOURCE_DIR/" "$BACKUP_DIR/data/latest/") ||
        return 1
    [ -z "$changes" ]
}

# keep_snapshot NAME STATUS: make the copy rsync finished with STATUS, 0, 23
# (files it could not read) or 24 (files that vanished), snapshot NAME and
# the latest; rsync named the files it left out on stderr and in the log
keep_snapshot() {
    local data="$BACKUP_DIR/data"
    if [ "$2" -ne 0 ]; then
        # rsync keeps a directory it could not read, empty, with its mode:
        # readable, the snapshot can be listed, restored and deleted
        find "$data/.partial-$1" -type d ! -perm -u=rx -exec chmod u+rx {} \; 2>/dev/null || true
        say "snapshot $NUMBER of $REPO_ROOT lacks the files rsync named above (rsync status $2)"
    fi
    mv -T -- "$data/.partial-$1" "$data/$1"
    ln -sfn "$data/$1" "$data/latest"
    record_excludes "$1"
    if [ -n "$MESSAGE" ]; then
        mkdir -p "$BACKUP_DIR/comments"
        printf '%s' "$MESSAGE" >"$BACKUP_DIR/comments/$1"
    fi
    say "created snapshot $NUMBER of $REPO_ROOT"
    snapshot_entries | NAME="$1" awk -F '\t' '$3 == ENVIRON["NAME"]' | with_sizes
}

# record_excludes NAME: keep the patterns left out of snapshot NAME in
# BACKUP_DIR/excludes/NAME, NUL-separated, for restore --delete to protect
record_excludes() {
    mkdir -p "$BACKUP_DIR/excludes"
    : >"$BACKUP_DIR/excludes/$1"
    if [ ${#EXCLUDE_PATTERNS[@]} -gt 0 ]; then
        printf '%s\0' "${EXCLUDE_PATTERNS[@]}" >"$BACKUP_DIR/excludes/$1"
    fi
}
