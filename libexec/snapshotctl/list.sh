# snapshotctl list: one record per snapshot, oldest first

show_help() {
    cat <<'HELP'
Usage:
  snapshotctl list [--human-readable] [--expired] [--older N] [--newer N] [--first N] [--last N] [--except-last N]
  snapshotctl list config

One record per snapshot, oldest first: number, date, size, files, the size
deleting it frees, and its comment. --expired and the age options select,
then --first, --last, then --except-last: list --except-last N | delete keeps
the newest N, and list --expired | delete removes the expired ones.
config prints its directories and where each came from.

Options:
  --human-readable  Sizes in K, M, G, T instead of bytes.
  --expired  Only the snapshots whose create --expires date has passed.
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
        return
    fi
    SELECT_EXPIRED=false
    # --expired is snapshotctl's own; the shared parser takes the rest
    for arg in "$@"; do
        case "$arg" in
            --expired) SELECT_EXPIRED=true ;;
            *) rest+=("$arg") ;;
        esac
    done
    set -- "${rest[@]}"
    parse_select_options "$@"
    enter_repo BACKUP_DIR
    snapshot_entries | select_expired | select_records | with_sizes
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
