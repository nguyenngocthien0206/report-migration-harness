"""The order transforms are built in: every transform after the ones it reads."""

from __future__ import annotations

from collections.abc import Iterable

from harness.core.project import Project
from harness.core.refdata.data import refdata_named
from harness.core.transform.lookup import builder_of, inputs_of
from harness.errors import ConfigError


def upstream(project: Project, transform_id: str) -> list[str]:
    """Return the transforms and reference tables that one transform reads directly, sorted."""
    if refdata_named(project, transform_id) is not None:
        return []
    artifact = project.by_id("transform").get(transform_id)
    if artifact is None:
        known = ", ".join(sorted(project.ids("transform"))) or "none"
        raise ConfigError(f"Unknown transform `{transform_id}`. Known: {known}.")
    found = {builder_of(project, target) for target in inputs_of(artifact.data).values()}
    return sorted(name for name in found if name is not None and name != transform_id)


def build_order(project: Project, ids: Iterable[str] | None = None) -> list[str]:
    """Return the transforms to build, upstream first. No ids means every transform.

    The transforms and reference tables that the asked ones read are built too. Ties keep id
    order, so the order is always the same.
    """
    wanted = sorted(project.ids("transform")) if ids is None else list(dict.fromkeys(ids))
    order: list[str] = []
    done: set[str] = set()

    def visit(name: str, path: tuple[str, ...]) -> None:
        if name in done:
            return
        if name in path:
            cycle = " -> ".join([*path[path.index(name) :], name])
            raise ConfigError(f"Transforms read each other in a cycle: {cycle}.")
        for parent in upstream(project, name):
            visit(parent, (*path, name))
        done.add(name)
        order.append(name)

    for name in sorted(wanted):
        visit(name, ())
    return order


def levels(project: Project, order: list[str]) -> list[list[str]]:
    """Group transforms in build order into levels: each reads only levels before its own.

    A binding can build one level in one run, which matters for tools that take seconds to start.
    """
    depth: dict[str, int] = {}
    for name in order:
        parents = [depth[parent] for parent in upstream(project, name) if parent in depth]
        depth[name] = 1 + max(parents, default=-1)
    grouped: list[list[str]] = [[] for _ in range(1 + max(depth.values(), default=-1))]
    for name in order:
        grouped[depth[name]].append(name)
    return grouped
