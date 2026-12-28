"""The Evidence project of a report, and the site that Node builds from it (SPEC 40.2, Q-028).

Solved when: "the `evidence` binding renders (and builds when Node is present) with matching query
results" (SPEC 24 criterion 27). `test_report_bindings.py` compares the numbers of the rendered
pages for every binding. Here: what stands in the files, damaged files, and the build. The real
build needs the network for the packages of the lock file; it is the only test here that does.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections.abc import Callable
from pathlib import Path

import pyarrow as pa
import pytest
from node_support import calls, needs_node, stand_in
from report_expected import EXPECTED, problems
from report_support import (
    DATABASE,
    LANGUAGES,
    PORT,
    Rendered,
    Spec,
    block,
    on_disk,
    project_copy,
    read_yaml,
    render,
)

from harness.bindings.report.evidence.binding import EvidenceBinding
from harness.bindings.report.evidence.site import node_folder
from harness.core.report.conformance import STRUCTURE, VALUES, check_outputs
from harness.errors import CheckFailedError, InfrastructureError
from harness.interfaces import ExecContext

BINDING = "evidence"
SOURCE = "sources/ports/sample_sales.sql"
OVERVIEW, DETAILS = "pages/en/overview.md", "pages/en/details.md"


@pytest.fixture(scope="module")
def right(tmp_path_factory: pytest.TempPathFactory) -> Rendered:
    root = project_copy(tmp_path_factory.mktemp("evidence") / "project")
    job, results = on_disk(root)
    return render(root, BINDING, root / "build" / "evidence", job, results)


@pytest.fixture
def copied(right: Rendered) -> Rendered:
    """The rendered files, to be damaged. They stay next to the first ones, for the database."""
    out = right.out.with_name("damaged")
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(right.out, out)
    return Rendered(right.root, right.binding, right.job, right.results, out, right.files)


def text_of(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def text(found: Rendered, name: str) -> str:
    return text_of(found.out / name)


# --- the project ----------------------------------------------------------------------------------


def test_every_package_is_pinned(right: Rendered) -> None:
    """The site of next year is built with the packages of today, checked by their hashes."""
    package = json.loads(text(right, "package.json"))
    lock = json.loads(text(right, "package-lock.json"))
    assert package["dependencies"]["@evidence-dev/evidence"] == "40.1.8"
    for name, version in package["dependencies"].items():
        assert re.fullmatch(r"\d+\.\d+\.\d+", version), name
        assert lock["packages"][f"node_modules/{name}"]["version"] == version
    assert lock["packages"][""]["dependencies"] == package["dependencies"]
    outside = [
        name
        for name, item in lock["packages"].items()
        if name
        and not item.get("inBundle")
        and not (
            str(item.get("resolved")).startswith("https://registry.npmjs.org/")
            and str(item.get("integrity")).startswith("sha512-")
        )
    ]
    assert outside == []


def test_no_usage_statistics_are_sent(right: Rendered) -> None:
    chosen = json.loads(text(right, "evidence.settings.json"))
    assert chosen["send_anonymous_usage_stats"] == "no"


def test_the_connection_leads_to_the_database_and_holds_nothing_else(right: Rendered) -> None:
    file = right.out / "sources" / "ports" / "connection.yaml"
    connection = read_yaml(file)
    assert set(connection["options"]) == {"filename"}
    assert (file.parent / connection["options"]["filename"]).resolve().is_file()


def test_only_the_columns_of_the_report_leave_the_mart(tmp_path: Path) -> None:
    """Evidence sends the data of its sources to the browser, so every other column stays."""

    def change(spec: Spec) -> None:
        query = "select store, quantity from sample_sales where channel is not null"
        spec["datasets"] = [{"name": "stock", "from": PORT, "select": query}]
        spec["parameters"] = []
        spec["formatting"] = {}
        shown = {"type": "table", "name": "stock", "dataset": "stock"}
        spec["pages"] = [{**spec["pages"][0], "blocks": [shown]}]

    root = project_copy(tmp_path / "project", change)
    job, results = on_disk(root)
    found = render(root, BINDING, tmp_path / "out", job, results)
    assert check_outputs(job, results, found.read(), BINDING) == []
    for name in ("store", "quantity", "channel"):
        assert f'"{name}"' in text(found, SOURCE)
    for name in ("revenue", "cost", "sold_on", "*"):
        assert name not in text(found, SOURCE)


def test_the_first_page_leads_to_every_page(right: Rendered) -> None:
    links = re.findall(r"\(/(\w+)/(\w+)\)", text(right, "pages/index.md"))
    wanted = [(language, page) for language in ("en", "vi") for page in ("details", "overview")]
    assert sorted(links) == wanted
    assert all((right.out / "pages" / lang / f"{page}.md").is_file() for lang, page in links)


COMPONENTS = {
    "overview/total_revenue": "<BigValue ",
    "overview/by_store": "<Pivot ",
    "overview/by_day": "<BarChart ",
    "details/every_sale": "<DataTable ",
    "details/line": "<LineChart ",
    "details/area": "<AreaChart ",
    "details/bar": "<BarChart ",
    "details/share": "<Pie ",
    "details/points": "<ScatterPlot ",
}


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("path", COMPONENTS)
def test_a_block_becomes_the_component_of_its_kind(
    path: str, language: str, right: Rendered
) -> None:
    page, _, name = path.partition("/")
    parts = re.split(r"<!-- block (\S+) \w+ -->", text(right, f"pages/{language}/{page}.md"))
    (body,) = [parts[at + 1] for at in range(1, len(parts), 2) if parts[at] == path]
    assert COMPONENTS[path] in body
    if name in ("bar", "by_day"):
        assert ("swapXY=true" in body) is (name == "bar"), "a bar lies, a column stands"


def test_labels_are_in_the_language_of_the_page(right: Rendered) -> None:
    english, vietnamese = text(right, OVERVIEW), text(right, "pages/vi/overview.md")
    assert "Total revenue (VND)" in english
    assert "Tổng doanh thu (VND)" in vietnamese
    assert "Tổng doanh thu" not in english
    assert "Total revenue" not in vietnamese


def test_a_reader_chooses_from_a_list_or_types(right: Rendered) -> None:
    """The values of a list come from the data; every page has both inputs."""
    for name in (OVERVIEW, DETAILS):
        page = text(right, name)
        (dropdown,) = re.findall(r"^<Dropdown .*$", page, re.MULTILINE)
        assert "name=until" in dropdown
        assert 'defaultValue="2026-02-28"' in dropdown
        (typed,) = re.findall(r"^<TextInput .*$", page, re.MULTILINE)
        assert "name=min_quantity" in typed
        assert 'defaultValue="0"' in typed


def test_a_format_that_does_not_fit_is_named(right: Rendered, tmp_path: Path) -> None:
    (item,) = read_yaml(right.out / "unsupported.yaml")["unsupported"]
    assert "revenue < 0" in item["item"]
    root = project_copy(tmp_path / "project", lambda spec: spec["formatting"].pop("conditional"))
    job, results = on_disk(root)
    found = render(root, BINDING, tmp_path / "out", job, results)
    assert not (found.out / "unsupported.yaml").exists()


NASTY = "{alert(1)} <script>x</script> \"a\" 'b' \\ `c`"


def test_text_of_the_spec_is_no_markup(tmp_path: Path) -> None:
    """A brace or a tag in a title or a label would run in the browser of the reader."""

    def change(spec: Spec) -> None:
        spec["title_en"] = NASTY
        block(spec, "overview/intro")["text_en"] = f"Note: {NASTY}"
        block(spec, "overview/total_revenue")["label_en"] = NASTY
        spec["formatting"]["labels"]["store"]["en"] = NASTY
        spec["formatting"]["labels"]["revenue"]["en"] = NASTY

    root = project_copy(tmp_path / "project", change)
    job, results = on_disk(root)
    found = render(root, BINDING, tmp_path / "out", job, results)
    assert found.validate() == []
    assert check_outputs(job, results, found.read(), BINDING) == []
    for name in (OVERVIEW, DETAILS, "pages/index.md"):
        _, _, body = text(found, name).removeprefix("---\n").partition("\n---\n")
        assert body, "the front matter is YAML, not markup"
        assert "<script" not in body
        assert "{alert" not in body


def test_a_platform_without_a_connector_is_refused() -> None:
    class Elsewhere:
        platform = "fabric"

    report = EvidenceBinding().supports({"job": Elsewhere()}, {})
    assert not report.supported
    assert "fabric" in report.unsupported_fields["platform"]


# --- damaged files --------------------------------------------------------------------------------


def swap(name: str, old: str, new: str) -> Callable[[Path], None]:
    """Replace a text that stands in the file."""

    def change(out: Path) -> None:
        before = text_of(out / name)
        assert old in before, old
        (out / name).write_text(before.replace(old, new), encoding="utf-8")

    return change


def swap_all(name: str, old: str, new: str) -> Callable[[Path], None]:
    """Replace every match of a pattern, of which there is at least one."""

    def change(out: Path) -> None:
        after, count = re.subn(old, new, text_of(out / name))
        assert count, old
        (out / name).write_text(after, encoding="utf-8")

    return change


BROKEN: dict[str, tuple[Callable[[Path], None], str]] = {
    "a page that is missing": (lambda out: (out / DETAILS).unlink(), "details"),
    "a source that is missing": (lambda out: (out / SOURCE).unlink(), "sample_sales"),
    "a query that is missing": (
        swap(DETAILS, "```sql block_line\n", "```sql block_other\n"),
        "block_line",
    ),
    "an input that is missing": (swap(OVERVIEW, "<TextInput ", "<Nothing "), "min_quantity"),
    "a component that is missing": (swap(OVERVIEW, "<Pivot ", "<Table "), "by_store"),
}


@pytest.mark.parametrize("name", BROKEN)
def test_a_damaged_project_is_caught(name: str, copied: Rendered) -> None:
    assert copied.validate() == []
    change, named = BROKEN[name]
    change(copied.out)
    (found,) = copied.validate()
    assert found.severity == "error"
    assert named in found.message


WRONG: dict[str, tuple[Callable[[Path], None], str]] = {
    "another aggregation": (
        swap(OVERVIEW, 'sum("revenue") as "revenue"', 'max("revenue") as "revenue"'),
        "overview/total_revenue",
    ),
    "a condition that is lost": (
        swap_all(OVERVIEW, r"(?i)\bwhere\b", "where true or"),
        "overview/total_revenue",
    ),
    "a pivot without its totals": (
        swap_all(
            OVERVIEW, r"group by grouping sets \(\(([^)]*)\).*\)", r"group by grouping sets ((\1))"
        ),
        "overview/by_store",
    ),
}


@pytest.mark.parametrize("name", WRONG)
def test_a_page_with_other_numbers_is_found(name: str, copied: Rendered) -> None:
    """The names are right, so only the numbers tell."""
    change, named = WRONG[name]
    change(copied.out)
    assert copied.validate() == []
    found = check_outputs(copied.job, copied.results, copied.read(), BINDING)
    assert {item.rule for item in found} == {VALUES}
    assert all("(en)" in item.message for item in found), "the other language is right"
    assert any(named in item.message for item in found)


def test_pages_in_another_order_are_found(copied: Rendered) -> None:
    index = copied.out / "pages" / "index.md"
    lines = text_of(index).splitlines()
    first = next(at for at, line in enumerate(lines) if "/en/overview" in line)
    lines[first], lines[first + 1] = lines[first + 1], lines[first]
    index.write_text("\n".join(lines) + "\n", encoding="utf-8")
    found = check_outputs(copied.job, copied.results, copied.read(), BINDING)
    assert STRUCTURE in {item.rule for item in found}


# --- the build, with a stand-in for npm -----------------------------------------------------------


def built(found: Rendered) -> tuple[bool, list[str]]:
    context = ExecContext(env="dev", sandbox=str(found.root / DATABASE), root=found.root)
    done = EvidenceBinding().execute(found.out, context)
    return done.success, [item.message for item in done.findings]


def test_the_locked_packages_are_installed_and_run_no_script(
    copied: Rendered, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`npm ci` keeps to the lock file. The scripts of a package could do anything here."""
    node = stand_in(tmp_path / "node")
    monkeypatch.setenv("HARNESS_NODE", str(node))
    assert built(copied) == (True, [])
    assert calls(node) == [
        f"{copied.out}: npm {step}" for step in ("ci --ignore-scripts", "run sources", "run build")
    ]


def test_npm_gets_no_secret_of_the_harness(
    copied: Rendered, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    node = stand_in(tmp_path / "node")
    monkeypatch.setenv("HARNESS_NODE", str(node))
    for name in ("HARNESS_SECRET_SALESDB", "DATABRICKS_TOKEN", "NPM_TOKEN", "PGPASSWORD"):
        monkeypatch.setenv(name, "synthetic")
    built(copied)
    given = set(text_of(node / "names.txt").split())
    assert "PATH" in given
    assert not [name for name in given if re.search("SECRET|TOKEN|PASSWORD|HARNESS", name)]


@pytest.mark.parametrize("step", ["--ignore-scripts", "sources", "build"])
def test_a_step_that_fails_stops_the_build_with_its_message(
    step: str, copied: Rendered, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    node = stand_in(tmp_path / "node", fails_at=step)
    monkeypatch.setenv("HARNESS_NODE", str(node))
    success, (message,) = built(copied)
    assert not success
    assert "no such table: ports" in message
    assert calls(node)[-1].endswith(step)


def test_without_node_the_build_says_what_to_install(
    copied: Rendered, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("HARNESS_NODE", raising=False)
    monkeypatch.setenv("PATH", "")
    with pytest.raises(InfrastructureError, match="Node 22"):
        built(copied)


def test_node_needs_its_own_npm(tmp_path: Path) -> None:
    """WSL shows the npm of Windows on the PATH, which cannot build here."""
    node = stand_in(tmp_path / "node")
    (npm := tmp_path / "windows").mkdir()
    shutil.copy2(node / "npm", npm / "npm")
    (alone := tmp_path / "alone").mkdir()
    shutil.copy2(node / "node", alone / "node")
    assert node_folder({"PATH": str(node)}) == str(node)
    assert node_folder({"PATH": str(npm)}) is None
    assert node_folder({"PATH": f"{npm}:{alone}"}) is None
    assert node_folder({"HARNESS_NODE": str(node), "PATH": ""}) == str(node)
    assert node_folder({"HARNESS_NODE": str(npm), "PATH": str(node)}) is None, "no silent choice"


def test_a_site_that_was_not_built_has_no_numbers(copied: Rendered) -> None:
    with pytest.raises(CheckFailedError, match="not built"):
        EvidenceBinding().read_built(copied.out)


def test_queries_with_one_text_share_their_result(tmp_path: Path) -> None:
    """Evidence runs a text once and saves it under one name; two datasets may have one text."""

    def twice(spec: Spec) -> None:
        spec["datasets"] = [
            {"name": name, "from": PORT, "select": "select quantity from sample_sales"}
            for name in ("first", "second")
        ]
        kpi = {"type": "kpi", "value": "quantity", "aggregation": "sum"}
        kpi |= {"label_en": "Quantity", "label_vi": "Số lượng"}
        blocks = [{**kpi, "name": name, "dataset": name} for name in ("first", "second")]
        spec["pages"] = [{**spec["pages"][0], "blocks": blocks}]
        spec["parameters"] = []
        spec["formatting"] = {}

    job, results = on_disk(project_copy(tmp_path / "project", twice))
    found = render(tmp_path / "project", BINDING, tmp_path / "out", job, results)
    api = found.out / "build" / "api"
    (api / "prerendered_queries").mkdir(parents=True)
    table = pa.table({"quantity": [results.views["overview/first"].cells[((), "quantity")]]})
    with pa.ipc.new_stream(api / "prerendered_queries" / "one.arrow", table.schema) as stream:
        stream.write_table(table)
    folders = []
    for language in ("vi", "en"):
        route = f"/{language}/overview".encode()
        folder = api / hashlib.md5(route, usedforsecurity=False).hexdigest() / "x"
        folder.mkdir(parents=True)
        folders.append(folder)
        (folder / "all-queries.json").write_text('{"block_first_data": "one"}', "utf-8")
    assert check_outputs(job, results, EvidenceBinding().read_built(found.out), BINDING) == []
    for folder in folders:
        (folder / "all-queries.json").write_text('{"data_first_data": "one"}', "utf-8")
    with pytest.raises(CheckFailedError, match="no result of `block_first`"):
        EvidenceBinding().read_built(found.out)


# --- the build with Node --------------------------------------------------------------------------


@needs_node
def test_the_built_site_holds_the_computed_numbers(right: Rendered) -> None:
    """Built once. The numbers are those that the build saved for each query of the pages."""
    out = right.out.with_name("site")
    shutil.copytree(right.out, out)
    site = Rendered(right.root, right.binding, right.job, right.results, out, right.files)
    assert built(site) == (True, [])
    outputs = EvidenceBinding().read_built(out)
    assert check_outputs(site.job, site.results, outputs, BINDING) == []
    for output in outputs:
        for item in output.blocks:
            if item.type != "text":
                wanted = EXPECTED["default"][f"{item.page}/{item.name}"]
                assert problems(item.cells, wanted) == [], (output.language, item.name)

    # The build ends well even when a query fails, so a result that is missing must be an error.
    results = sorted((out / "build" / "api" / "prerendered_queries").glob("*.arrow"))
    assert results
    for path in results:
        path.unlink()
    with pytest.raises(CheckFailedError, match="no result"):
        EvidenceBinding().read_built(out)
