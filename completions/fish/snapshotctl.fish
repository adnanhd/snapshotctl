# fish completion for snapshotctl: commands, options, directories where one
# is wanted, the snapshot numbers list prints with their dates, and the
# paths in a snapshot after its number

function __snapshotctl_args --argument-names want --description 'dir: the directory -C names; operands: the words after the command, options and their values left out'
    set -l words (commandline -opc)
    set -e words[1]
    set -l dir .
    set -l command ""
    set -l skip ""
    for word in $words
        if test -n "$skip"
            test $skip = C; and set dir (string replace -r '^~' -- $HOME $word)
            set skip ""
            continue
        end
        switch $word
            case -C
                test -z "$command"; and set skip C
            case --to --exclude --older --newer --first --last --except-last --expires
                set skip value
            case '-*'
            case '*'
                if test -z "$command"
                    set command $word
                else if test $want = operands
                    echo $word
                end
        end
    end
    test $want = dir; and echo $dir
end

function __snapshotctl_ids --description 'the snapshot numbers snapshotctl list prints, with their dates'
    snapshotctl -C (__snapshotctl_args dir) list </dev/null 2>/dev/null | cut -f1,2
end

function __snapshotctl_paths --description 'the paths in the snapshot that begin with the current token'
    set -l dir (bash -c 'dir=$(realpath -- "$1") || exit 1
        until [ -f "$dir/.snapshotctl" ]; do [ "$dir" != / ] || exit 1; dir=$(dirname "$dir"); done
        cd "$dir" && source ./.snapshotctl >/dev/null 2>&1 || exit 1
        for snapshot in "$BACKUP_DIR/data/$2" "$BACKUP_DIR/data/$2"_*; do
            [ ! -d "$snapshot" ] || { printf %s "$snapshot"; exit 0; }
        done
        exit 1' _ (__snapshotctl_args dir) (__snapshotctl_args operands)[1] 2>/dev/null); or return
    set -l cur (commandline -ct)
    for path in $dir/$cur*
        set -l name (string sub -s (math (string length -- $dir) + 2) -- $path)
        test -d $path; and set name $name/
        echo $name
    end
end

function __snapshotctl_operands_fewer_than --argument-names n --description 'whether the command has fewer than N operands before the current token'
    test (count (__snapshotctl_args operands)) -lt $n
end

complete -c snapshotctl -f
complete -c snapshotctl -n 'not __fish_seen_subcommand_from init create status watch list delete restore diff check initialise' -a init -d 'Make a directory a backup source'
complete -c snapshotctl -n 'not __fish_seen_subcommand_from init create status watch list delete restore diff check initialise' -a create -d 'Copy the source into a new snapshot'
complete -c snapshotctl -n 'not __fish_seen_subcommand_from init create status watch list delete restore diff check initialise' -a status -d 'Print the source and its storage'
complete -c snapshotctl -n 'not __fish_seen_subcommand_from init create status watch list delete restore diff check initialise' -a watch -d 'Print a record when the source changes'
complete -c snapshotctl -n 'not __fish_seen_subcommand_from init create status watch list delete restore diff check initialise' -a list -d 'Print each snapshot: number, date, size'
complete -c snapshotctl -n 'not __fish_seen_subcommand_from init create status watch list delete restore diff check initialise' -a delete -d 'Delete the snapshots named or piped in'
complete -c snapshotctl -n 'not __fish_seen_subcommand_from init create status watch list delete restore diff check initialise' -a restore -d 'Copy a snapshot, or paths in it, back'
complete -c snapshotctl -n 'not __fish_seen_subcommand_from init create status watch list delete restore diff check initialise' -a diff -d 'Print the paths that differ'
complete -c snapshotctl -n 'not __fish_seen_subcommand_from init create status watch list delete restore diff check initialise' -a check -d 'Print the problems found'
complete -c snapshotctl -n 'not __fish_seen_subcommand_from init create status watch list delete restore diff check initialise' -a initialise -d 'Same as init'
complete -c snapshotctl -n 'not __fish_seen_subcommand_from init create status watch list delete restore diff check initialise' -s C -x -a '(__fish_complete_directories (commandline -ct))' -d 'run in <dir>'
complete -c snapshotctl -s h -l help -d 'this help'
complete -c snapshotctl -n '__fish_seen_subcommand_from init initialise' -s n -l dry-run -d 'Report what would be written and write nothing.'
complete -c snapshotctl -n '__fish_seen_subcommand_from create' -s n -l dry-run -d 'Report what would be renamed and copied and write nothing.'
complete -c snapshotctl -n '__fish_seen_subcommand_from create' -s m -l message -x -d 'Keep <text> with the snapshot as its comment.'
complete -c snapshotctl -n '__fish_seen_subcommand_from create' -l expires -x -d 'Mark the snapshot safe to delete after Nd or YYYY-MM-DD.'
complete -c snapshotctl -n '__fish_seen_subcommand_from create' -l force-full -d 'Copy every file instead of hard-linking unchanged ones.'
complete -c snapshotctl -n '__fish_seen_subcommand_from create' -l if-changed -d 'Make none when nothing changed since the newest.'
complete -c snapshotctl -n '__fish_seen_subcommand_from list' -l human-readable -d 'Sizes in K, M, G, T instead of bytes.'
complete -c snapshotctl -n '__fish_seen_subcommand_from list' -l expired -d 'Only the snapshots whose create --expires date has passed.'
complete -c snapshotctl -n '__fish_seen_subcommand_from list' -l surplus -d 'All but the newest KEEP; none with KEEP unset.'
complete -c snapshotctl -n '__fish_seen_subcommand_from list' -l older -x -d 'Only the snapshots older than N days.'
complete -c snapshotctl -n '__fish_seen_subcommand_from list' -l newer -x -d 'Only the snapshots newer than N days.'
complete -c snapshotctl -n '__fish_seen_subcommand_from list' -l first -x -d 'Then only the oldest N of those.'
complete -c snapshotctl -n '__fish_seen_subcommand_from list' -l last -x -d 'Then only the newest N of those.'
complete -c snapshotctl -n '__fish_seen_subcommand_from list' -l except-last -x -d 'Then all but the newest N.'
complete -c snapshotctl -n '__fish_seen_subcommand_from delete' -s n -l dry-run -d 'Report what would be renamed and deleted and change nothing.'
complete -c snapshotctl -n '__fish_seen_subcommand_from restore' -s n -l dry-run -d 'Report what would be copied and write nothing.'
complete -c snapshotctl -n '__fish_seen_subcommand_from restore' -l to -x -a '(__fish_complete_directories (commandline -ct))' -d 'Restore into <dir> instead.'
complete -c snapshotctl -n '__fish_seen_subcommand_from restore' -l delete -d 'Also delete what the snapshot does not hold, if the newest snapshot holds it unchanged.'
complete -c snapshotctl -n '__fish_seen_subcommand_from restore' -l exclude -x -d 'Leave out files matching <pat>.'
complete -c snapshotctl -n '__fish_seen_subcommand_from init initialise; and __snapshotctl_operands_fewer_than 1' -a '(__fish_complete_directories (commandline -ct))'
complete -c snapshotctl -n '__fish_seen_subcommand_from list; and __snapshotctl_operands_fewer_than 1' -a config -d 'Print the directories and the source keys'
complete -c snapshotctl -n '__fish_seen_subcommand_from delete' -a '(__snapshotctl_ids)'
complete -c snapshotctl -n '__fish_seen_subcommand_from diff; and __snapshotctl_operands_fewer_than 2' -a '(__snapshotctl_ids)'
complete -c snapshotctl -n '__fish_seen_subcommand_from restore; and __snapshotctl_operands_fewer_than 1' -a '(__snapshotctl_ids)'
complete -c snapshotctl -n '__fish_seen_subcommand_from restore; and not __snapshotctl_operands_fewer_than 1' -a '(__snapshotctl_paths)'
