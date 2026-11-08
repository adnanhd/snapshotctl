# hlinkctl prune command
# Prune backup snapshots from the repository

# Source the shared prune library
source "$LIB_DIR/prune.sh"

# Configure item type for messages
ITEM_TYPE="snapshot"
ITEM_TYPE_PLURAL="snapshots"

# Module-level variables set during run()
_DATA_DIR=""

# Callback: List all snapshots and populate PRUNE_ITEMS array
list_items() {
    mapfile -t PRUNE_ITEMS < <(find "${_DATA_DIR}" -maxdepth 1 -mindepth 1 -type d ! -name "latest" -printf "%f\n" | sort)
}

# Callback: Delete a single snapshot
delete_item() {
    local snapshot="$1"
    rm -rf "${_DATA_DIR}/${snapshot}"
}

# Callback: Format a snapshot for display
format_item() {
    local snapshot="$1"
    echo "${_DATA_DIR}/${snapshot}"
}

run() {
    parse_prune_options "$@"   # refuse a bad option before anything else
    local repo_root
    repo_root=$(find_repo_root "$(pwd)" ".myrsyncbackup") || {
        echo "No backup repository found (missing .myrsyncbackup)."
        exit 1
    }
    cd "$repo_root" || exit 1

    require_config ".myrsyncbackup" BACKUP_DIR

    _DATA_DIR="${BACKUP_DIR}/data"
    if [ ! -d "${_DATA_DIR}" ]; then
        echo "Data directory ${_DATA_DIR} does not exist. No snapshots to prune."
        exit 0
    fi

    run_prune "$@"
}
