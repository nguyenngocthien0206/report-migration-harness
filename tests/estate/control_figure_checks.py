"""What `test_control_figures_*.py` check of the control figures of a pack (SPEC 25.3).

A subclass of `FigureChecks` in the test file of the pack names its files, and the rows of the demo
estate that they have to add up to.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, ClassVar

import pytest
from estate_support import ROOT
from ruamel.yaml import YAML
from telco_answers import month_ends

type Row = dict[str, Any]

FIGURES = ROOT / "reconciliations" / "control_figures"


@dataclass(frozen=True, slots=True)
class Close:
    """One control figure file and the mart that it is compared with."""

    file: str
    migration: str
    rows: Callable[[], list[Row]]
    keys: frozenset[str]  # what may be in `grain`: the keys and dates of the mart, or its month
    measures: Mapping[str, str | None]  # measures that the file must have -> currency

    @property
    def period(self) -> str:
        """The month that the file closes."""
        return self.file.rpartition("/")[2].removesuffix(".yaml")

    def expected(self) -> list[Row]:
        """The rows of the mart in the period."""
        return [row for row in self.rows() if row["report_month"] == self.period]


def load(file: str) -> Any:
    path = FIGURES / file
    assert path.is_file(), f"{path.relative_to(ROOT)} is missing"
    return YAML(typ="safe", pure=True).load(path.read_text(encoding="utf-8"))


def in_grain(row: Row, grain: Mapping[str, Any]) -> bool:
    """The row belongs to the figure. Dates compare as text, quoted or not."""
    return all(str(row[name]) == str(value) for name, value in grain.items())


class FigureChecks:
    """The tests of the control figures of one pack."""

    closes: ClassVar[Mapping[str, Close]]

    def pytest_generate_tests(self, metafunc: pytest.Metafunc) -> None:
        """Every test runs for every file of the subclass."""
        metafunc.parametrize("file", list(self.closes))

    def test_a_figure_equals_the_number_of_the_demo_estate(self, file: str) -> None:
        close, data = self.closes[file], load(file)
        rows = close.expected()
        assert rows
        for figure in data["figures"]:
            grain, measure = figure["grain"], str(figure["measure"])
            assert set(grain) <= close.keys, figure
            mine = [row for row in rows if in_grain(row, grain)]
            assert mine, f"{file}: nothing in the estate has the grain {grain}"
            assert measure in mine[0], figure
            added = sum((Decimal(row[measure]) for row in mine), Decimal(0))
            assert Decimal(str(figure["value"])) == added, f"{file}: {figure}"

    def test_the_figures_of_a_measure_cover_the_whole_month_once(self, file: str) -> None:
        """A figure that is left out would hide a wrong prefix, type or channel."""
        close, data = self.closes[file], load(file)
        rows = close.expected()
        measures = {str(figure["measure"]) for figure in data["figures"]}
        assert set(close.measures) <= measures, sorted(measures)
        for measure in measures:
            grains = [f["grain"] for f in data["figures"] if f["measure"] == measure]
            for row in rows:
                found = [grain for grain in grains if in_grain(row, grain)]
                assert len(found) == 1, f"{file}: {measure} has {len(found)} figures for {row}"

    def test_a_figure_file_names_its_month_its_unit_and_the_record_of_its_migration(
        self, file: str
    ) -> None:
        close, data = self.closes[file], load(file)
        source, _, _ = file.partition("/")
        assert (data["source"], str(data["period"])) == (source, close.period)
        assert str(data["provided_by"]).endswith("@example.com"), "synthetic people only"
        provided = dt.datetime.fromisoformat(str(data["provided_at"]))
        (end,) = [day for day in month_ends() if day.strftime("%Y-%m") == close.period]
        assert provided.date() > end, "a month is closed after its last day"
        for figure in data["figures"]:
            assert str(figure["unit"]).strip(), figure
            if (currency := close.measures.get(str(figure["measure"]))) is not None:
                assert figure["unit"] == currency, figure
        (folder,) = (ROOT / "migrations").glob(f"{close.migration}-*")
        assert data["sign_off"] == f"migrations/{folder.name}/signoffs/G2.yaml"
