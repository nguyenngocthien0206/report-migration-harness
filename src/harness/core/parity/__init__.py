"""Parity: is the new output the old one, and if not, which rule is wrong? (SPEC 11.1)."""

from harness.core.parity.compare import CaseResult, Side, compare_case
from harness.core.parity.spec import resolve

__all__ = ["CaseResult", "Side", "compare_case", "resolve"]
