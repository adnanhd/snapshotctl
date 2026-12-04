# bash completion for snapshotctl: commands, options, directories where one
# is wanted, the snapshot numbers list prints, and the paths in a snapshot
# after its number

# _snapshotctl_dirs: the directories that begin with cur
_snapshotctl_dirs() {
    mapfile -t COMPREPLY < <(compgen -d -- "$cur")
    compopt -o filenames 2>/dev/null
}

# _snapshotctl_ids DIR: the snapshot numbers that begin with cur, of the source of DIR
_snapshotctl_ids() {
    mapfile -t COMPREPLY < <(compgen -W "$(snapshotctl -C "$1" list </dev/null 2>/dev/null | cut -f1)" -- "$cur")
}

# _snapshotctl_paths DIR ID: the paths that begin with cur in snapshot ID
# of the source of DIR, a directory with / after it
_snapshotctl_paths() {
    local dir path
    dir=$(bash -c 'dir=$(realpath -- "$1") || exit 1
        until [ -f "$dir/.snapshotctl" ]; do [ "$dir" != / ] || exit 1; dir=$(dirname "$dir"); done
        cd "$dir" && source ./.snapshotctl >/dev/null 2>&1 || exit 1
        for snapshot in "$BACKUP_DIR/data/$2" "$BACKUP_DIR/data/$2"_*; do
            [ ! -d "$snapshot" ] || { printf %s "$snapshot"; exit 0; }
        done
        exit 1' _ "$1" "$2" 2>/dev/null) || return 0
    while IFS= read -r path; do
        [ -d "$dir/$path" ] && path+=/
        COMPREPLY+=("$path")
    done < <(cd "$dir" && compgen -f -- "$cur")
    compopt -o nospace 2>/dev/null
}

_snapshotctl() {
    local line=${COMP_LINE:0:COMP_POINT} cur previous word cmd="" value="" cdir=. opts=""
    local subcommands="init initialise create status watch list delete restore diff check"
    local -a words operands=()
    COMPREPLY=()
    read -ra words <<<"$line"
    [[ $line == *[[:space:]] || ${#words[@]} -eq 1 ]] && words+=("")
    cur=${words[-1]}
    previous=${words[-2]}
    # the directory -C names, the command, then the operands before cur, option values left out
    for word in "${words[@]:1:${#words[@]}-2}"; do
        if [ -n "$value" ]; then
            [ "$value" = C ] && cdir=${word/#\~/$HOME}
            value=""
            continue
        fi
        case $word in
            -C) if [ -z "$cmd" ]; then value=C; fi ;;
            --to|--exclude|--older|--newer|--first|--last|--except-last|-m|--message|--expires) value=1 ;;
            -*) ;;
            *) if [ -z "$cmd" ]; then cmd=$word; else operands+=("$word"); fi ;;
        esac
    done
    if [ -z "$cmd" ]; then
        if [ "$previous" = -C ]; then
            _snapshotctl_dirs
        else
            mapfile -t COMPREPLY < <(compgen -W "$subcommands -C -h --help" -- "$cur")
        fi
        return
    fi
    case $cmd in
        init|initialise) opts="-n --dry-run -h --help" ;;
        create) opts="-n --dry-run -m --message --expires --force-full --if-changed -h --help" ;;
        status) opts="-h --help" ;;
        watch) opts="-h --help" ;;
        list) opts="--human-readable --expired --surplus --older --newer --first --last --except-last -h --help" ;;
        delete) opts="-n --dry-run -h --help" ;;
        restore) opts="-n --dry-run --to --delete --exclude -h --help" ;;
        diff) opts="-h --help" ;;
        check) opts="-h --help" ;;
    esac
    case $previous in
        --to) _snapshotctl_dirs; return ;;
        --exclude|--older|--newer|--first|--last|--except-last|-m|--message|--expires) return ;;
    esac
    if [[ $cur == -* ]]; then
        mapfile -t COMPREPLY < <(compgen -W "$opts" -- "$cur")
        return
    fi
    case $cmd in
        init|initialise) [ ${#operands[@]} -gt 0 ] || _snapshotctl_dirs ;;
        list) [ ${#operands[@]} -gt 0 ] || mapfile -t COMPREPLY < <(compgen -W "config" -- "$cur") ;;
        delete) _snapshotctl_ids "$cdir" ;;
        diff) [ ${#operands[@]} -ge 2 ] || _snapshotctl_ids "$cdir" ;;
        restore)
            if [ ${#operands[@]} -eq 0 ]; then
                _snapshotctl_ids "$cdir"
            else
                _snapshotctl_paths "$cdir" "${operands[0]}"
            fi
            ;;
    esac
}

complete -F _snapshotctl snapshotctl
