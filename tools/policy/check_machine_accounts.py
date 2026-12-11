#!/usr/bin/env python3
"""Check that no machine account can approve as a human.

policy-bot's human review rules accept any member of the owning team. It
cannot exclude individual users, so a machine account inside an owning team
(or the unowned reviewers team) would count as a human approval.

Machine accounts are `machine_users` plus every member of `machine_teams`
(policies/_render.yml). This script lists the members of every team that can approve in
the committed policy.yml and fails if any of them is a machine account.

Needs a token that can read organisation team membership:
  GH_TOKEN=... python3 tools/policy/check_machine_accounts.py
"""
import subprocess
import sys
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]


def members(org, team):
    """Logins of a team's members (including child teams), or None if not found."""
    result = subprocess.run(
        ["gh", "api", "--paginate", f"orgs/{org}/teams/{team}/members", "--jq", ".[].login"],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        if "404" in result.stderr or "Not Found" in result.stderr:
            return None
        raise RuntimeError(f"listing {team}: {result.stderr.strip()}")
    return set(result.stdout.split())


def main():
    settings = yaml.safe_load((ROOT / "policies/_render.yml").read_text())
    org = settings["org"]
    machine = set(settings.get("machine_users") or [])
    problems = []
    for team in settings.get("machine_teams") or []:
        found = members(org, team)
        if found is None:
            problems.append(f"{team}: machine team not found, so its members cannot be checked")
            continue
        machine |= found

    # Every team that can approve in the committed policy.yml (what policy-bot
    # reads): human review rules, the unowned reviewers team and any team a
    # team file names. Freshness is checked separately (render_policy --check).
    policy = yaml.safe_load((ROOT / "policy.yml").read_text())
    teams = sorted({
        slug.split("/", 1)[1]
        for rule in policy["approval_rules"]
        for slug in rule["requires"].get("teams") or []
    })
    for team in teams:
        found = members(org, team)
        if found is None:
            problems.append(f"{team}: team not found")
            continue
        for login in sorted(found & machine):
            problems.append(f"{team}: machine account {login} would count as a human approval")

    print(f"checked {len(teams)} teams against {len(machine)} machine accounts")
    for problem in problems:
        print(f"  - {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
