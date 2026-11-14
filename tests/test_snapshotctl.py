"""snapshotctl: delete reads back what list prints, -n writes nothing,
delete without input does nothing, and stdout carries records only."""
from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from conftest import CONFIG, ROOT, TOOL, Sandbox, options_table

RECORD = re.compile(r"(\d{4}-\d\d-\d\d_\d\d:\d\d:\d\d)\t(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)\t(\d+)")
WRITE_VERBS = ["create", "delete", "init", "initialise", "restore"]
OLD_NAMES = ["snapshot", "prune", "size", "log"]
OPTIONS = options_table()
REPOSITORY_PATHS = {"src": ["a.txt", "plain", "inner/b.txt"], "inner": ["b.txt", "sub"]}

# An age is (days, seconds) before now, the seconds keeping every snapshot
# at least an hour away from a whole number of days.
AGES = st.lists(st.tuples(st.integers(0, 60), st.integers(3600, 82800)), max_size=8, unique=True)
FILTERS = st.fixed_dictionaries({}, optional={
    "--older": st.integers(0, 61), "--newer": st.integers(0, 61),
    "--first": st.integers(0, 9), "--last": st.integers(0, 9)})


def record_ids(stdout: str) -> list[str]:
    """The ids of the records on STDOUT; any other line fails the test."""
    ids = []
    for line in stdout.splitlines():
        match = RECORD.fullmatch(line)
        assert match, f"not a record: {line!r}"
        ids.append(match.group(1))
    return ids


def changes(stdout: str) -> set[tuple[str, ...]]:
    return {tuple(line.split("\t")) for line in stdout.splitlines()}


def expected_selection(ages: list[tuple[int, int]], filters: dict[str, int]) -> list[int]:
    """Indexes of the AGES list selects with FILTERS, oldest first."""
    kept = [i for i in sorted(range(len(ages)), key=lambda i: ages[i], reverse=True)
            if ("--older" not in filters or ages[i][0] >= filters["--older"])
            and ("--newer" not in filters or ages[i][0] < filters["--newer"])]
    if "--first" in filters:
        kept = kept[:filters["--first"]]
    if "--last" in filters:
        kept = kept[max(0, len(kept) - filters["--last"]):] if filters["--last"] else []
    return kept


@settings(max_examples=40)
@given(ages=AGES, filters=FILTERS)
def test_delete_reads_back_what_list_prints(ages: list[tuple[int, int]], filters: dict[str, int]) -> None:
    with Sandbox() as box:
        box.run_ok("initialise")
        now = datetime.now(timezone.utc)
        ids = [box.fake_snapshot(now - timedelta(days=days, seconds=seconds)) for days, seconds in ages]
        listed = box.run_ok("list", *[str(word) for option in filters.items() for word in option])
        assert listed.stderr == ""
        selected = record_ids(listed.stdout)
        assert selected == [ids[i] for i in expected_selection(ages, filters)]
        before = box.state()
        dry_run = box.run_ok("delete", "-n", stdin=listed.stdout)
        assert (dry_run.stdout, box.state()) == ("", before)
        assert re.findall(r"would delete snapshot (\S+)", dry_run.stderr) == selected
        assert box.run_ok("delete", stdin=listed.stdout).stdout == ""
        assert record_ids(box.run_ok("list").stdout) == sorted(set(ids) - set(selected))
        assert box.run_ok("check").stdout == ""


def draw_options(data: st.DataObject, verb: str, box: Sandbox) -> list[str]:
    """-n or --dry-run among a drawn subset of VERB's other options, values filled in."""
    values = {"--to": str(box.root / "elsewhere"), "--exclude": "*.log"}
    others = [(name, takes) for name, takes in OPTIONS[verb] if name not in ("-n", "--dry-run")]
    chosen = data.draw(st.lists(st.sampled_from(others), unique=True)) if others else []
    groups = [[name, values[name]] if takes else [name] for name, takes in chosen]
    groups.insert(data.draw(st.integers(0, len(groups))), [data.draw(st.sampled_from(["-n", "--dry-run"]))])
    return [word for group in groups for word in group]


def draw_operands(data: st.DataObject, verb: str, box: Sandbox, cwd: Path) -> tuple[list[str], str]:
    """The arguments after the options and the standard input VERB needs, run from CWD."""
    if verb in ("init", "initialise"):
        return data.draw(st.sampled_from([[], [str(box.source / "fresh")]])), ""
    if verb == "delete":
        return [], box.run_ok("list", cwd=cwd).stdout
    if verb == "restore":
        snapshot_id = record_ids(box.run_ok("list", "--last", "1", cwd=cwd).stdout)[0]
        paths = REPOSITORY_PATHS["inner" if cwd.name == "inner" else "src"]
        return [snapshot_id, *data.draw(st.lists(st.sampled_from(paths), unique=True))], ""
    return [], ""


@settings(max_examples=60)
@given(data=st.data())
def test_dry_run_writes_nothing(data: st.DataObject) -> None:
    assert sorted(verb for verb, options in OPTIONS.items() if ("-n", False) in options) == WRITE_VERBS
    with Sandbox() as box:
        box.populate()
        verb = data.draw(st.sampled_from(WRITE_VERBS))
        cwd = data.draw(st.sampled_from([box.source, box.source / "plain", box.source / "inner"]))
        options = draw_options(data, verb, box)
        operands, stdin = draw_operands(data, verb, box, cwd)
        if verb == "create":
            box.wait_for_a_new_second()
        before = box.state()
        result = box.run(verb, *options, *operands, cwd=cwd, stdin=stdin)
        assert (result.returncode, result.stdout) == (0, ""), result.stderr
        assert box.state() == before


@settings(max_examples=30)
@given(text=st.text(alphabet=" \t\n", max_size=12), flags=st.sampled_from([[], ["-n"], ["--dry-run"]]))
def test_delete_without_input_does_nothing(text: str, flags: list[str]) -> None:
    with Sandbox() as box:
        box.populate()
        before = box.state()
        for cwd in (box.source, box.root):
            result = box.run("delete", *flags, cwd=cwd, stdin=text)
            assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
        assert box.state() == before


def test_stdout_carries_records_only(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    assert sandbox.run_ok("list").stdout == ""
    created = sandbox.run_ok("create")
    assert created.stderr != ""
    assert len(record_ids(created.stdout)) == 1
    listed = sandbox.run_ok("list")
    assert (listed.stdout, listed.stderr) == (created.stdout, "")
    snapshot_id = record_ids(created.stdout)[0]
    for args in (["check"], ["diff", snapshot_id], ["restore", snapshot_id],
                 ["restore", "--to", str(sandbox.root / "out"), snapshot_id, "a.txt"],
                 ["initialise", str(sandbox.source / "fresh")]):
        assert sandbox.run_ok(*args).stdout == ""
    assert sandbox.run_ok("delete", stdin=created.stdout).stdout == ""
    assert sandbox.run_ok("list").stdout == ""


def test_create_in_a_parent_keeps_stdout_to_this_repository(sandbox: Sandbox) -> None:
    inner = sandbox.source / "inner"
    sandbox.run_ok("initialise")
    sandbox.run_ok("initialise", cwd=inner)
    created = sandbox.run_ok("create", cwd=inner)
    assert created.stdout == sandbox.run_ok("list", cwd=inner).stdout
    assert len(record_ids(sandbox.run_ok("list").stdout)) == 1


@pytest.mark.parametrize("name", OLD_NAMES)
def test_old_commands_are_gone(sandbox: Sandbox, name: str) -> None:
    sandbox.populate()
    before = sandbox.state()
    result = sandbox.run(name)
    assert (result.returncode, result.stdout) == (1, "")
    assert "unknown command" in result.stderr
    assert sandbox.state() == before
    assert not (ROOT / "hlinkctl").exists()


@pytest.mark.parametrize("command", sorted(OPTIONS))
def test_unknown_option_is_refused(sandbox: Sandbox, command: str) -> None:
    sandbox.populate()
    before = sandbox.state()
    result = sandbox.run(command, "--no-such-option", stdin="x\n")
    assert (result.returncode, result.stdout) == (2, "")
    assert sandbox.state() == before


@pytest.mark.parametrize("bad", ["nosuch", "..", ".", "latest", "../data"])
def test_delete_refuses_an_unknown_id(sandbox: Sandbox, bad: str) -> None:
    sandbox.populate()
    listed = sandbox.run_ok("list").stdout
    before = sandbox.state()
    result = sandbox.run("delete", stdin=listed + bad + "\n")
    assert (result.returncode, result.stdout) == (1, "")
    assert sandbox.state() == before


def test_init_is_initialise(sandbox: Sandbox) -> None:
    sandbox.run_ok("init", "-n")
    assert not (sandbox.source / CONFIG).exists()
    sandbox.run_ok("init")
    assert (sandbox.source / CONFIG).read_text().count("BACKUP_DIR=") == 1


def test_restore_puts_files_back(sandbox: Sandbox) -> None:
    sandbox.populate()
    snapshot_id = record_ids(sandbox.run_ok("list").stdout)[0]
    (sandbox.source / "a.txt").unlink()
    (sandbox.source / "plain/p.txt").write_text("changed\n")
    sandbox.run_ok("restore", snapshot_id, cwd=sandbox.source / "plain")
    assert (sandbox.source / "a.txt").read_text() == "outer\n"
    assert (sandbox.source / "plain/p.txt").read_text() == "plain\n"
    elsewhere = sandbox.root / "elsewhere"
    sandbox.run_ok("restore", "--to", str(elsewhere), snapshot_id, "plain", "inner/b.txt")
    restored = sorted(str(path.relative_to(elsewhere)) for path in elsewhere.rglob("*") if path.is_file())
    assert restored == ["inner/b.txt", "plain/p.txt"]
    assert sandbox.run("restore", snapshot_id, "../a.txt").returncode == 2


def test_diff_prints_one_record_per_changed_path(sandbox: Sandbox) -> None:
    sandbox.populate()
    first = record_ids(sandbox.run_ok("list").stdout)[0]
    (sandbox.source / "a.txt").write_text("changed\n")
    (sandbox.source / "new.txt").write_text("new\n")
    (sandbox.source / "plain/p.txt").unlink()
    (sandbox.source / ".cache").mkdir()
    (sandbox.source / ".cache/x").write_text("excluded\n")
    expected = {("a.txt", "modified"), ("new.txt", "added"), ("plain/p.txt", "removed")}
    assert changes(sandbox.run_ok("diff", first).stdout) == expected
    time.sleep(1)
    second = record_ids(sandbox.run_ok("create").stdout)[0]
    assert changes(sandbox.run_ok("diff", first, second).stdout) == expected
    assert sandbox.run_ok("diff", second).stdout == ""


def test_writes_are_logged_under_the_state_directory(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    snapshot_id = record_ids(sandbox.run_ok("create").stdout)[0]
    logs = list((sandbox.home / ".local/state/snapshotctl").iterdir())
    assert len(logs) == 1
    assert "initialised" in logs[0].read_text()
    assert f"created snapshot {snapshot_id}" in logs[0].read_text()


def test_docs_agree_with_the_code() -> None:
    result = subprocess.run(["python3", str(ROOT / "scripts" / "gen-docs.py"), "--check"],
                            capture_output=True, text=True)
    assert (result.returncode, result.stdout) == (0, "")


def newest(box: Sandbox, directory: Path | None = None) -> str:
    return record_ids(box.run_ok("list", "--last", "1", cwd=directory).stdout)[0]


def inode(path: Path) -> int:
    return path.lstat().st_ino


def test_create_hard_links_what_is_unchanged_and_force_full_copies_it(sandbox: Sandbox) -> None:
    inner = sandbox.source / "inner"
    sandbox.populate()
    ids = [(newest(sandbox), newest(sandbox, inner))]
    for flags in ([], ["--force-full"]):
        sandbox.wait_for_a_new_second()
        sandbox.run_ok("create", *flags, cwd=inner)
        ids.append((newest(sandbox), newest(sandbox, inner)))
    outer = [inode(sandbox.data() / pair[0] / "a.txt") for pair in ids]
    nested = [inode(sandbox.data(inner) / pair[1] / "b.txt") for pair in ids]
    assert outer[0] == outer[1] and nested[0] == nested[1]
    assert outer[1] != outer[2] and nested[1] != nested[2]


def test_create_keeps_a_snapshot_with_files_rsync_could_not_read(sandbox: Sandbox) -> None:
    inner = sandbox.source / "inner"
    sandbox.populate()
    parent_listed = sandbox.run_ok("list").stdout
    (inner / "locked").write_text("unreadable\n")
    (inner / "locked").chmod(0)
    sandbox.wait_for_a_new_second()
    result = sandbox.run("create", cwd=inner)
    assert result.returncode == 0 and "locked" in result.stderr
    snapshot_id = record_ids(result.stdout)[0]
    assert newest(sandbox, inner) == snapshot_id
    assert os.readlink(sandbox.data(inner) / "latest") == str(sandbox.data(inner) / snapshot_id)
    assert (sandbox.data(inner) / snapshot_id / "b.txt").exists()
    logs = (sandbox.home / ".local/state/snapshotctl").iterdir()
    assert any("locked" in log.read_text(errors="replace") for log in logs)
    assert len(record_ids(sandbox.run_ok("list").stdout)) == len(record_ids(parent_listed)) + 1


def shim(box: Sandbox, name: str, script: str) -> None:
    """A command NAME in front of the real one on the sandbox's PATH."""
    directory = box.root / "shims"
    directory.mkdir(exist_ok=True)
    (directory / name).write_text("#!/bin/sh\n" + script)
    (directory / name).chmod(0o755)
    box.env["PATH"] = f"{directory}:{box.env['PATH']}"


def test_create_discards_its_copy_on_an_rsync_error(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    sandbox.run_ok("create")
    listed, latest = sandbox.run_ok("list").stdout, os.readlink(sandbox.data() / "latest")
    shim(sandbox, "rsync", f'{shutil.which("rsync")} "$@"\nexit 12\n')
    sandbox.wait_for_a_new_second()
    result = sandbox.run("create")
    assert (result.returncode, result.stdout) == (12, "")
    assert sandbox.run_ok("list").stdout == listed and os.readlink(sandbox.data() / "latest") == latest
    assert not [path for path in sandbox.data().iterdir() if path.name.startswith(".")]


def test_create_leaves_a_copy_of_an_earlier_run_alone(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    shim(sandbox, "date", f'case "$1" in +%Y-%m-%d_%H:%M:%S) echo 2030-01-01_00:00:00 ;; '
                          f'*) exec {shutil.which("date")} "$@" ;; esac\n')
    partial = sandbox.data() / ".partial-2030-01-01_00:00:00"
    (partial / "kept").mkdir(parents=True)
    result = sandbox.run("create")
    assert (result.returncode, result.stdout) == (1, "")
    assert (partial / "kept").is_dir() and sandbox.run_ok("list").stdout == ""


def test_delete_removes_read_only_snapshots_and_goes_on_past_a_failure(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    (sandbox.source / "ro").mkdir()
    (sandbox.source / "ro/f").write_text("read only\n")
    (sandbox.source / "ro/f").chmod(0o444)
    (sandbox.source / "ro").chmod(0o555)
    ids = []
    for _ in range(3):
        sandbox.wait_for_a_new_second()
        ids.append(record_ids(sandbox.run_ok("create").stdout)[0])
    data = sandbox.data()
    (data / f".deleting-{ids[1]}" / "blocks-the-rename").mkdir(parents=True)
    result = sandbox.run("delete", stdin=sandbox.run_ok("list").stdout)
    assert result.returncode == 1 and ids[1] in result.stderr
    assert record_ids(sandbox.run_ok("list").stdout) == [ids[1]]
    assert os.readlink(data / "latest") == str(data / ids[1])
    assert stat.S_IMODE((data / ids[1] / "ro/f").stat().st_mode) == 0o444
    checked = sandbox.run("check")
    assert (checked.returncode, checked.stdout) == (1, f".deleting-{ids[1]}\tpartly-deleted\n")


def test_delete_takes_no_ids_as_arguments(sandbox: Sandbox) -> None:
    sandbox.populate()
    snapshot_id = record_ids(sandbox.run_ok("list").stdout)[0]
    before = sandbox.state()
    for stdin in ("", snapshot_id + "\n"):
        result = sandbox.run("delete", snapshot_id, stdin=stdin)
        assert (result.returncode, result.stdout) == (2, "")
    assert sandbox.state() == before


def test_restore_delete_removes_only_what_the_newest_snapshot_holds(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    for name in (".cache/big", "tmp/work"):
        (sandbox.source / name).parent.mkdir()
        (sandbox.source / name).write_text("excluded, never backed up\n")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    (sandbox.source / "new.txt").write_text("in no snapshot\n")
    before = sandbox.state()
    for flags in (["-n"], []):
        result = sandbox.run("restore", *flags, "--delete", first)
        assert (result.returncode, result.stdout) == (1, "") and "new.txt" in result.stderr
        assert sandbox.state() == before
    sandbox.wait_for_a_new_second()
    sandbox.run_ok("create")
    sandbox.run_ok("restore", "--delete", first)
    assert not (sandbox.source / "new.txt").exists()
    assert (sandbox.source / ".cache/big").exists() and (sandbox.source / "tmp/work").exists()


def checked(box: Sandbox) -> tuple[int, str]:
    result = box.run("check")
    return result.returncode, result.stdout


def test_check_reports_each_problem(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    sandbox.wait_for_a_new_second()
    second = record_ids(sandbox.run_ok("create").stdout)[0]
    data = sandbox.data()
    assert checked(sandbox) == (0, "")
    (data / first / "dangling").symlink_to("nowhere")
    broken = f"{first}\tbroken-symlinks\t1\n"
    assert checked(sandbox) == (0, broken)
    (data / "latest").unlink()
    assert checked(sandbox) == (0, broken + "latest\tmissing\n")
    (data / "latest").symlink_to(data / "gone")
    assert checked(sandbox) == (1, broken + "latest\tbroken\n")
    (data / f".partial-{second}").mkdir()
    assert checked(sandbox) == (1, broken + f".partial-{second}\tincomplete\nlatest\tbroken\n")
    (data / second).chmod(0)
    assert checked(sandbox) == (1, broken + f"{second}\tunreadable\n.partial-{second}\tincomplete\nlatest\tbroken\n")


def test_repositories_made_by_hlinkctl_keep_working(sandbox: Sandbox) -> None:
    old = sandbox.old_tool()
    sandbox.run_ok("init", tool=old)
    sandbox.run_ok("snapshot", tool=old)
    assert (Path(sandbox.config_value("BACKUP_DIR")) / "logs").is_dir()
    first = record_ids(sandbox.run_ok("list").stdout)[0]
    assert sandbox.run_ok("check").stdout == ""
    sandbox.wait_for_a_new_second()
    second = record_ids(sandbox.run_ok("create").stdout)[0]
    assert inode(sandbox.data() / first / "a.txt") == inode(sandbox.data() / second / "a.txt")
    sandbox.run_ok("restore", "--to", str(sandbox.root / "out"), first, "a.txt")
    assert (sandbox.root / "out/a.txt").read_text() == "outer\n"
    assert sandbox.run_ok("diff", first, second).stdout == ""
    sandbox.run_ok("delete", stdin=sandbox.run_ok("list").stdout)
    assert sandbox.run_ok("list").stdout == ""


def test_initialise_refuses_storage_under_the_old_name(sandbox: Sandbox) -> None:
    sandbox.run_ok("init", tool=sandbox.old_tool())
    storage = sandbox.config_value("BACKUP_DIR")
    (sandbox.source / CONFIG).unlink()
    before = sandbox.state()
    for flags in (["-n"], []):
        result = sandbox.run("initialise", *flags)
        assert result.returncode == 1 and storage in result.stderr
        assert sandbox.state() == before


def storage_names(function: str, paths: list[str]) -> list[str]:
    """What FUNCTION of lib/common.sh makes of every one of PATHS."""
    script = f'source "$0" && for path in "$@"; do {function} "$path"; done'
    output = subprocess.run(["bash", "-c", script, str(ROOT / "lib" / "common.sh"), *paths],
                            capture_output=True, text=True, errors="surrogateescape", check=True).stdout
    return output.split("\n")[:-1]


@settings(max_examples=100)
@given(paths=st.lists(st.text(alphabet="/!%_aF2\n\u015f", min_size=1, max_size=300).map(lambda text: "/" + text),
                      min_size=2, max_size=6, unique=True))
def test_storage_names_are_one_to_one_short_and_never_old_names(paths: list[str]) -> None:
    names = storage_names("safe_name", paths)
    assert len(set(names)) == len(paths)
    assert not [name for name in names if "/" in name or "\n" in name or len(os.fsencode(name)) > 200]
    plain = [path for path in paths if "\n" not in path]
    assert not set(storage_names("safe_name", plain)) & set(storage_names("old_safe_name", plain))


@pytest.mark.parametrize("name", ["cost$USER", "`touch PWNED`", "$RECYCLE.BIN", "it's \"quoted\""])
def test_a_path_with_shell_characters_stays_one_path(sandbox: Sandbox, name: str) -> None:
    directory = sandbox.root / "w" / name
    directory.mkdir(parents=True)
    (directory / "f.txt").write_text("kept\n")
    sandbox.run_ok("initialise", cwd=directory)
    storage = Path(sandbox.config_value("BACKUP_DIR", directory))
    assert storage.parent == sandbox.backups and storage.is_dir()
    snapshot_id = record_ids(sandbox.run_ok("create", cwd=directory).stdout)[0]
    assert (storage / "data" / snapshot_id / "f.txt").exists()
    assert not list(sandbox.root.rglob("PWNED"))


def test_logs_are_private(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    sandbox.run_ok("create")
    directory = sandbox.home / ".local/state/snapshotctl"
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    assert [stat.S_IMODE(log.stat().st_mode) for log in directory.iterdir()] == [0o600]


def test_diff_escapes_tab_newline_and_backslash_in_a_path(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    for name in ("tab\tname", "new\nline", "back\\slash", "türkçe ş"):
        (sandbox.source / name).write_text("new\n")
    expected = {("tab\\tname", "added"), ("new\\nline", "added"), ("back\\\\slash", "added"),
                ("türkçe ş", "added")}
    assert changes(sandbox.run_ok("diff", first).stdout) == expected


def test_diff_reports_a_change_of_type_as_modified(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    source = sandbox.source
    (source / "typ").write_text("a file\n")
    (source / "dtyp").mkdir()
    (source / "dtyp/q").write_text("in a directory\n")
    (source / "lnk").symlink_to("a.txt")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    (source / "typ").unlink()
    (source / "typ").mkdir()
    shutil.rmtree(source / "dtyp")
    (source / "dtyp").write_text("a file now\n")
    (source / "lnk").unlink()
    (source / "lnk").write_text("a file now\n")
    expected = {("typ", "modified"), ("dtyp", "modified"), ("dtyp/q", "removed"), ("lnk", "modified")}
    assert changes(sandbox.run_ok("diff", first).stdout) == expected
    sandbox.wait_for_a_new_second()
    second = record_ids(sandbox.run_ok("create").stdout)[0]
    assert changes(sandbox.run_ok("diff", first, second).stdout) == expected


def test_completions_know_the_init_alias() -> None:
    script = (f"source {ROOT}/completions/bash/{TOOL.name}.bash; COMP_WORDS=({TOOL.name} init -); "
              f'COMP_CWORD=2; _{TOOL.name}; printf "%s\\n" "${{COMPREPLY[@]}}"')
    offered = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True).stdout.split()
    assert {"-n", "--dry-run"} <= set(offered)


def test_restore_brings_back_what_the_snapshot_holds_whatever_excludes_says_now(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    (sandbox.source / "data/big").mkdir(parents=True)
    (sandbox.source / "data/big/f").write_text("the only copy\n")
    snapshot_id = record_ids(sandbox.run_ok("create").stdout)[0]
    with open(sandbox.source / CONFIG, "a") as config:
        config.write("EXCLUDES=(big)\n")
    shutil.rmtree(sandbox.source / "data")
    sandbox.run_ok("restore", snapshot_id)
    assert (sandbox.source / "data/big/f").read_text() == "the only copy\n"


def test_restore_delete_spares_what_the_snapshot_left_out(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    config = sandbox.source / CONFIG
    plain = config.read_text()
    config.write_text(plain + "EXCLUDES=(build)\n")
    (sandbox.source / "build").mkdir()
    (sandbox.source / "build/x").write_text("built\n")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    config.write_text(plain)
    sandbox.wait_for_a_new_second()
    sandbox.run_ok("create")
    sandbox.run_ok("restore", "--delete", first)
    assert (sandbox.source / "build/x").exists()
    (sandbox.data().parent / "excludes" / first).unlink()
    config.write_text(plain + "EXCLUDES=(build)\n")
    sandbox.run_ok("restore", "--delete", first)
    assert (sandbox.source / "build/x").exists()
    config.write_text(plain)
    sandbox.run_ok("restore", "--delete", first)
    assert not (sandbox.source / "build/x").exists()


def test_restore_delete_refusal_holds_for_a_name_that_is_not_utf8(sandbox: Sandbox) -> None:
    sandbox.env["LC_ALL"] = "C.UTF-8"
    sandbox.run_ok("initialise")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    name = sandbox.source / os.fsdecode(b"caf\xe9")
    name.write_text("in no snapshot\n")
    for flags in (["-n"], []):
        result = sandbox.run("restore", *flags, "--delete", first)
        assert (result.returncode, result.stdout) == (1, "") and name.exists()


def long_directory(root: Path) -> Path:
    """A directory whose path fits in one file name the old way, a / being one
    byte, but not percent-encoded, a / being three."""
    directory = root / "w"
    while len(os.fsencode(directory)) < 230:
        directory = directory / "dd"
    directory.mkdir(parents=True)
    (directory / "f.txt").write_text("deep\n")
    return directory


def test_long_paths_keep_their_names_under_name_max(sandbox: Sandbox) -> None:
    old_repository = long_directory(sandbox.root / "old-made")
    sandbox.run_ok("init", tool=sandbox.old_tool(), cwd=old_repository)
    sandbox.run_ok("snapshot", tool=sandbox.old_tool(), cwd=old_repository)
    sandbox.wait_for_a_new_second()
    sandbox.run_ok("create", cwd=old_repository)
    assert len(record_ids(sandbox.run_ok("list", cwd=old_repository).stdout)) == 2
    new_repository = long_directory(sandbox.root / "new-made")
    sandbox.run_ok("initialise", cwd=new_repository)
    sandbox.run_ok("create", cwd=new_repository)
    names = [path.name for path in sandbox.backups.iterdir()]
    names += [path.name for path in (sandbox.home / ".local/state/snapshotctl").iterdir()]
    assert len(names) == 4 and max(len(os.fsencode(name)) for name in names) <= 255


MAKE_DIRECTORIES = {"BINDIR": "bin", "LIBDIR": f"lib/{TOOL.name}", "BASH_COMPLETIONS_DIR": "share/bash-completion/completions",
                    "FISH_COMPLETIONS_DIR": "share/fish/vendor_completions.d", "ZSH_COMPLETIONS_DIR": "share/zsh/site-functions",
                    "MAN1DIR": "share/man/man1", "MAN5DIR": "share/man/man5", "OLD_FISH_COMPLETIONS_DIR": "old-fish"}
OLD_PROG, CONFIG_NAME = "hlinkctl", "myrsyncbackup"


def make(target: str, prefix: Path, **overrides: str) -> subprocess.CompletedProcess[str]:
    """make TARGET with PREFIX and every directory the Makefile writes inside PREFIX."""
    directories = {"PREFIX": str(prefix), **{name: str(prefix / path) for name, path in MAKE_DIRECTORIES.items()},
                   **overrides}
    assert all(Path(path).is_relative_to(prefix.parent) for path in directories.values())
    env = {name: value for name, value in os.environ.items()
           if name not in directories and name not in ("DESTDIR", "MAKEFLAGS")}
    return subprocess.run(["make", "-s", target, "DESTDIR=", *(f"{name}={path}" for name, path in directories.items())],
                          cwd=ROOT, env=env, capture_output=True, text=True, check=False)


def test_install_replaces_a_link_and_not_what_it_points_at(tmp_path: Path) -> None:
    prefix, checkout = tmp_path / "prefix", tmp_path / "checkout-copy"
    shutil.copy(TOOL, checkout)
    (prefix / "bin").mkdir(parents=True)
    (prefix / "bin" / TOOL.name).symlink_to(checkout)
    assert make("install", prefix, LIBDIR=str(tmp_path / "elsewhere")).returncode == 0
    installed = prefix / "bin" / TOOL.name
    assert not installed.is_symlink() and checkout.read_bytes() == TOOL.read_bytes()
    result = subprocess.run([str(installed), "list"], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 1 and f"no {CONFIG}" in result.stderr


def test_list_old_shows_what_uninstall_old_removes(tmp_path: Path) -> None:
    prefix = tmp_path / "prefix"
    assert make("install", prefix).returncode == 0
    installed = sorted(path for path in prefix.rglob("*") if not path.is_dir())
    old = [prefix / "bin" / OLD_PROG, prefix / "lib" / OLD_PROG, prefix / "libexec" / OLD_PROG,
           prefix / "old-fish" / f"{OLD_PROG}.fish", prefix / f"share/man/man1/{OLD_PROG}.1",
           prefix / f"share/man/man5/{OLD_PROG}.{CONFIG_NAME}.5"]
    for path in old:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("old\n")
    dangling = prefix / "share/bash-completion/completions" / OLD_PROG
    dangling.symlink_to(tmp_path / "gone")
    assert sorted(make("list-old", prefix).stdout.splitlines()) == sorted(map(str, old + [dangling]))
    assert make("uninstall-old", prefix).returncode == 0
    assert make("list-old", prefix).stdout == ""
    assert sorted(path for path in prefix.rglob("*") if not path.is_dir()) == installed


def test_fish_completes_directories_after_initialise(tmp_path: Path) -> None:
    if shutil.which("fish") is None:
        pytest.skip("fish is not installed")
    (tmp_path / "subdir").mkdir()
    script = (f"source {ROOT}/completions/fish/{TOOL.name}.fish; "
              f"complete -C '{TOOL.name} initialise su'; complete -C '{TOOL.name} init su'")
    env = {**os.environ, "HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path), "XDG_DATA_HOME": str(tmp_path)}
    offered = subprocess.run(["fish", "--no-config", "-c", script], cwd=tmp_path, env=env,
                             capture_output=True, text=True, check=True).stdout.split()
    assert offered == ["subdir/", "subdir/"]


def test_restore_delete_keeps_what_is_new_in_an_excluded_directory(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    config = sandbox.source / CONFIG
    plain = config.read_text()
    for name in ("build/a", "tmp/x"):
        (sandbox.source / name).parent.mkdir(exist_ok=True)
        (sandbox.source / name).write_text("old\n")
    config.write_text(plain + "EXCLUDES=(tmp)\n")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    config.write_text(plain + "EXCLUDES=(build)\n")
    sandbox.wait_for_a_new_second()
    sandbox.run_ok("create")
    for name in ("build/new", "tmp/new"):
        (sandbox.source / name).write_text("in no snapshot\n")
    sandbox.run_ok("restore", "--delete", first)
    assert all((sandbox.source / name).exists() for name in ("build/a", "build/new", "tmp/x", "tmp/new"))


def test_restore_delete_refuses_a_path_deep_in_a_directory_the_newest_snapshot_lacks(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    (sandbox.source / "d/e").mkdir(parents=True)
    (sandbox.source / "d/e/a").write_text("backed up\n")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    (sandbox.source / "d/e/new").write_text("in no snapshot\n")
    (sandbox.source / "d/e/a").write_text("changed since\n")
    before = sandbox.state()
    for flags in (["-n"], []):
        result = sandbox.run("restore", *flags, "--delete", first)
        assert result.returncode == 1 and "d/e/new" in result.stderr
        assert sandbox.state() == before


EIO_SHIM = r"""
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
/* read() on a file whose path holds $EIO_MATCH fails with EIO past byte 4096 */
ssize_t read(int fd, void *buf, size_t count) {
    static ssize_t (*real_read)(int, void *, size_t);
    const char *match = getenv("EIO_MATCH");
    char link[64], path[4096];
    ssize_t length;
    if (!real_read) real_read = dlsym(RTLD_NEXT, "read");
    snprintf(link, sizeof link, "/proc/self/fd/%d", fd);
    length = readlink(link, path, sizeof path - 1);
    if (match && length > 0 && (path[length] = 0, strstr(path, match))) {
        off_t offset = lseek(fd, 0, SEEK_CUR);
        if (offset >= 4096) { errno = EIO; return -1; }
        if (count > (size_t)(4096 - offset)) count = 4096 - offset;
    }
    return real_read(fd, buf, count);
}
"""


def test_a_file_that_fails_to_read_part_way_is_left_out_not_kept_corrupt(sandbox: Sandbox) -> None:
    compiler = shutil.which("cc") or shutil.which("gcc")
    if compiler is None:
        pytest.skip("no C compiler for the read() shim")
    (sandbox.root / "eio.c").write_text(EIO_SHIM)
    subprocess.run([compiler, "-shared", "-fPIC", "-o", str(sandbox.root / "eio.so"), str(sandbox.root / "eio.c"),
                    "-ldl"], check=True, capture_output=True)
    sandbox.run_ok("initialise")
    (sandbox.source / "thesis.pdf").write_bytes(os.urandom(20000))
    sandbox.env.update(LD_PRELOAD=str(sandbox.root / "eio.so"), EIO_MATCH="thesis")
    result = sandbox.run("create")
    del sandbox.env["LD_PRELOAD"], sandbox.env["EIO_MATCH"]
    assert result.returncode == 0 and "thesis.pdf" in result.stderr
    snapshot = sandbox.data() / record_ids(result.stdout)[0]
    assert (snapshot / "a.txt").exists() and not (snapshot / "thesis.pdf").exists()


def test_a_directory_rsync_could_not_read_is_kept_empty_and_readable(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    (sandbox.source / "lockdir").mkdir()
    (sandbox.source / "lockdir/x").write_text("unread\n")
    (sandbox.source / "lockdir").chmod(0)
    created = sandbox.run("create")
    (sandbox.source / "lockdir").chmod(0o755)
    assert created.returncode == 0
    snapshot_id = record_ids(created.stdout)[0]
    kept = sandbox.data() / snapshot_id / "lockdir"
    assert stat.S_IMODE(kept.stat().st_mode) == 0o500 and not list(kept.iterdir())
    assert sandbox.run_ok("list").stderr == ""
    sandbox.run_ok("restore", "--to", str(sandbox.root / "out"), snapshot_id)
    sandbox.run_ok("delete", stdin=snapshot_id + "\n")
    assert sandbox.run_ok("list").stdout == ""


def test_create_without_its_source_fails_and_still_creates_in_the_parent(sandbox: Sandbox) -> None:
    inner = sandbox.source / "inner"
    sandbox.run_ok("initialise")
    sandbox.run_ok("initialise", cwd=inner)
    with open(inner / CONFIG, "a") as config:
        config.write("SOURCE_DIR=./missing\n")
    result = sandbox.run("create", cwd=inner)
    assert (result.returncode, result.stdout) == (1, "") and "no directory ./missing" in result.stderr
    assert not (sandbox.data(inner).parent / "excludes").exists() and not sandbox.data(inner).exists()
    assert len(record_ids(sandbox.run_ok("list").stdout)) == 1


def test_restore_delete_follows_no_link_on_the_way_to_a_path(sandbox: Sandbox) -> None:
    source = sandbox.source
    sandbox.run_ok("initialise")
    (source / "a").mkdir()
    (source / "a/x").write_text("x\n")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    (source / "a").rename(source / "b")
    (source / "a").symlink_to(source / "b")
    sandbox.wait_for_a_new_second()
    sandbox.run_ok("create")
    (source / "a").unlink()
    (source / "b").rename(source / "a")
    (source / "b").symlink_to(source / "a")
    (source / "a/new").write_text("the only copy\n")
    result = sandbox.run("restore", "--delete", first, "a")
    assert result.returncode == 1 and "a/new" in result.stderr
    assert (source / "a/new").read_text() == "the only copy\n"


def test_restore_delete_follows_no_link_the_newest_snapshot_holds(sandbox: Sandbox) -> None:
    source = sandbox.source
    sandbox.run_ok("initialise")
    with open(source / CONFIG, "a") as config:
        config.write("EXCLUDES=(build)\n")
    (source / "out").mkdir()
    (source / "out/old.txt").write_text("old\n")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    shutil.rmtree(source / "out")
    (source / "build").mkdir()
    (source / "build/report.txt").write_text("report\n")
    (source / "out").symlink_to(source / "build")
    sandbox.wait_for_a_new_second()
    sandbox.run_ok("create")
    (source / "out").unlink()
    (source / "out").mkdir()
    shutil.copy(source / "build/report.txt", source / "out/report.txt")
    result = sandbox.run("restore", "--delete", first)
    assert result.returncode == 1 and "out/report.txt" in result.stderr
    assert (source / "out/report.txt").exists()


def test_restore_delete_tells_link_targets_apart_by_a_trailing_newline(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    (sandbox.source / "l").symlink_to("target")
    sandbox.wait_for_a_new_second()
    sandbox.run_ok("create")
    (sandbox.source / "l").unlink()
    (sandbox.source / "l").symlink_to("target\n")
    result = sandbox.run("restore", "--delete", first)
    assert result.returncode == 1 and os.readlink(sandbox.source / "l") == "target\n"


OPENDIR_SHIM = r"""
#define _GNU_SOURCE
#include <dirent.h>
#include <dlfcn.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
/* opendir() and fdopendir() of a directory whose path holds $EIO_DIR fail with EIO */
static int bad(const char *name) {
    const char *match = getenv("EIO_DIR");
    return match && strstr(name, match);
}
DIR *opendir(const char *name) {
    static DIR *(*real_opendir)(const char *);
    if (!real_opendir) real_opendir = dlsym(RTLD_NEXT, "opendir");
    if (bad(name)) { errno = EIO; return NULL; }
    return real_opendir(name);
}
DIR *fdopendir(int fd) {
    static DIR *(*real_fdopendir)(int);
    char link[64], path[4096];
    ssize_t length;
    if (!real_fdopendir) real_fdopendir = dlsym(RTLD_NEXT, "fdopendir");
    snprintf(link, sizeof link, "/proc/self/fd/%d", fd);
    length = readlink(link, path, sizeof path - 1);
    if (length > 0 && (path[length] = 0, bad(path))) { errno = EIO; return NULL; }
    return real_fdopendir(fd);
}
"""


def compiled(box: Sandbox, name: str, source: str) -> Path:
    """SOURCE compiled into a shared object for LD_PRELOAD, or the test skipped."""
    compiler = shutil.which("cc") or shutil.which("gcc")
    if compiler is None:
        pytest.skip("no C compiler for the shim")
    (box.root / f"{name}.c").write_text(source)
    subprocess.run([compiler, "-shared", "-fPIC", "-o", str(box.root / f"{name}.so"), str(box.root / f"{name}.c"),
                    "-ldl"], check=True, capture_output=True)
    return box.root / f"{name}.so"


@pytest.mark.parametrize("cause", ["mode", "listing"])
def test_create_keeps_no_snapshot_of_a_source_it_cannot_list(sandbox: Sandbox, cause: str) -> None:
    source = sandbox.source / "unlistable-source"
    source.mkdir()
    (source / "f").write_text("unread\n")
    sandbox.run_ok("initialise")
    with open(sandbox.source / CONFIG, "a") as config:
        config.write("SOURCE_DIR=unlistable-source\n")
    if cause == "mode":
        source.chmod(0o100)
    else:
        sandbox.env.update(LD_PRELOAD=str(compiled(sandbox, "opendir", OPENDIR_SHIM)), EIO_DIR="unlistable-source")
    result = sandbox.run("create")
    source.chmod(0o755)
    sandbox.env.pop("LD_PRELOAD", None)
    assert (result.returncode, result.stdout) == ((1, "") if cause == "mode" else (23, ""))
    assert sandbox.run_ok("list").stdout == ""
    assert not [path for path in sandbox.data().iterdir() if path.name != "latest"] if sandbox.data().exists() else True
