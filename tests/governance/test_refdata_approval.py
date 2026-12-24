"""The steward's approval of a reference data change: `harness refdata` and `harness guard`.

Solved when: "A channel-mapping change ... is refused without steward approval" (SPEC 33.2, RDM-001,
SPEC 24 criterion 20). A change of the spec, the CSV or the contract needs a record next to it that
names the data before and after, and that counts by the rules of a gate sign-off: in `solo` the
commit is signed with the sign-off key, in `enterprise` the approvers reviewed that request on the
forge. The label `oracle-change-approved` replaces no record.

No transform of the example project reads the channel map, so `request` builds nothing here. What
an impact holds is tested in tests/integration/test_refdata_impact.py.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML
from signoff_support import (
    ALLOWED_SIGNERS,
    HUMAN,
    REVIEW,
    SOLO_EMAIL,
    MockGitHub,
    Run,
    build_enterprise_base,
    build_solo_base,
    commit,
    copy_repo,
    git,
    harness,
    head,
    load_yaml,
    make_key,
    mock_github,
    principal_line,
    replace_text,
    signer_line,
)
from typer.testing import CliRunner

from git_repo import LEGACY_SQL, MART_SQL, REFDATA, REFDATA_CSV, REFERENCE, isolate
from harness.cli import app
from harness.core.refdata.impact import Impact

ID = "ref.telco.recharge_channel_map"
RECORD = "reference_data/telco/recharge_channel_map.approval.yaml"
FILES = (REFDATA, REFDATA_CSV, REFERENCE)
LABEL = "oracle-change-approved"
RULE = "RDM-001"
NEW_ID = "ref.telco.shop_type"
NEW_RECORD = "reference_data/telco/shop_type.approval.yaml"
OTHER = "0" * 64
AGENTS = {
    "HARNESS_AGENT": {"HARNESS_AGENT": "1"},
    "CLAUDE_CODE_CHILD_SESSION": {"CLAUDE_CODE_CHILD_SESSION": "1"},
}
# One small change of each file of the table that breaks nobody.
CHANGES = {
    "csv": (REFDATA_CSV, "APP,MOBILE_APP", "APP,SUPER_APP"),
    "spec": (REFDATA, "update_cadence: on_change", "update_cadence: monthly"),
    "contract": (REFERENCE, "description: Reporting channel.", "description: Channel of reports."),
}

# A mart that does not read the table.
MART_ENTRY = {
    "contract": "mart.telco.recharge_daily",
    **dict.fromkeys(("rows_before", "rows_after", "rows_changed"), 10),
    "rows_added": 0,
    "rows_removed": 0,
    "measures": [{"column": "amount_vnd", "before": "123.00", "after": "123.00"}],
}

type Env = dict[str, str | None]


class Keys:
    """The sign-off key that the base trusts, and another one."""

    def __init__(self, folder: Path) -> None:
        self.signoff = make_key(folder, "signoff")
        self.other = make_key(folder, "other")


@pytest.fixture(scope="module")
def keys(tmp_path_factory: pytest.TempPathFactory) -> Keys:
    return Keys(tmp_path_factory.mktemp("keys"))


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory, examples: Path, keys: Keys) -> Path:
    """The example project as `solo`: its channel map is on `main` and has no record yet."""
    root = build_solo_base(examples, tmp_path_factory.mktemp("refdata") / "base", keys.signoff)
    git(root, "config", "user.email", SOLO_EMAIL)  # who asks for the approval
    return root


@pytest.fixture(autouse=True)
def human(monkeypatch: pytest.MonkeyPatch) -> None:
    isolate(monkeypatch)
    monkeypatch.delenv("SSH_AUTH_SOCK", raising=False)


@pytest.fixture
def repo(base: Path, tmp_path: Path) -> Path:
    return copy_repo(base, tmp_path / "repo")


# --- helpers ------------------------------------------------------------------------------------


def change(root: Path, what: str = "csv") -> None:
    replace_text(root, *CHANGES[what])


def request(root: Path, name: str = ID, env: Env | None = None, code: int = 0) -> None:
    harness(root, "refdata", "request", name, code=code, env=env)


def approve(
    root: Path,
    *more: str,
    role: str = "data_steward",
    decision: str = "approve",
    by: str = SOLO_EMAIL,
    name: str = ID,
    code: int = 0,
    env: Env | None = None,
) -> Run:
    args = ("--role", role, "--decision", decision, "--by", by, *more)
    return harness(root, "refdata", "approve", name, *args, code=code, env=env)


def status(root: Path, *names: str, code: int = 0, env: Env | None = None) -> Run:
    return harness(root, "refdata", "status", *names, code=code, env=env)


def edit(root: Path, change: Callable[[Any], None], record: str = RECORD) -> None:
    """Change a record by hand, as a person with a text editor would."""
    yaml = YAML()
    path = root / record
    data = yaml.load(path.read_text(encoding="utf-8"))
    change(data)
    with path.open("w", encoding="utf-8") as stream:
        yaml.dump(data, stream)


def guard(root: Path, *labels: str, env: Env | None = None) -> list[dict[str, str]]:
    """The findings of `harness guard --base main`; the exit code must agree with them."""
    args = ["guard", "--base", "main", "--root", str(root), "--json"]
    args += [part for label in labels for part in ("--label", label)]
    result = CliRunner().invoke(app, args, env={**HUMAN, **(env or {})})
    assert result.exit_code in (0, 1), result.output
    data = json.loads(result.stdout)
    assert (data["status"] == "pass") == (result.exit_code == 0)
    found: list[dict[str, str]] = data["findings"]
    return found


def errors(found: list[dict[str, str]]) -> set[tuple[str, str]]:
    """Rule and file of every error."""
    return {
        (item["rule"], item["location"].partition(":")[0])
        for item in found
        if item["severity"] == "error"
    }


def refused(root: Path, record: str = RECORD, env: Env | None = None) -> str:
    """The guard refuses the change at its record, with and without the label. Return why."""
    for labels in ((), (LABEL,)):
        found = guard(root, *labels, env=env)
        assert (RULE, record) in errors(found), found
    return " ".join(item["message"] for item in found if item["rule"] == RULE)


def passes(root: Path, env: Env | None = None) -> None:
    """The guard has no error, and no label was needed."""
    assert errors(guard(root, env=env)) == set()


def approved(root: Path, key: Path, what: str = "csv") -> None:
    """A change with the steward's approval, in one commit signed with a key."""
    change(root, what)
    request(root)
    approve(root)
    commit(root, key)


def merged(root: Path) -> None:
    """Merge the work into `main`, and start another branch."""
    git(root, "branch", "-f", "main", "HEAD")


def sha256(root: Path, path: str) -> str:
    return hashlib.sha256((root / path).read_bytes()).hexdigest()


# --- the approval counts ------------------------------------------------------------------------


@pytest.mark.parametrize("what", CHANGES)
def test_a_change_is_refused_without_steward_approval(repo: Path, keys: Keys, what: str) -> None:
    """The CSV, the spec alone and the contract alone; the label does not lower the error."""
    change(repo, what)
    refused(repo)
    commit(repo, keys.signoff)
    refused(repo)


@pytest.mark.parametrize("what", CHANGES)
def test_a_signed_record_passes_without_the_label(repo: Path, keys: Keys, what: str) -> None:
    approved(repo, keys.signoff, what)
    passes(repo)
    status(repo, ID)


def test_the_record_says_what_was_approved(repo: Path) -> None:
    """Data before and after, and the three files of the table with their own hashes."""
    change(repo)
    request(repo)
    draft = load_yaml(repo / RECORD)
    assert (draft["approvals"], draft["status"]) == ([], "pending")
    assert draft["impact"] == {"control_figures_moved": False, "marts": []}
    approve(repo, "--comment", "Agreed with the sales team.")
    found = load_yaml(repo / RECORD)
    assert found["status"] == "approved"
    assert {name: found[name] for name in draft if name not in ("approvals", "status")} == {
        name: draft[name] for name in draft if name not in ("approvals", "status")
    }
    (item,) = found["approvals"]
    assert (item["role"], item["principal"], item["decision"]) == (
        "data_steward",
        SOLO_EMAIL,
        "approve",
    )
    assert item["comment"] == "Agreed with the sales team."
    assert {entry["path"]: entry["sha256"] for entry in item["evidence"]} == {
        path: sha256(repo, path) for path in FILES
    }


def test_a_branch_that_leaves_reference_data_alone_needs_nothing(repo: Path) -> None:
    """Although the channel map on the base has no record."""
    replace_text(repo, MART_SQL, "round(", "round( ")
    commit(repo, None)
    passes(repo)


def test_a_record_approves_no_other_protected_file(repo: Path, keys: Keys) -> None:
    approved(repo, keys.signoff)
    file = "governance/legal_holds.yaml"
    path = repo / file
    path.write_text(path.read_text(encoding="utf-8") + "# changed\n", encoding="utf-8")
    assert errors(guard(repo)) == {("guard/oracle", file)}


# --- the record is about this change ------------------------------------------------------------


@pytest.mark.parametrize("what", CHANGES)
def test_data_that_changed_after_the_approval_is_refused(repo: Path, keys: Keys, what: str) -> None:
    """Wrong `to`: each of the three files belongs to what was approved."""
    approved(repo, keys.signoff, "csv" if what != "csv" else "spec")
    change(repo, what)
    refused(repo)
    commit(repo, keys.signoff)
    refused(repo)
    status(repo, ID, code=1)


@pytest.mark.parametrize("start", [OTHER, None], ids=["other data", "claims to be new"])
def test_a_record_that_starts_from_other_data_is_refused(
    repo: Path, keys: Keys, start: str | None
) -> None:
    """Wrong `from`: the approver compared with something that is not on the base."""
    change(repo)
    request(repo)
    approve(repo)
    edit(repo, lambda data: data["change"].update({"from": start}))
    commit(repo, keys.signoff)
    refused(repo)


def test_an_approval_is_stale_once_the_base_moved_on(repo: Path, keys: Keys) -> None:
    """`main` changed the same table meanwhile. A new request and approval settle it."""
    approved(repo, keys.signoff)
    git(repo, "checkout", "-q", "main")
    change(repo, "spec")
    commit(repo, None)
    git(repo, "checkout", "-q", "work")
    git(repo, "merge", "-q", "--no-edit", "main")
    refused(repo)
    request(repo)
    assert load_yaml(repo / RECORD)["approvals"] == []
    refused(repo)
    approve(repo)
    commit(repo, keys.signoff)
    passes(repo)


def test_other_work_on_the_base_keeps_the_approval(repo: Path, keys: Keys) -> None:
    approved(repo, keys.signoff)
    git(repo, "checkout", "-q", "main")
    replace_text(repo, MART_SQL, "round(", "round( ")
    commit(repo, None)
    git(repo, "checkout", "-q", "work")
    git(repo, "merge", "-q", "--no-edit", "main")
    passes(repo)


def test_an_old_record_does_not_approve_the_next_change(repo: Path, keys: Keys) -> None:
    approved(repo, keys.signoff)
    merged(repo)
    passes(repo)
    change(repo, "spec")
    commit(repo, keys.signoff)
    refused(repo)


def test_the_record_of_another_table_is_refused(repo: Path, keys: Keys) -> None:
    change(repo)
    request(repo)
    approve(repo)
    edit(repo, lambda data: data.update(refdata="ref.telco.another_map"))
    commit(repo, keys.signoff)
    refused(repo)


def test_removing_the_record_of_a_table_that_stays_is_refused(repo: Path, keys: Keys) -> None:
    approved(repo, keys.signoff)
    merged(repo)
    (repo / RECORD).unlink()
    assert RECORD in {file for _, file in errors(guard(repo))}


# --- who approved -------------------------------------------------------------------------------


def test_an_approval_that_is_not_committed_is_refused(repo: Path) -> None:
    change(repo)
    request(repo)
    approve(repo)
    refused(repo)
    status(repo, ID, code=1)


def test_an_unsigned_commit_is_refused(repo: Path) -> None:
    change(repo)
    request(repo)
    approve(repo)
    commit(repo, None)
    refused(repo)
    status(repo, ID, code=1)


def test_a_commit_signed_by_an_untrusted_key_is_refused(repo: Path, keys: Keys) -> None:
    approved(repo, keys.other)
    refused(repo)
    status(repo, ID, code=1)


def test_a_key_that_the_branch_trusts_itself_is_refused(repo: Path, keys: Keys) -> None:
    """The keys of the base decide, not the ones the branch brings (Q-046)."""
    path = repo / ALLOWED_SIGNERS
    line = signer_line(SOLO_EMAIL, keys.other)
    path.write_text(path.read_text(encoding="utf-8") + line, encoding="utf-8")
    commit(repo, keys.other)
    approved(repo, keys.other)
    refused(repo)


def test_figures_edited_after_the_approval_are_refused(repo: Path, keys: Keys) -> None:
    """The last commit of the record is the one that must be signed."""
    approved(repo, keys.signoff)
    edit(repo, lambda data: data["impact"].update(marts=[MART_ENTRY]))
    refused(repo)
    commit(repo, None)
    refused(repo)


def test_a_draft_edited_before_the_approval_is_refused(repo: Path, keys: Keys) -> None:
    """An agent may request, so what it left in the draft is computed again."""
    change(repo)
    request(repo)
    edit(repo, lambda data: data["impact"].update(control_figures_moved=True))
    before = (repo / RECORD).read_bytes()
    assert "other numbers" in approve(repo, code=1).message
    assert (repo / RECORD).read_bytes() == before
    edit(repo, lambda data: data["impact"].update(control_figures_moved=False, marts=[MART_ENTRY]))
    assert "mart.telco.recharge_daily" in approve(repo, code=1).message


def test_a_signed_record_with_marts_that_do_not_read_the_table_is_refused(
    repo: Path, keys: Keys
) -> None:
    approved(repo, keys.signoff)
    edit(repo, lambda data: data["impact"].update(marts=[MART_ENTRY]))
    commit(repo, keys.signoff)
    assert "mart.telco.recharge_daily" in refused(repo)


@pytest.mark.parametrize("variable", sorted(AGENTS))
def test_an_agent_may_request_and_never_approve(repo: Path, variable: str) -> None:
    env: Env = dict(AGENTS[variable])
    change(repo)
    request(repo, env=env)
    before = (repo / RECORD).read_bytes()
    assert "agent" in approve(repo, code=1, env=env).message.lower()
    assert (repo / RECORD).read_bytes() == before


def test_an_agent_as_principal_is_refused(repo: Path, keys: Keys) -> None:
    change(repo)
    request(repo)
    before = (repo / RECORD).read_bytes()
    approve(repo, by="agent:claude", code=1)
    assert (repo / RECORD).read_bytes() == before
    approve(repo)
    edit(repo, lambda data: data["approvals"][0].update(principal="agent:claude"))
    commit(repo, keys.signoff)
    assert "SGN-001" in refused(repo)


def test_somebody_who_is_not_the_principal_is_refused(repo: Path, keys: Keys) -> None:
    change(repo)
    request(repo)
    before = (repo / RECORD).read_bytes()
    approve(repo, by="someone.else@example.com", code=1)
    assert (repo / RECORD).read_bytes() == before
    approve(repo)
    edit(repo, lambda data: data["approvals"][0].update(principal="someone.else@example.com"))
    commit(repo, keys.signoff)
    refused(repo)


def test_a_role_that_is_not_the_steward_is_refused(repo: Path, keys: Keys) -> None:
    change(repo)
    request(repo)
    before = (repo / RECORD).read_bytes()
    approve(repo, role="data_owner", code=1)
    assert (repo / RECORD).read_bytes() == before
    approve(repo)
    edit(repo, lambda data: data["approvals"][0].update(role="data_owner"))
    commit(repo, keys.signoff)
    assert "data_steward" in refused(repo)


def test_moved_control_figures_also_need_the_data_owner(
    repo: Path, keys: Keys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The impact is a stand-in here; tests/integration/test_refdata_impact.py has a real one."""
    monkeypatch.setattr(Impact, "control_figures_moved", True)
    change(repo)
    request(repo)
    assert load_yaml(repo / RECORD)["impact"]["control_figures_moved"] is True
    approve(repo)
    assert load_yaml(repo / RECORD)["status"] == "pending"
    commit(repo, keys.signoff)
    assert "data_owner" in refused(repo)
    status(repo, ID, code=1)
    approve(repo, role="data_owner")
    assert load_yaml(repo / RECORD)["status"] == "approved"
    commit(repo, keys.signoff)
    passes(repo)


def test_the_approval_rule_of_the_spec_adds_to_the_matrix(repo: Path, keys: Keys) -> None:
    """A spec can ask for more people; it cannot replace the steward."""
    rule = "approval: {all_of: [data_steward]}"
    replace_text(repo, REFDATA, rule, "approval: {all_of: [compliance]}")
    request(repo)
    approve(repo, role="compliance")
    commit(repo, keys.signoff)
    assert "data_steward" in refused(repo)
    approve(repo)
    commit(repo, keys.signoff)
    passes(repo)


def test_a_rejected_change_is_refused(repo: Path, keys: Keys) -> None:
    change(repo)
    request(repo)
    approve(repo, "--comment", "Ask the sales team first.", decision="reject")
    assert load_yaml(repo / RECORD)["status"] == "rejected"
    commit(repo, keys.signoff)
    refused(repo)
    status(repo, ID, code=1)


# --- `approve` refuses --------------------------------------------------------------------------


def test_approve_needs_a_request(repo: Path) -> None:
    change(repo)
    approve(repo, code=1)
    assert not (repo / RECORD).exists()


@pytest.mark.parametrize("what", ["csv", "contract"])
def test_approve_refuses_data_that_changed_since_the_request(repo: Path, what: str) -> None:
    change(repo, "spec")
    request(repo)
    before = (repo / RECORD).read_bytes()
    change(repo, what)
    approve(repo, code=1)
    assert (repo / RECORD).read_bytes() == before


def test_an_approval_with_conditions_says_so(repo: Path) -> None:
    change(repo)
    request(repo)
    more = ("--condition", "Finance confirms the new channel|2027-01-15")
    approve(repo, *more, decision="approve_with_conditions")
    found = load_yaml(repo / RECORD)
    assert found["status"] == "approved_with_open_conditions"
    (condition,) = found["approvals"][0]["conditions"]
    assert "Finance confirms the new channel" in condition.values()
    assert "2027-01-15" in condition.values()


def test_an_unknown_decision_is_a_usage_error(repo: Path) -> None:
    change(repo)
    request(repo)
    approve(repo, decision="maybe", code=2)


# --- files that are not what they seem ----------------------------------------------------------


def test_a_broken_spec_hides_no_other_finding(repo: Path) -> None:
    replace_text(repo, REFDATA, "update_cadence:", "update_cadense:")
    (repo / LEGACY_SQL).write_text("select 1\n", encoding="utf-8")
    commit(repo, None)
    found = errors(guard(repo))
    assert (RULE, REFDATA) in found
    assert ("guard/oracle", LEGACY_SQL) in found
    assert "not valid" in status(repo, code=1).stdout


def test_a_second_contract_file_needs_the_approval_too(repo: Path) -> None:
    """`input` sorts before `reference`, so the copy would be the contract in use."""
    copy = REFERENCE.replace("/reference/", "/input/")
    text = (repo / REFERENCE).read_text(encoding="utf-8")
    (repo / copy).write_text(text.replace("Reporting channel.", "Another."), encoding="utf-8")
    commit(repo, None)
    assert copy in refused(repo)


def test_a_link_in_place_of_the_data_is_refused(repo: Path, keys: Keys) -> None:
    """Git holds only where a link points, so an approval would not cover the rows."""
    path = repo / REFDATA_CSV
    path.rename(path.with_name("elsewhere.csv"))
    path.symlink_to("elsewhere.csv")
    request(repo, code=1)
    commit(repo, keys.signoff)
    assert "link" in refused(repo)


# --- new and deleted tables, and what keeps the label -------------------------------------------


def add_table(root: Path) -> None:
    """A new reference table: a copy of the channel map under another name."""
    for path in FILES:
        text = (root / path).read_text(encoding="utf-8")
        target = root / path.replace("recharge_channel_map", "shop_type")
        target.write_text(text.replace("recharge_channel_map", "shop_type"), encoding="utf-8")


def test_a_new_table_needs_an_approval_too(repo: Path, keys: Keys) -> None:
    add_table(repo)
    commit(repo, keys.signoff)
    found = guard(repo)
    assert errors(found) == {(RULE, NEW_RECORD)}
    refused(repo, NEW_RECORD)
    request(repo, NEW_ID)
    assert load_yaml(repo / NEW_RECORD)["change"]["from"] is None
    approve(repo, name=NEW_ID)
    commit(repo, keys.signoff)
    passes(repo)


def test_a_new_table_whose_record_names_an_older_one_is_refused(repo: Path, keys: Keys) -> None:
    add_table(repo)
    request(repo, NEW_ID)
    approve(repo, name=NEW_ID)
    edit(repo, lambda data: data["change"].update({"from": OTHER}), NEW_RECORD)
    commit(repo, keys.signoff)
    refused(repo, NEW_RECORD)


def test_each_changed_table_needs_its_own_record(repo: Path, keys: Keys) -> None:
    add_table(repo)
    approved(repo, keys.signoff)
    assert errors(guard(repo)) == {(RULE, NEW_RECORD)}


def test_a_deleted_table_keeps_the_label_rule(repo: Path) -> None:
    for path in FILES:
        (repo / path).unlink()
    commit(repo, None)
    assert errors(guard(repo)) == {("guard/oracle", path) for path in FILES}
    assert errors(guard(repo, LABEL)) == set()


def test_a_reference_contract_without_a_spec_keeps_the_label_rule(repo: Path) -> None:
    add_table(repo)
    for path in (REFDATA, REFDATA_CSV):
        (repo / path.replace("recharge_channel_map", "shop_type")).unlink()
    commit(repo, None)
    merged(repo)
    path = REFERENCE.replace("recharge_channel_map", "shop_type")
    replace_text(repo, path, "description: Reporting channel.", "description: Type of a shop.")
    assert errors(guard(repo)) == {("guard/oracle", path)}
    assert errors(guard(repo, LABEL)) == set()


def test_a_project_without_governance_keeps_the_label_rule(repo: Path) -> None:
    shutil.rmtree(repo / "governance")
    commit(repo, None)
    merged(repo)
    change(repo)
    found = errors(guard(repo))
    assert found == {("guard/oracle", REFDATA_CSV)}
    assert errors(guard(repo, LABEL)) == set()


def test_a_branch_cannot_drop_governance_to_pass(repo: Path) -> None:
    """The label covers the deletion of `roles.yaml`, and still not the change of the table."""
    (repo / "governance/roles.yaml").unlink()
    change(repo)
    commit(repo, None)
    assert errors(guard(repo))
    assert errors(guard(repo, LABEL))


# --- `refdata status` ---------------------------------------------------------------------------


def test_status_fails_until_every_record_counts(repo: Path, keys: Keys) -> None:
    """Missing, pending and not committed do not count. Without ids it judges every table."""
    status(repo, ID, code=1)
    status(repo, code=1)
    change(repo)
    request(repo)
    status(repo, ID, code=1)
    approve(repo)
    status(repo, ID, code=1)
    commit(repo, keys.signoff)
    status(repo, ID)
    status(repo)
    add_table(repo)
    status(repo, ID)
    assert NEW_ID in status(repo, code=1).stdout


def test_status_of_an_unknown_table_is_a_usage_error(repo: Path) -> None:
    assert "ref.telco.no_such_table" in status(repo, "ref.telco.no_such_table", code=2).message


# --- profile `enterprise` -----------------------------------------------------------------------

STEWARD, OWNER, OUTSIDER, AUTHOR = "steward-a", "owner-b", "steward-c", "author-h"
EMAILS = {login: f"{login}@example.com" for login in (STEWARD, OWNER, OUTSIDER, AUTHOR)}
STEWARDS = "example-org/telco-data-stewards"
TEAMS = {
    STEWARDS: [STEWARD],
    "example-org/telco-data-owners": [OWNER],
    "example-org/retail-data-stewards": [OUTSIDER],
    "example-org/retail-data-owners": [OUTSIDER],
}
PR = 7


@pytest.fixture(scope="module")
def company(tmp_path_factory: pytest.TempPathFactory, examples: Path) -> Path:
    """The example project as `enterprise`, with people of the telco domain."""
    root = build_enterprise_base(examples, tmp_path_factory.mktemp("company") / "base")
    people = "".join(principal_line(login, email) for login, email in EMAILS.items())
    (root / "governance/principals.yaml").write_text(
        f"principals:\n{people}{REVIEW}", encoding="utf-8"
    )
    commit(root, None, "people")
    git(root, "checkout", "-q", "-b", "work")
    git(root, "config", "user.email", EMAILS[AUTHOR])
    return root


@pytest.fixture
def root(company: Path, tmp_path: Path) -> Path:
    return copy_repo(company, tmp_path / "company")


@pytest.fixture
def forge() -> Iterator[MockGitHub]:
    with mock_github() as server:
        server.teams.update({team: list(members) for team, members in TEAMS.items()})
        server.pull(PR, AUTHOR, files=[RECORD, REFDATA_CSV])
        yield server


def draft_to_review(root: Path, forge: MockGitHub) -> None:
    """Commit a change and its request: what the reviewers see.

    Control figures moved, so a steward and a data owner approve. Two people also satisfy
    `min_distinct_humans_per_gate: 2` of the example matrix.
    """
    change(root)
    request(root, env=forge.env())
    edit(root, lambda data: data["impact"].update(control_figures_moved=True))
    commit(root, None, "request")
    forge.head = head(root)


def record_both(root: Path, forge: MockGitHub, pr: int = PR) -> None:
    for role, login in (("data_steward", STEWARD), ("data_owner", OWNER)):
        approve(root, "--pr", str(pr), role=role, by=EMAILS[login], env=forge.env())
    commit(root, None, "approve")


def reviewed(root: Path, forge: MockGitHub) -> None:
    """The happy path: both reviewed the draft, and then recorded their approvals."""
    draft_to_review(root, forge)
    for login in (STEWARD, OWNER):
        forge.review(PR, login, "APPROVED")
    record_both(root, forge)


def test_enterprise_approvals_backed_by_reviews_pass(root: Path, forge: MockGitHub) -> None:
    reviewed(root, forge)
    passes(root, forge.env())
    status(root, ID, env=forge.env())
    assert forge.unknown == []


def test_enterprise_needs_one_steward_when_no_control_figure_moved(
    root: Path, forge: MockGitHub
) -> None:
    """Two distinct humans are a rule of gates. The steward is another person than the author."""
    change(root)
    request(root, env=forge.env())
    commit(root, None, "request")
    forge.head = head(root)
    forge.review(PR, STEWARD, "APPROVED")
    options = ("--pr", str(PR))
    approve(root, *options, role="data_steward", by=EMAILS[STEWARD], env=forge.env())
    commit(root, None, "approve")
    passes(root, forge.env())


def test_enterprise_refuses_an_approval_without_a_review(root: Path, forge: MockGitHub) -> None:
    draft_to_review(root, forge)
    forge.review(PR, OWNER, "APPROVED")
    forge.review(PR, STEWARD, "COMMENTED")
    record_both(root, forge)
    assert STEWARD in refused(root, env=forge.env())
    status(root, ID, code=1, env=forge.env())


def test_enterprise_refuses_the_author_as_reviewer(root: Path, forge: MockGitHub) -> None:
    forge.pull(8, STEWARD, files=[RECORD, REFDATA_CSV])
    draft_to_review(root, forge)
    for login in (STEWARD, OWNER):
        forge.review(8, login, "APPROVED")
    record_both(root, forge, pr=8)
    assert STEWARD in refused(root, env=forge.env())


def test_enterprise_refuses_a_steward_of_another_domain(root: Path, forge: MockGitHub) -> None:
    """The id says the domain: telco. The reviewer is a steward of retail."""
    draft_to_review(root, forge)
    before = (root / RECORD).read_bytes()
    forge.review(PR, OUTSIDER, "APPROVED")
    approve(root, "--pr", str(PR), by=EMAILS[OUTSIDER], code=1, env=forge.env())
    assert (root / RECORD).read_bytes() == before
    for login in (STEWARD, OWNER):
        forge.review(PR, login, "APPROVED")
    record_both(root, forge)
    passes(root, forge.env())
    forge.teams[STEWARDS].remove(STEWARD)
    forge.teams["example-org/retail-data-stewards"].append(STEWARD)
    assert STEWARD in refused(root, env=forge.env())


@pytest.mark.parametrize("what", ["figures", "control figures", "request"])
def test_enterprise_refuses_a_record_changed_after_the_reviewed_commit(
    root: Path, forge: MockGitHub, what: str
) -> None:
    """The approvals stay, but the numbers or the request are not what the reviewers saw."""
    changes: dict[str, Callable[[Any], None]] = {
        "figures": lambda data: data["impact"].update(marts=[MART_ENTRY]),
        "control figures": lambda data: data["impact"].update(control_figures_moved=False),
        "request": lambda data: data.update(requested_at="2026-12-01T08:00:00Z"),
    }
    reviewed(root, forge)
    edit(root, changes[what])
    commit(root, None, "polish")
    refused(root, env=forge.env())


def test_enterprise_refuses_data_changed_after_the_reviewed_commit(
    root: Path, forge: MockGitHub
) -> None:
    """The record is rewritten to fit the new data, with the approvals of the old one."""
    reviewed(root, forge)
    old = load_yaml(root / RECORD)
    replace_text(root, REFDATA_CSV, "APP,SUPER_APP", "APP,OTHER_APP")
    request(root, env=forge.env())
    new = load_yaml(root / RECORD)["change"]
    for item in old["approvals"]:
        for file in item["evidence"]:
            file["sha256"] = sha256(root, file["path"])
    edit(root, lambda data: data.update(old | {"change": new}))
    commit(root, None, "polish")
    refused(root, env=forge.env())


def test_a_table_in_the_folder_of_another_domain_keeps_its_stewards(
    root: Path, forge: MockGitHub
) -> None:
    """Moving the files to `retail` does not make the change a matter of retail."""
    change(root)
    (root / "reference_data/retail").mkdir(exist_ok=True)
    for path in (REFDATA, REFDATA_CSV):
        git(root, "mv", path, path.replace("/telco/", "/retail/"))
    request(root, env=forge.env())
    record = RECORD.replace("/telco/", "/retail/")
    commit(root, None, "request")
    forge.head = head(root)
    forge.pull(PR, AUTHOR, files=[record, REFDATA_CSV.replace("/telco/", "/retail/")])
    options = ("--pr", str(PR))
    forge.review(PR, OUTSIDER, "APPROVED")
    approve(root, *options, by=EMAILS[OUTSIDER], code=1, env=forge.env())
    refused(root, record, env=forge.env())
    forge.review(PR, STEWARD, "APPROVED")
    approve(root, *options, by=EMAILS[STEWARD], env=forge.env())
    commit(root, None, "approve")
    passes(root, forge.env())
