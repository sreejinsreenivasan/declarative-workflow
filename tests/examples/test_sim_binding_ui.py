import json
import shutil
from pathlib import Path

import httpx
import pytest
from sim_binding.app import create_app
from sim_binding.rules import DEFINITIONS, explain, load_rules

ACCOUNT = {
    "surface": "phone",
    "sim_present": "false",
    "creating_account": "false",
    "failed_checks": "1",
    "web_session_hours": "0",
    "web_risk_flagged": "false",
}


@pytest.fixture
def definitions(tmp_path: Path) -> Path:
    return Path(shutil.copytree(DEFINITIONS, tmp_path / "definitions"))


@pytest.fixture
async def client(definitions: Path):
    transport = httpx.ASGITransport(app=create_app(definitions))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", follow_redirects=True
    ) as client:
        yield client


async def submit(client: httpx.AsyncClient, **changes: str) -> str:
    page = (await client.get("/")).text
    path = page.split('action="')[1].split('"')[0]
    response = await client.post(path, data={**ACCOUNT, **changes})
    assert response.status_code == 200
    return response.text


def actions(page: str) -> list[str]:
    return [part.split('"')[0] for part in page.split('data-action="')[1:]]


async def test_first_page_asks_and_gives_no_answer(client: httpx.AsyncClient):
    page = (await client.get("/")).text
    assert "Check this account" in page
    assert actions(page) == []


async def test_submit_shows_the_answer_of_every_version(client: httpx.AsyncClient):
    assert actions(await submit(client)) == ["block", "block", "prompt"]


async def test_web_session_of_eight_hours(client: httpx.AsyncClient):
    page = await submit(client, surface="web", web_session_hours="8")
    assert actions(page) == ["logout_web", "allow", "allow"]


async def test_same_page_can_check_a_second_account(client: httpx.AsyncClient):
    path = (await client.get("/")).text.split('action="')[1].split('"')[0]
    await client.post(path, data=ACCOUNT)
    second = await client.post(path, data={**ACCOUNT, "sim_present": "true"})
    assert actions(second.text) == ["allow", "allow", "allow"]


async def test_invalid_number_shows_an_error_and_no_answer(client: httpx.AsyncClient):
    page = await submit(client, failed_checks="-1")
    assert "Enter a whole number, 0 or more." in page
    assert actions(page) == []


async def test_edited_definition_applies_without_a_restart(
    client: httpx.AsyncClient, definitions: Path
):
    assert actions(await submit(client, failed_checks="5"))[-1] == "restrict"

    path = definitions / "2026-12-12.json"
    raw = json.loads(path.read_text())
    raw["workflow"]["nodes"]["in_prompt_phase"]["params"]["value"] = 5
    path.write_text(json.dumps(raw))

    page = await submit(client, failed_checks="5")
    assert actions(page)[-1] == "prompt"
    assert "failed checks ≤ 5" in page


async def test_explain_lists_each_decision_taken():
    facts = {"surface": "phone", "sim_present": True, "web_session_hours": 0}
    decision = await explain(load_rules("2025-11-28"), facts)
    assert [(s.question, s.answer) for s in decision.steps] == [
        ("surface = web", False),
        ("sim present = yes", True),
    ]


async def test_error_in_a_question_the_page_would_hide_is_still_shown(client: httpx.AsyncClient):
    page = await submit(client, sim_present="true", failed_checks="")
    assert '<div class="field ">\n  <label for="failed_checks">' in page
    assert "Enter a whole number, 0 or more." in page
