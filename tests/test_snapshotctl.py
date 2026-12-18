"""snapshotctl: delete reads back what list prints, -n writes nothing,
delete without input does nothing, stdout carries records only, snapshots
are numbered once and for good, and the help and completions say what the
code does."""
from __future__ import annotations

import fcntl
import itertools
import os
import pty
import re
import shlex
import shutil
import signal
import stat
import subprocess
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from conftest import CONFIG, IGNORE, ROOT, TOOL, Sandbox, options_table

# a record of list: number, date, size
RECORD = re.compile(r"([1-9]\d*)\t(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\t(\d+)\t(\d+)\t(\d+)\t(.*)")
WRITE_VERBS = ["create", "delete", "init", "initialise", "restore"]
OPTIONS = options_table()
REPOSITORY_PATHS = {"src": ["a.txt", "plain", "inner/b.txt"], "inner": ["b.txt", "sub"]}

# An age is (days, seconds) before now, the seconds keeping every snapshot
# at least an hour away from a whole number of days.
AGES = st.lists(st.tuples(st.integers(0, 60), st.integers(3600, 82800)), max_size=8, unique=True)
FILTERS = st.fixed_dictionaries({}, optional={
    "--older": st.integers(0, 61), "--newer": st.integers(0, 61),
    "--first": st.integers(0, 9), "--last": st.integers(0, 9), "--except-last": st.integers(0, 9)})


def record_ids(stdout: str) -> list[str]:
    """The ids of the records on STDOUT; any other line fails the test."""
    ids = []
    for line in stdout.splitlines():
        match = RECORD.fullmatch(line)
        assert match, f"not a record: {line!r}"
        ids.append(match.group(1))
    return ids


def changes(stdout: str) -> set[tuple[str, ...]]:
    """The fields of each line of STDOUT, a line ending at a newline alone, not at a C1 or other separator."""
    return {tuple(line.split("\t")) for line in stdout.removesuffix("\n").split("\n")} if stdout else set()


def expected_selection(ages: list[tuple[int, int]], filters: dict[str, int]) -> list[int]:
    """Indexes of the AGES list selects with FILTERS, oldest first."""
    kept = [i for i in sorted(range(len(ages)), key=lambda i: ages[i], reverse=True)
            if ("--older" not in filters or ages[i][0] >= filters["--older"])
            and ("--newer" not in filters or ages[i][0] < filters["--newer"])]
    if "--first" in filters:
        kept = kept[:filters["--first"]]
    if "--last" in filters:
        kept = kept[max(0, len(kept) - filters["--last"]):] if filters["--last"] else []
    if "--except-last" in filters:
        kept = kept[:max(0, len(kept) - filters["--except-last"])]
    return kept


@settings(max_examples=40)
@given(ages=AGES, filters=FILTERS)
def test_delete_reads_back_what_list_prints(ages: list[tuple[int, int]], filters: dict[str, int]) -> None:
    with Sandbox() as box:
        box.run_ok("initialise")
        now = datetime.now(timezone.utc)
        oldest_first = sorted(range(len(ages)), key=lambda i: ages[i], reverse=True)
        numbers = {i: str(rank + 1) for rank, i in enumerate(oldest_first)}
        for i, (days, seconds) in enumerate(ages):
            box.fake_snapshot(now - timedelta(days=days, seconds=seconds), int(numbers[i]))
        listed = box.run_ok("list", *[str(word) for option in filters.items() for word in option])
        assert listed.stderr == ""
        selected = record_ids(listed.stdout)
        assert selected == [numbers[i] for i in expected_selection(ages, filters)]
        before = box.state()
        dry_run = box.run_ok("delete", "-n", stdin=listed.stdout)
        assert (dry_run.stdout, box.state()) == ("", before)
        assert re.findall(r"would delete snapshot (\S+)", dry_run.stderr) == selected
        assert box.run_ok("delete", stdin=listed.stdout).stdout == ""
        assert record_ids(box.run_ok("list").stdout) == [numbers[i] for i in oldest_first if numbers[i] not in selected]
        assert box.run_ok("check").stdout == ""


def draw_options(data: st.DataObject, verb: str, box: Sandbox) -> list[str]:
    """-n or --dry-run among a drawn subset of VERB's other options, values filled in."""
    values = {"--to": str(box.root / "elsewhere"), "--exclude": "*.log", "-m": "a note", "--message": "a note",
              "--expires": data.draw(st.sampled_from(["30d", "0d", "2020-01-01", "2030-12-31"]))}
    others = [(name, takes) for name, takes in OPTIONS[verb] if name not in ("-n", "--dry-run")]
    chosen = data.draw(st.lists(st.sampled_from(others), unique=True)) if others else []
    groups = [[name, values[name]] if takes else [name] for name, takes in chosen]
    groups.insert(data.draw(st.integers(0, len(groups))), [data.draw(st.sampled_from(["-n", "--dry-run"]))])
    return [word for group in groups for word in group]


def draw_operands(data: st.DataObject, verb: str, box: Sandbox, cwd: Path) -> tuple[list[str], str | None]:
    """The arguments after the options and the standard input VERB needs, run from CWD."""
    if verb in ("init", "initialise"):
        return data.draw(st.sampled_from([[], [str(box.source / "fresh")]])), ""
    if verb == "delete":
        listed = box.run_ok("list", cwd=cwd).stdout
        return (record_ids(listed), None) if data.draw(st.booleans()) else ([], listed)
    if verb == "restore":
        snapshot_id = record_ids(box.run_ok("list", "--last", "1", cwd=cwd).stdout)[0]
        paths = REPOSITORY_PATHS["inner" if cwd.name == "inner" else "src"]
        return [snapshot_id, *data.draw(st.lists(st.sampled_from(paths), unique=True))], None
    return [], None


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
    status = sandbox.run_ok("status")
    assert (status.stdout.count("\n"), status.stderr) == (1, "")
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


# A wrong invocation: arguments ({root} the sandbox), standard input, status, and what its one line says.
WRONG = [
    (["frobnicate"], None, 2, "unknown command 'frobnicate'; see"),
    (["--frobnicate", "list"], None, 2, "unknown option '--frobnicate'; see"),
    *[([command, "--no-such-option"], None, 2, "'--no-such-option'") for command in sorted(OPTIONS)],
    (["restore", "99"], None, 1, "no such snapshot: 99"),
    (["diff", "99"], None, 1, "no such snapshot: 99"),
    (["delete", "99"], None, 1, "no such snapshot: 99"),
    (["restore"], None, 2, "restore needs a snapshot id"),
    (["restore", "abc"], None, 1, "no such snapshot: abc"),
    (["list", "--older", "abc"], None, 2, "--older needs a number"),
    (["list", "--first", "-3"], None, 2, "--first needs a number"),
    (["list", "--except-last", "x"], None, 2, "--except-last needs a number"),
    *[([command, "extra"], None, 2, "'extra'") for command in ("create", "check", "status", "list", "watch")],
    (["-C", "{root}/missing", "list"], None, 2, "cannot change into"),
    (["init", "{root}/missing"], None, 2, "is not a directory"),
    (["restore", "--to"], None, 2, "--to needs a directory"),
    (["restore", "--exclude"], None, 2, "--exclude needs a pattern"),
    (["delete", "1"], "1\n", 2, "not both"),
]


@pytest.mark.parametrize("args, stdin, status, says", WRONG, ids=[" ".join(case[0]) for case in WRONG])
def test_a_wrong_invocation_is_refused_in_one_line_and_changes_nothing(
        populated: Sandbox, args: list[str], stdin: str | None, status: int, says: str) -> None:
    before = populated.state()
    result = populated.run(*[arg.format(root=populated.root) for arg in args], stdin=stdin)
    assert (result.returncode, result.stdout) == (status, "")
    assert result.stderr.count("\n") == 1 and says in result.stderr, result.stderr
    assert populated.state() == before


@pytest.mark.parametrize("bad", ["nosuch", "..", ".", "latest", "../data"])
def test_delete_says_an_unknown_id_and_deletes_the_others(sandbox: Sandbox, bad: str) -> None:
    sandbox.populate()
    sandbox.run_ok("create")
    first, *rest = record_ids(sandbox.run_ok("list").stdout)
    before = sandbox.state()
    alone = sandbox.run("delete", stdin=bad + "\n")
    assert (alone.returncode, alone.stdout, alone.stderr) == (1, "", f"{TOOL.name}: no such snapshot: {bad}\n")
    assert sandbox.state() == before
    result = sandbox.run("delete", stdin=f"{first}\n{bad}\n")
    assert (result.returncode, result.stdout) == (1, "") and f"no such snapshot: {bad}\n" in result.stderr
    assert record_ids(sandbox.run_ok("list").stdout) == rest and rest


def test_a_missing_number_names_the_nearest_and_a_missing_name_the_closest(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    fixed_date(sandbox)
    numbers = [record_ids(sandbox.run_ok("create").stdout)[0] for _ in range(2)]
    # the misspelt name is one edit from the second snapshot's name and two from the first's
    for args, says in [(["diff", "99"], f"no such snapshot: 99; did you mean {numbers[1]}?"),
                       (["restore", "-n", "0"], f"no such snapshot: 0; did you mean {numbers[0]}?"),
                       (["delete", "-n", "2_2030-01-01_000001"],
                        "no such snapshot: 2_2030-01-01_000001; did you mean 2_2030-01-01_000000?"),
                       (["delete", "-n", "latest"], "no such snapshot: latest")]:
        result = sandbox.run(*args)
        assert (result.returncode, result.stdout, result.stderr) == (1, "", f"{TOOL.name}: {says}\n"), args


def test_restore_says_a_path_the_snapshot_lacks_and_restores_the_others(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    for name in ("a.txt", "plain/p.txt"):
        (sandbox.source / name).write_text("changed\n")
    before = sandbox.state()
    alone = sandbox.run("restore", first, "nosuch")
    assert (alone.returncode, alone.stdout, alone.stderr) == (1, "", f"{TOOL.name}: snapshot {first} has no nosuch\n")
    assert sandbox.state() == before
    result = sandbox.run("restore", first, "plain/pp.txt", "a.txt")
    assert (result.returncode, result.stdout) == (1, "")
    assert f"{TOOL.name}: snapshot {first} has no plain/pp.txt; did you mean plain/p.txt?\n" in result.stderr
    assert [(sandbox.source / name).read_text() for name in ("a.txt", "plain/p.txt")] == ["outer\n", "changed\n"]


@pytest.mark.parametrize(("near", "far", "typed"), [("d\\tx/a\\tb", "d\\tx/a b", "d\\tx/a\\tbx"),
                                                    ("d\\\\x/a\\\\b", "d\\\\x/a\\b", "d\\\\x/a\\\\bx")])
def test_restore_names_the_closest_path_with_its_backslashes_as_written(sandbox: Sandbox, near: str, far: str,
                                                                        typed: str) -> None:
    """A folder and a name holding \\t or \\\\ reach the hint as written: the closest path is the one with the same backslashes."""
    for name in (near, far):
        (sandbox.source / name).parent.mkdir(parents=True, exist_ok=True)
        (sandbox.source / name).write_text("x\n")
    sandbox.run_ok("init")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    result = sandbox.run("restore", "-n", first, typed)
    assert result.returncode == 1
    assert f"{TOOL.name}: snapshot {first} has no {typed}; did you mean {near}?\n" in result.stderr


# A typo: arguments, and what the one line on stderr says after the program name; status 2
TYPOS = [
    (["lsit"], "unknown command 'lsit'; did you mean list?"),
    (["--verison"], "unknown option '--verison'; did you mean --version?"),
    (["list", "confg"], "list: unknown argument 'confg'; did you mean config?"),
    (["list", "--expird"], "list: unknown argument '--expird'; did you mean --expired?"),
    (["list", "--cahced"], "list: unknown argument '--cahced'; did you mean --cached?"),
]


@pytest.mark.parametrize("args, says", TYPOS, ids=[" ".join(case[0]) for case in TYPOS])
def test_a_typo_of_a_word_names_its_nearest_spelling(populated: Sandbox, args: list[str], says: str) -> None:
    result = populated.run(*args)
    assert (result.returncode, result.stdout, result.stderr) == (2, "", f"{TOOL.name}: {says}\n")


def test_a_misspelt_key_is_a_configuration_error_naming_the_nearest_key(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    config = sandbox.source / CONFIG
    config.write_text(config.read_text() + "KEPE=3\n")
    before = sandbox.state()
    for args in (["list"], ["list", "config"], ["list", "--cached"], ["create"], ["delete", first], ["check"]):
        result = sandbox.run(*args)
        assert (result.returncode, result.stdout) == (3, ""), args
        assert result.stderr == f"{TOOL.name}: {config}: unknown key KEPE; did you mean KEEP?\n", args
    assert sandbox.state() == before


def test_a_misspelt_key_of_the_config_directory_is_a_configuration_error(sandbox: Sandbox) -> None:
    config = sandbox.home / ".config" / TOOL.name / "config"
    config.parent.mkdir(parents=True)
    config.write_text("RSYNC_BACKUP_ROT=/nowhere\n")
    del sandbox.env["RSYNC_BACKUP_ROOT"]
    before = sandbox.state()
    result = sandbox.run("init")
    assert (result.returncode, result.stdout) == (3, "")
    assert result.stderr == f"{TOOL.name}: {config}: unknown key RSYNC_BACKUP_ROT; did you mean RSYNC_BACKUP_ROOT?\n"
    assert sandbox.state() == before


def checkout_copy(tmp_path: Path) -> Path:
    """A git repository holding a copy of the dispatcher, the library and the modules, committed once."""
    copy = tmp_path / "checkout"
    shutil.copytree(ROOT / "libexec", copy / "libexec")
    shutil.copytree(ROOT / "lib", copy / "lib", ignore=shutil.ignore_patterns(".git"))
    shutil.copy(TOOL, copy / TOOL.name)
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "c"],
                 ["tag", "v1.2.3"]):
        subprocess.run(["git", "-C", str(copy), *args], env=env, check=True, capture_output=True)
    return copy


def test_version_names_the_tag_the_commit_and_its_date_and_a_dirty_tree(tmp_path: Path) -> None:
    copy = checkout_copy(tmp_path)
    commit = subprocess.run(["git", "-C", str(copy), "log", "-1", "--format=%h %cs"], capture_output=True,
                            text=True, check=True).stdout.strip()
    for flag in ("-V", "--version"):
        result = subprocess.run([str(copy / TOOL.name), flag], capture_output=True, text=True)
        assert (result.returncode, result.stdout, result.stderr) == (0, f"{TOOL.name} 1.2.3 ({commit})\n", "")
    (copy / "lib" / "common.sh").write_text((copy / "lib" / "common.sh").read_text() + "\n")
    result = subprocess.run([str(copy / TOOL.name), "-V"], capture_output=True, text=True)
    assert result.stdout == f"{TOOL.name} 1.2.3 ({commit.replace(' ', '-dirty ')})\n"
    assert re.fullmatch(rf"{TOOL.name} \d+\.\d+\.\d+ \([0-9a-f]{{7,}}(-dirty)? \d{{4}}-\d\d-\d\d\)\n",
                        subprocess.run([str(TOOL), "-V"], capture_output=True, text=True).stdout)


def test_initialise_is_init(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise", "-n")
    assert not (sandbox.source / CONFIG).exists()
    sandbox.run_ok("initialise")
    assert (sandbox.source / CONFIG).read_text().count("BACKUP_DIR=") == 1


def test_restore_leaves_every_configuration_as_it_is(sandbox: Sandbox) -> None:
    sandbox.populate()
    first = record_ids(sandbox.run_ok("list").stdout)[0]
    configs = [sandbox.source / CONFIG, sandbox.source / "inner" / CONFIG]
    for config in configs:
        config.write_text(config.read_text() + "# changed after the backup\n")
    after = [config.read_text() for config in configs]
    (sandbox.source / "a.txt").unlink()
    sandbox.run_ok("restore", first)
    assert [config.read_text() for config in configs] == after
    assert (sandbox.source / "a.txt").read_text() == "outer\n"
    elsewhere = sandbox.root / "elsewhere"
    sandbox.run_ok("restore", "--to", str(elsewhere), first)
    assert (elsewhere / "a.txt").read_text() == "outer\n" and not list(elsewhere.rglob(CONFIG))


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
    second = record_ids(sandbox.run_ok("create").stdout)[0]
    assert changes(sandbox.run_ok("diff", first, second).stdout) == expected
    assert sandbox.run_ok("diff", second).stdout == ""


def test_writes_are_logged_under_the_state_directory(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    snapshot_id = record_ids(sandbox.run_ok("create").stdout)[0]
    logs = list((sandbox.home / ".local/state/snapshotctl").glob("*.log"))
    assert len(logs) == 1
    assert "initialised" in logs[0].read_text()
    assert f"created snapshot {snapshot_id} of" in logs[0].read_text()


def test_docs_agree_with_the_code() -> None:
    result = subprocess.run(["python3", str(ROOT / "scripts" / "gen-docs.py"), "--check"],
                            capture_output=True, text=True)
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


def newest(box: Sandbox, directory: Path | None = None) -> str:
    return record_ids(box.run_ok("list", "--last", "1", cwd=directory).stdout)[0]


def inode(path: Path) -> int:
    return path.lstat().st_ino


def test_create_hard_links_what_is_unchanged_and_force_full_copies_it(sandbox: Sandbox) -> None:
    inner = sandbox.source / "inner"
    sandbox.populate()
    ids = [(newest(sandbox), newest(sandbox, inner))]
    for flags in ([], ["--force-full"]):
        sandbox.run_ok("create", *flags, cwd=inner)
        ids.append((newest(sandbox), newest(sandbox, inner)))
    outer = [inode(sandbox.snapshot(pair[0]) / "a.txt") for pair in ids]
    nested = [inode(sandbox.snapshot(pair[1], inner) / "b.txt") for pair in ids]
    assert outer[0] == outer[1] and nested[0] == nested[1]
    assert outer[1] != outer[2] and nested[1] != nested[2]


def test_create_keeps_a_snapshot_with_files_rsync_could_not_read(sandbox: Sandbox) -> None:
    inner = sandbox.source / "inner"
    sandbox.populate()
    parent_listed = sandbox.run_ok("list").stdout
    (inner / "locked").write_text("unreadable\n")
    (inner / "locked").chmod(0)
    result = sandbox.run("create", cwd=inner)
    assert result.returncode == 0 and "locked" in result.stderr
    snapshot_id = record_ids(result.stdout)[0]
    assert newest(sandbox, inner) == snapshot_id
    assert os.readlink(sandbox.data(inner) / "latest") == str(sandbox.snapshot(snapshot_id, inner))
    assert (sandbox.snapshot(snapshot_id, inner) / "b.txt").exists()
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
    result = sandbox.run("create")
    assert (result.returncode, result.stdout) == (12, "")
    assert sandbox.run_ok("list").stdout == listed and os.readlink(sandbox.data() / "latest") == latest
    assert not [path for path in sandbox.data().iterdir() if path.name.startswith(".")]


def fixed_date(box: Sandbox) -> None:
    """date tells the time as 2030-01-01 00:00:00 and counts +N days from it; a given date as the real one does."""
    real = shutil.which("date")
    shim(box, "date", f'case "$1" in\n'
                      f'    +*) exec {real} -d 2030-01-01 "$@" ;;\n'
                      f'    -d) case "$2" in +*) day="2030-01-01 $2"; shift 2; exec {real} -d "$day" "$@" ;; esac ;;\n'
                      f'esac\n'
                      f'exec {real} "$@"\n')


def test_create_leaves_a_copy_of_an_earlier_run_alone(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    fixed_date(sandbox)
    partial = sandbox.data() / ".partial-1_2030-01-01_000000"
    (partial / "kept").mkdir(parents=True)
    assert record_ids(sandbox.run_ok("create").stdout) == ["2"]
    assert (partial / "kept").is_dir() and sandbox.snapshot("2").name == "2_2030-01-01_000000"


def test_creates_in_the_same_second_get_the_next_numbers(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    fixed_date(sandbox)
    created = [record_ids(sandbox.run_ok("create").stdout)[0] for _ in range(3)]
    assert created == ["1", "2", "3"]
    assert record_ids(sandbox.run_ok("list").stdout) == created
    assert sorted(path.name for path in sandbox.data().iterdir()) == [
        "1_2030-01-01_000000", "2_2030-01-01_000000", "3_2030-01-01_000000", "latest"]


def test_creates_at_once_never_share_a_number(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    runs = [subprocess.Popen([str(TOOL), "create"], cwd=sandbox.source, env=sandbox.env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) for _ in range(4)]
    created = sorted(record_ids(run.communicate(timeout=120)[0])[0] for run in runs)
    assert created == ["1", "2", "3", "4"] and all(run.returncode == 0 for run in runs)


def test_numbers_are_never_given_again_after_a_delete(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    created = [record_ids(sandbox.run_ok("create").stdout)[0] for _ in range(3)]
    sandbox.run_ok("delete", "3")
    assert record_ids(sandbox.run_ok("create").stdout) == ["4"]
    sandbox.run_ok("delete", stdin=sandbox.run_ok("list").stdout)
    assert sandbox.run_ok("list").stdout == "" and not (sandbox.data() / "latest").exists()
    assert record_ids(sandbox.run_ok("create").stdout) == ["5"] and created == ["1", "2", "3"]


def test_a_number_and_a_full_name_name_one_snapshot(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    name = sandbox.snapshot(first).name
    (sandbox.source / "a.txt").write_text("changed\n")
    assert sandbox.run_ok("diff", first, name).stdout == ""
    assert changes(sandbox.run_ok("diff", name).stdout) == {("a.txt", "modified")}
    sandbox.run_ok("restore", "--to", str(sandbox.root / "out"), name, "a.txt")
    assert (sandbox.root / "out/a.txt").read_text() == "outer\n"
    assert re.findall(r"would delete snapshot (\S+)", sandbox.run_ok("delete", "-n", name, first).stderr) == [first]
    sandbox.run_ok("delete", name)
    assert sandbox.run_ok("list").stdout == ""
    assert sandbox.run("diff", first).returncode == 1


def test_delete_removes_read_only_snapshots_and_goes_on_past_a_failure(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    (sandbox.source / "ro").mkdir()
    (sandbox.source / "ro/f").write_text("read only\n")
    (sandbox.source / "ro/f").chmod(0o444)
    (sandbox.source / "ro").chmod(0o555)
    ids = [record_ids(sandbox.run_ok("create").stdout)[0] for _ in range(3)]
    data = sandbox.data()
    kept = sandbox.snapshot(ids[1])
    (data / f".deleting-{kept.name}" / "blocks-the-rename").mkdir(parents=True)
    result = sandbox.run("delete", stdin=sandbox.run_ok("list").stdout)
    assert result.returncode == 1 and ids[1] in result.stderr
    assert record_ids(sandbox.run_ok("list").stdout) == [ids[1]]
    assert os.readlink(data / "latest") == str(kept)
    assert stat.S_IMODE((kept / "ro/f").stat().st_mode) == 0o444
    checked = sandbox.run("check")
    assert (checked.returncode, checked.stdout) == (1, f".deleting-{kept.name}\tpartly-deleted\n")


def test_delete_takes_ids_as_arguments_or_on_standard_input_not_both(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    ids = [record_ids(sandbox.run_ok("create").stdout)[0] for _ in range(3)]
    before = sandbox.state()
    dry_run = sandbox.run_ok("delete", "-n", ids[0], ids[2])
    assert re.findall(r"would delete snapshot (\S+)", dry_run.stderr) == [ids[0], ids[2]]
    for stdin in ("", ids[1] + "\n"):
        result = sandbox.run("delete", ids[0], stdin=stdin)
        assert (result.returncode, result.stdout) == (2, "") and "not both" in result.stderr
    assert sandbox.state() == before
    assert sandbox.run_ok("delete", ids[0], ids[2]).stdout == ""
    assert record_ids(sandbox.run_ok("list").stdout) == [ids[1]]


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
    second = record_ids(sandbox.run_ok("create").stdout)[0]
    data = sandbox.data()
    assert checked(sandbox) == (0, "")
    (sandbox.snapshot(first) / "dangling").symlink_to("nowhere")
    broken = f"{first}\tbroken-symlinks\t1\n"
    assert checked(sandbox) == (0, broken)
    (data / "stray").mkdir()
    assert checked(sandbox) == (0, broken + "stray\tunknown\n")
    (data / "stray").rmdir()
    (data / "latest").unlink()
    assert checked(sandbox) == (0, broken + "latest\tmissing\n")
    (data / "latest").symlink_to(data / "gone")
    assert checked(sandbox) == (1, broken + "latest\tbroken\n")
    partial = f".partial-9_{sandbox.snapshot(second).name.split('_', 1)[1]}"
    (data / partial).mkdir()
    assert checked(sandbox) == (1, broken + f"{partial}\tincomplete\nlatest\tbroken\n")
    sandbox.snapshot(second).chmod(0)
    assert checked(sandbox) == (1, broken + f"{second}\tunreadable\n{partial}\tincomplete\nlatest\tbroken\n")


def storage_names(function: str, paths: list[str]) -> list[str]:
    """What FUNCTION of lib/common.sh makes of every one of PATHS."""
    script = f'source "$0" && for path in "$@"; do {function} "$path"; done'
    output = subprocess.run(["bash", "-c", script, str(ROOT / "lib" / "common.sh"), *paths],
                            capture_output=True, text=True, errors="surrogateescape", check=True).stdout
    return output.split("\n")[:-1]


@settings(max_examples=100)
@given(paths=st.lists(st.text(alphabet="/!%_aF2\n\u015f", min_size=1, max_size=300).map(lambda text: "/" + text),
                      min_size=2, max_size=6, unique=True))
def test_storage_names_are_one_to_one_and_short(paths: list[str]) -> None:
    names = storage_names("safe_name", paths)
    assert len(set(names)) == len(paths)
    assert not [name for name in names if "/" in name or "\n" in name or len(os.fsencode(name)) > 200]


def test_storage_names_are_the_path_with_double_underscores(sandbox: Sandbox) -> None:
    assert storage_names("safe_name", ["/srv/data/test", "/srv/data/my_dir", "/a/_b", "/a_/b"]) == [
        "srv__data__test", "srv__data__my_dir", "a__%5Fb", "a%5F__b"]
    sandbox.run_ok("init")
    assert sandbox.config_value("BACKUP_DIR") == str(sandbox.backups / storage_names("safe_name", [str(sandbox.source)])[0])


def test_storage_goes_under_the_configured_root_else_the_data_directory(sandbox: Sandbox) -> None:
    del sandbox.env["RSYNC_BACKUP_ROOT"]
    name = storage_names("safe_name", [str(sandbox.source)])[0]
    data = sandbox.home / ".local/share/snapshotctl"
    assert f"create {data}/{name}" in sandbox.run_ok("init", "-n").stderr
    config = sandbox.home / ".config/snapshotctl/config"
    config.parent.mkdir(parents=True)
    config.write_text(f"RSYNC_BACKUP_ROOT={shlex.quote(str(sandbox.backups))}\n")
    assert f"create {sandbox.backups}/{name}" in sandbox.run_ok("init", "-n").stderr
    sandbox.env["RSYNC_BACKUP_ROOT"] = str(sandbox.root / "env")
    assert f"create {sandbox.root / 'env'}/{name}" in sandbox.run_ok("init", "-n").stderr


KINDS = ("config", "data", "state", "cache")
# what list config prints in a source whose .snapshotctl sets none of the keys
UNSET = "KEEP\t\tunset\nDEBOUNCE\t\tunset\nHOLD_LOCK\t\tunset\n"
# what it prints of HUMAN_READABLE while the file config of the config directory sets none
HUMAN = "HUMAN_READABLE\ttrue\tdefault\n"


def on_terminal(box: Sandbox, *args: str) -> str:
    """TOOL with ARGS in src/ on a terminal, which script gives it: stdout with the terminal's line ends undone, and
    stderr dropped."""
    command = shlex.join([str(TOOL), *args]) + " 2>/dev/null"
    done = subprocess.run(["script", "-qec", command, "/dev/null"], cwd=box.source, env={**box.env, "SHELL": "/bin/sh"},
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr
    return done.stdout.replace("\r\n", "\n")


def iec(n: int) -> str:
    """N bytes as du -h and numfmt --to=iec write them."""
    return subprocess.run(["numfmt", "--to=iec", str(n)], capture_output=True, text=True, check=True).stdout.strip()


def test_sizes_are_in_iec_units_on_a_terminal_and_with_human_readable(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    (sandbox.source / "big.bin").write_bytes(os.urandom(3_000_000))
    sandbox.run_ok("create")
    (sandbox.source / "mid.bin").write_bytes(os.urandom(5000))
    created = on_terminal(sandbox, "create").rstrip("\n").split("\t")
    assert created[2].endswith("M") and created[4][-1] in "0123456789K", created
    for create in (lambda: sandbox.run_ok("create", "--human-readable").stdout, lambda: on_terminal(sandbox, "create")):
        made = create()
        assert made == sandbox.run_ok("list", "--human-readable").stdout.splitlines(keepends=True)[-1]
    sized = ((("status",), (6,)), (("list",), (3, 5)))
    for args, fields in sized:
        piped = sandbox.run_ok(*args).stdout
        units = sandbox.run_ok(*args, "--human-readable").stdout
        want = "".join("\t".join(iec(int(field)) if n + 1 in fields and field.isdigit() else field
                                 for n, field in enumerate(line.split("\t"))) + "\n" for line in piped.splitlines())
        assert units == want and units != piped, args
        assert on_terminal(sandbox, *args) == units, args
    config = sandbox.home / ".config" / "snapshotctl" / "config"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("HUMAN_READABLE=false\n")
    for args, _ in sized:
        assert on_terminal(sandbox, *args) == sandbox.run_ok(*args).stdout, args
    assert "\nHUMAN_READABLE\tfalse\tconfig\n" in sandbox.run_ok("list", "config").stdout


def test_a_misspelt_human_readable_option_key_or_value_names_the_nearest(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    for args in (["status", "--human-readabel"], ["list", "--human-readabel"], ["create", "--human-readabel"]):
        result = sandbox.run(*args)
        assert (result.returncode, result.stdout) == (2, "") and "did you mean --human-readable?" in result.stderr, args
    config = sandbox.home / ".config" / "snapshotctl" / "config"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("HUMAN_READABLE=ture\n")
    result = sandbox.run("list")
    assert (result.returncode, result.stdout) == (3, "")
    assert f"{config}: HUMAN_READABLE cannot be 'ture'; did you mean true?" in result.stderr
    config.write_text("HUMAN_REDABLE=false\n")
    result = sandbox.run("status")
    assert (result.returncode, result.stdout) == (3, "")
    assert f"{config}: unknown key HUMAN_REDABLE; did you mean HUMAN_READABLE?" in result.stderr


def test_list_config_prints_each_directory_and_its_source(sandbox: Sandbox) -> None:
    listed = sandbox.run_ok("list", "config", cwd=sandbox.root)
    assert listed.stdout == "".join(f"{kind}\t{sandbox.env[f'XDG_{key}_HOME']}/snapshotctl\txdg\n"
                                    for kind, key in zip(KINDS, ("CONFIG", "DATA", "STATE", "CACHE"))) + HUMAN
    for key in ("CONFIG", "DATA", "STATE", "CACHE"):
        del sandbox.env[f"XDG_{key}_HOME"]
    sandbox.env["SNAPSHOTCTL_DATA_DIR"] = str(sandbox.root / "d")
    assert sandbox.run_ok("list", "config").stdout == (
        f"config\t{sandbox.home}/.config/snapshotctl\tdefault\n"
        f"data\t{sandbox.root}/d\tenv\n"
        f"state\t{sandbox.home}/.local/state/snapshotctl\tdefault\n"
        f"cache\t{sandbox.home}/.cache/snapshotctl\tdefault\n" + HUMAN)
    sandbox.run_ok("init")
    assert sandbox.run_ok("list", "config").stdout.endswith(UNSET)
    set_keys(sandbox, KEEP="20", HOLD_LOCK="/run/a lock")
    assert sandbox.run_ok("list", "config", cwd=sandbox.source / "plain").stdout.endswith(
        "KEEP\t20\tsource\nDEBOUNCE\t\tunset\nHOLD_LOCK\t/run/a lock\tsource\n")


def test_the_cache_directory_follows_its_variable_then_sdmr_cache_home_then_xdg_then_home(sandbox: Sandbox) -> None:
    def cache() -> str:
        return next(row for row in sandbox.run_ok("list", "config").stdout.splitlines() if row.startswith("cache\t"))

    home, sdmr, own = sandbox.home / ".cache/snapshotctl", sandbox.root / "sdmr", sandbox.root / "own"
    assert cache() == f"cache\t{home}\txdg"
    sandbox.env["SDMR_CACHE_HOME"] = str(sdmr)
    assert cache() == f"cache\t{sdmr}/snapshotctl\tsdmr"
    sandbox.env["SNAPSHOTCTL_CACHE_DIR"] = str(own)
    assert cache() == f"cache\t{own}\tenv"
    del sandbox.env["SNAPSHOTCTL_CACHE_DIR"]
    sandbox.env["SDMR_CACHE_HOME"] = "relative/cache"
    assert cache() == f"cache\t{home}\txdg"
    del sandbox.env["XDG_CACHE_HOME"]
    assert cache() == f"cache\t{home}\tdefault"


def test_a_full_run_creates_nothing_under_home(sandbox: Sandbox) -> None:
    for name in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "RSYNC_BACKUP_ROOT"):
        del sandbox.env[name]
    dirs = {kind: sandbox.root / "dirs" / kind for kind in KINDS}
    sandbox.env.update({f"SNAPSHOTCTL_{kind.upper()}_DIR": str(path) for kind, path in dirs.items()})
    inner = sandbox.source / "inner"
    sandbox.run_ok("init")
    sandbox.run_ok("init", cwd=inner)
    first = record_ids(sandbox.run_ok("create", "-m", "one", "--expires", "2000-01-01", cwd=inner).stdout)[0]
    (sandbox.source / "a.txt").write_text("changed\n")
    second = record_ids(sandbox.run_ok("create", "--if-changed").stdout)[0]
    for args in (["list"], ["list", "--expired"], ["status"], ["check"], ["diff", second],
                 ["restore", "--to", str(sandbox.root / "out"), second], ["restore", second, "a.txt"]):
        sandbox.run_ok(*args)
    sandbox.run_ok("delete", stdin=sandbox.run_ok("list", "--expired", cwd=inner).stdout, cwd=inner)
    assert first not in record_ids(sandbox.run_ok("list", cwd=inner).stdout)
    assert sandbox.run_ok("list", "config").stdout == "".join(f"{kind}\t{dirs[kind]}\tenv\n" for kind in KINDS) + HUMAN + UNSET
    assert Path(sandbox.config_value("BACKUP_DIR")).parent == dirs["data"]
    assert list(dirs["state"].glob("*.log"))
    assert list(sandbox.home.iterdir()) == []


@pytest.mark.parametrize("name", ["cost$USER", "`touch PWNED`", "$RECYCLE.BIN", "it's \"quoted\""])
def test_a_path_with_shell_characters_stays_one_path(sandbox: Sandbox, name: str) -> None:
    directory = sandbox.root / "w" / name
    directory.mkdir(parents=True)
    (directory / "f.txt").write_text("kept\n")
    sandbox.run_ok("initialise", cwd=directory)
    storage = Path(sandbox.config_value("BACKUP_DIR", directory))
    assert storage.parent == sandbox.backups and storage.is_dir()
    snapshot_id = record_ids(sandbox.run_ok("create", cwd=directory).stdout)[0]
    assert (sandbox.snapshot(snapshot_id, directory) / "f.txt").exists()
    assert not list(sandbox.root.rglob("PWNED"))


def test_logs_are_private(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    sandbox.run_ok("create")
    directory = sandbox.home / ".local/state/snapshotctl"
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    assert list(directory.glob("*.log"))
    assert {stat.S_IMODE(path.stat().st_mode) for path in directory.iterdir()} == {0o600}


def test_diff_escapes_tab_newline_and_backslash_in_a_path(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    for name in ("tab\tname", "new\nline", "back\\slash", "türkçe ş"):
        (sandbox.source / name).write_text("new\n")
    expected = {("tab\\tname", "added"), ("new\\nline", "added"), ("back\\\\slash", "added"),
                ("türkçe ş", "added")}
    assert changes(sandbox.run_ok("diff", first).stdout) == expected


# A name, and the path field diff prints for it in folder d: tierctl's escapes, \\ \t \n \r and \xNN for each other
# control byte and each byte of no UTF-8 character; a dot, star, bracket and C1 character stay as they are
WRITTEN = [("a.b*c[d", "a.b*c[d"), ("a\\b", "a\\\\b"), ("a\tb", "a\\tb"), ("a\nb", "a\\nb"), ("a\rb", "a\\rb"),
           ("a\x01b\x7f", "a\\x01b\\x7f"), (os.fsdecode(b"a\xffb"), "a\\xffb"), ("\x85", "\x85")]


@pytest.mark.parametrize(("name", "written"), WRITTEN)
def test_diff_writes_a_path_as_tierctl_writes_a_field(sandbox: Sandbox, name: str, written: str) -> None:
    sandbox.run_ok("initialise")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    (sandbox.source / "d").mkdir()
    (sandbox.source / "d" / name).write_text("new\n")
    assert (f"d/{written}", "added") in changes(sandbox.run_ok("diff", first).stdout)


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
    second = record_ids(sandbox.run_ok("create").stdout)[0]
    assert changes(sandbox.run_ok("diff", first, second).stdout) == expected


def test_restore_brings_back_what_the_snapshot_holds_whatever_excludes_says_now(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    (sandbox.source / "data/big").mkdir(parents=True)
    (sandbox.source / "data/big/f").write_text("the only copy\n")
    snapshot_id = record_ids(sandbox.run_ok("create").stdout)[0]
    (sandbox.source / IGNORE).write_text("big\n")
    shutil.rmtree(sandbox.source / "data")
    sandbox.run_ok("restore", snapshot_id)
    assert (sandbox.source / "data/big/f").read_text() == "the only copy\n"


def test_restore_delete_spares_what_the_snapshot_left_out(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    ignore = sandbox.source / IGNORE
    ignore.write_text("build\n")
    (sandbox.source / "build").mkdir()
    (sandbox.source / "build/x").write_text("built\n")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    ignore.unlink()
    sandbox.run_ok("create")
    sandbox.run_ok("restore", "--delete", first)
    assert (sandbox.source / "build/x").exists()
    (sandbox.data().parent / "excludes" / sandbox.snapshot(first).name).unlink()
    ignore.write_text("build\n")
    sandbox.run_ok("restore", "--delete", first)
    assert (sandbox.source / "build/x").exists()
    ignore.unlink()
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
    """A directory whose path is longer than one file name may be once its
    characters are written out as the storage name writes them."""
    directory = root / "w"
    while len(os.fsencode(directory)) < 230:
        directory = directory / "dd"
    directory.mkdir(parents=True)
    (directory / "f.txt").write_text("deep\n")
    return directory


def test_long_paths_keep_their_names_under_name_max(sandbox: Sandbox) -> None:
    repository = long_directory(sandbox.root / "made")
    sandbox.run_ok("initialise", cwd=repository)
    sandbox.run_ok("create", cwd=repository)
    names = [path.name for path in sandbox.backups.iterdir()]
    names += [path.name for path in (sandbox.home / ".local/state/snapshotctl").iterdir()]
    assert len(names) == 4 and max(len(os.fsencode(name)) for name in names) <= 255


MAKE_DIRECTORIES = {"BINDIR": "bin", "LIBDIR": f"lib/{TOOL.name}", "BASH_COMPLETIONS_DIR": "share/bash-completion/completions",
                    "FISH_COMPLETIONS_DIR": "share/fish/vendor_completions.d", "ZSH_COMPLETIONS_DIR": "share/zsh/site-functions",
                    "MAN1DIR": "share/man/man1", "MAN5DIR": "share/man/man5", "SYSTEMD_USER_DIR": "share/systemd/user"}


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
    versions = [subprocess.run([str(tool), "-V"], cwd=tmp_path, capture_output=True, text=True).stdout
                for tool in (installed, TOOL)]
    assert versions[0] == versions[1] and versions[0].startswith(f"{TOOL.name} ")


def test_install_and_uninstall_take_the_prefix_as_written(tmp_path: Path) -> None:
    prefix = tmp_path / "pre fix ' \" & \\ | %i"  # a space, both quotes, &, a backslash, | and a systemd specifier
    assert make("install", prefix).returncode == 0
    installed = prefix / "bin" / TOOL.name
    result = subprocess.run([str(installed), "list"], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 1 and f"no {CONFIG}" in result.stderr
    versions = [subprocess.run([str(tool), "-V"], cwd=tmp_path, capture_output=True, text=True).stdout
                for tool in (installed, TOOL)]
    assert versions[0] == versions[1] and versions[0].startswith(f"{TOOL.name} ")
    unit = (prefix / "share/systemd/user" / UNIT.name).read_text()
    line = next(line for line in unit.splitlines() if line.startswith("ExecStart="))
    # systemd fills in the specifiers, splits the words at quotes and escapes, then turns $$ into $ when it runs them
    words = shlex.split(re.sub("%(.)", lambda m: {"%": "%", "i": "notes"}[m[1]], line.removeprefix("ExecStart=")))
    assert [word.replace("$$", "$") for word in words[-2:]] == [str(installed), "notes"]
    assert [path.name for path in tmp_path.iterdir()] == [prefix.name]
    assert make("uninstall", prefix).returncode == 0
    assert [path for path in prefix.rglob("*") if not path.is_dir()] == []


def test_restore_delete_keeps_what_is_new_in_an_excluded_directory(sandbox: Sandbox) -> None:
    sandbox.run_ok("initialise")
    ignore = sandbox.source / IGNORE
    for name in ("build/a", "tmp/x"):
        (sandbox.source / name).parent.mkdir(exist_ok=True)
        (sandbox.source / name).write_text("old\n")
    ignore.write_text("tmp\n")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    ignore.write_text("build\n")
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
    snapshot = sandbox.snapshot(record_ids(result.stdout)[0])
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
    kept = sandbox.snapshot(snapshot_id) / "lockdir"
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
    (source / IGNORE).write_text("build\n")
    (source / "out").mkdir()
    (source / "out/old.txt").write_text("old\n")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    shutil.rmtree(source / "out")
    (source / "build").mkdir()
    (source / "build/report.txt").write_text("report\n")
    (source / "out").symlink_to(source / "build")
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


def bash_completion(box: Sandbox, line: str) -> list[str]:
    """What the bash completion offers for LINE, the cursor at its end, run in src/."""
    script = (f"source {ROOT}/completions/bash/{TOOL.name}.bash; COMP_LINE=$1; COMP_POINT=${{#1}}; "
              f'_{TOOL.name}; printf "%s\\n" "${{COMPREPLY[@]}}"')
    result = subprocess.run(["bash", "-c", script, "bash", line], cwd=box.source, env=box.env,
                            capture_output=True, text=True, check=True)
    return sorted(word for word in result.stdout.split("\n") if word)


def fish_completion(box: Sandbox, line: str) -> list[str]:
    """What the fish completion offers for LINE, run in src/: candidate and description, one per line."""
    if shutil.which("fish") is None:
        pytest.skip("fish is not installed")
    script = f"source {ROOT}/completions/fish/{TOOL.name}.fish; complete -C {shlex.quote(line)}"
    result = subprocess.run(["fish", "--no-config", "-c", script], cwd=box.source, env=box.env,
                            capture_output=True, text=True, check=True)
    return sorted(result.stdout.splitlines())


def completion_sandbox(box: Sandbox) -> str:
    """src initialised with one snapshot create made and a second, number 2,
    made by hand and then listed, which puts it in the cache, src/ holding
    files and the directories plain, inner and fresh, the tool on PATH; the
    number of the snapshot create made"""
    box.run_ok("init")
    first = record_ids(box.run_ok("create").stdout)[0]
    (box.data() / "2_2026-01-01_120000").mkdir()
    box.run_ok("list")
    box.env["PATH"] = f"{ROOT}:{box.env['PATH']}"
    return first


HOSTILE = ["$(touch${IFS}pwned)", "x$HOME", "y*", "w\\v", "a b", "[z"]  # what compgen -W would run, expand or split


def test_the_completions_offer_records_as_written_and_read_a_tilde_as_home_as_written(sandbox: Sandbox) -> None:
    """The first fields of the records the tool prints are offered as printed, by literal prefix: none runs,
    expands, splits or globs; ~ in -C DIR is HOME with its &, backslash and $1."""
    home, fake = sandbox.root / "ho&me \\ $1", sandbox.root / "fake"
    (home / "src").mkdir(parents=True)
    fake.mkdir()
    (fake / TOOL.name).write_text(f'#!/bin/bash\nprintf "%s\\n" "$@" >>{shlex.quote(str(fake / "args"))}\n'
                                  f'printf "%s\\t2026-01-01 12:00:00\\n" {" ".join(shlex.quote(h) for h in HOSTILE)}\n')
    (fake / TOOL.name).chmod(0o755)
    (sandbox.source / "yes").write_text("")  # what y* globs to there
    sandbox.env.update(PATH=f"{fake}:{sandbox.env['PATH']}", HOME=str(home))
    assert bash_completion(sandbox, f"{TOOL.name} delete ") == sorted(HOSTILE)
    assert bash_completion(sandbox, f"{TOOL.name} delete x") == ["x$HOME"]
    assert bash_completion(sandbox, f"{TOOL.name} delete [") == ["[z"]
    assert sorted(path.name for path in sandbox.source.iterdir() if path.name in ("pwned", "yes")) == ["yes"]
    for complete in (bash_completion, fish_completion):
        (fake / "args").unlink()
        complete(sandbox, f"{TOOL.name} -C ~/src delete ")
        assert (fake / "args").read_text().startswith(f"-C\n{home / 'src'}\n"), complete.__name__


def test_bash_completes_the_cached_numbers_and_directories(sandbox: Sandbox) -> None:
    first = completion_sandbox(sandbox)
    directories = ["fresh", "inner", "plain"]
    cases = {"restore ": [first, "2"], "delete ": [first, "2"], f"delete {first} ": [first, "2"],
             f"diff {first} ": [first, "2"], f"diff {first} 2 ": [], "restore 1 pl": [], "restore 1 plain/": [],
             "restore --to /x 1 inner/s": [], "lis": ["list"], "--v": ["--version"],
             "init ": directories, "init fresh ": [], "-C ": directories, "restore --to ": directories,
             "list --older ": [], "restore --exclude ": [], "create ": [], "check ": [], "list ": ["config"],
             "list config ": [], "status ": [], "watch ": [], f"-C {sandbox.root} restore ": [],
             f"-C {sandbox.source}/plain restore ": [first, "2"]}
    for line, offered in cases.items():
        assert bash_completion(sandbox, f"{TOOL.name} {line}") == sorted(offered), line


def test_fish_completes_the_cached_numbers_with_dates_and_directories(sandbox: Sandbox) -> None:
    first = completion_sandbox(sandbox)
    dated = sorted([f"{first}\t{record_dates(sandbox)[0]}", "2\t2026-01-01 12:00:00"])
    directories = ["fresh/\tDirectory", "inner/\tDirectory", "plain/\tDirectory"]
    cases = {"restore ": dated, "delete ": dated, f"delete {first} ": dated, f"diff {first} ": dated,
             f"diff {first} 2 ": [], "restore 1 pl": [], "init ": directories, "-C ": directories,
             "lis": ["list\tPrint each snapshot: number, date, size"], "list --cac": [
                 "--cached\tOnly number and date, from the cache, reading no snapshot"],
             "restore --to ": directories, "list --older ": [], "list --last ": [], "restore --exclude ": [],
             "create ": [], "check ": [], "list ": ["config\tPrint the directories and the source keys"],
             "list config ": [], "status ": [], "watch ": [], f"-C {sandbox.source}/plain restore ": dated}
    for line, offered in cases.items():
        assert fish_completion(sandbox, f"{TOOL.name} {line}") == offered, line


def record_dates(box: Sandbox) -> list[str]:
    return [line.split("\t")[1] for line in box.run_ok("list").stdout.splitlines()]


def test_list_cached_and_the_completions_read_the_cache_only_and_offer_nothing_quickly_without_it(
        sandbox: Sandbox) -> None:
    first = completion_sandbox(sandbox)
    cached = f"{first}\t{record_dates(sandbox)[0]}\n2\t2026-01-01 12:00:00\n"
    data = sandbox.data()
    data.rename(data.with_name("away"))
    assert sandbox.run_ok("list", "--cached").stdout == cached
    assert bash_completion(sandbox, f"{TOOL.name} delete ") == [first, "2"]
    assert [line.split("\t")[0] for line in fish_completion(sandbox, f"{TOOL.name} delete ")] == [first, "2"]
    data.with_name("away").rename(data)
    sandbox.run_ok("delete", "2")
    assert sandbox.run_ok("list", "--cached").stdout == cached.split("\n")[0] + "\n"
    shutil.rmtree(sandbox.home / ".cache")
    for complete in (bash_completion, fish_completion):
        start = time.monotonic()
        assert complete(sandbox, f"{TOOL.name} restore ") == []
        assert time.monotonic() - start < 1
    assert sandbox.run_ok("list", "--cached").stdout == ""


def test_delete_with_a_terminal_on_stdin_waits_for_nothing(sandbox: Sandbox) -> None:
    sandbox.populate()
    before = sandbox.state()
    leader, follower = pty.openpty()
    try:
        result = subprocess.run([str(TOOL), "delete", "-n"], cwd=sandbox.source, stdin=follower,
                                capture_output=True, text=True, env=sandbox.env, timeout=30)
    finally:
        os.close(follower)
        os.close(leader)
    assert (result.returncode, result.stdout) == (2, "")
    assert f"{TOOL.name} list --older 30 | {TOOL.name} delete -n" in result.stderr
    assert result.stderr.count("\n") == 1
    assert sandbox.state() == before


# The column help descriptions start at, the widest line, the commands
# nested under another that the source parses as an operand, and the
# aliases, which the help leaves out, with the command each stands for.
COLUMN, WIDTH = 31, 79
NESTED = ["list config"]
ALIASES = {"initialise": "init"}


def help_text(*command: str) -> str:
    return subprocess.run([str(TOOL), *command, "--help"], capture_output=True, text=True, check=True,
                          stdin=subprocess.DEVNULL).stdout


def help_problems(text: str, first: str, commands: list[str], options: list[str],
                  arguments: list[str] = []) -> list[str]:
    """How TEXT breaks the layout of systemctl --help: the first four lines,
    FIRST the first, the last two, a block without a heading, an entry whose
    description is not at COLUMN, a line over WIDTH, ending in a space or not
    ASCII, a command not starting exactly one entry, an option not in exactly
    one Options entry, an argument not exactly one Arguments entry."""
    lines = text.split("\n")[:-1]
    last = f"See the {TOOL.name}(1) man page for details."
    if len(lines) < 8 or lines[:2] != [first, ""] or not re.match(
            r"^[A-Z].*\.$", lines[2]) or lines[3] != "" or lines[-2:] != ["", last]:
        return [f"not the first four or the last two lines:\n{text}"]
    out, heading, entries, listed, given = [], "", [], [], []
    for number, line in enumerate(lines[4:-2], 5):
        at = f"line {number}: {line!r}"
        if len(line) > WIDTH or line.endswith(" ") or not line.isascii() or "\t" in line:
            out.append(f"{at} is over {WIDTH} columns, ends in a space or is not plain ASCII")
        elif not line:
            heading = ""
        elif not heading:
            if re.match(r"^[A-Z][a-z]+( [A-Z][a-z]+)* Commands:$|^Arguments:$|^Options:$", line):
                heading = line
            else:
                out.append(f"{at} is not a heading")
        else:
            left, right = line[:COLUMN], line[COLUMN:]
            indent = len(left) - len(left.lstrip())
            entry = indent == 2 or indent == 5 and heading == "Options:"
            if not (entry or indent == 4 or not left.strip()) or right and not (
                    left.endswith("  ") and not right.startswith(" ")):
                out.append(f"{at} is not an entry with its text at column {COLUMN}")
            elif entry and heading == "Options:":
                listed += [word for word in left.split() if word.startswith("-")]
            elif entry and heading == "Arguments:":
                given.append(left.strip())
            elif entry and heading.endswith(" Commands:"):
                entries.append(left.split())
    # an entry is the command its longest leading words name
    names = [max((c for c in commands if words[:len(c.split())] == c.split()), key=len, default=None)
             for words in entries]
    for command in commands:
        if names.count(command) != 1:
            out.append(f"command {command!r} starts {names.count(command)} entries")
    for words, name in zip(entries, names):
        if name is None:
            out.append(f"entry {' '.join(words)!r} is no command of the source")
    for kind, wanted, found in [("option", options, listed), ("argument", arguments, given)]:
        for name in wanted:
            if found.count(name) != 1:
                out.append(f"{kind} {name!r} is listed {found.count(name)} times")
        for name in sorted(set(found) - set(wanted)):
            out.append(f"{kind} {name!r} is listed but not in the source")
    return out


def help_entries() -> dict[str, tuple[list[str], str]]:
    """Each command of the help, all its words: its synopsis, and its description."""
    found: dict[str, tuple[list[str], str]] = {}
    heading, command = "", ""
    for line in help_text().splitlines():
        heading = line if not line.startswith(" ") else heading
        if not heading.endswith(" Commands:") or not line.startswith("  "):
            continue
        words, description = found.get(command, ([], ""))
        if line[2] != " ":
            words = re.findall(r"\[[^]]*\]|\S+", line[:COLUMN])
            command = " ".join(itertools.takewhile(lambda w: re.match(r"^[a-z][a-z-]*$", w), words))
            found[command] = (words, line[COLUMN:])
        else:
            found[command] = (words + re.findall(r"\[[^]]*\]|\S+", line[:COLUMN]),
                              f"{description} {line[COLUMN:]}".strip())
    return found


def all_options() -> list[str]:
    return sorted({"-C", "-h", "--help", "-V", "--version"} |
                  {name for spellings in OPTIONS.values() for name, _ in spellings})


def test_the_help_has_the_layout_of_systemctl_help() -> None:
    commands = [name for name in OPTIONS if name not in ALIASES] + NESTED
    assert help_problems(help_text(), f"{TOOL.name} [OPTION...] COMMAND ...", commands, all_options()) == []


@pytest.mark.parametrize("broken", ["wide", "column", "heading", "twice", "missing", "first", "last"])
def test_the_help_layout_check_finds_each_kind_of_break(broken: str) -> None:
    text = help_text()
    lines = text.split("\n")
    entry = next(i for i, line in enumerate(lines) if line.startswith("  status "))
    if broken == "wide":
        lines[entry] += " x" * 30
    elif broken == "column":
        lines[entry] = lines[entry].replace("  Print", " Print")
    elif broken == "heading":
        lines[next(i for i, line in enumerate(lines) if line.endswith(" Commands:"))] = "Sources:"
    elif broken == "twice":
        lines.insert(entry, lines[entry])
    elif broken == "missing":
        del lines[entry]
    elif broken == "first":
        lines[0] = "usage: " + lines[0]
    else:
        lines[-2] = "See man snapshotctl."
    commands = [name for name in OPTIONS if name not in ALIASES] + NESTED
    assert help_problems("\n".join(lines), f"{TOOL.name} [OPTION...] COMMAND ...", commands, all_options()) != []


def command_help_shape(verb: str) -> tuple[str, list[str], list[str], list[str], str]:
    """What the help of VERB must hold: its first line, the commands nested
    under it, its options, its arguments and its description sentence. The
    first line is the command and its synopsis, with [OPTION...] for the
    options when that passes WIDTH."""
    command = ALIASES.get(verb, verb)
    words, description = help_entries()[command]
    arguments = [word for word in words[1:] if not word.startswith("[-")]
    first = " ".join([TOOL.name, *words])
    if len(first) > WIDTH:
        first = " ".join([TOOL.name, command, "[OPTION...]", *arguments])
    nested = [name for name in NESTED if name.startswith(f"{command} ")]
    options = ["-h", "--help"] + [name for name, _ in OPTIONS[verb]]
    return first, nested, options, arguments, f"{description}."


@pytest.mark.parametrize("verb", list(OPTIONS))
def test_each_command_help_has_the_layout_of_systemctl_help(verb: str) -> None:
    first, nested, options, arguments, sentence = command_help_shape(verb)
    text = help_text(verb)
    assert help_problems(text, first, nested, options, arguments) == []
    assert text.splitlines()[2] == sentence


@pytest.mark.parametrize("broken", ["argument missing", "argument twice", "option missing", "option twice"])
def test_the_command_help_check_finds_a_missing_or_doubled_entry(broken: str) -> None:
    first, nested, options, arguments, _ = command_help_shape("restore")
    lines = help_text("restore").split("\n")
    kind, change = broken.split()
    entry = next(i for i, line in enumerate(lines) if line.startswith(" ") and
                 lines[max(j for j in range(i) if not lines[j].startswith(" "))] == f"{kind.title()}s:")
    if change == "missing":
        del lines[entry]
    else:
        lines.insert(entry, lines[entry])
    assert help_problems("\n".join(lines), first, nested, options, arguments) != []


def test_completions_describe_commands_with_the_phrases_of_the_help() -> None:
    fish = (ROOT / "completions/fish" / f"{TOOL.name}.fish").read_text()
    fished = dict(re.findall(r"-a (\w+) -d '([^']*)'", fish))
    zsh = (ROOT / "completions/zsh" / f"_{TOOL.name}").read_text()
    zshed = {name: text.replace("\\:", ":") for name, text in re.findall(r"^    '(\w+):(.*)'$", zsh, re.M)}
    for command, (_, phrase) in help_entries().items():
        word = command.split()[-1]
        assert fished[word] == phrase and (" " in command or zshed[word] == phrase), command


def test_status_prints_the_source_and_the_bare_command_status_then_help(sandbox: Sandbox) -> None:
    result = sandbox.run("status")
    assert (result.returncode, result.stdout) == (1, "") and CONFIG in result.stderr
    sandbox.run_ok("init")
    storage = sandbox.config_value("BACKUP_DIR")
    assert sandbox.run_ok("status").stdout.split("\t")[:5] == [str(sandbox.source), storage, "0", "", ""]
    record = record_ids(sandbox.run_ok("create").stdout)
    sandbox.run_ok("create")
    fields = sandbox.run_ok("status", cwd=sandbox.source / "plain").stdout.rstrip("\n").split("\t")
    assert fields[:5] == [str(sandbox.source), storage, "2", "2", record_dates(sandbox)[1]] and record == ["1"]
    assert int(fields[5]) > 0
    bare = sandbox.run_ok(cwd=sandbox.source)
    assert bare.stdout == sandbox.run_ok("status").stdout + help_text()
    elsewhere = sandbox.run(cwd=sandbox.root)
    assert elsewhere.returncode == 1 and elsewhere.stdout == help_text() and CONFIG in elsewhere.stderr


def test_dash_c_runs_as_if_started_in_the_directory(sandbox: Sandbox) -> None:
    sandbox.populate()
    inner = sandbox.source / "inner"
    assert sandbox.run_ok("-C", str(inner), "list", cwd=sandbox.root).stdout == sandbox.run_ok("list", cwd=inner).stdout
    assert sandbox.run_ok("-C", "src", "-C", "inner", "status", cwd=sandbox.root).stdout.startswith(f"{inner}\t")
    result = sandbox.run("-C", str(sandbox.root / "nowhere"), "list")
    assert (result.returncode, result.stdout) == (2, "")


def test_the_manual_pages_fit_150_lines_at_80_columns() -> None:
    if shutil.which("man") is None:
        pytest.skip("man is not installed")
    pages = sorted((ROOT / "man").glob("*.[15]"))
    assert len(pages) == 2
    for page in pages:
        rendered = subprocess.run(["man", "-l", str(page)], env={**os.environ, "MANWIDTH": "80", "MANPAGER": "cat"},
                                  capture_output=True, text=True, check=True).stdout
        assert 0 < len(rendered.splitlines()) <= 150, page.name


def test_list_shows_the_files_the_size_only_a_snapshot_holds_and_its_note(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    sandbox.run_ok("create", "-m", "first\tnote")
    (sandbox.source / "plain" / "new.txt").write_text("x" * 5000)
    sandbox.run_ok("create")
    records = [RECORD.fullmatch(line) for line in sandbox.run_ok("list").stdout.splitlines()]
    assert len(records) == 2 and all(records)
    first, second = records
    assert (first.group(6), second.group(6)) == ("first\\tnote", "")
    assert int(second.group(4)) == int(first.group(4)) + 1 and int(second.group(5)) >= 5000
    human = sandbox.run_ok("list", "--human-readable").stdout
    assert [line.split("\t")[0] for line in human.splitlines()] == ["1", "2"]
    assert all(re.fullmatch(r"\d+(\.\d)?[KMGTPE]|\d{1,4}", line.split("\t")[2]) for line in human.splitlines())
    sandbox.run_ok("delete", first.group(1))
    assert not list((sandbox.backups.glob("*/comments/*")))


def test_create_if_changed_writes_nothing_while_no_file_changed(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    assert record_ids(sandbox.run_ok("create", "--if-changed").stdout) == ["1"]
    (sandbox.source / ".cache").mkdir()
    (sandbox.source / ".cache" / "x").write_text("left out\n")
    before = sandbox.state()
    quiet = sandbox.run_ok("create", "--if-changed")
    assert (quiet.stdout, quiet.stderr, sandbox.state()) == ("", "", before)
    dry_run = sandbox.run_ok("create", "-n", "--if-changed")
    assert (dry_run.stdout, sandbox.state()) == ("", before) and "nothing changed" in dry_run.stderr


# A second's start, as nanoseconds since the epoch, for a.txt's time when snapshot 1 copies it.
SECOND_NS = 1_700_000_000 * 10**9


def rewrite_within_the_second(path: Path) -> None:
    """Other bytes, as many, and a time later in the second snapshot 1 copied."""
    path.write_text(path.read_text().upper())
    os.utime(path, ns=(SECOND_NS + 700_000_000, SECOND_NS + 700_000_000))


# A change to the source, given src/.
CHANGES: dict[str, Callable[[Path], object]] = {
    "content": lambda source: (source / "a.txt").write_text("other\n"),
    "time": lambda source: os.utime(source / "a.txt", ns=(0, 0)),
    "same size in the same second": lambda source: rewrite_within_the_second(source / "a.txt"),
    "added": lambda source: (source / "plain" / "new.txt").write_text("new\n"),
    "removed": lambda source: (source / "plain" / "p.txt").unlink(),
}


@pytest.mark.parametrize("change", sorted(CHANGES))
def test_create_if_changed_snapshots_each_kind_of_change_and_links_the_rest(sandbox: Sandbox, change: str) -> None:
    sandbox.run_ok("init")
    os.utime(sandbox.source / "a.txt", ns=(SECOND_NS + 100_000_000, SECOND_NS + 100_000_000))
    sandbox.run_ok("create")
    CHANGES[change](sandbox.source)
    before = sandbox.state()
    dry_run = sandbox.run_ok("create", "-n", "--if-changed")
    assert (dry_run.stdout, sandbox.state()) == ("", before) and "would create snapshot 2" in dry_run.stderr
    assert record_ids(sandbox.run_ok("create", "--if-changed").stdout) == ["2"]
    assert sandbox.run_ok("create", "--if-changed").stdout == ""
    assert sandbox.run_ok("diff", "2").stdout == ""
    assert inode(sandbox.snapshot("1") / "inner/b.txt") == inode(sandbox.snapshot("2") / "inner/b.txt")


@settings(max_examples=20)
@given(count=st.integers(0, 7), keep=st.integers(0, 9))
def test_list_except_last_into_delete_keeps_the_newest_n(count: int, keep: int) -> None:
    with Sandbox() as box:
        box.run_ok("init")
        now = datetime.now(timezone.utc)
        for number in range(1, count + 1):
            box.fake_snapshot(now - timedelta(hours=count + 1 - number), number)
        listed = box.run_ok("list", "--except-last", str(keep))
        assert record_ids(listed.stdout) == [str(number) for number in range(1, count - keep + 1)]
        assert box.run_ok("delete", stdin=listed.stdout).stdout == ""
        assert record_ids(box.run_ok("list").stdout) == [str(number) for number in range(max(1, count - keep + 1), count + 1)]
        assert box.run_ok("list", "--except-last", str(keep)).stdout == ""
        assert box.run_ok("check").stdout == ""


@settings(max_examples=15)
@given(keep=st.integers(1, 4), steps=st.lists(st.booleans(), min_size=1, max_size=8))
def test_create_if_changed_then_list_except_last_into_delete_keeps_a_ring(keep: int, steps: list[bool]) -> None:
    """Each step changes a.txt or not, then runs create --if-changed and list --except-last KEEP | delete."""
    with Sandbox() as box:
        box.run_ok("init")
        made: list[str] = []
        for step, change in enumerate(steps):
            if change:
                (box.source / "a.txt").write_text(f"version {step}\n")
            made += record_ids(box.run_ok("create", "--if-changed").stdout)
            box.run_ok("delete", stdin=box.run_ok("list", "--except-last", str(keep)).stdout)
            assert record_ids(box.run_ok("list").stdout) == made[-keep:]
            assert box.run_ok("diff", made[-1]).stdout == ""
        assert len(made) == 1 + sum(steps[1:])
        assert box.run_ok("check").stdout == ""


def test_an_ignore_file_with_negations_keeps_only_what_it_lets_back_in(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    (sandbox.source / IGNORE).write_text("*\n!*/\n!*.txt\n.*\n")
    (sandbox.source / "plain/skip.log").write_text("left out\n")
    (sandbox.source / ".hidden").mkdir()
    (sandbox.source / ".hidden/x.txt").write_text("let back in, but in a directory left out\n")
    (sandbox.source / "logs").mkdir()
    (sandbox.source / "logs/run.log").write_text("left out, and its directory with it\n")
    first = record_ids(sandbox.run_ok("create").stdout)[0]
    snapshot = sandbox.snapshot(first)
    assert sorted(str(path.relative_to(snapshot)) for path in snapshot.rglob("*")) == [
        "a.txt", "inner", "inner/b.txt", "inner/sub", "inner/sub/c.txt", "plain", "plain/p.txt"]
    (sandbox.source / "plain/skip.log").write_text("changed, and still left out\n")
    assert sandbox.run_ok("diff", first).stdout == ""
    assert sandbox.run_ok("create", "--if-changed").stdout == ""
    (sandbox.source / "plain/p.txt").unlink()
    sandbox.run_ok("restore", "--delete", first)
    assert (sandbox.source / "plain/p.txt").read_text() == "plain\n"
    assert all((sandbox.source / name).exists() for name in ("plain/skip.log", "logs/run.log", ".hidden/x.txt"))


def test_create_expires_records_the_date_and_list_expired_names_only_passed_ones(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    fixed_date(sandbox)
    past = record_ids(sandbox.run_ok("create", "--expires", "2020-01-01").stdout)[0]
    never = record_ids(sandbox.run_ok("create").stdout)[0]
    future = record_ids(sandbox.run_ok("create", "--expires", "30d").stdout)[0]
    expires = sandbox.data().parent / "expires"
    assert (expires / sandbox.snapshot(past).name).read_text() == "2020-01-01\n"
    assert (expires / sandbox.snapshot(future).name).read_text() == "2030-01-31\n"
    assert not (expires / sandbox.snapshot(never).name).exists()
    assert record_ids(sandbox.run_ok("list", "--expired").stdout) == [past]
    assert record_ids(sandbox.run_ok("list", "--expired", "--last", "5").stdout) == [past]


def test_list_expired_into_delete_removes_only_the_expired_and_their_date(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    past = record_ids(sandbox.run_ok("create", "--expires", "2020-01-01").stdout)[0]
    kept = [record_ids(sandbox.run_ok("create", *args).stdout)[0] for args in ([], ["--expires", "1d"])]
    name = sandbox.snapshot(past).name
    before = sandbox.state()
    dry_run = sandbox.run_ok("delete", "-n", stdin=sandbox.run_ok("list", "--expired").stdout)
    assert sandbox.state() == before and f"would delete snapshot {past}" in dry_run.stderr
    sandbox.run_ok("delete", stdin=sandbox.run_ok("list", "--expired").stdout)
    assert record_ids(sandbox.run_ok("list").stdout) == kept
    assert not (sandbox.data().parent / "expires" / name).exists()
    assert sandbox.run_ok("list", "--expired").stdout == ""


@pytest.mark.parametrize("when", ["30", "d", "-1d", "2026-02-30", "2026-1-01", "tomorrow", ""])
def test_create_refuses_a_bad_expiry_and_writes_nothing(sandbox: Sandbox, when: str) -> None:
    sandbox.run_ok("init")
    before = sandbox.state()
    result = sandbox.run("create", "--expires", when)
    assert (result.returncode, result.stdout) == (2, "") and "--expires" in result.stderr
    assert sandbox.state() == before


def test_create_expires_needs_a_value(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    result = sandbox.run("create", "--expires")
    assert (result.returncode, result.stdout) == (2, "")


def test_create_dry_run_with_expires_writes_nothing(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    before = sandbox.state()
    result = sandbox.run_ok("create", "-n", "--expires", "2027-06-01")
    assert (result.stdout, sandbox.state()) == ("", before)
    assert "would expire after 2027-06-01" in result.stderr


@settings(max_examples=30, deadline=None)
@given(days=st.integers(min_value=0, max_value=4000))
def test_expiry_in_days_is_that_many_days_from_today(days: int) -> None:
    with Sandbox() as sandbox:
        sandbox.run_ok("init")
        fixed_date(sandbox)
        number = record_ids(sandbox.run_ok("create", "--expires", f"{days}d").stdout)[0]
        written = (sandbox.data().parent / "expires" / sandbox.snapshot(number).name).read_text().strip()
        assert written == (datetime(2030, 1, 1) + timedelta(days=days)).strftime("%Y-%m-%d")
        assert sandbox.run_ok("list", "--expired").stdout == ""


UNIT = ROOT / "systemd" / f"{TOOL.name}-watch@.service"
# a record of watch: the time changes settled, how many, the last path
CHANGE = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\t([1-9]\d*)\t(.+)")


def set_keys(box: Sandbox, directory: Path | None = None, **keys: str) -> None:
    """KEY=value lines appended to the .snapshotctl of DIRECTORY (src)."""
    with ((directory or box.source) / CONFIG).open("a") as config:
        config.writelines(f"{key}={shlex.quote(value)}\n" for key, value in keys.items())


def changes_seen(stdout: str) -> list[tuple[str, str]]:
    """The number and the path of each record of watch on STDOUT; any other line fails the test."""
    seen = []
    for line in stdout.splitlines():
        match = CHANGE.fullmatch(line)
        assert match, f"not a record: {line!r}"
        seen.append((match.group(2), match.group(3)))
    return seen


def fed_events(box: Sandbox, top: Path, paths: list[str], events: str = "CLOSE_WRITE,CLOSE") -> None:
    """An inotifywait on the sandbox's PATH that prints EVENTS for each of PATHS under TOP and ends."""
    feed = box.root / "events"
    feed.write_bytes(b"".join(os.fsencode(f"{events} {top}/{path}") + b"\0" for path in paths))
    shim(box, "inotifywait", f"cat {shlex.quote(str(feed))}\n")


def test_watch_prints_a_record_per_change_and_with_debounce_one_per_burst(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    paths = ["a.txt", "plain/p.txt", "tab\there", ".cache/x", "a.txt"]
    fed_events(sandbox, sandbox.source, paths)
    before = sandbox.state()
    assert changes_seen(sandbox.run_ok("watch").stdout) == [
        ("1", "a.txt"), ("1", "plain/p.txt"), ("1", "tab\\there"), ("1", "a.txt")]
    assert sandbox.state() == before
    set_keys(sandbox, DEBOUNCE="30")
    before = sandbox.state()
    assert changes_seen(sandbox.run_ok("watch", cwd=sandbox.source / "plain").stdout) == [("4", "a.txt")]
    assert sandbox.state() == before


NAMES = st.sampled_from(["a", "b", ".h", "x.org", "y.txt", "z_1"])
PATTERNS = st.lists(st.sampled_from(["*", "!*/", "!*.org", ".*", "/a/", "b", "!/a/x.org", "*.txt", "a/b", "/b/*",
                                     "!b/", "x.org", "[ab]", "[!a]*", "?", "**/x.org", "a/**", "a/**/x.org",
                                     "!z_1", "!.h/"]), max_size=6)


@settings(max_examples=60)
@given(paths=st.lists(st.lists(NAMES, min_size=1, max_size=3).map("/".join), min_size=1, max_size=12, unique=True),
       patterns=PATTERNS)
def test_watch_counts_a_change_to_exactly_the_files_create_copies(paths: list[str], patterns: list[str]) -> None:
    with Sandbox() as box:
        tree = box.root / "tree"
        files = [path for path in paths if not any(other.startswith(path + "/") for other in paths)]
        for path in files:
            (tree / path).parent.mkdir(parents=True, exist_ok=True)
            (tree / path).write_text(path)
        box.run_ok("init", cwd=tree)
        if patterns:
            (tree / IGNORE).write_text("\n".join(patterns) + "\n")
        snapshot = box.snapshot(record_ids(box.run_ok("create", cwd=tree).stdout)[0], tree)
        copied = {str(path.relative_to(snapshot)) for path in snapshot.rglob("*") if path.is_file()}
        fed_events(box, tree, [str(path.relative_to(tree)) for path in tree.rglob("*") if path.is_file()])
        assert {path for _, path in changes_seen(box.run_ok("watch", cwd=tree).stdout)} == copied


@settings(max_examples=20)
@given(count=st.integers(0, 7), keep=st.one_of(st.none(), st.integers(1, 9)))
def test_list_surplus_into_delete_keeps_the_newest_keep_and_with_keep_unset_all(count: int, keep: int | None) -> None:
    with Sandbox() as box:
        box.run_ok("init")
        if keep is not None:
            set_keys(box, KEEP=str(keep))
        now = datetime.now(timezone.utc)
        for number in range(1, count + 1):
            box.fake_snapshot(now - timedelta(hours=count + 1 - number), number)
        listed = box.run_ok("list", "--surplus")
        left = count if keep is None else min(count, keep)
        assert record_ids(listed.stdout) == [str(number) for number in range(1, count - left + 1)]
        if keep is not None:
            assert listed.stdout == box.run_ok("list", "--except-last", str(keep)).stdout
        box.run_ok("delete", stdin=listed.stdout)
        assert record_ids(box.run_ok("list").stdout) == [str(number) for number in range(count - left + 1, count + 1)]
        assert box.run_ok("list", "--surplus").stdout == ""


def waits_for_a_lock(path: Path) -> bool:
    """Whether a process waits for a lock on PATH, as /proc/locks lists it."""
    status = path.stat()
    file = f"{os.major(status.st_dev):02x}:{os.minor(status.st_dev):02x}:{status.st_ino} "
    return any(" -> " in line and file in line for line in Path("/proc/locks").read_text().splitlines())


def test_create_waits_for_the_hold_lock_only_with_hold_lock_set(sandbox: Sandbox) -> None:
    sandbox.run_ok("init")
    lock = sandbox.root / "hold.lock"
    set_keys(sandbox, HOLD_LOCK=str(sandbox.root / "missing.lock"))
    sandbox.run_ok("create", "-n")
    assert not (sandbox.root / "missing.lock").exists()
    (sandbox.source / CONFIG).write_text((sandbox.source / CONFIG).read_text().replace("missing.lock", "hold.lock"))
    with lock.open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        run = subprocess.Popen([str(TOOL), "create"], cwd=sandbox.source, env=sandbox.env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        assert eventually(lambda: waits_for_a_lock(lock)), "create never waited for the hold lock"
        assert run.poll() is None and sandbox.run_ok("list").stdout == ""
        (sandbox.source / CONFIG).write_text((sandbox.source / CONFIG).read_text().replace("HOLD_LOCK=", "#HOLD_LOCK="))
        assert record_ids(sandbox.run_ok("create").stdout) == ["1"]
        fcntl.flock(held, fcntl.LOCK_UN)
        assert record_ids(run.communicate(timeout=60)[0]) == ["2"]


@pytest.mark.parametrize("key, value, args", [
    ("KEEP", "0", ["list", "--surplus"]), ("KEEP", "two", ["list", "--surplus"]), ("KEEP", "-1", ["list", "--surplus"]),
    ("DEBOUNCE", "soon", ["watch"]), ("DEBOUNCE", "-1", ["watch"]), ("DEBOUNCE", "1e3", ["watch"])])
def test_a_key_with_a_value_it_cannot_take_is_refused(sandbox: Sandbox, key: str, value: str, args: list[str]) -> None:
    sandbox.run_ok("init")
    set_keys(sandbox, **{key: value})
    before = sandbox.state()
    result = sandbox.run(*args)
    assert (result.returncode, result.stdout) == (3, "") and f"{key} cannot be '{value}'" in result.stderr
    assert sandbox.state() == before


def unit_command(box: Sandbox, name: str) -> tuple[list[str], Path]:
    """The ExecStart of the watch unit for the instance NAME as systemd runs
    it, the tool of the checkout in place of the installed one, and its
    WorkingDirectory."""
    settings_ = dict(line.split("=", 1) for line in UNIT.read_text().splitlines() if re.match(r"^\w+=", line))
    command = settings_["ExecStart"].replace("$$", "$").replace("@BINDIR@", str(ROOT)).replace("%i", name)
    return shlex.split(command), Path(settings_["WorkingDirectory"].replace("%E", box.env["XDG_CONFIG_HOME"]))


def eventually(check: Callable[[], bool], timeout: float = 30) -> bool:
    """Whether CHECK holds within TIMEOUT seconds."""
    end = time.monotonic() + timeout
    while not check():
        if time.monotonic() > end:
            return False
        time.sleep(0.1)
    return True


def watched(top: Path) -> int:
    """How many watches an inotifywait for TOP holds."""
    count = 0
    for process in Path("/proc").glob("[0-9]*"):
        try:
            words = (process / "cmdline").read_bytes().split(b"\0")
            if not words[0].endswith(b"inotifywait") or os.fsencode(str(top)) not in words:
                continue
            count += sum((fd).read_text().count("inotify wd:") for fd in (process / "fdinfo").iterdir())
        except OSError:
            continue
    return count


def busy(session: int) -> bool:
    """Whether a create, list or delete of the tool started in SESSION runs."""
    for process in Path("/proc").glob("[0-9]*"):
        try:
            fields = (process / "stat").read_text().rsplit(")", 1)[1].split()
            words = (process / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        mine = int(fields[3]) == session and str(TOOL).encode() in words[:2]
        if mine and {b"create", b"list", b"delete"} & set(words):
            return True
    return False


def test_the_unit_snapshots_a_burst_once_an_unchanged_tree_never_and_keeps_keep(sandbox: Sandbox) -> None:
    """The watch unit for a source in the config directory, KEEP 2 and DEBOUNCE 2 s, long enough for a busy machine."""
    source = sandbox.home / ".config" / TOOL.name / "notes"
    source.mkdir(parents=True)
    (source / CONFIG).write_text(f"SOURCE_DIR={shlex.quote(str(sandbox.source))}\n"
                                 f"BACKUP_DIR={shlex.quote(str(sandbox.backups / 'notes'))}\n")
    set_keys(sandbox, source, KEEP="2", DEBOUNCE="2")
    command, cwd = unit_command(sandbox, "notes")
    unit = subprocess.Popen(command, cwd=cwd, env=sandbox.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, start_new_session=True)

    def numbers() -> list[str]:
        """The snapshots once the unit has finished its create and delete."""
        assert eventually(lambda: not busy(unit.pid))
        return record_ids(sandbox.run_ok("-C", str(source), "list").stdout)
    try:
        directories = 1 + sum(1 for path in sandbox.source.rglob("*") if path.is_dir())
        top = Path(os.path.realpath(sandbox.source))
        assert eventually(lambda: numbers() == ["1"] and watched(top) >= directories)
        for step in range(5):
            (sandbox.source / "a.txt").write_text(f"step {step}\n")
        (sandbox.source / "plain" / "new.txt").write_text("new\n")
        assert eventually(lambda: numbers() == ["1", "2"])
        (sandbox.source / ".cache").mkdir()
        (sandbox.source / ".cache" / "x").write_text("left out\n")
        os.utime(sandbox.source / "a.txt", ns=(0, (sandbox.source / "a.txt").stat().st_mtime_ns))
        time.sleep(5)
        assert numbers() == ["1", "2"]
        for step in range(2):
            (sandbox.source / "a.txt").write_text(f"burst {step}\n")
            assert eventually(lambda: numbers()[-1] == str(3 + step))
        assert eventually(lambda: numbers() == ["3", "4"])
        assert unit.poll() is None
    finally:
        os.killpg(unit.pid, signal.SIGTERM)
        out, err = unit.communicate(timeout=30)
    assert record_ids(out) == ["1", "2", "3", "4"]
    assert "deleted snapshot 1" in err and "deleted snapshot 2" in err


def test_install_writes_the_watch_unit_for_the_installed_command(tmp_path: Path) -> None:
    prefix = tmp_path / "prefix"
    installed = prefix / "share/systemd/user" / UNIT.name
    assert make("install", prefix).returncode == 0
    text = installed.read_text()
    assert f" {prefix}/bin/{TOOL.name} %i\n" in text and "@BINDIR@" not in text
    assert make("uninstall", prefix).returncode == 0 and not installed.exists()


@pytest.mark.parametrize("reader, operand", [("du", 5), ("find", 1)])
def test_list_skips_a_snapshot_deleted_while_it_reads_and_fails_on_other_errors(
        sandbox: Sandbox, reader: str, operand: int) -> None:
    """READER renames snapshot 2 away as delete does, then reads it, which fails; the second time it only fails."""
    sandbox.run_ok("init")
    for _ in range(3):
        sandbox.run_ok("create")
    real, path = shutil.which(reader), f'"${operand}"'
    shim(sandbox, reader, f'case {path} in */2_*) mv {path} "$(dirname {path})/.deleting-$(basename {path})" ;; esac\n'
                          f'exec {real} "$@"\n')
    listed = sandbox.run("list")
    assert (listed.returncode, listed.stderr) == (0, "") and record_ids(listed.stdout) == ["1", "3"]
    gone = next(sandbox.data().glob(".deleting-2_*"))
    gone.rename(gone.parent / gone.name.removeprefix(".deleting-"))
    shim(sandbox, reader, f'case {path} in */2_*) exit 1 ;; esac\nexec {real} "$@"\n')
    assert sandbox.run("list").returncode != 0
