# rsnap snapshot command
# Create a new backup snapshot

perform_backup() {
    local source_dir="$1"
    shift
    local backup_dir="$1"
    shift

    local DRY_RUN=false
    local FORCE_FULL=false

    while [[ $# -gt 0 ]]; do
        case "$1" in
            --dry-run)
                DRY_RUN=true
                shift
                ;;
            --force-full|--create)
                FORCE_FULL=true
                shift
                ;;
            *)
                echo "Unknown option: $1"
                shift
                ;;
        esac
    done

    local DATETIME
    DATETIME=$(date '+%Y-%m-%d_%H:%M:%S')

    local data_dir="${backup_dir}/data"
    local logs_dir="${backup_dir}/logs"

    mkdir -p "${data_dir}" "${logs_dir}"

    local backup_path="${data_dir}/${DATETIME}"
    local latest_link="${data_dir}/latest"
    local log_file="${logs_dir}/${DATETIME}.log"

    local LINK_DEST_PARAM=()
    if [ "$FORCE_FULL" = true ]; then
        echo "Force full backup enabled: performing a full backup without incremental linking."
    elif [ -L "${latest_link}" ] && [ -d "${latest_link}" ]; then
        echo "Using incremental backup (hard links from '${latest_link}')."
        LINK_DEST_PARAM=(--link-dest="${latest_link}")
    else
        echo "No previous backup found. Performing a full backup."
    fi

    local DRY_RUN_FLAG=""
    if [ "$DRY_RUN" = true ]; then
        echo "Dry run mode enabled. No changes will be made."
        DRY_RUN_FLAG="--dry-run"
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

    echo "Starting backup of '${source_dir}' to '${backup_path}'..."
    rsync $DRY_RUN_FLAG --partial --archive --verbose --delete \
        "${source_dir}/" \
        "${LINK_DEST_PARAM[@]}" \
        "${exclude_params[@]}" \
        --log-file="${log_file}" \
        "${backup_path}"

    if [ "$DRY_RUN" != true ]; then
        echo "Updating 'latest' symlink..."
        rm -rf "${latest_link}"
        ln -s "${backup_path}" "${latest_link}"
    fi

    echo "Backup of '${source_dir}' completed."

    local parent_repo
    parent_repo=$(find_parent_repo "${source_dir}" ".myrsyncbackup") || true
    if [ -n "${parent_repo:-}" ]; then
        echo "Found parent backup repository at '${parent_repo}'."
        echo "Initiating backup for the parent repository..."
        ( cd "${parent_repo}" && exec "$SCRIPT_PATH" snapshot "$@" )
    fi
}

run() {
    local repo_root
    repo_root=$(find_repo_root "$(pwd)" ".myrsyncbackup") || {
        echo "No backup repository found in the current directory or its parents (missing .myrsyncbackup)."
        exit 1
    }
    cd "$repo_root" || exit 1

    require_config ".myrsyncbackup" SOURCE_DIR BACKUP_DIR

    perform_backup "$SOURCE_DIR" "$BACKUP_DIR" "$@"
}
