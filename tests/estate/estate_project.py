"""Copies of this repository with the demo estate loaded, for tests that run `harness` commands.

The estate is built in this process, which takes a tenth of the time of `harness demo setup`. All
changes after that go through `harness demo mutate`, or through SQL that a test writes itself.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable, Collection, Iterator, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
from estate_support import ROOT, built
from ruamel.yaml import YAML

from estate import load_duckdb, sources
from estate.files import Record, write_text
from estate.mock_api import make_server

FOLDERS = (
    "catalog",
    "demo",
    "governance",
    "ingestion",
    "inventory",
    "packs",
    "platforms",
    "standards",
    "transforms",
)
TOKEN = "demo-token-for-tests"  # noqa: S105  # pragma: allowlist secret
WORKERS = 6


@dataclass(frozen=True, slots=True)
class Done:
    """A finished command."""

    code: int
    out: str
    err: str

    @property
    def data(self) -> dict[str, Any]:
        """What `--json` printed."""
        try:
            found: dict[str, Any] = json.loads(self.out)
        except ValueError as error:
            raise AssertionError(f"no JSON (exit {self.code}): {self.out}\n{self.err}") from error
        return found

    @property
    def text(self) -> str:
        """Everything that a person can read."""
        return f"{self.out}\n{self.err}"

    def ok(self) -> dict[str, Any]:
        """The JSON of a command that must have worked."""
        assert self.code == 0, f"exit {self.code}: {self.text}"
        return self.data


@dataclass(frozen=True, slots=True)
class Project:
    """A project folder. Copy it before a test changes something that others read."""

    root: Path
    token: str | None = TOKEN

    @property
    def home(self) -> Path:
        """A home folder of its own, so that tools leave nothing in the real one."""
        return self.root.with_name(f"{self.root.name}-home")

    def run(self, *args: str, env: Mapping[str, str] | None = None) -> Done:
        """Run `harness` as a process of its own, without settings of this machine."""
        self.home.mkdir(exist_ok=True)
        # No address, secret or setting of a tool may come in from the machine.
        ours = ("DLT", "RUNTIME__", "DESTINATION__", "SOURCES__", "HARNESS_", "CLAUDE")
        full = {k: v for k, v in os.environ.items() if not k.startswith(ours) and "_URL" not in k}
        full.pop("WEB_ANALYTICS_TOKEN", None)
        full |= {"HOME": str(self.home), "COLUMNS": "240", "NO_COLOR": "1"}
        full |= {"NO_PROXY": "127.0.0.1,localhost"}
        full |= {"WEB_ANALYTICS_TOKEN": self.token} if self.token else {}
        done = subprocess.run(
            [str(Path(sys.executable).parent / "harness"), *args, "--root", str(self.root)],
            cwd=self.root,
            env=full | dict(env or {}),
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        return Done(done.returncode, done.stdout, done.stderr)

    def json(self, *args: str, env: Mapping[str, str] | None = None) -> Done:
        """Run a command with `--json`."""
        return self.run(*args, "--json", env=env)

    def copy(self, target: Path) -> Project:
        """Copy the folder in its current state, with everything that tools left in it."""
        shutil.copytree(self.root, target, symlinks=True)
        return dataclasses.replace(self, root=target)

    def edit(self, file: str, change: Callable[[Any], None]) -> None:
        """Change a YAML file."""
        yaml = YAML()
        yaml.width = 4096
        path = self.root / file
        data = yaml.load(path.read_text(encoding="utf-8"))
        change(data)
        with path.open("w", encoding="utf-8") as stream:
            yaml.dump(data, stream)

    def read(self, file: str) -> Any:
        """Read a YAML file as plain data."""
        return YAML(typ="safe", pure=True).load((self.root / file).read_text(encoding="utf-8"))

    def api_at(self, url: str) -> None:
        """Set the address of the web analytics API."""

        def change(config: Any) -> None:
            config["connections"]["web_analytics_api"]["base_url"] = url

        self.edit("harness.yaml", change)

    def sql(self, *statements: str, database: str = "SalesDB") -> list[tuple[Any, ...]]:
        """Run statements in a source database and return the rows of the last one."""
        with duckdb.connect(str(load_duckdb.database_file(self.root, database))) as connection:
            rows: list[tuple[Any, ...]] = []
            for statement in statements:
                rows = connection.execute(statement).fetchall()
            return rows

    def mutate(self, *args: str) -> None:
        """Change the sources with the real command."""
        self.json("demo", "mutate", *args).ok()


def create(target: Path, estate: bool = True) -> Project:
    """Copy the artifacts of this repository, and load the sources of the demo."""
    ignore = shutil.ignore_patterns("__pycache__")
    for name in FOLDERS:
        shutil.copytree(ROOT / name, target / name, ignore=ignore)
    shutil.copy(ROOT / "harness.yaml", target / "harness.yaml")
    drop_waivers(Project(target))  # `migrations/` is not copied
    if estate:
        data = built()
        load_duckdb.write_csv(target, data)
        load_duckdb.load(target)
        for path, text in sources.drop_files(data).items():
            write_text(target / path, text)
        sources.write_api_rows(target, sources.api_rows(data))
        Record().save(target)
    return Project(target)


def keep_transforms(root: Path, kept: Collection[str]) -> None:
    """Remove every transform of a copy whose spec is not listed, with its SQL."""
    for path in sorted((root / "transforms").rglob("*.transform.yaml")):
        if path.relative_to(root).as_posix() not in kept:
            path.unlink()
            path.with_name(path.name.replace(".transform.yaml", ".sql")).unlink(missing_ok=True)


def drop_waivers(project: Project, gone: Collection[str] = ()) -> None:
    """Remove the waivers of migrations, which `create` does not copy, and of missing contracts."""

    def change(data: Any) -> None:
        targets = [str(waiver["target"]).partition("#")[0] for waiver in data["waivers"]]
        data["waivers"] = [
            waiver
            for waiver, target in zip(data["waivers"], targets, strict=True)
            if target not in gone and not re.fullmatch(r"[A-Z]{2,5}-\d{3}", target)
        ]

    project.edit("standards/waivers.yaml", change)


@contextmanager
def demo_api(project: Project, token: str = TOKEN) -> Iterator[str]:
    """Serve the touchpoints of a project with the API of the demo, and point the project to it."""
    server = make_server(lambda: sources.read_api_rows(project.root), token)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        project.api_at(url)
        yield url
    finally:
        server.shutdown()
        server.server_close()


class Results[K, V]:
    """Results of jobs that run side by side. A failed job fails only the tests that read it."""

    def __init__(self, futures: Mapping[K, Future[V]]) -> None:
        self._futures = futures

    def __getitem__(self, key: K) -> V:
        return self._futures[key].result()


def parallel[K, V](jobs: Mapping[K, Callable[[], V]], workers: int = WORKERS) -> Results[K, V]:
    """Run all jobs to their end. One run of a tool takes seconds, most of it start-up."""
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return Results({key: pool.submit(job) for key, job in jobs.items()})
