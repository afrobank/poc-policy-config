# Review policy (policy-bot)

> **Status: not active.** policy-bot does not read `policy.yml` yet. Nothing
> in this directory changes repository access or merge rules today. Design and
> rollout: IADR-7 in the Infra Handbook (`docs/decision_record/architecture/`).

This repository holds the single [policy-bot](https://github.com/palantir/policy-bot)
policy for the organisation. It answers one question for every pull request:
*has the right person, or the right review agent, approved it?*

- Every repository needs approval from someone other than the author (INC-442).
- By default that is **a member of the team that owns the repository**.
- A team can also let **its review agents** approve its own repositories.
- Ownership comes from the same place the ACL sync uses: the `squad` field in
  each repository's `meta-dev.yml`, mapped to a GitHub team.

## How it fits together

```mermaid
flowchart TB
    meta["meta-dev.yml<br/>squad: infra.core.squad"] --> sync[ACL sync]
    sync --> prop["repository custom property<br/>squad = infra-core-squad"]
    teams["policies/&lt;team&gt;.yml<br/>(each team)"] --> render[tools/policy/render_policy.py<br/>merge + lint]
    global["policies/_global.yml<br/>policies/_render.yml<br/>(ITOps)"] --> render
    map[mappings/teams.json] --> render
    render --> policy["policy.yml<br/>(generated)"]
    policy --> pb[policy-bot]
    prop --> pb
    pb --> status["status check on the PR"]
```

## How a pull request is evaluated

`policy.yml` is one OR of rules. policy-bot reads the repository's `squad`
custom property and applies only the rules for that team:

| Rule | Applies when | Approved by |
|---|---|---|
| `<team>: human review` (one per owning team) | `squad` is that team | a member of that team |
| `unowned: human review` | `squad` is unset or not a known team | a member of `unowned_reviewers_team` |
| `<team>: <rule>` (from `policies/<team>.yml`) | `squad` is that team | what the team file says, and only if no protected file changed |

Global defaults apply to every rule: the author's approval never counts, and
only GitHub approving reviews count.

Examples, all tested in `tools/policy/validate/scenarios.yml`:

| Pull request | Who can approve |
|---|---|
| infra-core repository, normal change | `infra-core-pr-reviewer[bot]` or an infra-core-squad member |
| infra-core repository, changes `meta-dev.yml` | an infra-core-squad member only |
| itops repository (no policy file) | an itops-squad member only |
| repository with no `squad` property | a member of the unowned reviewers team |
| any repository, the author approves | nobody: the author's approval does not count |

If no rule applies, policy-bot posts an error status, which blocks the merge.
Missing or stale data therefore means "a human must approve", never "anyone can merge".

## Files

| Path | Edited by | Purpose |
|---|---|---|
| `policies/_global.yml` | ITOps | `approval_defaults` for every repository |
| `policies/_render.yml` | ITOps | render settings: owner property, protected files, unowned reviewers, agent allowlist, machine accounts |
| `policies/<team>.yml` | the team (CODEOWNERS) | the team's extra approval rules |
| `policy.yml` | generated | what policy-bot reads; never edit by hand |
| `tools/policy/render_policy.py` | ITOps | merge and lint |
| `tools/policy/test_render_policy.py` | ITOps | lint and render tests |
| `tools/policy/validate/` | ITOps | evaluates `policy.yml` with policy-bot itself against example pull requests |
| `tools/policy/check_machine_accounts.py` | ITOps | fails if a machine account is in any team that can approve (run from `main` only) |

See [policies/README.md](../policies/README.md) for how a team adds its policy.

## Checks (CI)

The `Review policy` workflow runs on changes to these paths, without credentials:

1. `render_policy.py --check`: lint, and fail if `policy.yml` is not the
   current render.
2. Unit tests for the lint rules and the rendered shape.
3. `go test` in `tools/policy/validate`: parses `policy.yml` with the pinned
   policy-bot version exactly as the server does, then evaluates every
   scenario in `scenarios.yml`.

The `Review policy audit` workflow runs weekly and on manual dispatch, from
`main` only, with an App token limited to reading organisation members:

- `render_policy.py --check`, so a `policy.yml` the daily refresh could not
  re-render (for example, a removed team that still has a policy file) is
  reported.
- `check_machine_accounts.py`. policy-bot cannot exclude individual users from
  a team rule, so a machine account in any team that can approve (generated
  human rules, the unowned reviewers team, teams named in team files) would
  count as a human approval. Machine accounts are `machine_users` plus the members of
`machine_teams` (`bots`). It is report only until the policy is active.

The daily mappings refresh (`refresh-saml-mappings.yml`) re-renders
`policy.yml` so new teams get a human review rule. If that render fails, the
refresh still runs and `policy.yml` is left unchanged; a team missing from
`policy.yml` falls under the unowned rule.

Local run:

```sh
python3 tools/policy/render_policy.py          # write policy.yml
python3 tools/policy/render_policy.py --check
python3 -m unittest discover -s tools/policy -v
(cd tools/policy/validate && go test -count=1 ./...)
```

## Before this is switched on

These are needed before policy-bot reads `policy.yml`. None are part of this
change.

1. **`squad` custom property.** Define an organisation property `squad`
   (string) that only organisation actors can set, and have the ACL sync write
   the resolved team slug to each repository. Repository admins must not be able
   to edit it. Changing the sync scripts re-evaluates every repository once
   (`SYNC_LOGIC_HASH`).
2. **Unowned reviewers team.** Create `engineering-reviewers` (humans only) or
   choose an existing team, and update `_render.yml`.
3. **Machine accounts out of human teams.** `check_machine_accounts.py` must
   pass, then its CI job becomes blocking. On 2026-12-11 it found machine
   accounts in 13 teams (for example `TelnyxIntegrations` in 12 teams,
   `ai-swe-agent` in `ai-swe-squad`).
4. **policy-bot.** Point the server at this repository
   (`shared_repository: itops-svc-github-repo-acl`,
   `shared_policy_path: policy.yml`), name the status check
   `approval-policy` (`status_check_context`; shown as `approval-policy: main`), run it in production, and grant the App
   *Custom properties: read*.
