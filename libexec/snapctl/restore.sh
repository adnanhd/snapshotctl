# rsnap restore command
# Restore a backup snapshot to the current directory

run() {
    local repo_root
    repo_root=$(find_repo_root "$(pwd)" ".myrsyncbackup") || {
        echo "No backup repository found in the current directory or its parents (missing .myrsyncbackup)."
        exit 1
    }
    cd "$repo_root" || exit 1

    require_config ".myrsyncbackup" BACKUP_DIR

    local data_dir="${BACKUP_DIR}/data"
    mapfile -t snapshots < <(find "${data_dir}" -maxdepth 1 -mindepth 1 -type d ! -name "latest" -printf "%f\n" | sort)
    if [ ${#snapshots[@]} -eq 0 ]; then
        echo "No snapshots available to restore."
        exit 1
    fi

    local snapshot=""
    if [ $# -gt 0 ]; then
        snapshot="$1"
    else
        echo "Available snapshots:"
        local i=1
        for snap in "${snapshots[@]}"; do
            echo "  $i) $snap"
            ((i++))
        done
        read -rp "Enter the number of the snapshot to restore: " choice
        if ! [[ "$choice" =~ ^[0-9]+$ ]] || [ "$choice" -lt 1 ] || [ "$choice" -gt "${#snapshots[@]}" ]; then
            echo "Invalid selection."
            exit 1
        fi
        snapshot="${snapshots[$((choice-1))]}"
    fi

    # Build exclusion parameters
    local exclude_params=()
    if declare -p EXCLUDES >/dev/null 2>&1; then
        for ex in "${EXCLUDES[@]}"; do
            exclude_params+=(--exclude="$ex")
        done
    else
        exclude_params+=(--exclude=".cache" --exclude="tmp" --exclude="__pycache__")
    fi

    local snapshot_path="${data_dir}/${snapshot}"
    echo "Restoring snapshot '${snapshot}' from '${snapshot_path}' to the current directory..."
    rsync "${snapshot_path}/" "./" \
        --archive --verbose --delete "${exclude_params[@]}"
    echo "Restore completed."
}
