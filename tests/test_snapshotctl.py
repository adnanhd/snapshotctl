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


def test_create_keeps_no_incomplete_snapshot_and_still_creates_in_the_parent(sandbox: Sandbox) -> None:
    inner = sandbox.source / "inner"
    sandbox.populate()
    with open(sandbox.source / CONFIG, "a") as config:
        config.write("EXCLUDES=(locked)\n")
    listed, parent_listed, latest = (sandbox.run_ok("list", cwd=inner).stdout, sandbox.run_ok("list").stdout,
                                     os.readlink(sandbox.data(inner) / "latest"))
    (inner / "locked").write_text("unreadable\n")
    (inner / "locked").chmod(0)
    sandbox.wait_for_a_new_second()
    result = sandbox.run("create", cwd=inner)
    assert (result.returncode, result.stdout) == (23, "")
    assert sandbox.run_ok("list", cwd=inner).stdout == listed
    assert os.readlink(sandbox.data(inner) / "latest") == latest
    assert not [path for path in sandbox.data(inner).iterdir() if path.name.startswith(".")]
    assert len(record_ids(sandbox.run_ok("list").stdout)) == len(record_ids(parent_listed)) + 1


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
                            capture_output=True, text=True, check=True).stdout
    return output.split("\n")[:-1]


@settings(max_examples=100)
@given(paths=st.lists(st.text(alphabet="/!%_aF2\n", min_size=1, max_size=8).map(lambda text: "/" + text),
                      min_size=2, max_size=6, unique=True))
def test_storage_names_are_one_to_one_and_never_old_names(paths: list[str]) -> None:
    names = storage_names("safe_name", paths)
    assert len(set(names)) == len(paths)
    assert not [name for name in names if "/" in name or "\n" in name]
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
