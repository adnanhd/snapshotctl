# rsnap size command
# Display the size of a snapshot using du -sh

run() {
    local repo_root snapshot data_dir

    repo_root=$(find_repo_root "$(pwd)" ".myrsyncbackup") || {
        echo "No backup repository found (missing .myrsyncbackup)."
        exit 1
    }
    cd "$repo_root" || exit 1
    source ".myrsyncbackup" || {
        echo "Error: .myrsyncbackup not found."
        exit 1
    }
    if [ -z "${BACKUP_DIR:-}" ]; then
        echo "Invalid .myrsyncbackup file (BACKUP_DIR not defined)."
        exit 1
    fi

    data_dir="${BACKUP_DIR}/data"

    local snapshots
    mapfile -t snapshots < <(find "$data_dir" -maxdepth 1 -mindepth 1 -type d ! -name "latest" -printf "%f\n" | sort)
    if [ ${#snapshots[@]} -eq 0 ]; then
        echo "No snapshots available."
        exit 1
    fi

    echo "Available snapshots:"
    local i=1
    for snap in "${snapshots[@]}"; do
        echo "  $i) $snap"
        ((i++))
    done
    read -rp "Enter the number of the snapshot to check size: " choice
    if ! [[ "$choice" =~ ^[0-9]+$ ]] || [ "$choice" -lt 1 ] || [ "$choice" -gt "${#snapshots[@]}" ]; then
        echo "Invalid selection."
        exit 1
    fi
    snapshot="${snapshots[$((choice-1))]}"

    echo "Size information for snapshot '$snapshot':"
    du -sh "${data_dir}/${snapshot}"
}
