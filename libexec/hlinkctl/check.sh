# hlinkctl check command
# Verify integrity of backup snapshots

run() {
    reject_options check "$@"
    local repo_root
    repo_root=$(find_repo_root "$(pwd)" ".myrsyncbackup") || {
        echo "No backup repository found (missing .myrsyncbackup)."
        exit 1
    }
    cd "$repo_root" || exit 1

    require_config ".myrsyncbackup" BACKUP_DIR

    local data_dir="${BACKUP_DIR}/data"
    if [ ! -d "$data_dir" ]; then
        echo "Data directory ${data_dir} does not exist. No snapshots to check."
        exit 0
    fi

    local snapshots
    mapfile -t snapshots < <(find "$data_dir" -maxdepth 1 -mindepth 1 -type d ! -name "latest" -printf "%f\n" | sort)
    local total="${#snapshots[@]}"

    if [ "$total" -eq 0 ]; then
        echo "No snapshots to check."
        exit 0
    fi

    echo "Checking $total snapshot(s) in ${BACKUP_DIR}..."
    echo

    local errors=0
    for snapshot in "${snapshots[@]}"; do
        local snapshot_path="${data_dir}/${snapshot}"
        printf "Checking %s... " "$snapshot"

        # Check if directory is readable
        if [ ! -r "$snapshot_path" ]; then
            echo "ERROR: Not readable"
            ((errors++))
            continue
        fi

        # Count files and check for broken symlinks
        local file_count broken_links
        file_count=$(find "$snapshot_path" -type f 2>/dev/null | wc -l)
        broken_links=$(find "$snapshot_path" -xtype l 2>/dev/null | wc -l)

        if [ "$broken_links" -gt 0 ]; then
            echo "WARNING: $file_count files, $broken_links broken symlinks"
        else
            echo "OK ($file_count files)"
        fi
    done

    echo
    # Check latest symlink
    local latest_link="${data_dir}/latest"
    if [ -L "$latest_link" ]; then
        if [ -d "$latest_link" ]; then
            local target
            target=$(readlink "$latest_link")
            echo "Latest symlink: OK (-> $target)"
        else
            echo "Latest symlink: BROKEN (target does not exist)"
            ((errors++))
        fi
    else
        echo "Latest symlink: MISSING"
    fi

    echo
    if [ "$errors" -gt 0 ]; then
        echo "Check completed with $errors error(s)."
        exit 1
    else
        echo "Check completed. All snapshots OK."
    fi
}
