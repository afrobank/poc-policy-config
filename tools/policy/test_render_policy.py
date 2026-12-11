"""Tests for render_policy.py: lint rules and the shape of the rendered policy.

Run: python3 -m unittest discover -s tools/policy -v
Policy behaviour (who can approve what) is tested with policy-bot itself in
tools/policy/validate.
"""
import json
import shutil
import tempfile
import textwrap
import unittest
from pathlib import Path

import yaml

import render_policy

REPO = Path(__file__).resolve().parents[2]


class Sandbox:
    """A temporary copy of the policy sources with a small teams file."""

    def __init__(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "policies").mkdir()
        (self.root / "mappings").mkdir()
        for name in ("_global.yml", "_render.yml", "infra-core-squad.yml"):
            shutil.copy(REPO / "policies" / name, self.root / "policies" / name)
        teams = {"infra.core.squad": "infra-core-squad", "itops": "itops-squad", "bots": "bots"}
        (self.root / "mappings/teams.json").write_text(json.dumps(teams))

    def team_file(self, team, body):
        (self.root / "policies" / f"{team}.yml").write_text(textwrap.dedent(body))

    def render(self):
        return yaml.safe_load(render_policy.render(self.root))

    def cleanup(self):
        shutil.rmtree(self.root)


class RenderTest(unittest.TestCase):
    def setUp(self):
        self.box = Sandbox()

    def tearDown(self):
        self.box.cleanup()

    def rule(self, policy, name):
        return next(r for r in policy["approval_rules"] if r["name"] == name)

    def test_committed_policy_is_current(self):
        rendered = render_policy.render(REPO)
        self.assertEqual((REPO / "policy.yml").read_text(), rendered,
                         "policy.yml is stale: run tools/policy/render_policy.py")

    def test_every_owning_team_gets_a_scoped_human_rule(self):
        policy = self.box.render()
        rule = self.rule(policy, "itops-squad: human review")
        self.assertEqual(rule["requires"], {"count": 1, "teams": ["team-telnyx/itops-squad"]})
        self.assertEqual(rule["if"], {"custom_property_matches_any_of": {"squad": ["^itops\\-squad$"]}})

    def test_machine_teams_get_no_human_rule(self):
        names = [r["name"] for r in self.box.render()["approval_rules"]]
        self.assertNotIn("bots: human review", names)

    def test_unowned_rule_covers_every_unknown_owner(self):
        rule = self.rule(self.box.render(), "unowned: human review")
        self.assertEqual(rule["if"]["custom_property_matches_none_of"]["squad"],
                         ["^infra\\-core\\-squad$", "^itops\\-squad$"])

    def test_team_rules_are_scoped_and_guard_protected_files(self):
        rule = self.rule(self.box.render(), "infra-core-squad: reviewer agent")
        self.assertEqual(rule["if"]["custom_property_matches_any_of"], {"squad": ["^infra\\-core\\-squad$"]})
        self.assertIn("meta-dev.yml", rule["requires"]["conditions"]["no_changed_files"]["globs"])
        self.assertEqual(list(rule), ["name", "if", "requires"])

    def test_team_narrowing_is_kept_next_to_the_scope(self):
        self.box.team_file("itops-squad", """
            policy:
              approval: [agent]
            approval_rules:
              - name: agent
                if:
                  repository:
                    not_matches: ["^team-telnyx/prod-repo$"]
                requires: {count: 1, users: ["infra-core-pr-reviewer[bot]"]}
        """)
        rule = self.rule(self.box.render(), "itops-squad: agent")
        self.assertEqual(set(rule["if"]), {"repository", "custom_property_matches_any_of"})

    def test_all_alternatives_are_one_or(self):
        approval = self.box.render()["policy"]["approval"]
        self.assertEqual(len(approval), 1)
        self.assertIn("infra-core-squad: reviewer agent", approval[0]["or"])

    def test_and_tree_is_preserved(self):
        self.box.team_file("itops-squad", """
            policy:
              approval:
                - and: [a, b]
            approval_rules:
              - name: a
                requires: {count: 1, users: ["infra-core-pr-reviewer[bot]"]}
              - name: b
                requires: {count: 1, teams: ["team-telnyx/itops-squad"]}
        """)
        approval = self.box.render()["policy"]["approval"][0]["or"]
        self.assertIn({"and": ["itops-squad: a", "itops-squad: b"]}, approval)

    def test_no_yaml_anchors(self):
        self.assertNotIn("&id", render_policy.render(self.box.root))

    def test_output_is_deterministic(self):
        self.assertEqual(render_policy.render(self.box.root), render_policy.render(self.box.root))


class LintTest(unittest.TestCase):
    def setUp(self):
        self.box = Sandbox()

    def tearDown(self):
        self.box.cleanup()

    def lint(self, body, team="itops-squad"):
        self.box.team_file(team, body)
        with self.assertRaises(render_policy.LintError) as caught:
            render_policy.render(self.box.root)
        return str(caught.exception)

    def test_count_zero(self):
        out = self.lint("""
            policy: {approval: [auto]}
            approval_rules:
              - name: auto
                requires: {count: 0, users: ["infra-core-pr-reviewer[bot]"]}
        """)
        self.assertIn("requires.count must be 1 or more", out)

    def test_unknown_agent_or_machine_user(self):
        out = self.lint("""
            policy: {approval: [x]}
            approval_rules:
              - name: x
                requires: {count: 1, users: [ai-swe-agent]}
        """)
        self.assertIn("'ai-swe-agent' is not an allowed agent", out)

    def test_machine_team(self):
        out = self.lint("""
            policy: {approval: [x]}
            approval_rules:
              - name: x
                requires: {count: 1, teams: [team-telnyx/bots]}
        """)
        self.assertIn("is a machine team", out)

    def test_global_settings_are_rejected(self):
        out = self.lint("""
            approval_defaults: {options: {allow_author: true}}
            policy: {approval: [x], disapproval: {}}
            approval_rules:
              - name: x
                options: {allow_author: true}
                requires: {count: 1, users: ["infra-core-pr-reviewer[bot]"]}
        """)
        self.assertIn("are set globally", out)
        self.assertIn("disapproval is global", out)
        self.assertIn("rule options are global", out)

    def test_scope_cannot_be_overridden(self):
        out = self.lint("""
            policy: {approval: [x]}
            approval_rules:
              - name: x
                if: {custom_property_matches_any_of: {squad: [".*"]}}
                requires:
                  count: 1
                  users: ["infra-core-pr-reviewer[bot]"]
                  conditions: {custom_property_is_null: [squad]}
        """)
        self.assertIn("custom_property_* predicates are set by the render step", out)
        self.assertIn("custom_property_* conditions are set by the render step", out)

    def test_undefined_rule_and_unknown_team(self):
        out = self.lint("""
            policy: {approval: [missing]}
            approval_rules:
              - name: x
                requires: {count: 1, users: ["infra-core-pr-reviewer[bot]"]}
        """, team="not-a-team")
        self.assertIn("undefined rules ['missing']", out)
        self.assertIn("'not-a-team' is not an owning team", out)

    def test_generated_rule_names_are_reserved(self):
        out = self.lint("""
            policy: {approval: [human review]}
            approval_rules:
              - name: human review
                requires: {count: 1, users: ["infra-core-pr-reviewer[bot]"]}
        """)
        self.assertIn("'human review' is reserved", out)

    def test_unowned_team_name_is_reserved(self):
        out = self.lint("""
            policy: {approval: [x]}
            approval_rules:
              - name: x
                requires: {count: 1, users: ["infra-core-pr-reviewer[bot]"]}
        """, team="unowned")
        self.assertIn("'unowned' is reserved", out)

    def test_team_must_be_fully_qualified(self):
        out = self.lint("""
            policy: {approval: [x]}
            approval_rules:
              - name: x
                requires: {count: 1, teams: [itops-squad]}
        """)
        self.assertIn("must be written as 'team-telnyx/<team>'", out)


if __name__ == "__main__":
    unittest.main()
