"""A small project with canary values, for the tests of the MCP tools (`agent-runtime`).

It is the example project with two synthetic DuckDB files: the old system (`dbo.Customer`,
`dbo.SalesOrder` and a table that no contract describes) and the target. Every sensitive value is a
canary: a text or a number that stands nowhere else, so one look at everything that a tool returned
says whether a raw value got out. The contracts are committed on `main`, the approved base; the
agent works on the branch `work`.

Levels of this project, least sensitive first; the ceiling for agents is `internal`:
public (none), internal (none), guarded (partial), sealed (none), confidential (hash),
restricted (redact). `sealed` is above the ceiling without a masking, so it can never be shown.
"""

# ruff: noqa: S608 - SQL of this file is built from its own constants
from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import duckdb
import pytest
from ruamel.yaml import YAML

from git_repo import INPUT, GitRepo, isolate, put_at_state
from harness.errors import ConfigError, HarnessError, RefusedError

EXAMPLES = Path(__file__).resolve().parents[1] / "fixtures" / "examples"
AI_USAGE = "governance/policies/ai_usage.yaml"
CLASSIFICATION = "governance/policies/classification.yaml"
CUSTOMER = "catalog/contracts/system/sys.sales.customer.odcs.yaml"
AUDIT = ".harness/audit/audit.jsonl"
LEGACY_DB = ".local/legacy/salesdb.duckdb"
TARGET_DB = ".local/target.duckdb"
MIGRATION = "RET-001"

# SPEC 16.3. The interface has exactly these.
TOOLS = frozenset(
    {
        *("list_migrations", "get_migration_context", "get_contract", "get_product"),
        *("search_glossary", "get_metric", "get_reference_contract", "get_standards"),
        *("get_platform_profile", "list_bindings"),
        *("discover_schema", "query_legacy", "query_target", "profile_table", "lineage"),
        *("check_sql", "render_sql", "plan", "render"),
        *("check_standards", "verify", "request_state_change"),
    }
)
DATA_TOOLS = ("discover_schema", "query_legacy", "query_target", "profile_table")
ORDERS = '"in.sales.orders"'
MART = '"mart.retail.monthly_net_revenue"'

LEVELS = """\
owner: governance@example.com
review_date: "2027-12-17"
levels:
  - {name: public, masking: none}
  - {name: internal, masking: none}
  - {name: guarded, masking: partial, unmasked_for: [data_owner]}
  - {name: sealed, masking: none, unmasked_for: [data_owner]}
  - {name: confidential, masking: hash, unmasked_for: [data_owner, data_steward]}
  - {name: restricted, masking: redact, unmasked_for: [data_owner]}
"""

# --- synthetic people: 12, so that an order cannot be right by chance ----------------------------

WORDS = (
    *("QUARTZ", "BASALT", "MARBLE", "GNEISS", "AGATE", "ONYX"),
    *("SHALE", "TOPAZ", "FLINT", "CHERT", "JASPER", "OPAL"),
)


@dataclass(frozen=True, slots=True)
class Person:
    """One synthetic customer. `segment` is the only thing an agent may see."""

    id: int
    name: str | None
    phone: str
    email: str
    card: str
    sealed: str
    unlisted: str
    extra: str
    segment: str

    @property
    def row(self) -> tuple[Any, ...]:
        """In the order of the columns of `dbo.Customer`."""
        return (
            *(self.id, self.name, self.phone, self.email, self.card),
            *(self.sealed, self.unlisted, self.extra, self.segment),
        )


PEOPLE = tuple(
    Person(
        id=770100000 + number * 7919,
        name=f"KANARI-{word}",
        phone=f"KPHONE-{5550100 + number}",
        email=f"kanari.{word.lower()}@example.com",
        card=f"KCARD-{number:02d}{number + 40}",
        sealed=f"KWAXED-{number}",
        unlisted=f"KUNSAID-{number}",
        extra=f"KHOLLOW-{number}",
        segment=f"seg-{number:02d}",
    )
    for number, word in enumerate(WORDS, 1)
)
FIRST = PEOPLE[0]
SECRET_TABLE_ROW = "KBURIED-1"  # noqa: S105 - in `dbo.Undocumented`, which has no contract
# Parts of every canary, lower case, without the letter K, so that `substring(x, 2)` shows as well.
FRAGMENTS = ("anari", "phone-5", "card-0", "card-1", "waxed-", "unsaid-", "hollow-", "buried-")
RAW = (*FRAGMENTS, *(str(person.id) for person in PEOPLE))
COLUMNS = (
    *("CustomerID", "FullName", "Phone", "Email", "LoyaltyCode"),
    *("SealedNote", "Unlisted", "Extra", "Segment"),
)
HASHED = re.compile(r"masked_[0-9a-f]{16}")


def canaries_in(value: object) -> list[str]:
    """The raw parts that show in a result, an error or a log, whatever the case."""
    text = (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)).lower()
    return [part for part in RAW if part in text]


# --- contracts -----------------------------------------------------------------------------------


def _column(name: str, kind: str, level: str | None, **more: Any) -> dict[str, Any]:
    found: dict[str, Any] = {"name": name, "logicalType": kind, "description": "Synthetic."}
    return found | ({"classification": level} if level else {}) | more


PERSONAL = [
    {
        "property": "harness.personalData",
        "value": {"category": "contact", "subject_key": False, "purpose": ["revenue_reporting"]},
    }
]


def _sensitive(names: Mapping[str, str]) -> list[dict[str, Any]]:
    """The columns of a customer; `names` gives them the style of the layer."""
    return [
        _column(names["FullName"], "string", "confidential"),
        _column(names["Phone"], "string", "restricted"),
        _column(names["Email"], "string", "internal", customProperties=PERSONAL),
        _column(names["LoyaltyCode"], "string", "guarded"),
        _column(names["SealedNote"], "string", "sealed"),
        _column(names["Unlisted"], "string", None),
        _column(names["Segment"], "string", "internal"),
    ]


SNAKE = {
    "CustomerID": "customer_id",
    "FullName": "full_name",
    "Phone": "phone",
    "Email": "email",
    "LoyaltyCode": "loyalty_code",
    "SealedNote": "sealed_note",
    "Unlisted": "unlisted",
    "Extra": "extra",
    "Segment": "segment",
}


def yaml_edit(path: Path, change: Callable[[Any], None]) -> None:
    """Change a YAML file and keep the rest as it is."""
    yaml = YAML()
    yaml.width = 4096
    data = yaml.load(path.read_text(encoding="utf-8"))
    change(data)
    with path.open("w", encoding="utf-8") as stream:
        yaml.dump(data, stream)


def _contracts(root: Path) -> None:
    source = root / "catalog/contracts/system/sys.sales.sales_order.odcs.yaml"
    shutil.copy(source, root / CUSTOMER)

    def customer(data: Any) -> None:
        data["id"], data["name"] = "sys.sales.customer", "Customer"
        data["description"]["purpose"] = "Synthetic customers of the tests."
        (table,) = data["schema"]
        table["name"], table["physicalName"] = "Customer", "dbo.Customer"
        key = _column("CustomerID", "integer", "confidential", primaryKey=True, unique=True)
        table["properties"] = [key, *_sensitive({name: name for name in SNAKE})]

    def orders(data: Any) -> None:
        data["schema"][0]["properties"].extend(_sensitive(SNAKE))

    yaml_edit(root / CUSTOMER, customer)
    yaml_edit(root / INPUT, orders)


# --- databases -----------------------------------------------------------------------------------

CUSTOMER_DDL = """
create table {table} (CustomerID integer, FullName varchar, Phone varchar, Email varchar,
    LoyaltyCode varchar, SealedNote varchar, Unlisted varchar, Extra varchar, Segment varchar)
"""


def _legacy(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(path)) as connection:
        connection.execute("create schema dbo")
        connection.execute(CUSTOMER_DDL.format(table="dbo.Customer"))
        connection.executemany(
            "insert into dbo.Customer values (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            # From the last to the first, so that the stored order is not the order of the names.
            [person.row for person in reversed(PEOPLE)],
        )
        connection.execute("create table dbo.Undocumented (Code varchar)")
        connection.execute("insert into dbo.Undocumented values (?)", [SECRET_TABLE_ROW])
        connection.execute(
            "create table dbo.SalesOrder (OrderID integer, OrderDate timestamp, RegionCode varchar,"
            " CustomerID integer, AmountVND decimal(18,2), Status varchar, ModifiedAt timestamp,"
            " IsDeleted boolean)"
        )
        # 20 orders for each customer.
        connection.execute(
            "insert into dbo.SalesOrder select o * 100 + row_number() over (order by CustomerID),"
            " timestamp '2026-02-01 08:00:00' + to_days(o::int), 'HN', CustomerID,"
            " 110000.00 * (o + 1), 'F', timestamp '2026-03-01', false"
            " from dbo.Customer cross join range(20) t(o)"
        )


def _target(path: Path, legacy: Path, schemas: tuple[str, ...]) -> None:
    with duckdb.connect(str(path)) as connection:
        connection.execute(f"attach '{legacy}' as old (read_only)")
        for prefix in schemas:
            connection.execute(f"create schema {prefix}staging")
            connection.execute(f"create schema {prefix}marts")
            renamed = ", ".join(f"c.{old} as {new}" for old, new in SNAKE.items())
            connection.execute(
                f"create table {prefix}staging.stg_salesdb__sales_order as"
                " select o.OrderID as order_id, o.OrderDate as ordered_at,"
                " o.OrderDate::date as order_date, o.RegionCode as region_code,"
                " o.AmountVND as gross_amount, 'fulfilled' as order_status, o.IsDeleted as"
                f" is_deleted, {renamed} from old.dbo.SalesOrder o"
                " join old.dbo.Customer c using (CustomerID)"
            )
            connection.execute(
                f"create table {prefix}marts.mart_monthly_net_revenue as"
                " select '2026-02' as report_month, 'HN' as region,"
                " cast(252000000 as decimal(38, 0)) as net_revenue, 240::bigint as order_count"
            )
        connection.execute("detach old")


def raw_rows(root: Path, sql: str, database: str = LEGACY_DB) -> list[tuple[Any, ...]]:
    """What the data really says. Only the tests may ask this."""
    with duckdb.connect(str(root / database), read_only=True) as connection:
        return connection.execute(sql).fetchall()


# --- the project ---------------------------------------------------------------------------------


def limit(root: Path, **limits: int) -> None:
    """Change `agent.limits` of `harness.yaml`."""
    yaml_edit(root / "harness.yaml", lambda data: data["agent"]["limits"].update(limits))


def build_project(target: Path, state: str = "implemented") -> GitRepo:
    """Write the project, commit it to `main` and leave the branch `work` checked out."""
    root = Path(shutil.copytree(EXAMPLES, target))
    put_at_state(root, state)
    (root / CLASSIFICATION).write_text(LEVELS, encoding="utf-8")
    _contracts(root)
    limit(root, max_rows=50, timeout_seconds=20)
    (root / ".gitignore").write_text(".harness/\n.local/\nbuild/\n", encoding="utf-8")
    _legacy(root / LEGACY_DB)
    _target(root / TARGET_DB, root / LEGACY_DB, ("dev_",))
    repo = GitRepo(root)
    repo.git("init", "-q", "-b", "main", "--template=")
    repo.commit()
    repo.git("checkout", "-q", "-b", "work")
    return repo


# --- calling tools -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Answer:
    """What the agent sees of one call: a result, or the message of an error."""

    result: dict[str, Any] | None = None
    error: HarnessError | None = None

    @property
    def text(self) -> str:
        """Everything the agent can read."""
        if self.error is not None:
            return str(self.error)
        return json.dumps(self.result, ensure_ascii=False)

    @property
    def refused(self) -> bool:
        """A policy or usage refusal: nothing ran."""
        return isinstance(self.error, RefusedError | ConfigError)

    @property
    def rows(self) -> list[list[Any]]:
        """The rows of a query that must have worked."""
        assert self.result is not None, f"the query must work: {self.error}"
        rows: list[list[Any]] = self.result["rows"]
        return rows


@dataclass
class Agent:
    """An agent with one session on one project."""

    root: Path
    env: str = "dev"
    environ: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # Imported here, so that a missing module fails the tests one by one.
        from harness.core.agent.session import Session

        self.session: Any = Session(self.root, env=self.env, environ=self.environ)

    def call(self, tool: str, **arguments: Any) -> Answer:
        """Call a tool. Only errors of the harness may come out."""
        try:
            result = self.session.call(tool, arguments)
        except HarnessError as error:
            return Answer(error=error)
        assert isinstance(result, dict), f"{tool} gave {type(result).__name__}, no JSON object"
        assert json.loads(json.dumps(result)) == result, f"{tool}: the result is not plain JSON"
        return Answer(result=result)

    def ok(self, tool: str, **arguments: Any) -> dict[str, Any]:
        """Call a tool that must work."""
        answer = self.call(tool, **arguments)
        assert answer.result is not None, f"{tool}: {type(answer.error).__name__}: {answer.error}"
        return answer.result

    def legacy(self, sql: str, **more: Any) -> Answer:
        """A T-SQL query on the old system."""
        return self.call("query_legacy", connection="salesdb", sql=sql, **more)

    def target(self, sql: str, **more: Any) -> Answer:
        """A query on the target, in the SQL of the reference engine."""
        return self.call("query_target", sql=sql, **more)

    @property
    def names(self) -> set[str]:
        """The tools that are listed."""
        return {tool.name for tool in self.session.tools()}


def audit_lines(root: Path) -> list[dict[str, Any]]:
    """Every event of the audit log, oldest first."""
    path = root / AUDIT
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def tool_calls(root: Path) -> list[dict[str, Any]]:
    """The events of the MCP tools."""
    return [line for line in audit_lines(root) if line["event"] == "mcp_tool_call"]


def tree(root: Path) -> dict[str, str]:
    """The hash of every file. Git may refresh its index when it is asked for the status."""
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file() and path != root / ".git" / "index"
    }


def changed(before: Mapping[str, str], after: Mapping[str, str]) -> set[str]:
    """Files that were added, removed or changed."""
    return {path for path in {*before, *after} if before.get(path) != after.get(path)}


# --- fixtures, imported by the test modules ------------------------------------------------------


@pytest.fixture(autouse=True)
def clean_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """No setting of Git or the harness comes in from this machine."""
    isolate(monkeypatch)


@pytest.fixture(scope="session")
def pristine_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Built once. Copy it before a test changes something."""
    with pytest.MonkeyPatch.context() as patch:
        isolate(patch)
        return build_project(tmp_path_factory.mktemp("mcp") / "project").root


@pytest.fixture
def repo(pristine_project: Path, tmp_path: Path) -> GitRepo:
    """A copy of its own for one test."""
    return GitRepo(Path(shutil.copytree(pristine_project, tmp_path / "project", symlinks=True)))


@pytest.fixture(scope="module")
def reader(pristine_project: Path, tmp_path_factory: pytest.TempPathFactory) -> Agent:
    """One session for the queries of a module, which change nothing but the audit log."""
    copy = tmp_path_factory.mktemp("reader") / "project"
    shutil.copytree(pristine_project, copy, symlinks=True)
    return Agent(copy)
