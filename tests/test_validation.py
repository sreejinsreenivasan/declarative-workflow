"""A workflow definition is checked against the registry before it goes live."""

from __future__ import annotations

from typing import Any

import jinja2
import pytest

from workflow_core import Context, Node, NodeError, Registry, Result, Workflow
from workflow_core.nodes import (
    DecisionNode,
    FormNode,
    HTTPNode,
    PersistNode,
    ResponseNode,
    TransformNode,
    UINode,
)
from workflow_core.validation import InvalidWorkflow, NodeParams, check_workflow, ensure_valid

ROUTES: dict[str, dict[str, str | None]] = {
    "decision": {"true": None, "false": None},
    "ui": {"render": None, "error": None, "submitted": None},
}


class _Repo:
    async def get(self, key: str) -> dict[str, Any] | None:
        return None

    async def set(self, key: str, value: dict[str, Any]) -> None: ...

    async def delete(self, key: str) -> None: ...


@pytest.fixture
def registry() -> Registry:
    registry = Registry()
    registry.register("form")(FormNode)
    registry.register("decision")(DecisionNode)
    registry.register("http")(HTTPNode)
    registry.register("transform")(TransformNode)
    registry.register("response")(ResponseNode)
    registry.register("persist")(lambda: PersistNode(_Repo()))
    registry.register("ui")(lambda: UINode(jinja2.Environment()))
    return registry


def one_step(
    type_: str,
    params: dict[str, Any],
    transitions: dict[str, str | None] | None = None,
) -> Workflow:
    routes = ROUTES.get(type_, {"success": None}) if transitions is None else transitions
    return Workflow(
        id="w", start="s", nodes={"s": Node(type=type_, params=params, transitions=routes)}
    )


def field(**rules: Any) -> dict[str, Any]:
    return {"fields": {"age": rules}}


@pytest.mark.parametrize(
    ("type_", "params"),
    [
        ("form", field(type="int", required=True, min=18, max=150)),
        ("form", {"source": "body", **field(type="str", min_length=1, max_length=9, enum=["a"])}),
        ("form", field(type="float", min=0.5)),
        ("decision", {"key": "score", "operator": "gte", "value": 700}),
        ("decision", {"key": "status", "value": "approved"}),
        ("decision", {"key": "role", "operator": "in", "value": ["admin"]}),
        ("decision", {"key": "user", "operator": "exists"}),
        ("http", {"url": "https://x.test", "method": "post", "headers": {"A": "b"}}),
        ("transform", {"mapping": {"a": "b.c"}}),
        ("persist", {"operation": "read", "key": "user:42", "output_key": "user"}),
        ("response", {"status": 201, "include": ["validated"]}),
        ("response", {}),
        ("ui", {"template": "a.html", **field(type="int", label="Age")}),
    ],
)
def test_check_workflow_with_valid_step_reports_nothing(
    registry: Registry, type_: str, params: dict[str, Any]
) -> None:
    assert check_workflow(one_step(type_, params), registry) == []


@pytest.mark.parametrize(
    ("type_", "params", "where"),
    [
        ("form", field(type="int", mim=18), "fields.age.mim"),
        ("form", field(type="integer"), "fields.age.type"),
        ("form", field(type="int", min="18"), "fields.age.min"),
        ("form", field(type="str", min=18), "fields.age"),
        ("form", field(type="int", max_length=3), "fields.age"),
        ("form", field(type="int", min=9, max=1), "fields.age"),
        ("form", field(type="str", label="Age"), "fields.age.label"),
        ("form", {}, "fields"),
        ("decision", {"key": "a", "operater": "gt", "value": 1}, "operater"),
        ("decision", {"key": "a", "operator": "gtt", "value": 1}, "operator"),
        ("decision", {"key": "a", "operator": "gt"}, ""),
        ("decision", {"key": "a", "operator": "in", "value": "admin"}, ""),
        ("decision", {"value": 1}, "key"),
        ("decision", {"key": "kyc.score", "value": 1}, "key"),
        ("http", {"method": "POST"}, "url"),
        ("http", {"url": "https://x.test", "method": "FETCH"}, "method"),
        ("http", {"url": "https://x.test", "timeout": 5}, "timeout"),
        ("transform", {"mapping": {}}, "mapping"),
        ("persist", {"operation": "upsert", "key": "k"}, "operation"),
        ("persist", {"operation": "write"}, "key"),
        ("response", {"status": "201"}, "status"),
        ("response", {"status": 9000}, "status"),
        ("ui", field(type="int"), "template"),
    ],
)
def test_check_workflow_with_bad_setting_names_step_and_setting(
    registry: Registry, type_: str, params: dict[str, Any], where: str
) -> None:
    issues = check_workflow(one_step(type_, params), registry)
    assert [(i.node, i.setting) for i in issues] == [("s", where)]
    assert issues[0].message


def test_check_workflow_with_unregistered_type_reports_it(registry: Registry) -> None:
    [issue] = check_workflow(one_step("decison", {}), registry)
    assert issue.node == "s"
    assert "decison" in issue.message


def test_check_workflow_with_missing_route_reports_it(registry: Registry) -> None:
    params = {"key": "a", "value": 1}
    [issue] = check_workflow(one_step("decision", params, {"false": None}), registry)
    assert issue.setting == "transitions.true"


def test_check_workflow_with_misspelt_route_reports_it(registry: Registry) -> None:
    routes: dict[str, str | None] = {"success": None, "failur": None}
    [issue] = check_workflow(one_step("response", {}, routes), registry)
    assert issue.setting == "transitions.failur"


def test_check_workflow_with_page_without_fields_needs_only_render(registry: Registry) -> None:
    assert check_workflow(one_step("ui", {"template": "a"}, {"render": None}), registry) == []


def test_check_workflow_with_page_with_fields_needs_submit_routes(registry: Registry) -> None:
    params = {"template": "a", **field(type="int")}
    issues = check_workflow(one_step("ui", params, {"render": None}), registry)
    assert [i.setting for i in issues] == ["transitions.error", "transitions.submitted"]


def test_check_workflow_with_custom_node_params_model_uses_it(registry: Registry) -> None:
    class NotifyParams(NodeParams):
        channel: str

    @registry.register("notify")
    class Notify:
        params_model = NotifyParams

        async def run(self, context: Context, params: dict[str, Any]) -> Result | NodeError:
            return Result()

    [issue] = check_workflow(one_step("notify", {"channel": "sms", "chanel": "x"}), registry)
    assert (issue.setting, issue.message) == ("chanel", "unknown setting")


def test_check_workflow_allows_failure_route(registry: Registry) -> None:
    routes: dict[str, str | None] = {"success": None, "failure": None}
    assert check_workflow(one_step("response", {}, routes), registry) == []


def test_check_workflow_reports_every_problem_at_once(registry: Registry) -> None:
    workflow = Workflow(
        id="w",
        start="a",
        nodes={
            "a": Node(type="form", params=field(type="int", mim=18), transitions={"success": "b"}),
            "b": Node(type="response", params={"status": 9000}, transitions={}),
        },
    )
    found = {(i.node, i.setting) for i in check_workflow(workflow, registry)}
    assert found == {("a", "fields.age.mim"), ("b", "status"), ("b", "transitions.success")}


def test_check_workflow_with_node_that_cannot_be_built_reports_it() -> None:
    registry = Registry()
    registry.register("persist")(PersistNode(_Repo()))  # type: ignore[arg-type]
    [issue] = check_workflow(one_step("persist", {"key": "k"}), registry)
    assert "could not be created" in issue.message


def test_check_workflow_leaves_custom_node_without_declarations_alone(registry: Registry) -> None:
    @registry.register("custom")
    class Custom:
        async def run(self, context: Context, params: dict[str, Any]) -> Result | NodeError:
            return Result(transition="anything")

    assert check_workflow(one_step("custom", {"x": 1}, {"anything": None}), registry) == []


def test_ensure_valid_with_bad_workflow_raises_listing_issues(registry: Registry) -> None:
    with pytest.raises(InvalidWorkflow, match=r"s: fields\.age\.mim") as exc:
        ensure_valid(one_step("form", field(type="int", mim=18)), registry)
    assert exc.value.issues[0].setting == "fields.age.mim"


def test_ensure_valid_with_good_workflow_returns_none(registry: Registry) -> None:
    ensure_valid(one_step("response", {"status": 200}), registry)
