"""The legacy oracle: what the legacy returns for a case, in every mode (SPEC 6.6, 11.1).

Neutral: the legacy dialect comes from the connection, and each dialect brings its corrections
for the emulation (`dialects.py`). Only T-SQL has them today.
"""

from harness.core.legacy_oracle.dialects import DIALECTS, dialect_of, transpile
from harness.core.legacy_oracle.run import OracleResult, csv_text, run_oracle

__all__ = ["DIALECTS", "OracleResult", "csv_text", "dialect_of", "run_oracle", "transpile"]
