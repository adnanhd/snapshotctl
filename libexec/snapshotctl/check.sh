# snapshotctl check: one record per problem found in the snapshots

show_help() {
    cat <<'HELP'
Usage:
  snapshotctl check

Print one record per problem found in the snapshots: a snapshot that
cannot be read (unreadable), one holding symbolic links to nothing
(broken-symlinks and their count), the copy an interrupted create left
(incomplete), what an interrupted delete left (partly-deleted), a
directory in data/ that is not a snapshot (unknown), and a latest link
that is missing or broken. The status is 1 when one is unreadable,
incomplete, partly-deleted or a broken latest.
HELP
    exit 0
}

run() {
    local data number name broken count=0 errors=0
    reject_options check "$@"
    enter_repo BACKUP_DIR
    data="$BACKUP_DIR/data"
    while IFS=$'\t' read -r number _ name; do
        count=$((count + 1))
        if [ ! -r "$data/$name" ] || [ ! -x "$data/$name" ]; then
            printf '%s\tunreadable\n' "$number"
            errors=$((errors + 1))
            continue
        fi
        broken=$(find "$data/$name" -xtype l 2>/dev/null | wc -l || true)
        if [ "$broken" -gt 0 ]; then
            printf '%s\tbroken-symlinks\t%s\n' "$number" "$broken"
        fi
    done < <(snapshot_entries)
    while IFS= read -r name; do
        case "$name" in
            .partial-*) printf '%s\tincomplete\n' "$name" ;;
            .deleting-*) printf '%s\tpartly-deleted\n' "$name" ;;
            .*) continue ;;
            *) printf '%s\tunknown\n' "$(escaped "$name")"; continue ;;
        esac
        errors=$((errors + 1))
    done < <(find "$data" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' 2>/dev/null |
        LC_ALL=C awk -v numbered="$NUMBERED" -v unnumbered="$UNNUMBERED" '$0 !~ numbered && $0 !~ unnumbered' | LC_ALL=C sort)
    if [ -L "$data/latest" ] && [ ! -d "$data/latest" ]; then
        printf 'latest\tbroken\n'
        errors=$((errors + 1))
    elif [ "$count" -gt 0 ] && [ ! -L "$data/latest" ]; then
        printf 'latest\tmissing\n'
    fi
    say "checked $count snapshots, $errors errors"
    [ "$errors" -eq 0 ]
}
