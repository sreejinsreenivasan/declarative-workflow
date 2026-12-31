"""Check a workflow definition against its registry before it goes live.

``Workflow`` already rejects broken links between nodes. This module adds what needs the
registry: that every node type exists, its params are valid, and its outcomes have a route.
"""

from __future__ import annotations

from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, ValidationError

from workflow_core.registry import Registry
from workflow_core.workflow import Node, Workflow


class NodeParams(BaseModel):
    """Base for a node's settings. Set it as ``params_model`` on the node class.

    Unknown settings are rejected, so a misspelt name fails the check instead of being ignored.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    always_routed: ClassVar[frozenset[str]] = frozenset({"success"})
    may_be_routed: ClassVar[frozenset[str]] = frozenset({"failure"})

    def required_routes(self) -> frozenset[str]:
        """Outcomes that must have a transition, given these settings."""
        return self.always_routed


class WorkflowIssue(BaseModel):
    model_config = ConfigDict(frozen=True)

    node: str
    setting: str  # dotted path inside the node, empty when the issue is the node itself
    message: str

    def __str__(self) -> str:
        where = f"{self.node}: {self.setting}" if self.setting else self.node
        return f"{where}: {self.message}"


class InvalidWorkflow(ValueError):
    def __init__(self, workflow_id: str, issues: list[WorkflowIssue]) -> None:
        lines = "\n".join(f"  {issue}" for issue in issues)
        super().__init__(f"workflow '{workflow_id}' is not valid:\n{lines}")
        self.issues = issues


def ensure_valid(workflow: Workflow, registry: Registry) -> None:
    """Raise ``InvalidWorkflow`` listing every issue, or return if there are none."""
    issues = check_workflow(workflow, registry)
    if issues:
        raise InvalidWorkflow(workflow.id, issues)


def check_workflow(workflow: Workflow, registry: Registry) -> list[WorkflowIssue]:
    """Return every issue found. Nodes are created, as the runtime would, but never run."""
    return [
        issue
        for node_id, node in workflow.nodes.items()
        for issue in _check_node(node_id, node, registry)
    ]


def _check_node(node_id: str, node: Node, registry: Registry) -> list[WorkflowIssue]:
    if node.type not in registry:
        message = f"node type '{node.type}' is not registered"
        return [WorkflowIssue(node=node_id, setting="", message=message)]
    try:
        instance = registry.resolve(node.type)()
    except Exception as exc:
        message = f"node type '{node.type}' could not be created: {exc}"
        return [WorkflowIssue(node=node_id, setting="", message=message)]

    model: type[NodeParams] | None = getattr(instance, "params_model", None)
    if model is None:
        return []  # a custom node that doesn't declare its settings

    try:
        required = model.model_validate(node.params).required_routes()
        issues = []
    except ValidationError as exc:
        required = model.always_routed
        issues = [
            WorkflowIssue(node=node_id, setting=_path(e["loc"]), message=_message(e))
            for e in exc.errors()
        ]
    return issues + _check_routes(node_id, node, model, required)


def _check_routes(
    node_id: str, node: Node, model: type[NodeParams], required: frozenset[str]
) -> list[WorkflowIssue]:
    declared = node.transitions.keys()
    missing = sorted(required - declared)
    unknown = sorted(declared - required - model.always_routed - model.may_be_routed)
    return [
        WorkflowIssue(node=node_id, setting=f"transitions.{name}", message=message)
        for names, message in (
            (missing, "this outcome has no route"),
            (unknown, "the node never returns this outcome"),
        )
        for name in names
    ]


def _path(loc: tuple[int | str, ...]) -> str:
    return ".".join(str(part) for part in loc)


def _message(error: Any) -> str:  # Any: pydantic_core's ErrorDetails
    if error["type"] == "extra_forbidden":
        return "unknown setting"
    return str(error["msg"]).removeprefix("Value error, ")
