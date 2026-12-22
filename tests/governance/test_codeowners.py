"""SPEC 24 criterion 17, CODEOWNERS bullet: generated from `roles.yaml` and Appendix C (GOV-004).

GitHub reads `.github/CODEOWNERS` with gitignore-like patterns and "the last matching pattern
takes the most precedence" (`docs/REFERENCES.md`, CODEOWNERS). These tests use the `enterprise`
example; the `solo` variant and the guard are in `test_signoff_guard_solo.py`.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
from signoff_support import CODEOWNERS, CODEOWNERS_HEADER, harness, replace_text

from harness.core.governance.codeowners import differs, render
from harness.core.governance.model import load_governance
from harness.core.loading import parse_yaml
from harness.core.project import Project

OWNER = re.compile(r"^@[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)?$")


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory, examples: Path) -> Path:
    """One copy for the read-only tests of this module."""
    return Path(shutil.copytree(examples, tmp_path_factory.mktemp("codeowners") / "project"))


@pytest.fixture
def copy(tmp_path: Path, examples: Path) -> Path:
    return Path(shutil.copytree(examples, tmp_path / "project"))


def role_owners(root: Path, *roles: str) -> set[str]:
    """Every owner that `roles.yaml` gives the roles, in any group."""
    data = parse_yaml((root / "governance/roles.yaml").read_text(encoding="utf-8")).data
    return {
        owner
        for members in data["roles"].values()
        for role, owners in members.items()
        if role in roles
        for owner in owners
    }


def rules(text: str) -> list[tuple[str, list[str]]]:
    """Return (pattern, owners) of every line that is not a comment."""
    found = []
    for line in text.splitlines():
        if line.strip() and not line.startswith("#"):
            pattern, *owners = line.split()
            found.append((pattern, owners))
    return found


def matches(pattern: str, path: str) -> bool:
    """The gitignore subset the generated file uses: anchored, `*` within one folder."""
    body = re.escape(pattern.lstrip("/")).replace(r"\*", "[^/]+")
    return re.fullmatch(body + (".*" if pattern.endswith("/") else ""), path) is not None


def owners_of(text: str, path: str) -> set[str]:
    """Return the owners GitHub would request for a path: the last matching line wins."""
    found = [owners for pattern, owners in rules(text) if matches(pattern, path)]
    return set(found[-1]) if found else set()


# --- the file -------------------------------------------------------------------------------------


def test_generated_file_is_the_committed_one(project: Path) -> None:
    expected = (project / CODEOWNERS).read_bytes()
    assert render(load_governance(Project.load(project))).encode("utf-8") == expected


def test_first_line_is_the_generated_header(project: Path) -> None:
    text = render(load_governance(Project.load(project)))
    assert text.splitlines()[0] == CODEOWNERS_HEADER
    assert text.endswith("\n")


def test_every_line_is_valid_codeowners_syntax(project: Path) -> None:
    """Lines with invalid syntax are skipped by GitHub without an error."""
    found = rules((project / CODEOWNERS).read_text(encoding="utf-8"))
    assert found
    for pattern, owners in found:
        assert pattern.startswith("/")
        assert not set(pattern) & set("![]\\"), pattern
        assert owners, pattern
        assert all(OWNER.match(owner) for owner in owners), owners


# Appendix C rows with CODEOWNERS in their enforcement column, plus the code and workflows that
# enforce the rules (D-048 follow-up): path -> roles that own it. The last matching line wins.
APPENDIX_C = {
    "docs/SPEC.md": ("harness_maintainer",),
    "docs/DECISIONS.md": ("harness_maintainer",),
    "evals/reference/RET-001/answer.yaml": ("harness_maintainer",),
    ".github/workflows/ci.yml": ("harness_maintainer",),
    ".github/CODEOWNERS": ("governance_board",),
    "src/harness/core/guard.py": ("harness_maintainer",),
    "src/harness/core/governance/solo.py": ("harness_maintainer",),
    "migrations/RET-001-monthly-net-revenue/legacy/bundle.yaml": ("data_owner",),
    "catalog/contracts/legacy/legacy.retail.x.odcs.yaml": ("data_owner",),
    "catalog/contracts/target/mart.retail.x.odcs.yaml": ("data_owner",),
    "catalog/contracts/system/sys.sales.x.odcs.yaml": ("data_owner", "platform_owner"),
    "catalog/contracts/landing/land.sales.x.odcs.yaml": ("data_owner", "platform_owner"),
    "catalog/contracts/input/in.sales.x.odcs.yaml": ("data_owner", "platform_owner"),
    "ingestion/salesdb/sales_order.ingest.yaml": ("data_owner", "platform_owner"),
    "transforms/staging/sales/stg.transform.yaml": ("data_owner", "platform_owner"),
    "platforms/duckdb.yaml": ("platform_owner",),
    "src/harness/bindings/approvals/git/github.py": ("platform_owner",),
    "infrastructure/main.yaml": ("platform_owner",),
    "standards/naming.yaml": ("governance_board",),
    "reconciliations/retail/l2.recon.yaml": ("data_owner",),
    "reconciliations/control_figures/finance_close/2026-02.yaml": ("data_owner",),
    "governance/roles.yaml": ("governance_board",),
    "governance/approval_matrix.yaml": ("governance_board",),
    "governance/legal_holds.yaml": ("compliance",),
    "governance/policies/purposes.yaml": ("compliance",),
    "reference_data/telco/map.refdata.yaml": ("data_steward",),
    "catalog/contracts/reference/ref.telco.x.odcs.yaml": ("data_steward",),
    "inventory/sources/workbooks/book.xlsx": ("data_owner",),
}


@pytest.mark.parametrize("path", sorted(APPENDIX_C))
def test_owners_follow_roles_and_appendix_c(project: Path, path: str) -> None:
    text = (project / CODEOWNERS).read_text(encoding="utf-8")
    assert owners_of(text, path) == role_owners(project, *APPENDIX_C[path])


def test_pack_metrics_have_code_owners(project: Path) -> None:
    text = (project / CODEOWNERS).read_text(encoding="utf-8")
    assert owners_of(text, "packs/retail-ecommerce/metrics/net_revenue.yaml")


def test_crlf_line_endings_are_not_a_difference(project: Path) -> None:
    governance = load_governance(Project.load(project))
    text = render(governance)
    assert not differs(text.replace("\n", "\r\n"), governance)
    assert differs(None, governance)
    assert differs(text + "/extra/ @example-org/infosec\n", governance)


# --- the command ----------------------------------------------------------------------------------


def test_command_is_byte_stable(copy: Path) -> None:
    expected = (copy / CODEOWNERS).read_bytes()
    first = harness(copy, "governance", "codeowners").data
    assert first == {"path": CODEOWNERS, "changed": False, "written": False}
    (copy / CODEOWNERS).unlink()
    assert harness(copy, "governance", "codeowners").data["written"] is True
    assert (copy / CODEOWNERS).read_bytes() == expected
    assert harness(copy, "governance", "codeowners").data["changed"] is False
    assert (copy / CODEOWNERS).read_bytes() == expected


def test_check_passes_on_the_generated_file(copy: Path) -> None:
    data = harness(copy, "governance", "codeowners", "--check").data
    assert data == {"path": CODEOWNERS, "changed": False, "written": False}


def test_check_fails_after_a_hand_edit_and_writes_nothing(copy: Path) -> None:
    path = copy / CODEOWNERS
    path.write_text(path.read_text(encoding="utf-8") + "/docs/ @someone-else\n", encoding="utf-8")
    edited = path.read_bytes()
    run = harness(copy, "governance", "codeowners", "--check", code=1)
    assert run.data == {"path": CODEOWNERS, "changed": True, "written": False}
    assert path.read_bytes() == edited
    harness(copy, "governance", "codeowners")
    harness(copy, "governance", "codeowners", "--check")


def test_check_fails_when_roles_change(copy: Path) -> None:
    replace_text(
        copy,
        "governance/roles.yaml",
        'data_steward: ["@example-org/retail-data-stewards"]',
        'data_steward: ["@example-org/retail-stewards"]',
    )
    harness(copy, "governance", "codeowners", "--check", code=1)
    harness(copy, "governance", "codeowners")
    text = (copy / CODEOWNERS).read_text(encoding="utf-8")
    assert "@example-org/retail-stewards" in owners_of(text, "reference_data/x.yaml")
    assert "@example-org/retail-data-stewards" not in text


def test_a_missing_file_fails_the_check(copy: Path) -> None:
    (copy / CODEOWNERS).unlink()
    harness(copy, "governance", "codeowners", "--check", code=1)
    assert not (copy / CODEOWNERS).exists()
