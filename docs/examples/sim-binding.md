# Example: SIM Binding

India's SIM-binding rule for messaging apps changed more than once between November 2025 and December 2026. This example keeps three versions of it, each as a JSON workflow definition, and runs the same accounts through all three.

It is an illustration, not legal advice. Each definition lists its sources, and its assumptions where the published text is silent.

```bash
poetry run python examples/sim_binding
```

| Account | 2025-11-28 | 2026-04-02 | 2026-12-12 |
|---------|------------|------------|------------|
| Phone, SIM present | allow | allow | allow |
| Phone, SIM missing, 1st failed check | block | block | prompt |
| Phone, SIM missing, 11th failed check | block | block | logout |
| Sign-up, SIM missing | block | block | refuse_signup |
| Web, linked 8 hours, no risk | logout_web | allow | allow |
| Web, linked 1 hour, risky | allow | logout_web | logout_web |

The number of failed checks in each phase is a placeholder. The government release sets none.

---

## The web page

```bash
poetry install --extras fastapi
poetry run uvicorn --app-dir examples sim_binding.app:app
```

Open <http://localhost:8000>, describe an account, and the page shows what each version does and which decisions led there. The page is itself a workflow, built from the `ui` node and `ui_router`.

It reads the definitions on every check. Change `value` under `in_prompt_phase` in `2026-12-12.json`, submit again, and the answer changes without a restart.

---

## What changes in config alone

Dropping the six-hour web logout is one changed route in the November 2025 definition:

```diff
 "is_web": {
   "type": "decision",
   "params": {"key": "surface", "operator": "eq", "value": "web"},
-  "transitions": {"true": "web_session_expired", "false": "sim_in_phone"}
+  "transitions": {"true": "allow", "false": "sim_in_phone"}
 }
```

Limits, order of steps and which action follows which case all change the same way.

## What still needs code

- **New facts.** The April 2026 version asks whether a web session is risky. The December 2026 version asks whether the account is new and how many checks have failed. The app has to collect these before a definition can use them.
- **New actions.** A definition can choose `prompt` or `restrict`, but the app has to know how to carry them out. They are listed in the `Action` enum in `rules.py`.

---

## Files

| File | Role |
|------|------|
| `examples/sim_binding/definitions/*.json` | One published version of the rule per file |
| `examples/sim_binding/rules.py` | Loads a version, checks it, and returns the action for an account |
| `examples/sim_binding/app.py`, `templates/page.html` | The web page |
| `tests/examples/test_sim_binding_ui.py` | The page, from form to result |
| `tests/examples/test_sim_binding.py` | Expected action for each case in each version |

`rules.py` adds one custom node, `action`, because no built-in node can output a fixed value.
