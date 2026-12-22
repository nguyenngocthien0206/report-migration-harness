"""`harness verify`: the verification pipeline of SPEC 11 and its evidence (SPEC 5.10)."""

from harness.core.verify.pipeline import Outcome, run_verify
from harness.core.verify.steps import ORDER, parse_steps

__all__ = ["ORDER", "Outcome", "parse_steps", "run_verify"]
