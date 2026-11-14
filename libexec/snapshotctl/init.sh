# snapshotctl init: make a directory a backup source

show_help() {
    cat <<'HELP'
Usage:
  snapshotctl init [-n] [<path>]

Make <path>, or the current directory, a backup source: write its
.myrsyncbackup and create its storage directory under $RSYNC_BACKUP_ROOT,
named after the directory's path. initialise is an alias.

Options:
  -n, --dry-run  Report what would be written and write nothing.
HELP
    exit 0
}

run() {
    local path="" DRY_RUN=false storage
    while [ $# -gt 0 ]; do
        case "$1" in
            -n|--dry-run) DRY_RUN=true ;;
            -h|--help) show_help ;;
            -*) die "init: unknown option '$1'" $EXIT_INVALID_ARGS ;;
            *)
                [ -z "$path" ] || die "init takes at most one path." $EXIT_INVALID_ARGS
                path="$1"
                ;;
        esac
        shift
    done
    [ -z "$path" ] || [ -d "$path" ] || die "'$path' is not a directory." $EXIT_INVALID_ARGS
    REPO_ROOT=$(realpath "${path:-.}")
    if [ -f "$REPO_ROOT/$CONFIG" ]; then
        say "$REPO_ROOT holds a $CONFIG already."
        return 0
    fi
    storage=$(storage_for "$RSYNC_BACKUP_ROOT" "$REPO_ROOT")
    if [ "$DRY_RUN" = true ]; then
        say "would write $REPO_ROOT/$CONFIG and create $storage"
        return 0
    fi
    open_log
    mkdir -p "$storage"
    write_config "$REPO_ROOT/$CONFIG" SOURCE_DIR=./ BACKUP_DIR="$storage"
    say "initialised $REPO_ROOT, storage $storage"
}
