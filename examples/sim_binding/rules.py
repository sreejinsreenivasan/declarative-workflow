"""India's SIM-binding rule for messaging apps, kept in JSON definitions.

Each file in ``definitions/`` is one published version of the rule. This module loads a
version and asks it what the app should do; it holds none of the rule itself.

An illustration, not legal advice. ``assumptions`` in each file lists what the published
text does not say.
"""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, model_validator

from workflow_core import Context, ExecutionStatus, NodeError, Registry, Result, Runtime, Workflow
from workflow_core.nodes import DecisionNode, FormNode, TransformNode

DEFINITIONS = Path(__file__).parent / "definitions"


class Action(str, Enum):
    """What the app can be told to do. A new action needs app code to carry it out."""

    ALLOW = "allow"
    BLOCK = "block"
    REFUSE_SIGNUP = "refuse_signup"
    PROMPT = "prompt"
    RESTRICT = "restrict"
    LOGOUT = "logout"
    LOGOUT_WEB = "logout_web"


class InvalidFacts(ValueError):
    """The facts given don't fit what this version of the rule asks for."""


class ActionNode:
    """Ends a check by naming the action. No built-in node can output a fixed value."""

    async def run(self, context: Context, params: dict[str, Any]) -> Result | NodeError:
        return Result(output={"action": params["action"]})


class RuleSet(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: str
    summary: str
    sources: list[str]
    assumptions: list[str]
    workflow: Workflow

    @property
    def facts(self) -> frozenset[str]:
        """What the app has to know about an account to apply this version."""
        return frozenset(
            name
            for node in self.workflow.nodes.values()
            if node.type == "form"
            for name in node.params["fields"]
        )

    @model_validator(mode="after")
    def _names_exist(self) -> RuleSet:
        # A decision on a misspelt fact would quietly come out false, so catch it here.
        for node_id, node in self.workflow.nodes.items():
            if node.type == "decision" and node.params.get("key") not in self.facts:
                raise ValueError(f"{node_id}: '{node.params.get('key')}' is not a declared fact")
            if node.type == "action":
                Action(node.params.get("action"))
        return self


def load_rules(version: str) -> RuleSet:
    path = DEFINITIONS / f"{version}.json"
    return RuleSet.model_validate_json(path.read_text(encoding="utf-8"))


def build_registry() -> Registry:
    registry = Registry()
    registry.register("form")(FormNode)
    registry.register("transform")(TransformNode)
    registry.register("decision")(DecisionNode)
    registry.register("action")(ActionNode)
    return registry


async def decide(rules: RuleSet, facts: dict[str, Any]) -> Action:  # Any: facts vary by version
    context = await Runtime(rules.workflow, build_registry()).execute("check", {"input": facts})
    if context.status == ExecutionStatus.FAILED and context.error:
        if context.error.code == "VALIDATION_ERROR":
            raise InvalidFacts(context.error.details)
        raise RuntimeError(context.error.message)
    return Action(context.data["action"])
