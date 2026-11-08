# hlinkctl size command
# Display the size of a snapshot using du -sh

run() {
    reject_options size "$@"
    local repo_root snapshot data_dir

    repo_root=$(find_repo_root "$(pwd)" ".myrsyncbackup") || {
        echo "No backup repository found (missing .myrsyncbackup)."
        exit 1
    }
    cd "$repo_root" || exit 1

    require_config ".myrsyncbackup" BACKUP_DIR

    data_dir="${BACKUP_DIR}/data"

    local snapshots
    mapfile -t snapshots < <(find "$data_dir" -maxdepth 1 -mindepth 1 -type d ! -name "latest" -printf "%f\n" | sort)
    if [ ${#snapshots[@]} -eq 0 ]; then
        echo "No snapshots available."
        exit 1
    fi

    echo "Available snapshots:"
    if select_from_list "Enter the number of the snapshot to check size: " snapshots "snapshot"; then
        snapshot="$SELECTED_VALUE"
    else
        exit 1
    fi

    echo "Size information for snapshot '$snapshot':"
    du -sh "${data_dir}/${snapshot}"
}
