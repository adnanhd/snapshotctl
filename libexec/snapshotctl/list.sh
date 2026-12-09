# snapshotctl list: one record per snapshot, oldest first

show_help() {
    help_print list
    exit 0
}

run() {
    local -a rest=()
    if [ "${1:-}" = config ]; then
        shift
        reject_options "list config" "$@"
        ! REPO_ROOT=$(find_repo_root "$(pwd)" "$CONFIG") || check_keys "$REPO_ROOT/$CONFIG" "${CONFIG_KEYS[@]}"
        human_setting rsync >/dev/null
        tool_dir config record
        tool_dir data record
        tool_dir state record
        tool_dir cache record
        human_record rsync
        source_keys
        return
    fi
    if [ "${1:-}" = --cached ]; then
        [ $# -eq 1 ] || die "list --cached takes no other argument." $EXIT_INVALID_ARGS
        enter_repo BACKUP_DIR
        # the cache only: no snapshot or storage directory is read
        [ ! -f "$(cache_file)" ] || cat -- "$(cache_file)"
        return
    fi
    SELECT_EXPIRED=false SELECT_SURPLUS=false
    # --expired and --surplus are snapshotctl's own; the shared parser takes the rest
    for arg in "$@"; do
        case "$arg" in
            --expired) SELECT_EXPIRED=true ;;
            --surplus) SELECT_SURPLUS=true ;;
            --cached) die "list --cached takes no other argument." $EXIT_INVALID_ARGS ;;
            *) rest+=("$arg") ;;
        esac
    done
    set -- "${rest[@]}"
    LIST_WORDS=(config --expired --surplus --cached)
    parse_select_options "$@"
    units rsync "$HUMAN"
    enter_repo BACKUP_DIR
    [ "$SELECT_SURPLUS" = false ] || source_key KEEP '^[1-9][0-9]*$'
    lock_sequence shared
    snapshot_entries | select_expired | select_surplus | select_records | with_sizes
    unlock_sequence
}

# source_keys: in a backup source, the record "KEY<TAB>value<TAB>source" of
# each of SOURCE_KEYS its .snapshotctl sets, "KEY<TAB><TAB>unset" of the others
source_keys() {
    local key
    REPO_ROOT=$(find_repo_root "$(pwd)" "$CONFIG") || return 0
    (
        cd "$REPO_ROOT"
        source "./$CONFIG"
        for key in "${SOURCE_KEYS[@]}"; do
            if [ -n "${!key:-}" ]; then
                printf '%s\t%s\tsource\n' "$key" "$(escaped "${!key}")"
            else
                printf '%s\t\tunset\n' "$key"
            fi
        done
    )
}

# select_surplus: with --surplus, of the records "number<TAB>date<TAB>name"
# read oldest first all but the newest KEEP; none with KEEP unset, which
# keeps every snapshot
select_surplus() {
    if [ "$SELECT_SURPLUS" = false ]; then
        cat
    elif [ -z "${KEEP:-}" ]; then
        cat >/dev/null
    else
        head -n "-$KEEP"
    fi
}

# select_expired: with --expired, of the records "number<TAB>date<TAB>name"
# only those whose BACKUP_DIR/expires/NAME holds a date before today; one
# made without --expires has no such file and never expires
select_expired() {
    local today number date name expires
    if [ "$SELECT_EXPIRED" = false ]; then
        cat
        return
    fi
    today=$(date +%F)
    while IFS=$'\t' read -r number date name; do
        # a date gone since, its snapshot deleted, selects nothing
        { read -r expires <"$BACKUP_DIR/expires/$name"; } 2>/dev/null || continue
        if [[ "$expires" < "$today" ]]; then
            printf '%s\t%s\t%s\n' "$number" "$date" "$name"
        fi
    done
}
