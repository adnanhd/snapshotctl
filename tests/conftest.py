"""Sandboxes for the snapshotctl tests: every run gets its own HOME, state,
backup root and source tree under $TMPDIR."""
from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import tarfile
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import TracebackType

import pytest
from hypothesis import HealthCheck, settings

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "snapshotctl"
CONFIG = ".myrsyncbackup"
CONFIGS = (".myrsyncbackup", ".borgbackup")
# how versions before numbers named a snapshot
OLD_NAME_FORMAT = "%Y-%m-%d_%H:%M:%S"
# hlinkctl as it was before snapshotctl, and the backuplib it used
OLD_COMMIT, OLD_LIB_COMMIT = "0903d56", "560f5db"

settings.register_profile("tools", deadline=None, suppress_health_check=[HealthCheck.too_slow])
settings.load_profile("tools")


@dataclass
class Result:
    returncode: int
    stdout: str
    stderr: str


def refuse_inside_repository(path: Path) -> None:
    """A sandbox below a backed-up directory would make create back that up too."""
    for parent in path.parents:
        for name in CONFIGS:
            if (parent / name).exists():
                raise RuntimeError(f"{parent} holds {name}; run the tests under another TMPDIR")


def describe(path: Path) -> tuple[str, ...]:
    """Type, mode, and content hash and time or link target and time of PATH;
    a directory's time is left out, since reading a repository can touch it."""
    status = path.lstat()
    if path.is_symlink():
        return (str(path), "link", os.readlink(path), str(status.st_mtime_ns))
    if path.is_dir():
        return (str(path), "dir", oct(status.st_mode))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return (str(path), "file", oct(status.st_mode), digest, str(status.st_mtime_ns))


def export(repository: Path, commit: str, destination: Path) -> None:
    """The tree of COMMIT in the git REPOSITORY, written into DESTINATION."""
    archive = subprocess.run(["git", "archive", "--format=tar", commit], cwd=repository,
                             capture_output=True, check=False)
    if archive.returncode != 0:
        pytest.skip(f"{commit} is not in {repository}: {archive.stderr.decode().strip()}")
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(destination, filter="data")


class Sandbox:
    """home/ (HOME and XDG dirs), backups/ (the backup root) and src/, the
    source, with src/plain a plain directory and src/inner a nested source."""

    def __init__(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix=f"{TOOL.name}-test."))
        refuse_inside_repository(self.root)
        self.home = self.root / "home"
        self.backups = self.root / "backups"
        self.source = self.root / "src"
        for directory in (self.home, self.backups, self.root / "tmp", self.source / "plain",
                          self.source / "inner" / "sub", self.source / "fresh"):
            directory.mkdir(parents=True)
        for name, text in {"a.txt": "outer", "plain/p.txt": "plain", "inner/b.txt": "inner",
                           "inner/sub/c.txt": "sub"}.items():
            (self.source / name).write_text(text + "\n")
        self.env = self.environment()

    def environment(self) -> dict[str, str]:
        env = {name: value for name, value in os.environ.items()
               if not name.startswith("BORG_") and name not in ("EXCLUDES", "LOG_FILE")}
        env.update(HOME=str(self.home), XDG_CONFIG_HOME=str(self.home / ".config"),
                   XDG_CACHE_HOME=str(self.home / ".cache"), XDG_DATA_HOME=str(self.home / ".local/share"),
                   XDG_STATE_HOME=str(self.home / ".local/state"), TMPDIR=str(self.root / "tmp"),
                   RSYNC_BACKUP_ROOT=str(self.backups), TZ="UTC")
        return env

    def __enter__(self) -> Sandbox:
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None,
                 trace: TracebackType | None) -> None:
        subprocess.run(["chmod", "-R", "u+rwx", str(self.root)], check=False)
        shutil.rmtree(self.root)

    def run(self, *args: str, cwd: Path | None = None, stdin: str | None = None, tool: Path = TOOL) -> Result:
        """TOOL with ARGS in CWD (src); STDIN piped in, or else /dev/null as input."""
        completed = subprocess.run([str(tool), *args], cwd=cwd or self.source, input=stdin,
                                   stdin=subprocess.DEVNULL if stdin is None else None,
                                   capture_output=True, text=True, errors="surrogateescape", env=self.env, timeout=120)
        return Result(completed.returncode, completed.stdout, completed.stderr)

    def run_ok(self, *args: str, cwd: Path | None = None, stdin: str | None = None, tool: Path = TOOL) -> Result:
        result = self.run(*args, cwd=cwd, stdin=stdin, tool=tool)
        assert result.returncode == 0, f"{args}: {result.stderr}"
        return result

    def state(self) -> list[tuple[str, ...]]:
        """Every path in the sandbox, described by describe."""
        entries = []
        for directory, subdirectories, files in os.walk(self.root):
            entries += [describe(Path(directory) / name) for name in subdirectories + files]
        return sorted(entries)

    def populate(self) -> None:
        """Initialise src and src/inner, and create from src/inner, which creates in src too."""
        self.run_ok("initialise")
        self.run_ok("initialise", cwd=self.source / "inner")
        self.run_ok("create", cwd=self.source / "inner")

    def config_value(self, name: str, directory: Path | None = None) -> str:
        """NAME as the configuration of DIRECTORY (src) sets it, read the way the tool reads it."""
        script = f'source {CONFIG} && printf %s "${name}"'
        return subprocess.run(["bash", "-c", script], cwd=directory or self.source,
                               capture_output=True, text=True, check=True).stdout

    def data(self, directory: Path | None = None) -> Path:
        """The data/ directory of the repository of DIRECTORY (src)."""
        return Path(self.config_value("BACKUP_DIR", directory)) / "data"

    def snapshot(self, number: str, directory: Path | None = None) -> Path:
        """The directory of snapshot NUMBER of the repository of DIRECTORY (src)."""
        found = list(self.data(directory).glob(f"{number}_*"))
        assert len(found) == 1, f"snapshot {number}: {found}"
        return found[0]

    def fake_snapshot(self, moment: datetime) -> str:
        """A snapshot of src dated MOMENT, made by hand and named the way versions
        before numbers named it; data/latest points at the newest."""
        name = moment.strftime(OLD_NAME_FORMAT)
        data = self.data()
        (data / name).mkdir(parents=True)
        (data / name / "a.txt").write_text(name)
        newest = max(path.name for path in data.iterdir() if not path.is_symlink())
        (data / "latest").unlink(missing_ok=True)
        (data / "latest").symlink_to(data / newest)
        return name

    def old_tool(self) -> Path:
        """hlinkctl at OLD_COMMIT with its lib at OLD_LIB_COMMIT, exported from git."""
        old = self.root / "old"
        export(ROOT, OLD_COMMIT, old)
        export(ROOT / "lib", OLD_LIB_COMMIT, old / "lib")
        return old / "hlinkctl"


@pytest.fixture
def sandbox() -> Iterator[Sandbox]:
    with Sandbox() as box:
        yield box


@pytest.fixture(scope="module")
def populated() -> Iterator[Sandbox]:
    """One populated sandbox for the tests that must leave it unchanged."""
    with Sandbox() as box:
        box.populate()
        yield box


def options_table() -> dict[str, list[tuple[str, bool]]]:
    """Every command's options as the source parses them, from gen-docs.py --options."""
    output = subprocess.run(["python3", str(ROOT / "scripts" / "gen-docs.py"), "--options", TOOL.name],
                            capture_output=True, text=True, check=True).stdout
    table: dict[str, list[tuple[str, bool]]] = {}
    for line in output.splitlines():
        command, _, spellings = line.partition("\t")
        table[command] = [(word.rsplit(":", 1)[0], word.endswith(":value")) for word in spellings.split()]
    return table
