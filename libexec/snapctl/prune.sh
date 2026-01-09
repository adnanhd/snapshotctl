# rsnap prune command
# Prune backup snapshots from the repository

run() {
    local mode="" value=""
    if [ $# -gt 0 ]; then
        while [ $# -gt 0 ]; do
            case "$1" in
                --last)
                    if [ -n "$mode" ]; then
                        echo "Error: Options --last, --first, --older, --newer, and --all are mutually exclusive."
                        exit 1
                    fi
                    mode="last"
                    shift
                    if [ $# -gt 0 ] && [[ "$1" =~ ^[0-9]+$ ]]; then
                        value="$1"
                        shift
                    else
                        echo "Error: You must provide a numeric value for --last."
                        exit 1
                    fi
                    ;;
                --first)
                    if [ -n "$mode" ]; then
                        echo "Error: Options --last, --first, --older, --newer, and --all are mutually exclusive."
                        exit 1
                    fi
                    mode="first"
                    shift
                    if [ $# -gt 0 ] && [[ "$1" =~ ^[0-9]+$ ]]; then
                        value="$1"
                        shift
                    else
                        echo "Error: You must provide a numeric value for --first."
                        exit 1
                    fi
                    ;;
                --older)
                    if [ -n "$mode" ]; then
                        echo "Error: Options --last, --first, --older, --newer, and --all are mutually exclusive."
                        exit 1
                    fi
                    mode="older"
                    shift
                    if [ $# -gt 0 ] && [[ "$1" =~ ^[0-9]+$ ]]; then
                        value="$1"
                        shift
                    else
                        echo "Error: You must provide a numeric value (in days) for --older."
                        exit 1
                    fi
                    ;;
                --newer)
                    if [ -n "$mode" ]; then
                        echo "Error: Options --last, --first, --older, --newer, and --all are mutually exclusive."
                        exit 1
                    fi
                    mode="newer"
                    shift
                    if [ $# -gt 0 ] && [[ "$1" =~ ^[0-9]+$ ]]; then
                        value="$1"
                        shift
                    else
                        echo "Error: You must provide a numeric value (in days) for --newer."
                        exit 1
                    fi
                    ;;
                --all)
                    if [ -n "$mode" ]; then
                        echo "Error: Options --last, --first, --older, --newer, and --all are mutually exclusive."
                        exit 1
                    fi
                    mode="all"
                    shift
                    ;;
                *)
                    echo "Unknown option: $1"
                    usage
                    ;;
            esac
        done
    fi

    if [ -z "$mode" ]; then
        mode="interactive"
    fi

    local repo_root
    repo_root=$(find_repo_root "$(pwd)" ".myrsyncbackup") || {
        echo "No backup repository found (missing .myrsyncbackup)."
        exit 1
    }
    cd "$repo_root" || exit 1

    require_config ".myrsyncbackup" BACKUP_DIR

    local data_dir="${BACKUP_DIR}/data"
    if [ ! -d "${data_dir}" ]; then
        echo "Data directory ${data_dir} does not exist. No snapshots to purge."
        exit 0
    fi

    local backups
    mapfile -t backups < <(find "${data_dir}" -maxdepth 1 -mindepth 1 -type d ! -name "latest" -printf "%f\n" | sort)
    local total="${#backups[@]}"
    echo "Total snapshots found: $total"

    if [ "$mode" != "interactive" ]; then
        case "$mode" in
            last)
                if [ "$total" -lt "$value" ]; then
                    echo "Error: Total snapshots ($total) is less than the number to remove ($value)."
                    exit 1
                fi
                echo "Prune option --last: The following newest $value snapshots will be removed:"
                for (( i = total - value; i < total; i++ )); do
                    echo "- ${data_dir}/${backups[i]}"
                done
                ;;
            first)
                if [ "$total" -lt "$value" ]; then
                    echo "Error: Total snapshots ($total) is less than the number to remove ($value)."
                    exit 1
                fi
                echo "Prune option --first: The following oldest $value snapshots will be removed:"
                for (( i = 0; i < value; i++ )); do
                    echo "- ${data_dir}/${backups[i]}"
                done
                ;;
            older)
                local current_epoch
                current_epoch=$(date +%s)
                local cutoff=$(( current_epoch - value * 86400 ))
                local found=0
                echo "Prune option --older: The following snapshots older than $value days (cutoff: $(date -d @$cutoff)) will be removed:"
                for backup in "${backups[@]}"; do
                    local backup_epoch
                    backup_epoch=$(parse_timestamp "$backup")
                    if [ "$backup_epoch" -lt "$cutoff" ]; then
                        echo "- ${data_dir}/$backup"
                        found=$(( found + 1 ))
                    fi
                done
                if [ "$found" -eq 0 ]; then
                    echo "No snapshots older than $value days found."
                    exit 0
                fi
                ;;
            newer)
                local current_epoch
                current_epoch=$(date +%s)
                local cutoff=$(( current_epoch - value * 86400 ))
                local found=0
                echo "Prune option --newer: The following snapshots newer than $value days (cutoff: $(date -d @$cutoff)) will be removed:"
                for backup in "${backups[@]}"; do
                    local backup_epoch
                    backup_epoch=$(parse_timestamp "$backup")
                    if [ "$backup_epoch" -gt "$cutoff" ]; then
                        echo "- ${data_dir}/$backup"
                        found=$(( found + 1 ))
                    fi
                done
                if [ "$found" -eq 0 ]; then
                    echo "No snapshots newer than $value days found."
                    exit 0
                fi
                ;;
            all)
                if [ "$total" -eq 0 ]; then
                    echo "No snapshots to purge."
                    exit 0
                fi
                echo "Prune option --all: All snapshots will be removed:"
                for backup in "${backups[@]}"; do
                    echo "- ${data_dir}/$backup"
                done
                ;;
            *)
                echo "Unknown prune mode: $mode"
                usage
                ;;
        esac
        read -rp "Do you want to permanently delete these snapshots [yN]? " ans
        if [[ "$ans" =~ ^[Yy]$ ]]; then
            case "$mode" in
                last)
                    for (( i = total - value; i < total; i++ )); do
                        rm -rf "${data_dir}/${backups[i]}"
                    done
                    ;;
                first)
                    for (( i = 0; i < value; i++ )); do
                        rm -rf "${data_dir}/${backups[i]}"
                    done
                    ;;
                older)
                    for backup in "${backups[@]}"; do
                        local backup_epoch
                        backup_epoch=$(parse_timestamp "$backup")
                        if [ "$backup_epoch" -lt "$cutoff" ]; then
                            rm -rf "${data_dir}/$backup"
                        fi
                    done
                    ;;
                newer)
                    for backup in "${backups[@]}"; do
                        local backup_epoch
                        backup_epoch=$(parse_timestamp "$backup")
                        if [ "$backup_epoch" -gt "$cutoff" ]; then
                            rm -rf "${data_dir}/$backup"
                        fi
                    done
                    ;;
                all)
                    for backup in "${backups[@]}"; do
                        rm -rf "${data_dir}/$backup"
                    done
                    ;;
            esac
            echo "Snapshots removed."
        else
            echo "Aborted."
        fi
    else
        # Interactive mode
        echo "Interactive mode: Enter the snapshot numbers to purge (separated by spaces), or type 'all' to purge all snapshots:"
        echo "Available snapshots:"
        local i=1
        for backup in "${backups[@]}"; do
            echo "  $i) $backup"
            ((i++))
        done
        read -rp "Your selection: " selection
        if [ "$selection" = "all" ]; then
            echo "About to purge ALL snapshots."
            read -rp "Do you want to permanently delete these snapshots [yN]? " ans
            if [[ "$ans" =~ ^[Yy]$ ]]; then
                for backup in "${backups[@]}"; do
                    rm -rf "${data_dir}/$backup"
                done
                echo "All snapshots removed."
            else
                echo "Aborted."
            fi
        else
            local indices=($selection)
            echo "The following snapshots will be removed:"
            for index in "${indices[@]}"; do
                if ! [[ "$index" =~ ^[0-9]+$ ]]; then
                    echo "Invalid input: '$index' is not a number."
                    exit 1
                fi
                if [ "$index" -lt 1 ] || [ "$index" -gt "$total" ]; then
                    echo "Invalid selection: $index is out of range (1-$total)."
                    exit 1
                fi
                echo "- ${data_dir}/${backups[$(( index - 1 ))]}"
            done
            read -rp "Do you want to permanently delete these snapshots [yN]? " ans
            if [[ "$ans" =~ ^[Yy]$ ]]; then
                for index in "${indices[@]}"; do
                    rm -rf "${data_dir}/${backups[$(( index - 1 ))]}"
                done
                echo "Snapshots removed."
            else
                echo "Aborted."
            fi
        fi
    fi
}
