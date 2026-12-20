"""Runs SQL Server 2019 in Docker and loads the legacy databases with their objects."""

from __future__ import annotations

import csv
import os
import secrets
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from estate.data import Estate
from estate.ddl import DATABASES, KINDS, objects, tables
from estate.files import LOCAL, project_name, write_text
from estate.load_duckdb import csv_file, write_csv
from harness.errors import InfrastructureError

DEMO = Path(__file__).resolve().parents[1]
COMPOSE = DEMO / "docker-compose.yml"
SERVICE = "sqlserver"
PASSWORD = LOCAL / "demo-sa-password"
PORT = 14330
START_SECONDS = 90
SEPARATOR = "\x1f"
INSERT_ROWS = 1000  # the most that one INSERT takes
# Job, step, database, command, schedule, `freq_type` (4 daily, 16 monthly), start time, enabled.
# The jobs of inventory/usage/agent_jobs.csv. They never run: the Agent is off in the container.
JOBS = (
    (
        "BSS nightly load",
        "Load SubscriberDaily",
        "BssDB",
        "DECLARE @day date = DATEADD(DAY, -1, SYSDATETIME());\n"
        "EXEC dbo.usp_LoadSubscriberDaily @SnapshotDate = @day;",
        "daily 01:15",
        4,
        11500,
        1,
    ),
    (
        "Customer list 2019",
        "Export",
        "SalesDB",
        "EXEC dbo.usp_ExportCustomerList_2019;",
        "monthly day 1 06:00",
        16,
        60000,
        0,
    ),
)
# The password stays inside the container, so that it never shows in a process list.
SQLCMD = (
    'SQLCMDPASSWORD="$MSSQL_SA_PASSWORD" exec /opt/mssql-tools18/bin/sqlcmd'
    ' -S localhost -U sa -C -b -r 1 -f 65001 "$@"'
)


def locked_image() -> str:
    """Return the image of SQL Server with its digest, from `images.lock`."""
    for line in (DEMO / "images.lock").read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if parts and parts[0] == SERVICE:
            return f"{parts[1]}@{parts[-1]}"
    raise InfrastructureError("demo/images.lock has no SQL Server image.")


def unavailable() -> str | None:
    """Say why Docker cannot be used, or return None."""
    if shutil.which("docker") is None:
        return "Docker is not installed."
    try:
        for command in (
            ["docker", "compose", "version"],
            ["docker", "info", "--format", "{{.Architecture}}"],
        ):
            result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=20)
    except (subprocess.SubprocessError, OSError):
        return "Docker does not answer."
    if result.stdout.strip() not in ("x86_64", "amd64"):
        return "SQL Server needs an x86-64 processor."
    return None


def image_present() -> bool:
    """Tell whether the locked image was already pulled."""
    command = ["docker", "image", "inspect", locked_image()]
    return subprocess.run(command, check=False, capture_output=True).returncode == 0


@dataclass(frozen=True, slots=True)
class SqlServer:
    """The container that belongs to one project folder."""

    root: Path
    port: int

    @classmethod
    def at(cls, root: Path, port: int = PORT) -> SqlServer:
        """Return the server of a project, running or not."""
        return cls(root.resolve(), port)

    @classmethod
    def start(cls, root: Path, port: int = PORT) -> SqlServer:
        """Start the container and wait until it takes connections."""
        server = cls.at(root, port)
        server.stop()  # what a failed run left has another password
        (server.root / LOCAL / "legacy" / "load").mkdir(parents=True, exist_ok=True)
        secret = server.root / PASSWORD
        if not secret.exists():
            # Length and character classes satisfy the password policy of SQL Server.
            write_text(secret, f"Aa1-{secrets.token_urlsafe(24)}", private=True)
        server._compose("up", "--detach", "--wait=false", SERVICE)
        limit = time.monotonic() + START_SECONDS
        while True:
            try:
                server.call("master", "select 1")
            except InfrastructureError:
                if time.monotonic() > limit:
                    raise
                time.sleep(0.5)
            else:
                return server

    @property
    def project(self) -> str:
        """Name of the Compose project. Each project folder has its own container."""
        return project_name(self.root)

    def _run(self, command: list[str], text: str | None = None) -> str:
        secret = self.root / PASSWORD
        environment = os.environ | {
            "HARNESS_DEMO_SA_PASSWORD": secret.read_text(encoding="utf-8")
            if secret.exists()
            else "-",
            "HARNESS_DEMO_SQL_PORT": str(self.port),
            "HARNESS_DEMO_LOAD": str(self.root / LOCAL / "legacy" / "load"),
        }
        try:
            result = subprocess.run(
                command, check=False, capture_output=True, text=True, input=text, env=environment
            )
        except OSError as error:
            raise InfrastructureError(f"Docker cannot run: {error}") from error
        if result.returncode:
            detail = (result.stderr.strip() or result.stdout.strip())[-600:]
            raise InfrastructureError(f"SQL Server in Docker failed: {detail}")
        return result.stdout

    def _compose(self, *arguments: str, text: str | None = None) -> str:
        command = ["docker", "compose", "--project-name", self.project, "--file", str(COMPOSE)]
        return self._run([*command, "--profile", "legacy", *arguments], text)

    def _sqlcmd(self, *arguments: str, text: str | None = None) -> str:
        shell = ("exec", "-T", SERVICE, "bash", "-c", SQLCMD, "sqlcmd")
        return self._compose(*shell, *arguments, text=text)

    def call(self, database: str, sql: str) -> list[list[str | None]]:
        """Run a batch and return the rows of its result, as text. `NULL` becomes None."""
        # No header, and no padding after a value. Counts would look like rows.
        sql = f"SET NOCOUNT ON;\n{sql}"
        output = self._sqlcmd("-d", database, "-h", "-1", "-W", "-s", SEPARATOR, "-Q", sql)
        return [
            [None if value == "NULL" else value for value in line.split(SEPARATOR)]
            for line in output.splitlines()
            if line
        ]

    def load(self, estate: Estate) -> None:
        """Create the databases, tables, rows and objects. What was there is replaced."""
        write_csv(self.root, estate)
        self.load_files()

    def load_files(self) -> None:
        """Load the CSV files that are already written."""
        parts = [_statements(self.root, database) for database in DATABASES]
        script = "\nGO\n".join([*parts, *_jobs()])
        self._sqlcmd("-d", "master", text=script + "\nGO\n")

    def run(self, database: str, statements: list[str]) -> None:
        """Run statements in one transaction."""
        body = ";\nGO\n".join(statements)
        script = f"SET XACT_ABORT ON;\nBEGIN TRANSACTION;\nGO\n{body};\nGO\nCOMMIT;\nGO\n"
        self._sqlcmd("-d", database, text=script)

    def stop(self) -> None:
        """Remove the container and its data."""
        # Compose checks every value of its file, so do not pass on a port that is wrong.
        server = SqlServer.at(self.root)
        server._compose("down", "--volumes", "--timeout", "2")


def _bulk(table: str, path: Path) -> str:
    source = f"/load/{path.parent.name}/{path.name}"
    return (
        f"BULK INSERT dbo.{table} FROM '{source}' WITH (FORMAT = 'CSV', FIRSTROW = 2,"
        " ROWTERMINATOR = '0x0a', TABLOCK)"
    )


def _inserts(table: str, path: Path) -> list[str]:
    """Insert row by row: on Linux, SQL Server 2019 cannot bulk load UTF-8."""
    with path.open(encoding="utf-8", newline="") as file:
        rows = [
            ", ".join("NULL" if value == "" else f"N{_quoted(value)}" for value in row)
            for row in csv.reader(file)
        ][1:]
    return [
        f"INSERT INTO dbo.{table} VALUES\n({'),\n('.join(rows[start : start + INSERT_ROWS])})"
        for start in range(0, len(rows), INSERT_ROWS)
    ]


def _quoted(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _statements(root: Path, database: str) -> str:
    batches = [
        f"IF DB_ID('{database}') IS NOT NULL BEGIN"
        f" ALTER DATABASE {database} SET SINGLE_USER WITH ROLLBACK IMMEDIATE;"
        f" DROP DATABASE {database}; END",
        f"CREATE DATABASE {database}",
        f"ALTER DATABASE {database} SET RECOVERY SIMPLE",
        # Off by default on 2019. An inventory scan reads the runs from here. The default capture
        # mode leaves out what runs seldom, such as a monthly report.
        f"ALTER DATABASE {database} SET QUERY_STORE = ON (OPERATION_MODE = READ_WRITE,"
        " QUERY_CAPTURE_MODE = ALL)",
        f"USE {database}",
    ]
    for table in tables(root, database):
        batches.append(table.tsql)
        path = csv_file(root, database, table.name)
        batches += _inserts(table.name, path) if table.has_unicode else [_bulk(table.name, path)]
    for kind in KINDS[1:]:
        batches += [path.read_text(encoding="utf-8") for path in objects(root, database, kind)]
    return "\nGO\n".join(batches)


def _jobs() -> list[str]:
    """Create the jobs of SQL Agent. Jobs that were there are replaced, with their schedules."""
    batches = ["USE msdb"]
    for job, step, database, command, schedule, frequency, start, enabled in JOBS:
        name = f"@job_name = N{_quoted(job)}"
        batches += [
            f"IF EXISTS (SELECT 1 FROM dbo.sysjobs WHERE name = N{_quoted(job)})"
            f" EXEC dbo.sp_delete_job {name}",
            f"EXEC dbo.sp_add_job {name}, @enabled = {enabled}",
            f"EXEC dbo.sp_add_jobstep {name}, @step_name = N{_quoted(step)},"
            f" @subsystem = N'TSQL', @database_name = N'{database}',"
            f" @command = N{_quoted(command)}",
            f"EXEC dbo.sp_add_schedule @schedule_name = N{_quoted(schedule)},"
            f" @freq_type = {frequency}, @freq_interval = 1, @freq_recurrence_factor = 1,"
            f" @active_start_time = {start}",
            f"EXEC dbo.sp_attach_schedule {name}, @schedule_name = N{_quoted(schedule)}",
            f"EXEC dbo.sp_add_jobserver {name}",
        ]
    return batches
