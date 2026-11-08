# hlinkctl diff command
# Compare two snapshots

run() {
    reject_options diff "$@"
    local repo_root snapshot1 snapshot2 data_dir

    repo_root=$(find_repo_root "$(pwd)" ".myrsyncbackup") || {
         echo "No backup repository found (missing .myrsyncbackup)."
         exit 1
    }
    cd "$repo_root" || exit 1

    require_config ".myrsyncbackup" BACKUP_DIR

    data_dir="${BACKUP_DIR}/data"
    if [ ! -d "$data_dir" ]; then
         echo "Data directory ${data_dir} does not exist."
         exit 1
    fi

    # List snapshots in ascending order
    local snapshots
    mapfile -t snapshots < <(find "$data_dir" -maxdepth 1 -mindepth 1 -type d ! -name "latest" -printf "%f\n" | sort)
    if [ ${#snapshots[@]} -eq 0 ]; then
         echo "No snapshots available."
         exit 1
    fi

    echo "Available snapshots for comparison:"
    local i=1
    for s in "${snapshots[@]}"; do
        echo "  $i) $s"
        ((i++))
    done

    # Prompt for the first snapshot
    read -rp "Enter the number of the first snapshot for diff (or press Enter for current state): " choice
    if [ -z "$choice" ]; then
        snapshot1="current"
    elif [[ "$choice" =~ ^[0-9]+$ ]]; then
        if [ "$choice" -lt 1 ] || [ "$choice" -gt "${#snapshots[@]}" ]; then
            echo "Invalid selection."
            exit 1
        fi
        snapshot1="${snapshots[$((choice-1))]}"
    else
        echo "Invalid input."
        exit 1
    fi

    # Prompt for the second snapshot (must choose from snapshots)
    read -rp "Enter the number of the snapshot to compare with: " choice
    if ! [[ "$choice" =~ ^[0-9]+$ ]] || [ "$choice" -lt 1 ] || [ "$choice" -gt "${#snapshots[@]}" ]; then
        echo "Invalid selection."
        exit 1
    fi
    snapshot2="${snapshots[$((choice-1))]}"

    if [ "$snapshot1" = "current" ]; then
        echo "Comparing live state (current directory) with snapshot '$snapshot2'..."
        diff -r "$(pwd)" "${data_dir}/${snapshot2}" || true
    else
        echo "Comparing snapshot '$snapshot1' with snapshot '$snapshot2'..."
        diff -r "${data_dir}/${snapshot1}" "${data_dir}/${snapshot2}" || true
    fi
    echo "Diff complete."
}
