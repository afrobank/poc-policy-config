# Team review policies

Each file here says how pull requests in one team's repositories can be
approved, in addition to "a member of the owning team approves". The files
are merged into [`policy.yml`](../policy.yml), which policy-bot reads for
every repository. See [docs/policy-review.md](../docs/policy-review.md) for
how it works.

| File | Owner | Purpose |
|---|---|---|
| `_global.yml` | ITOps | policy-bot defaults for every repository |
| `_render.yml` | ITOps | settings for the render step: agents allowlist, protected files, unowned reviewers |
| `<team>.yml` | that team | the team's extra approval rules (review agents) |

## Add or change your team's policy

1. Create `policies/<team-slug>.yml`, named after your GitHub team
   (for example `infra-core-squad.yml`).
2. Write plain [policy-bot rules](https://github.com/palantir/policy-bot#policyyml-specification).
   List only the extra ways to approve. Do not list repositories or add a
   human rule: both are added for you.

   ```yaml
   policy:
     approval:
       - or:
         - reviewer agent

   approval_rules:
     - name: reviewer agent
       requires:
         count: 1
         users: ["infra-core-pr-reviewer[bot]"]
   ```

   To skip the agent on some repositories (they then need a human):

   ```yaml
   approval_rules:
     - name: reviewer agent
       if:
         repository:
           not_matches: ["^team-telnyx/my-prod-deploy-repo$"]
       requires:
         count: 1
         users: ["infra-core-pr-reviewer[bot]"]
   ```

   To require two agents together, use `and`:

   ```yaml
   policy:
     approval:
       - and:
         - code agent
         - security agent
   ```

3. Add a CODEOWNERS line for your file in `.github/CODEOWNERS`.
4. Run `python3 tools/policy/render_policy.py` and commit `policy.yml`.
5. Open a pull request. CI lints the files and tests the result with policy-bot.

## What the lint rejects

- `count: 0` (auto-approval)
- users that are not in `agent_allowlist` in `_render.yml`; humans approve
  through teams
- machine teams (for example `bots`) as approvers
- `approval_defaults`, `disapproval` or rule `options` (these are global)
- `custom_property_*` predicates or conditions (the render step sets the
  repository scope)
- rule names that the approval tree references but does not define
- a file name that is not an owning team in `mappings/teams.json`
