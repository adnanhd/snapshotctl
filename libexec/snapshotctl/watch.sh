# snapshotctl watch: a record each time changes to the source settle

show_help() {
    cat <<'HELP'
Usage:
  snapshotctl watch

Print a record each time changes the ignore file leaves in settle,
DEBOUNCE seconds after the last or at once with DEBOUNCE unset: time,
count, last path. Writes nothing; runs until stopped.
HELP
    exit 0
}

# The events inotifywait reports: a file written and closed, made, removed,
# moved in or out, or given another mode or time
EVENTS=(close_write create delete moved_to moved_from attrib)

run() {
    local top rules event
    local -a events=()
    reject_options watch "$@"
    command -v inotifywait >/dev/null || die "watch needs inotifywait, of inotify-tools."
    enter_repo SOURCE_DIR
    source_key DEBOUNCE '^[0-9]+([.][0-9]+)?$'
    # no wait, as read -t 0 would not read
    [[ ! "${DEBOUNCE:-}" =~ ^0*([.]0*)?$ ]] || DEBOUNCE=""
    top=$(realpath -e -- "$SOURCE_DIR" 2>/dev/null) && [ -d "$top" ] ||
        die "$REPO_ROOT has no directory $SOURCE_DIR to watch."
    build_exclude_params rsync
    rules=$(printf '%s\n' "${EXCLUDE_PATTERNS[@]}")
    for event in "${EVENTS[@]}"; do
        events+=(--event "$event")
    done
    inotifywait --monitor --recursive --quiet --no-newline --format '%e %w%f%0' "${events[@]}" -- "$top" |
        TOP="${top%/}/" RULES="$rules" LC_ALL=C awk "$AWK_ESCAPE$AWK_CHANGES" |
        settle
}

# An awk program that reads the events inotifywait prints with --format
# '%e %w%f%0' and prints "path<TAB>events" for each of a path under TOP
# that the patterns RULES leave in, the path relative to TOP. RULES holds
# the lines of the ignore file as rsync patterns, one a line, ! before one
# that lets a path back in; as in .gitignore the last that matches a path
# decides, and a path in a directory left out is left out.
AWK_CHANGES='
BEGIN {
    RS = "\0"
    n = split(ENVIRON["RULES"], lines, "\n")
    for (i = 1; i <= n; i++) if (lines[i] != "") compile(lines[i])
}
# compile P: rule number ++rules: keep (a ! line), dir_only (a trailing /),
# whole (matched against the whole path, not the last name) and regex
function compile(p,    k, anchored, tail, re, i, j, c) {
    k = ++rules
    keep[k] = sub(/^!/, "", p)
    tail = sub(/\/\*\*\*$/, "", p) ? "(/.*)?" : ""
    dir_only[k] = sub(/\/$/, "", p)
    anchored = sub(/^\//, "", p)
    whole[k] = anchored || tail != "" || index(p, "/") || index(p, "**")
    re = ""
    for (i = 1; i <= length(p); i++) {
        c = substr(p, i, 1)
        if (c == "*" && substr(p, i + 1, 1) == "*") {
            re = re ".*"
            while (substr(p, i + 1, 1) == "*") i++
        } else if (c == "*") re = re "[^/]*"
        else if (c == "?") re = re "[^/]"
        else if (c == "[" && (j = bracket_end(p, i))) {
            c = substr(p, i + 1, j - i - 1)
            re = re "[" (substr(c, 1, 1) == "!" ? "^" substr(c, 2) : c) "]"
            i = j
        } else {
            if (c == "\\" && i < length(p)) c = substr(p, ++i, 1)
            re = re (c ~ /[][\\.^$+(){}|*?]/ ? "\\" c : c)
        }
    }
    regex[k] = "^" (whole[k] && !anchored ? "(.*/)?" : "") re tail "$"
}
# bracket_end P I: where the class that begins at I in P ends, 0 if it does not
function bracket_end(p, i,    j) {
    j = i + 1
    if (substr(p, j, 1) ~ /[!^]/) j++
    if (substr(p, j, 1) == "]") j++
    for (; j <= length(p); j++) if (substr(p, j, 1) == "]") return j
    return 0
}
# left_out PATH ISDIR: whether the rules leave out PATH or a directory above it
function left_out(path, isdir,    parts, n, i, above) {
    n = split(path, parts, "/")
    above = ""
    for (i = 1; i < n; i++) {
        above = above (i > 1 ? "/" : "") parts[i]
        if (!(above in dir_out)) dir_out[above] = decided_out(above, 1)
        if (dir_out[above]) return 1
    }
    return decided_out(path, isdir)
}
# decided_out PATH ISDIR: whether the last rule that matches PATH leaves it out
function decided_out(path, isdir,    k, name, out) {
    name = path
    sub(/.*\//, "", name)
    out = 0
    for (k = 1; k <= rules; k++)
        if ((isdir || !dir_only[k]) && (whole[k] ? path : name) ~ regex[k]) out = !keep[k]
    return out
}
{
    events = substr($0, 1, index($0, " ") - 1)
    path = substr($0, index($0, " ") + 1)
    if (index(path, ENVIRON["TOP"]) != 1) next
    path = substr(path, length(ENVIRON["TOP"]) + 1)
    sub(/\/$/, "", path)
    if (path == "" || left_out(path, events ~ /(^|,)ISDIR(,|$)/)) next
    print esc(path) "\t" events
    fflush()
}'

# settle: of the lines "path<TAB>events" read, the record
# "date<TAB>changes<TAB>path" each time DEBOUNCE seconds pass without one,
# with the number of lines since the last record and the last path; with
# DEBOUNCE unset, one record per line
settle() {
    local line last="" count=0 status
    while :; do
        if [ "$count" -gt 0 ] && [ -n "$DEBOUNCE" ]; then
            status=0
            IFS= read -r -t "$DEBOUNCE" line || status=$?
            if [ "$status" -ne 0 ]; then
                # a time-out, status over 128, settles them; the end of input too
                printf '%(%Y-%m-%d %H:%M:%S)T\t%s\t%s\n' -1 "$count" "$last"
                count=0
                [ "$status" -gt 128 ] && continue
                return 0
            fi
        else
            IFS= read -r line || return 0
        fi
        count=$((count + 1))
        last=${line%%$'\t'*}
        if [ -z "$DEBOUNCE" ]; then
            printf '%(%Y-%m-%d %H:%M:%S)T\t%s\t%s\n' -1 "$count" "$last"
            count=0
        fi
    done
}
