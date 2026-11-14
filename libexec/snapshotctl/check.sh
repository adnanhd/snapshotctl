# snapshotctl check: one record per problem found in the snapshots

run() {
    local data id broken count=0 errors=0
    reject_options check "$@"
    enter_repo BACKUP_DIR
    data="$BACKUP_DIR/data"
    while IFS=$'\t' read -r id _; do
        count=$((count + 1))
        if [ ! -r "$data/$id" ] || [ ! -x "$data/$id" ]; then
            printf '%s\tunreadable\n' "$id"
            errors=$((errors + 1))
            continue
        fi
        broken=$(find "$data/$id" -xtype l 2>/dev/null | wc -l || true)
        if [ "$broken" -gt 0 ]; then
            printf '%s\tbroken-symlinks\t%s\n' "$id" "$broken"
        fi
    done < <(snapshot_dates)
    while IFS= read -r id; do
        case "$id" in
            .partial-*) printf '%s\tincomplete\n' "$id" ;;
            .deleting-*) printf '%s\tpartly-deleted\n' "$id" ;;
            *) continue ;;
        esac
        errors=$((errors + 1))
    done < <(find "$data" -mindepth 1 -maxdepth 1 -name '.*' -printf '%f\n' 2>/dev/null | LC_ALL=C sort)
    if [ -L "$data/latest" ] && [ ! -d "$data/latest" ]; then
        printf 'latest\tbroken\n'
        errors=$((errors + 1))
    elif [ "$count" -gt 0 ] && [ ! -L "$data/latest" ]; then
        printf 'latest\tmissing\n'
    fi
    say "checked $count snapshots, $errors errors"
    [ "$errors" -eq 0 ]
}
