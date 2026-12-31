# Validation

```python
from workflow_core import check_workflow, ensure_valid
```

Checks a workflow definition against its registry, so a mistake in config is found before the
workflow goes live. The checks are Pydantic models, one per built-in node.

```python
workflow = Workflow.model_validate_json(Path("signup.json").read_text())
ensure_valid(workflow, registry)   # raises InvalidWorkflow
runtime = Runtime(workflow, registry)
```

```
InvalidWorkflow: workflow 'signup' is not valid:
  collect: fields.age.mim: unknown setting
  decide: transitions.true: this outcome has no route
```

`Runtime` does not call it for you. Call it at startup, or in a test that loads each definition.

---

## Functions

| Function | Returns |
|----------|---------|
| `check_workflow(workflow, registry)` | `list[WorkflowIssue]`, with every issue found |
| `ensure_valid(workflow, registry)` | `None`, or raises `InvalidWorkflow` (a `ValueError`) with `.issues` |

A `WorkflowIssue` has `node`, `setting` (a dotted path, empty for the node itself) and `message`.

Each node is created once, as the runtime would, but never run.

---

## What is checked

- The node type is registered and can be created
- Every setting is known, and has the right type and a usable value
- Every outcome the node returns has a route, and no route names an outcome it never returns

`"failure"` may be left without a route: the runtime then ends the run as `FAILED`.

Unknown keys beside `type`, `params` and `transitions` on a `Node` are not reported, because
`Node` drops them when it is built.

---

## Custom nodes

Declare the settings as a `NodeParams` model and set it as `params_model`:

```python
from typing import ClassVar
from workflow_core import NodeParams

class NotifyParams(NodeParams):
    always_routed: ClassVar[frozenset[str]] = frozenset({"sent", "skipped"})

    channel: str

class NotifyNode:
    params_model = NotifyParams

    async def run(self, context, params): ...
```

`always_routed` defaults to `{"success"}`, and `may_be_routed` to `{"failure"}`. A custom node
without `params_model` only has its type checked.
