# snapshotctl check: one record per problem found in the snapshots

show_help() {
    help_print check
    exit 0
}

run() {
    local data number name broken live count=0 errors=0
    reject_options check "$@"
    enter_repo BACKUP_DIR
    data="$BACKUP_DIR/data"
    # under the sequence lock no snapshot shows or goes and latest stays;
    # what a create or a delete still running holds is no leftover
    lock_sequence shared
    live=$(live_copies)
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
        ! listed "$name" "$live" || continue
        case "$name" in
            .partial-*) printf '%s\tincomplete\n' "$name" ;;
            .deleting-*) printf '%s\tpartly-deleted\n' "$name" ;;
            .*) continue ;;
            *) printf '%s\tunknown\n' "$(escaped "$name")"; continue ;;
        esac
        errors=$((errors + 1))
    done < <(find "$data" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' 2>/dev/null |
        LC_ALL=C awk -v numbered="$NUMBERED" '$0 !~ numbered' | LC_ALL=C sort)
    if [ -L "$data/latest" ] && [ ! -d "$data/latest" ]; then
        printf 'latest\tbroken\n'
        errors=$((errors + 1))
    elif [ "$count" -gt 0 ] && [ ! -L "$data/latest" ]; then
        printf 'latest\tmissing\n'
    fi
    unlock_sequence
    say "checked $count snapshots, $errors errors"
    [ "$errors" -eq 0 ]
}
