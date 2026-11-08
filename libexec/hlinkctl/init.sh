# hlinkctl init command
# Initialize a backup repository

run() {
    local path=""
    while [ $# -gt 0 ]; do
        case "$1" in
            -h|--help)
                usage 0
                ;;
            -*)
                die "init takes no options: '$1'" $EXIT_INVALID_ARGS
                ;;
            *)
                [ -z "$path" ] || die "init takes at most one path." $EXIT_INVALID_ARGS
                path="$1"
                ;;
        esac
        shift
    done

    local src
    if [ -n "$path" ]; then
        [ -d "$path" ] || die "'$path' is not a directory." $EXIT_INVALID_ARGS
        src=$(realpath "$path")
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
