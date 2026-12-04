# snapshotctl list: one record per snapshot, oldest first

show_help() {
    cat <<'HELP'
Usage:
  snapshotctl list [--human-readable] [--expired] [--surplus] [--older N] [--newer N] [--first N] [--last N] [--except-last N]
  snapshotctl list config

One record per snapshot, oldest first: number, date, size, files, the size
deleting it frees, and its comment. --expired, --surplus and the age options
select, then --first, --last, then --except-last. Piped into delete,
--except-last N keeps the newest N, --surplus the newest KEEP, and --expired
removes the expired ones. config prints the directories and the source's
keys, with where each came from.

Options:
  --human-readable  Sizes in K, M, G, T instead of bytes.
  --expired  Only the snapshots whose create --expires date has passed.
  --surplus  All but the newest KEEP; none with KEEP unset.
  --older N  Only the snapshots older than N days.
  --newer N  Only the snapshots newer than N days.
  --first N  Then only the oldest N.
  --last N   Then only the newest N.
  --except-last N  Then all but the newest N.
HELP
    exit 0
}

run() {
    local -a rest=()
    if [ "${1:-}" = config ]; then
        shift
        reject_options "list config" "$@"
        tool_dir config record
        tool_dir data record
        tool_dir state record
        source_keys
        return
    fi
    SELECT_EXPIRED=false SELECT_SURPLUS=false
    # --expired and --surplus are snapshotctl's own; the shared parser takes the rest
    for arg in "$@"; do
        case "$arg" in
            --expired) SELECT_EXPIRED=true ;;
            --surplus) SELECT_SURPLUS=true ;;
            *) rest+=("$arg") ;;
        esac
    done
    set -- "${rest[@]}"
    parse_select_options "$@"
    enter_repo BACKUP_DIR
    [ "$SELECT_SURPLUS" = false ] || source_key KEEP '^[1-9][0-9]*$'
    snapshot_entries | select_expired | select_surplus | select_records | with_sizes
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
        [ -f "$BACKUP_DIR/expires/$name" ] || continue
        read -r expires <"$BACKUP_DIR/expires/$name" || continue
        if [[ "$expires" < "$today" ]]; then
            printf '%s\t%s\t%s\n' "$number" "$date" "$name"
        fi
    done
}
