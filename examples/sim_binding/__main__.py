"""Run the same accounts through each version of the rule: python examples/sim_binding"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from sim_binding.rules import DEFINITIONS, decide, load_rules  # noqa: E402

NO_CONCERNS = {
    "sim_present": True,
    "web_session_hours": 0,
    "web_risk_flagged": False,
    "creating_account": False,
    "failed_checks": 0,
}
ACCOUNTS = {
    "phone, SIM present": {"surface": "phone"},
    "phone, SIM missing, 1st failed check": {
        "surface": "phone", "sim_present": False, "failed_checks": 1
    },
    "phone, SIM missing, 11th failed check": {
        "surface": "phone", "sim_present": False, "failed_checks": 11
    },
    "sign-up, SIM missing": {"surface": "phone", "sim_present": False, "creating_account": True},
    "web, linked 8 hours, no risk": {"surface": "web", "web_session_hours": 8},
    "web, linked 1 hour, risky": {
        "surface": "web", "web_session_hours": 1, "web_risk_flagged": True
    },
}


async def main() -> None:
    versions = [load_rules(path.stem) for path in sorted(DEFINITIONS.glob("*.json"))]
    print(f"{'':40}" + "".join(f"{rules.version:16}" for rules in versions))
    for label, account in ACCOUNTS.items():
        actions = [await decide(rules, {**NO_CONCERNS, **account}) for rules in versions]
        print(f"{label:40}" + "".join(f"{action.value:16}" for action in actions))

    print()
    for before, after in zip(versions, versions[1:]):
        new = ", ".join(sorted(after.facts - before.facts))
        print(f"{before.version} to {after.version}: the app must also supply {new}")


if __name__ == "__main__":
    asyncio.run(main())
