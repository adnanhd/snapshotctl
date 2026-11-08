# hlinkctl snapshot command
# Create a new backup snapshot

# parse_snapshot_options: set DRY_RUN and FORCE_FULL from the options and
# refuse anything else, so that a mistyped flag never turns into a real
# snapshot.
parse_snapshot_options() {
    DRY_RUN=false
    FORCE_FULL=false
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --dry-run)
                DRY_RUN=true
                ;;
            --force-full|--create)
                FORCE_FULL=true
                ;;
            -h|--help)
                usage 0
                ;;
            *)
                die "snapshot: unknown option '$1'" $EXIT_INVALID_ARGS
                ;;
        esac
        shift
    done
}

perform_backup() {
    local source_dir="$1"
    shift
    local backup_dir="$1"
    shift

    # "$@" is the command line's options, already checked by
    # parse_snapshot_options; they are passed on unchanged to a parent
    # repository's snapshot below, so a --dry-run stays a dry run there.

    local DATETIME
    DATETIME=$(date '+%Y-%m-%d_%H:%M:%S')

    local data_dir="${backup_dir}/data"
    local logs_dir="${backup_dir}/logs"

    # A dry run creates no directory and writes no log: it must leave the
    # backup storage as it was.
    if [ "$DRY_RUN" != true ]; then
        mkdir -p "${data_dir}" "${logs_dir}"
    fi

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
    local LOG_PARAM=(--log-file="${log_file}")
    if [ "$DRY_RUN" = true ]; then
        echo "Dry run mode enabled. No changes will be made."
        DRY_RUN_FLAG="--dry-run"
        LOG_PARAM=()
    fi

    # Build exclusion parameters using common.sh function
    build_exclude_params "rsync"

    echo "Starting backup of '${source_dir}' to '${backup_path}'..."
    rsync $DRY_RUN_FLAG --partial --archive --verbose --delete \
        "${source_dir}/" \
        "${LINK_DEST_PARAM[@]}" \
        "${EXCLUDE_PARAMS[@]}" \
        "${LOG_PARAM[@]}" \
        "${backup_path}"

    if [ "$DRY_RUN" != true ]; then
        echo "Updating 'latest' symlink..."
        # Use rm -f to safely remove symlink (not rm -rf which could delete directory contents)
        if [ -L "${latest_link}" ] || [ -e "${latest_link}" ]; then
            rm -f "${latest_link}"
        fi
        ln -s "${backup_path}" "${latest_link}"
    fi

    echo "Backup of '${source_dir}' completed."

    local parent_repo
    # Search from the repository root (the current directory), not from
    # SOURCE_DIR: a SOURCE_DIR below the root would find this repository's
    # own .myrsyncbackup and snapshot it again.
    parent_repo=$(find_parent_repo "$(pwd)" ".myrsyncbackup") || true
    if [ -n "${parent_repo:-}" ]; then
        echo "Found parent backup repository at '${parent_repo}'."
        echo "Initiating backup for the parent repository..."
        ( cd "${parent_repo}" && exec "$SCRIPT_PATH" snapshot "$@" )
    fi
}

run() {
    parse_snapshot_options "$@"

    local repo_root
    repo_root=$(find_repo_root "$(pwd)" ".myrsyncbackup") || {
        echo "No backup repository found in the current directory or its parents (missing .myrsyncbackup)."
        exit 1
    }
    cd "$repo_root" || exit 1

    require_config ".myrsyncbackup" SOURCE_DIR BACKUP_DIR

    perform_backup "$SOURCE_DIR" "$BACKUP_DIR" "$@"
}
