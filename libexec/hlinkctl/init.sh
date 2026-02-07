# hlinkctl init command
# Initialize a backup repository

run() {
    local src
    if [ $# -gt 0 ] && [ -d "$1" ]; then
        src=$(realpath "$1")
    else
        src=$(pwd)
    fi

    if [ -f "$src/.myrsyncbackup" ]; then
        echo "Rsync backup repository already initialized in '$src'. Skipping initialization."
        exit 0
    fi

    local safe_name
    safe_name=$(echo "$src" | sed 's/!/!!/g' | sed 's/\//!/g')
    local backup_dir="${RSYNC_BACKUP_ROOT}/${safe_name}"
    mkdir -p "${backup_dir}"

    cat > "$src/.myrsyncbackup" <<EOF
# Backup repository configuration for ${src}
SOURCE_DIR="./"
BACKUP_DIR="${backup_dir}"
EOF

    echo "Initialized rsync backup repository for '${src}'."
    echo "Backup storage is located at '${backup_dir}'."
}
