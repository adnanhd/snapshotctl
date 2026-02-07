# Fish completions for hlinkctl (rsync backup script)

# Main subcommand completions with detailed descriptions:
complete -c hlinkctl -f -a "init" -d "Initialize repository: creates .myrsyncbackup and sets up backup storage."
complete -c hlinkctl -f -a "snapshot" -d "Take snapshot: create a new incremental backup using rsync."
complete -c hlinkctl -f -a "prune" -d "Purge snapshots: remove old snapshots. Options: --last, --first, --older, --newer, --all."
complete -c hlinkctl -f -a "restore" -d "Restore snapshot: restore a snapshot to the current directory."
complete -c hlinkctl -f -a "log" -d "Display log: show a backup log file."
complete -c hlinkctl -f -a "list" -d "List snapshots: list all available backup snapshots."
complete -c hlinkctl -f -a "diff" -d "Diff snapshots: compare two snapshots; leave the first prompt empty for live state."
complete -c hlinkctl -f -a "size" -d "Size: display the size (du -sh) of a snapshot."
complete -c hlinkctl -f -a "check" -d "Check: verify integrity of backup snapshots."

# Options for init and snapshot commands:
complete -c hlinkctl -n '__fish_seen_subcommand_from init snapshot' -a "--dry-run" -d "Simulate actions without making changes."
complete -c hlinkctl -n '__fish_seen_subcommand_from init snapshot' -a "--force-full" -d "Force a full snapshot (skip incremental linking)."
complete -c hlinkctl -n '__fish_seen_subcommand_from init snapshot' -a "--create" -d "Alias for --force-full."

# Options for the prune command:
complete -c hlinkctl -n '__fish_seen_subcommand_from prune' -a "--last" -d "Remove the newest X snapshots."
complete -c hlinkctl -n '__fish_seen_subcommand_from prune' -a "--first" -d "Remove the oldest X snapshots."
complete -c hlinkctl -n '__fish_seen_subcommand_from prune' -a "--older" -d "Remove snapshots older than X days."
complete -c hlinkctl -n '__fish_seen_subcommand_from prune' -a "--newer" -d "Remove snapshots newer than X days."
complete -c hlinkctl -n '__fish_seen_subcommand_from prune' -a "--all" -d "Remove all snapshots."

# Options for the restore command:
complete -c hlinkctl -n '__fish_seen_subcommand_from restore' -a "--delete" -d "Delete files not present in the snapshot (dangerous!)."
complete -c hlinkctl -n '__fish_seen_subcommand_from restore' -a "--exclude" -d "Exclude files matching pattern from restore."
