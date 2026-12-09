"""snapshotctl runs at once give what the same runs give one after another:
no number or name twice, no torn snapshot, record, cache or link, no error
a lone run would not give, and a run that has to wait says so."""
from __future__ import annotations

import os
import re
import shlex
import shutil
import signal
import subprocess
import time
from pathlib import Path

import pytest

from conftest import Result, Sandbox, TOOL
from test_snapshotctl import eventually, record_ids, shim

# A gate in a shim: a run started with GATE=NAME stops there, marks that it
# has, and goes on once the test opens the gate NAME.
GATE = r'''
gate() {
    touch "$GATES/$GATE.reached"
    while [ ! -e "$GATES/$GATE.open" ]; do [ -d "$GATES" ] || exit 1; sleep 0.05; done
}
'''


def gates(box: Sandbox) -> Path:
    path = box.root / "gates"
    path.mkdir(exist_ok=True)
    return path


def start(box: Sandbox, *args: str, gate: str = "", cwd: Path | None = None,
          env: dict[str, str] | None = None) -> subprocess.Popen[str]:
    """TOOL with ARGS in CWD (src) and the variables ENV, started and left running; GATE names the gate it stops
    at."""
    env = dict(box.env, GATES=str(gates(box)), GATE=gate, **(env or {}))
    return subprocess.Popen([str(TOOL), *args], cwd=cwd or box.source, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="surrogateescape")


def finish(run: subprocess.Popen[str]) -> Result:
    out, err = run.communicate(timeout=120)
    return Result(run.returncode, out, err)


def piped(box: Sandbox, feed: str, verb: str, timeout: float = 60) -> Result | None:
    """TOOL FEED piped into TOOL VERB in src, in a process group of their own; None, the group killed, if they
    have not ended within TIMEOUT seconds."""
    tool = shlex.quote(str(TOOL))
    run = subprocess.Popen(["bash", "-c", f"set -o pipefail; {tool} {feed} | {tool} {verb}"], cwd=box.source,
                           env=box.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True, errors="surrogateescape", start_new_session=True)
    try:
        out, err = run.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(run.pid, signal.SIGKILL)
        run.communicate()
        return None
    return Result(run.returncode, out, err)


def reached(box: Sandbox, name: str) -> bool:
    return (gates(box) / f"{name}.reached").exists()


def open_gate(box: Sandbox, name: str) -> None:
    (gates(box) / f"{name}.open").touch()


def settle(runs: list[subprocess.Popen[str]], seconds: float = 3) -> None:
    """Wait until RUNS have ended, or SECONDS for those that wait for a lock."""
    eventually(lambda: all(run.poll() is not None for run in runs), timeout=seconds)


def waited(result: Result, what: str) -> bool:
    return f"{TOOL.name}: waiting for {what}\n" in result.stderr


def outcome(box: Sandbox, args: tuple[str, ...]) -> tuple[int, str]:
    result = box.run(*args)
    return result.returncode, result.stdout


def readers_see_before_or_after(box: Sandbox, writer: list[str], gate: str, readers: list[list[str]],
                                copies: int = 4) -> Result:
    """COPIES of each of READERS at once while WRITER stops at GATE: each exits and prints as it does before the
    writer or after it. The writer's result."""
    before = {tuple(args): outcome(box, tuple(args)) for args in readers}
    writing = start(box, *writer, gate=gate)
    assert eventually(lambda: reached(box, gate)), "the writer never reached its gate"
    runs = [(tuple(args), start(box, *args)) for args in readers for _ in range(copies)]
    settle([run for _, run in runs])
    open_gate(box, gate)
    written = finish(writing)
    assert written.returncode == 0, written.stderr
    after = {tuple(args): outcome(box, tuple(args)) for args in readers}
    for args, run in runs:
        result = finish(run)
        assert (result.returncode, result.stdout) in (before[args], after[args]), (args, result, before[args], after[args])
    return written


def cache(box: Sandbox) -> Path:
    found = list((box.home / ".cache" / TOOL.name).glob("*.tsv"))
    assert len(found) == 1, found
    return found[0]


def test_the_run_that_read_the_snapshots_last_writes_the_cache(sandbox: Sandbox) -> None:
    """A list stops before it puts its cache in place; a delete meanwhile writes the cache after it."""
    sandbox.run_ok("init")
    for _ in range(3):
        sandbox.run_ok("create")
    cache(sandbox).unlink()
    shim(sandbox, "mv", GATE + f'for last; do :; done\ncase "$GATE:$last" in list:*.tsv) gate ;; esac\n'
                        f'exec {shutil.which("mv")} "$@"\n')
    listing = start(sandbox, "list", gate="list")
    assert eventually(lambda: reached(sandbox, "list"))
    deleting = start(sandbox, "delete", "3")
    settle([deleting])
    open_gate(sandbox, "list")
    listed, deleted = finish(listing), finish(deleting)
    assert (listed.returncode, deleted.returncode) == (0, 0)
    assert record_ids(listed.stdout) in (["1", "2", "3"], ["1", "2"])
    assert [line.split("\t")[0] for line in cache(sandbox).read_text().splitlines()] == ["1", "2"]
    assert waited(deleted, str(cache(sandbox)))


def test_creates_at_once_take_numbers_in_turn_and_say_they_wait(sandbox: Sandbox) -> None:
    """The first of eight creates stops while it holds the sequence; the others wait for it, saying so."""
    sandbox.run_ok("init")
    shim(sandbox, "mkdir", GATE + f'case "$GATE:$*" in number:*.partial-*) gate ;; esac\n'
                           f'exec {shutil.which("mkdir")} "$@"\n')
    runs = [start(sandbox, "create", gate="number") for _ in range(8)]
    assert eventually(lambda: reached(sandbox, "number"))
    settle(runs, 2)
    open_gate(sandbox, "number")
    results = [finish(run) for run in runs]
    assert [result.returncode for result in results] == [0] * 8
    assert sorted(int(record_ids(result.stdout)[0]) for result in results) == list(range(1, 9))
    assert any(waited(result, sandbox.config_value("BACKUP_DIR")) for result in results)


def test_a_dry_run_create_names_no_number_given_before(sandbox: Sandbox) -> None:
    """The newest snapshot deleted each round, the sequence alone holds the last number, which create -n reads
    while a create writes it."""
    sandbox.run_ok("init")
    for _ in range(3):
        sandbox.run_ok("create")
    sandbox.run_ok("delete", "3")
    for _ in range(10):
        given = int((sandbox.data().parent / "sequence").read_text())
        runs = [start(sandbox, "create")] + [start(sandbox, "create", "-n") for _ in range(4)]
        results = [finish(run) for run in runs]
        assert [result.returncode for result in results] == [0] * 5
        named = [int(re.findall(r"would create snapshot (\d+)", result.stderr)[0]) for result in results[1:]]
        assert all(number > given for number in named), (given, named)
        sandbox.run_ok("delete", record_ids(results[0].stdout)[0])


def test_latest_is_the_newest_when_creates_end_out_of_turn(sandbox: Sandbox) -> None:
    """Three creates at once, the copy of snapshot N taking longer the smaller N is, so that 3 ends first."""
    sandbox.run_ok("init")
    shim(sandbox, "rsync", 'for arg; do case "$arg" in *.partial-1_*) sleep 2.4 ;; *.partial-2_*) sleep 1.2 ;; esac; done\n'
                           f'exec {shutil.which("rsync")} "$@"\n')
    results = [finish(run) for run in [start(sandbox, "create") for _ in range(3)]]
    assert [result.returncode for result in results] == [0] * 3
    assert os.readlink(sandbox.data() / "latest") == str(sandbox.snapshot("3"))


@pytest.mark.parametrize("snapshots, deleted, step, target", [(3, "3", "ln", "*/data/2_*"), (1, "1", "rm", "*/data/latest")])
def test_latest_is_the_newest_when_a_create_ends_while_a_delete_moves_it(
        sandbox: Sandbox, snapshots: int, deleted: str, step: str, target: str) -> None:
    """A delete of the newest stops before STEP points latest at the next newest or removes it, none being left;
    a create meanwhile ends, so latest points at its snapshot."""
    sandbox.run_ok("init")
    for _ in range(snapshots):
        sandbox.run_ok("create")
    shim(sandbox, step, GATE + f'case "$GATE:$*" in relink:{target}) gate ;; esac\nexec {shutil.which(step)} "$@"\n')
    deleting = start(sandbox, "delete", deleted, gate="relink")
    assert eventually(lambda: reached(sandbox, "relink"))
    creating = start(sandbox, "create")
    settle([creating])
    open_gate(sandbox, "relink")
    removed, created = finish(deleting), finish(creating)
    assert (removed.returncode, created.returncode) == (0, 0)
    assert os.readlink(sandbox.data() / "latest") == str(sandbox.snapshot(record_ids(created.stdout)[0]))
    assert waited(created, sandbox.config_value("BACKUP_DIR"))


def test_a_snapshot_shows_with_its_comment_and_expiry_written(sandbox: Sandbox) -> None:
    """A create stops where it makes excludes/; lists meanwhile print the snapshots as before it or after it."""
    sandbox.run_ok("init")
    sandbox.run_ok("create")
    shim(sandbox, "mkdir", GATE + f'case "$GATE:$*" in shown:*/excludes) gate ;; esac\n'
                           f'exec {shutil.which("mkdir")} "$@"\n')
    readers_see_before_or_after(sandbox, ["create", "--force-full", "-m", "note", "--expires", "2000-01-01"], "shown",
                                [["list"], ["list", "--expired"]])


def without_waits(stderr: str) -> str:
    return "".join(line for line in stderr.splitlines(keepends=True)
                   if not line.startswith(f"{TOOL.name}: waiting for "))


def test_deletes_of_one_snapshot_at_once_end_as_one_after_another(sandbox: Sandbox) -> None:
    """The first of four deletes of snapshot 2 stops before it moves it away; the others wait, then find it gone."""
    sandbox.run_ok("init")
    for _ in range(3):
        sandbox.run_ok("create")
    snapshot = sandbox.snapshot("2")
    shim(sandbox, "mv", GATE + f'case "$GATE:$*" in delete:*.deleting-*) gate ;; esac\n'
                        f'exec {shutil.which("mv")} "$@"\n')
    first = start(sandbox, "delete", "2", gate="delete")
    assert eventually(lambda: reached(sandbox, "delete"))
    others = [start(sandbox, "delete", "2") for _ in range(3)]
    settle(others)
    open_gate(sandbox, "delete")
    deleted, results = finish(first), [finish(run) for run in others]
    again = sandbox.run("delete", "2")
    assert deleted.returncode == 0 and f"{TOOL.name}: deleted snapshot 2\n" in deleted.stderr, deleted.stderr
    for result in results:
        assert (result.returncode, without_waits(result.stderr)) == (again.returncode, again.stderr)
        assert waited(result, str(snapshot))
    assert record_ids(sandbox.run_ok("list").stdout) == ["1", "3"]


def three_versions(box: Sandbox) -> None:
    """Snapshots 1 to 3 of src, src/f holding 0, 1 and 2."""
    box.run_ok("init")
    for version in range(3):
        (box.source / "f").write_text(f"{version}\n")
        box.run_ok("create")


@pytest.mark.parametrize("reader, read", [(("restore", "2", "--to", "{root}/restored"), "restored/f"),
                                          (("diff", "1", "2"), ""), (("diff", "2"), "")])
def test_a_snapshot_read_is_deleted_after_its_reader_ends(sandbox: Sandbox, reader: tuple[str, ...],
                                                          read: str) -> None:
    """A reader of snapshot 2 stops before its rsync; four deletes of 2 meanwhile wait for it, then one deletes 2."""
    three_versions(sandbox)
    args = tuple(arg.format(root=sandbox.root) for arg in reader)
    alone = outcome(sandbox, args)
    snapshot = sandbox.snapshot("2")
    shim(sandbox, "rsync", GATE + f'case "$GATE" in read) gate ;; esac\nexec {shutil.which("rsync")} "$@"\n')
    reading = start(sandbox, *args, gate="read")
    assert eventually(lambda: reached(sandbox, "read"))
    deletes = [start(sandbox, "delete", "2") for _ in range(4)]
    settle(deletes)
    open_gate(sandbox, "read")
    result = finish(reading)
    assert (result.returncode, result.stdout) == alone, result.stderr
    if read:
        assert (sandbox.root / read).read_text() == "1\n"
    results = [finish(run) for run in deletes]
    assert sorted(result.returncode for result in results) == [0, 1, 1, 1]
    assert all(waited(result, str(snapshot)) for result in results)


def deleting_the_newest(box: Sandbox) -> subprocess.Popen[str]:
    """delete 3, of snapshots 1 to 3, stopped where it points latest at 2, 3 being gone."""
    shim(box, "ln", GATE + f'case "$GATE:$*" in relink:*/data/2_*) gate ;; esac\nexec {shutil.which("ln")} "$@"\n')
    run = start(box, "delete", "3", gate="relink")
    assert eventually(lambda: reached(box, "relink"))
    return run


def test_restore_delete_compares_with_the_newest_a_delete_leaves(sandbox: Sandbox) -> None:
    """Snapshot 1 lacks g, which 2 and 3 hold: restore --delete 1 removes g, backed by the newest snapshot, also
    while a delete of 3 has not yet pointed latest at 2."""
    sandbox.run_ok("init")
    sandbox.run_ok("create")
    (sandbox.source / "g").write_text("g\n")
    sandbox.run_ok("create")
    sandbox.run_ok("create")
    deleting = deleting_the_newest(sandbox)
    restoring = start(sandbox, "restore", "--delete", "1")
    settle([restoring])
    open_gate(sandbox, "relink")
    deleted, restored = finish(deleting), finish(restoring)
    assert (deleted.returncode, restored.returncode) == (0, 0), restored.stderr
    assert not (sandbox.source / "g").exists()


@pytest.mark.parametrize("options", [("--if-changed",), ()])
def test_a_create_reads_the_newest_a_delete_leaves(sandbox: Sandbox, options: tuple[str, ...]) -> None:
    """While a delete of 3 has not yet pointed latest at 2, a create with nothing changed makes no snapshot with
    --if-changed, and else one whose files are those of 2, hard-linked."""
    sandbox.run_ok("init")
    for _ in range(3):
        sandbox.run_ok("create")
    deleting = deleting_the_newest(sandbox)
    creating = start(sandbox, "create", *options)
    settle([creating])
    open_gate(sandbox, "relink")
    deleted, created = finish(deleting), finish(creating)
    assert (deleted.returncode, created.returncode) == (0, 0), created.stderr
    if options:
        assert created.stdout == "" and record_ids(sandbox.run_ok("list").stdout) == ["1", "2"]
    else:
        new = sandbox.snapshot(record_ids(created.stdout)[0])
        assert (new / "a.txt").stat().st_ino == (sandbox.snapshot("2") / "a.txt").stat().st_ino


def test_a_run_that_reads_takes_the_sequence_lock_it_cannot_write(sandbox: Sandbox) -> None:
    """create -n and restore --delete -n lock the sequence shared, which needs no write permission on it."""
    sandbox.run_ok("init")
    sandbox.run_ok("create")
    (sandbox.data().parent / "sequence").chmod(0o444)
    assert sandbox.run("create", "-n").returncode == 0
    assert sandbox.run("restore", "--delete", "-n", "1").returncode == 0


def four_versions(box: Sandbox) -> None:
    """Snapshots 1 to 3 of src, src/f holding 0, 1 and 2, src/h made before 2, so that 2 and 3 share it; then src/g
    added for a fourth."""
    box.run_ok("init")
    for version in range(3):
        (box.source / "f").write_text(f"{version}\n")
        if version == 1:
            (box.source / "h").write_text("h\n")
        box.run_ok("create")
    (box.source / "g").write_text("g\n")


@pytest.mark.parametrize("writer, gate", [(("create", "-m", "note"), "copied"), (("delete", "2"), "removing")])
def test_readers_see_the_snapshots_before_or_after_a_create_or_a_delete(sandbox: Sandbox, writer: tuple[str, ...],
                                                                         gate: str) -> None:
    """A create stops once rsync has made its copy, a delete of 2 before it removes it; every reader meanwhile prints
    what it prints before that run or after it."""
    four_versions(sandbox)
    shim(sandbox, "rsync", GATE + f'{shutil.which("rsync")} "$@"\nstatus=$?\n'
                           f'case "$GATE" in copied) gate ;; esac\nexit $status\n')
    shim(sandbox, "rm", GATE + f'case "$GATE:$*" in removing:*.deleting-*) gate ;; esac\n'
                        f'exec {shutil.which("rm")} "$@"\n')
    readers_see_before_or_after(sandbox, list(writer), gate,
                                [["list"], ["list", "--cached"], ["status"], ["check"], ["diff", "1"],
                                 ["restore", "-n", "1"]])


def version(number: int) -> str:
    """The text of src/f and src/g in version NUMBER, each version of another size, as rsync's quick check of
    a restore compares the size and the second a file was written."""
    return f"{number}\n" * (number + 1)


def two_versions(box: Sandbox) -> None:
    """Snapshot 1 with src/f and src/g in version 0, 2 with version 1, and src then in version 2."""
    box.run_ok("init")
    for number in range(3):
        for name in "fg":
            (box.source / name).write_text(version(number))
        if number < 2:
            box.run_ok("create")


def half_restoring(box: Sandbox, *args: str) -> subprocess.Popen[str]:
    """restore ARGS, stopped once it has written all but g, which it writes next."""
    real = shutil.which("rsync")
    shim(box, "rsync", GATE + f'case "$GATE" in half) {real} --exclude=g "$@" || exit; gate; '
                       f'exec {real} --exclude=f "$@" ;; esac\nexec {real} "$@"\n')
    run = start(box, "restore", *args, gate="half")
    assert eventually(lambda: reached(box, "half"))
    return run


def versions(directory: Path) -> tuple[str, str]:
    return (directory / "f").read_text(), (directory / "g").read_text()


def test_creates_during_a_restore_into_their_source_copy_it_before_or_after(sandbox: Sandbox) -> None:
    """A restore of 1 into src stops with f written and g not; four creates meanwhile wait, then copy it whole."""
    two_versions(sandbox)
    restoring = half_restoring(sandbox, "1")
    creates = [start(sandbox, "create") for _ in range(4)]
    settle(creates)
    open_gate(sandbox, "half")
    assert finish(restoring).returncode == 0
    results = [finish(run) for run in creates]
    assert [result.returncode for result in results] == [0] * 4
    for result in results:
        assert versions(sandbox.snapshot(record_ids(result.stdout)[0])) in ((version(2),) * 2, (version(0),) * 2)
        assert waited(result, str(sandbox.source))


def test_restores_into_one_target_at_once_end_as_one_after_another(sandbox: Sandbox) -> None:
    """A restore of 1 into a target stops with f written and g not; three restores of 2 into it meanwhile wait."""
    two_versions(sandbox)
    target = sandbox.root / "target"
    first = half_restoring(sandbox, "1", "--to", str(target))
    others = [start(sandbox, "restore", "2", "--to", str(target)) for _ in range(3)]
    settle(others)
    open_gate(sandbox, "half")
    assert finish(first).returncode == 0
    results = [finish(run) for run in others]
    assert [result.returncode for result in results] == [0] * 3
    assert versions(target) == (version(1),) * 2
    assert all(waited(result, str(target)) for result in results)


def test_diffs_with_the_source_see_it_before_or_after_a_restore(sandbox: Sandbox) -> None:
    """A restore of 1 into src stops with f written and g not; diffs with src meanwhile print what they print
    before it or after it."""
    two_versions(sandbox)
    real = shutil.which("rsync")
    shim(sandbox, "rsync", GATE + f'case "$GATE" in half) {real} --exclude=g "$@" || exit; gate; '
                           f'exec {real} --exclude=f "$@" ;; esac\nexec {real} "$@"\n')
    readers_see_before_or_after(sandbox, ["restore", "1"], "half", [["diff", "1"], ["diff", "2"]])


def test_inits_of_one_source_at_once_end_as_one_after_another(sandbox: Sandbox) -> None:
    """The first of four inits of src, each with a backup root of its own, stops where it makes its storage; the
    others wait, then find src a source already and make no storage."""
    roots = [sandbox.root / f"root{number}" for number in range(4)]
    shim(sandbox, "mkdir", GATE + f'case "$GATE:$*" in init:*/root0/*) gate ;; esac\n'
                           f'exec {shutil.which("mkdir")} "$@"\n')
    first = start(sandbox, "init", gate="init", env={"RSYNC_BACKUP_ROOT": str(roots[0])})
    assert eventually(lambda: reached(sandbox, "init"))
    others = [start(sandbox, "init", env={"RSYNC_BACKUP_ROOT": str(root)}) for root in roots[1:]]
    settle(others)
    open_gate(sandbox, "init")
    results = [finish(first)] + [finish(run) for run in others]
    assert [result.returncode for result in results] == [0] * 4
    assert "initialised" in results[0].stderr
    for result in results[1:]:
        assert "holds a .snapshotctl already" in result.stderr, result.stderr
        assert waited(result, str(sandbox.source / ".snapshotctl"))
    assert sandbox.config_value("BACKUP_DIR").startswith(str(roots[0]))
    assert not any(root.exists() for root in roots[1:])


def test_runs_at_once_log_whole_lines_that_name_their_run(sandbox: Sandbox) -> None:
    """Eight creates at once: each line of the log is whole and names the process of its run, rsync's as well."""
    sandbox.run_ok("init")
    results = [finish(run) for run in [start(sandbox, "create") for _ in range(8)]]
    assert [result.returncode for result in results] == [0] * 8
    log = next((sandbox.home / ".local/state" / TOOL.name).glob("*.log")).read_text()
    created = re.findall(r"^\S+ \[(\d+)\] created snapshot (\d+) of ", log, re.M)
    assert sorted(int(number) for _, number in created) == list(range(1, 9))
    assert len({pid for pid, _ in created}) == 8
    assert all(re.match(r"(\S+|\d{4}/\d\d/\d\d \d\d:\d\d:\d\d) \[\d+\] ", line) for line in log.splitlines())


def test_delete_reads_what_list_pipes_in_before_it_waits_for_the_lock_list_holds(sandbox: Sandbox) -> None:
    """list writes more than a pipe holds under the sequence lock, and delete, which takes it, ends all the same."""
    sandbox.run_ok("init")
    for n in range(3):
        sandbox.run_ok("create", "-m", f"{n} {'y' * 30000}")
    hung = []
    for feed, verb in [("list", "delete -n"), ("list", "delete")]:
        result = piped(sandbox, feed, verb)
        if result is None:
            hung.append(f"{feed} | {verb}")
        else:
            assert result.returncode == 0, f"{feed} | {verb}: {result.stderr}"
    assert not hung, f"these pipes did not end: {hung}"
    assert sandbox.run_ok("list").stdout == ""
