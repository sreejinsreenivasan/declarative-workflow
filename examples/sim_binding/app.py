"""Web page for the SIM-binding example.

Run:
    poetry install --extras fastapi
    poetry run uvicorn --app-dir examples sim_binding.app:app

Then open http://localhost:8000. The page is itself a workflow: the ``account`` step shows
the form, ``check`` runs the submitted account through every version of the rule, and the
result is shown back on the ``account`` step.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import jinja2
from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from sim_binding.rules import DEFINITIONS, explain, load_rules
from workflow_core import (
    Context,
    InMemoryStore,
    Node,
    NodeError,
    Registry,
    Result,
    Runtime,
    Workflow,
)
from workflow_core.adapters.fastapi import ui_router
from workflow_core.nodes import UINode

TEMPLATES = Path(__file__).parent / "templates"

PAGE = Workflow(
    id="sim_binding_page",
    start="account",
    nodes={
        "account": Node(
            type="ui",
            params={
                "template": "page.html",
                "fields": {
                    "surface": {"type": "str", "enum": ["phone", "web"]},
                    "sim_present": {"type": "bool"},
                    "creating_account": {"type": "bool"},
                    "failed_checks": {"type": "int", "min": 0},
                    "web_session_hours": {"type": "int", "min": 0},
                    "web_risk_flagged": {"type": "bool"},
                },
            },
            transitions={"render": None, "error": None, "submitted": "check"},
        ),
        "check": Node(type="check_rules", transitions={"success": "account"}),
    },
)


class CheckRulesNode:
    """Runs the submitted account through every version of the rule."""

    def __init__(self, definitions: Path) -> None:
        self._definitions = definitions

    async def run(self, context: Context, params: dict[str, Any]) -> Result | NodeError:
        # Read on every check, so an edited definition applies without a restart.
        versions = [
            load_rules(path.stem, self._definitions)
            for path in sorted(self._definitions.glob("*.json"))
        ]
        answers = [
            {
                "version": rules.version,
                "summary": rules.summary,
                "assumptions": rules.assumptions,
                **(await explain(rules, context.data["validated"])).model_dump(mode="json"),
            }
            for rules in versions
        ]
        # Back to GET, so the page step shows the result instead of submitting again.
        return Result(output={"answers": answers, "request": {"method": "GET"}})


def create_app(definitions: Path = DEFINITIONS) -> FastAPI:
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(TEMPLATES), autoescape=True)
    registry = Registry()
    registry.register("ui")(lambda: UINode(env))
    registry.register("check_rules")(lambda: CheckRulesNode(definitions))
    runtime = Runtime(PAGE, registry, store=InMemoryStore())

    app = FastAPI(title="SIM-binding rule")

    @app.get("/")
    async def home() -> RedirectResponse:
        return RedirectResponse("/new")

    app.include_router(ui_router(runtime))
    return app


app = create_app()
