"""snapshotctl runs at once give what the same runs give one after another:
no number or name twice, no torn snapshot, record, cache or link, no error
a lone run would not give, and a run that has to wait says so."""
from __future__ import annotations

import os
import re
import shutil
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
    while [ ! -e "$GATES/$GATE.open" ]; do sleep 0.05; done
}
'''


def gates(box: Sandbox) -> Path:
    path = box.root / "gates"
    path.mkdir(exist_ok=True)
    return path


def start(box: Sandbox, *args: str, gate: str = "", cwd: Path | None = None) -> subprocess.Popen[str]:
    """TOOL with ARGS in CWD (src), started and left running; GATE names the gate it stops at."""
    env = dict(box.env, GATES=str(gates(box)), GATE=gate)
    return subprocess.Popen([str(TOOL), *args], cwd=cwd or box.source, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="surrogateescape")


def finish(run: subprocess.Popen[str]) -> Result:
    out, err = run.communicate(timeout=120)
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
