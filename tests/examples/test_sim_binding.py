import json
from typing import Any

import pytest
from pydantic import ValidationError
from sim_binding.rules import DEFINITIONS, Action, InvalidFacts, RuleSet, decide, load_rules

NOV_2025, APR_2026, DEC_2026 = "2025-11-28", "2026-04-02", "2026-12-12"

PHONE = {"surface": "phone", "sim_present": True}
WEB = {"surface": "web", "sim_present": True}


async def test_all_definitions_load():
    assert sorted(p.stem for p in DEFINITIONS.glob("*.json")) == [NOV_2025, APR_2026, DEC_2026]
    for version in (NOV_2025, APR_2026, DEC_2026):
        assert load_rules(version).version == version


@pytest.mark.parametrize(
    ("facts", "action"),
    [
        (PHONE, Action.ALLOW),
        ({**PHONE, "sim_present": False}, Action.BLOCK),
        ({**WEB, "web_session_hours": 5.9}, Action.ALLOW),
        ({**WEB, "web_session_hours": 6}, Action.LOGOUT_WEB),
    ],
)
async def test_november_2025_rule(facts: dict[str, Any], action: Action):
    assert await decide(load_rules(NOV_2025), {"web_session_hours": 0, **facts}) == action


@pytest.mark.parametrize(
    ("facts", "action"),
    [
        (PHONE, Action.ALLOW),
        ({**PHONE, "sim_present": False}, Action.BLOCK),
        (WEB, Action.ALLOW),
        ({**WEB, "web_risk_flagged": True}, Action.LOGOUT_WEB),
    ],
)
async def test_april_2026_rule(facts: dict[str, Any], action: Action):
    assert await decide(load_rules(APR_2026), {"web_risk_flagged": False, **facts}) == action


@pytest.mark.parametrize(
    ("facts", "action"),
    [
        (PHONE, Action.ALLOW),
        ({**PHONE, "creating_account": True}, Action.ALLOW),
        ({**PHONE, "sim_present": False, "creating_account": True}, Action.REFUSE_SIGNUP),
        ({**PHONE, "sim_present": False, "failed_checks": 3}, Action.PROMPT),
        ({**PHONE, "sim_present": False, "failed_checks": 4}, Action.RESTRICT),
        ({**PHONE, "sim_present": False, "failed_checks": 10}, Action.RESTRICT),
        ({**PHONE, "sim_present": False, "failed_checks": 11}, Action.LOGOUT),
        (WEB, Action.ALLOW),
        ({**WEB, "web_risk_flagged": True}, Action.LOGOUT_WEB),
    ],
)
async def test_december_2026_rule(facts: dict[str, Any], action: Action):
    defaults = {"web_risk_flagged": False, "creating_account": False, "failed_checks": 0}
    assert await decide(load_rules(DEC_2026), {**defaults, **facts}) == action


async def test_dropping_the_six_hour_logout_is_one_changed_route():
    raw = json.loads((DEFINITIONS / f"{NOV_2025}.json").read_text())
    facts = {**WEB, "web_session_hours": 48}
    assert await decide(RuleSet.model_validate(raw), facts) == Action.LOGOUT_WEB

    raw["workflow"]["nodes"]["is_web"]["transitions"]["true"] = "allow"

    assert await decide(RuleSet.model_validate(raw), facts) == Action.ALLOW


def test_later_versions_need_facts_the_app_did_not_collect_before():
    nov, apr, dec = (load_rules(v).facts for v in (NOV_2025, APR_2026, DEC_2026))
    assert apr - nov == {"web_risk_flagged"}
    assert dec - apr == {"creating_account", "failed_checks"}


@pytest.mark.parametrize("facts", [{"surface": "phone"}, {**PHONE, "surface": "watch"}])
async def test_missing_or_unknown_fact_is_rejected_not_blocked(facts: dict[str, Any]):
    with pytest.raises(InvalidFacts):
        await decide(load_rules(NOV_2025), {"web_session_hours": 0, **facts})


async def test_text_from_a_form_is_read_as_its_declared_type():
    facts = {"surface": "phone", "sim_present": "true", "web_session_hours": "0"}
    assert await decide(load_rules(NOV_2025), facts) == Action.ALLOW


@pytest.mark.parametrize(
    ("node", "params", "message"),
    [
        ("sim_in_phone", {"key": "sim_presnt", "value": True}, "sim_presnt"),
        ("block", {"action": "blok"}, "blok"),
    ],
)
def test_misspelt_definition_fails_when_loaded(node: str, params: dict[str, Any], message: str):
    raw = json.loads((DEFINITIONS / f"{NOV_2025}.json").read_text())
    raw["workflow"]["nodes"][node]["params"] = params
    with pytest.raises(ValidationError, match=message):
        RuleSet.model_validate(raw)
