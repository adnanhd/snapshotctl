# hlinkctl restore command
# Restore a backup snapshot into the repository root

run() {
    # Parse options first, so that a bad option is refused before anything else
    local delete_flag=false
    local snapshot=""
    local exclude_params=()

    while [ $# -gt 0 ]; do
        case "$1" in
            --delete)
                delete_flag=true
                shift
                ;;
            --exclude=*)
                exclude_params+=("$1")
                shift
                ;;
            --exclude)
                shift
                if [ $# -gt 0 ]; then
                    exclude_params+=(--exclude="$1")
                    shift
                fi
                ;;
            -h|--help)
                usage 0
                ;;
            -*)
                die "restore: unknown option '$1'" $EXIT_INVALID_ARGS
                ;;
            *)
                if [ -z "$snapshot" ]; then
                    snapshot="$1"
                fi
                shift
                ;;
        esac
    done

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

    # If snapshot provided, validate it exists
    if [ -n "$snapshot" ]; then
        local valid=false
        for snap in "${snapshots[@]}"; do
            if [ "$snap" = "$snapshot" ]; then
                valid=true
                break
            fi
        done
        if [ "$valid" = false ]; then
            echo "Error: Snapshot '$snapshot' not found."
            echo "Available snapshots:"
            for snap in "${snapshots[@]}"; do
                echo "  - $snap"
            done
            exit 1
        fi
    else
        # Interactive selection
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

    local snapshot_path="${data_dir}/${snapshot}"

    # Confirm before restore
    echo "This will restore snapshot '${snapshot}' to: $(pwd)"
    if [ "$delete_flag" = true ]; then
        echo "WARNING: --delete flag is set. Files not in the snapshot will be DELETED."
    fi
    read -rp "Continue? [yN] " ans
    if [[ ! "$ans" =~ ^[Yy]$ ]]; then
        echo "Aborted."
        exit 0
    fi

    # Build rsync command
    local rsync_opts=(--archive --verbose)
    if [ "$delete_flag" = true ]; then
        rsync_opts+=(--delete)
    fi

    echo "Restoring snapshot '${snapshot}' from '${snapshot_path}' into the repository root '$(pwd)'..."
    rsync "${snapshot_path}/" "./" "${rsync_opts[@]}" "${exclude_params[@]}"
    echo "Restore completed."
}
