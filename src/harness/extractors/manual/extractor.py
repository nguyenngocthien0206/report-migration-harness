"""Checks a bundle that a person wrote by hand (SPEC 6.5)."""

from __future__ import annotations

from pathlib import Path

from harness.core.loading import DocumentError, load_document
from harness.errors import ConfigError
from harness.interfaces import Artifact, ExtractorContext


class ManualExtractor:
    """Changes nothing: the bundle belongs to the person who wrote it."""

    name = "manual"
    layer = "extractors"
    version = "0.1.0"

    def __init__(self, context: ExtractorContext) -> None:
        """Keep the project."""
        self.context = context

    def can_handle(self, ref: str) -> bool:
        """Accept any object: the person described it."""
        return bool(ref.strip())

    def extract(self, ref: str, out_dir: Path) -> Artifact:
        """Return the bundle in the folder. `harness extract` checks it against the schema."""
        path = out_dir / "bundle.yaml"
        if not path.is_file():
            raise ConfigError(
                f"`{ref}` has no legacy/bundle.yaml. Write it by hand: docs/examples/bundle.yaml "
                "shows one."
            )
        try:
            data = load_document(path).data
        except DocumentError as error:
            where = f", line {error.line}" if error.line else ""
            raise DocumentError(f"legacy/bundle.yaml{where}: {error}") from error
        return data if isinstance(data, dict) else {}

    def review(self, ref: str) -> list[str]:
        """Return nothing: a hand-written bundle says itself whether it needs a review."""
        return []
