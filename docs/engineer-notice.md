# GitHub Repository Access -- Automated Management

**From:** IT Operations
**Affects:** All engineering teams with repos in `team-telnyx`

---

## What's Changed

### 1. Internal visibility is the new default

All repos in the org (except those explicitly set to private) are now **internal** visibility. This means every org member can **read** any internal repo -- no more requesting access just to clone.

Private repos remain private -- only users/teams with explicit access can see them.

### 2. Write access is managed through code

The org base permission is now set to **"none"**. All org members can still **read** internal repos (that's how internal visibility works), but **write access** requires explicit grants through:

- A correctly configured `meta-dev.yml`, **and/or**
- A local definition file in the [ACL repo](https://github.com/team-telnyx/itops-svc-github-repo-acl)

Currently, every repo has the `all-github` team (all org members) with push access — so the day-to-day experience hasn't changed. Over time, repos will have `all-github` removed as teams scope down access to just who needs it.

### 3. Authoritative enforcement is active

Access that isn't declared in `meta-dev.yml` or a local definition file **will be removed** on the next sync. If your `meta-dev.yml` has stale or incorrect entries, those users/teams won't get access.

Repos with neither `meta-dev.yml` nor a local definition file are skipped -- their access won't be touched until they're configured.

### 4. Access is validated against SSO

Maintainer names in `meta-dev.yml` are validated against SAML/SSO. If a name doesn't match an active employee, access won't be granted. This means:

- People who leave the company automatically lose access on the next sync
- Typos or outdated names won't accidentally grant access to the wrong person
- Outside collaborators can't be added through `meta-dev.yml` -- use the `external-users` section in an definition file instead (see below)

---

## What You Need to Do

### Check your `meta-dev.yml`

Every repo should have a `meta-dev.yml` in its root. The fields that control write access:

```yaml
project:
  squad: "your.squad"                    # Maps to your GitHub team -> gets push (write) access
  primary_maintainer: "yourname"         # Telnyx email prefix -> gets maintain access
  secondary_maintainer: "othername"      # Telnyx email prefix -> gets maintain access
```

**Rules:**

- **`squad`** -- use your squad name as it appears in the org (e.g. `messaging.squad`, `platform.squad`, `itops.squad`). Both dot and dash formats work (`messaging.squad` and `messaging-squad` both resolve).
- **`primary_maintainer` / `secondary_maintainer`** -- must be the **Telnyx email prefix** (the part before `@telnyx.com`):
  - YES: `ryan` (from ryan@telnyx.com)
  - YES: `filippo` (from filippo@telnyx.com)
  - NO: `Ryan O'Brien` (display names don't work)
  - NO: `CodeOnRye` (GitHub usernames don't work)
- **Names must match an active employee.** We validate against SSO -- if someone has left or the name is misspelled, access won't be granted.

### Permission levels from meta-dev.yml

Squad teams defined in `meta-dev.yml` receive **push** (write) access by default. Maintainers (primary and secondary) receive **maintain** access, which includes push plus the ability to manage non-admin repo settings like branch protection and merging.

If your team needs admin access on a specific repo, add it via a per-repo override file (see below).

### Verify your squad mapping

Squad names are automatically mapped to GitHub team slugs. The mapping is refreshed weekly (Mondays) from the org's team list. If your squad isn't resolving, check that the team exists in GitHub or reach out in **#help-itops**.

---

## How Syncing Works

### Automatic triggers

| Trigger | When | Scope |
|---------|------|-------|
| **Push to ACL repo** | definition file or config changed | Only the affected repos (max 50 per push) |
| **Global config change** | config.yml updated | Full org sync |
| **Repo dispatch** | Your repo's `meta-dev.yml` updated | Your repo only (requires trigger workflow) |
| **Weekly sweep** | Sunday 22:00 CET | All repos (drift detection + enforcement) |
| **Mapping refresh** | Sunday 21:00 CET | Updates user + team mappings from SSO/GitHub (1hr before sweep) |

### What determines your repo's access

For each repo, access comes from these sources (merged, highest permission wins):

1. **`meta-dev.yml`** in your repo -- squad team + named maintainers (admin)
2. **Org-wide defaults** -- baseline for CI bots, service accounts:
   - `repos/_default.yml` -- applied to ALL repos
   - `repos/_default-internal.yml` -- applied to internal repos only
   - `repos/_default-private.yml` -- applied to private repos only
3. **Per-repo definitions** (`repos/<your-repo>.yml` in ACL repo) -- explicit team/user grants

Anything not declared in the above sources is **removed**.

Public repos are excluded from sync entirely.

---

## Requesting Additional Access

### For a team or individual

If you need access beyond what `meta-dev.yml` provides, open a PR on [`itops-svc-github-repo-acl`](https://github.com/team-telnyx/itops-svc-github-repo-acl).

Create or edit `repos/<repo-name>.yml`:

```yaml
teams:
  admin:
    - your-team-slug
  push:
    - another-team-slug
users:
  admin:
    - github-username
  push:
    - another-github-username
```

Permission levels (highest to lowest): `admin` / `maintain` / `push` / `triage` / `pull`

### For external collaborators

Outside collaborators (non-org members) can't be added through `meta-dev.yml`. Use the `external-users` section in a per-repo definition file:

```yaml
# repos/<repo-name>.yml
external-users:
  push:
    - contractor-github-username
  maintain:
    - partner-github-username
```

Use their **GitHub username** directly (no SAML mapping needed). They are added as [outside collaborators](https://docs.github.com/en/organizations/managing-user-access-to-your-organizations-repositories/managing-outside-collaborators). Open a PR on [`itops-svc-github-repo-acl`](https://github.com/team-telnyx/itops-svc-github-repo-acl) to add them.

**Note:** Do NOT use the `users:` section for external people — that section resolves through SAML and will fail for non-org members.

### For bot/service accounts

Bot accounts that are org members and in SSO work automatically via `meta-dev.yml`. For bots that need org-wide access, add them to `repos/_default.yml` via PR.

---

## Triggering a Sync for Your Repo

### Option 1: Add the trigger workflow (recommended)

Copy [this workflow](https://github.com/team-telnyx/itops-svc-github-repo-acl/blob/main/examples/trigger-acl-sync.yml) into your repo at `.github/workflows/trigger-acl-sync.yml`.

It fires automatically when you update `meta-dev.yml`, syncing your repo's access within minutes.

### Option 2: Manual trigger

Go to the [Sync Repo ACLs workflow](https://github.com/team-telnyx/itops-svc-github-repo-acl/actions/workflows/sync.yml) -> **Run workflow**:

- **repo:** Your repo name (e.g. `my-service`)
- **dry_run:** Check first to preview, uncheck to apply

### Option 3: Wait

The weekly sweep on Sunday catches everything.

---

## FAQ

**My repo doesn't have a `meta-dev.yml` -- what happens?**
If your repo has no `meta-dev.yml` and no local definition file, it is **skipped** -- existing access won't be touched. However, you should add a `meta-dev.yml` to ensure your team's access is properly managed and survives future changes.

**I updated `meta-dev.yml` but nothing changed.**
- Verify your squad name maps to a real GitHub team (check `mappings/teams.json`)
- Verify maintainer names are Telnyx email prefixes (not display names or GitHub usernames)
- Check the health report at the end of sync runs for resolution errors
- Trigger a manual sync or wait for the weekly sweep

**Someone left but still has access.**
Their SAML identity gets removed when they leave. The Monday mapping refresh drops them from `users.json`, and the next sync removes their repo access. If urgent, trigger a manual mapping refresh + sync.

**Can I still manage access through GitHub's UI?**
You can, but any access not declared in `meta-dev.yml` or an definition file will be **removed** on the next sync. Manage access through code.

**What about `GITHUB_TOKEN` in CI workflows?**
Not affected. `GITHUB_TOKEN` permissions are controlled by the org's workflow permission setting, which is independent of repo collaborator permissions. Your CI pipelines will continue to work.

**What about public repos?**
Public repos are excluded from sync entirely. Their access is managed separately.

**What if my repo needs everyone to have write access (like before)?**
Most repos currently have the `all-github` team with push access from the initial migration. If your repo's entry was removed and you need org-wide write access back, open a PR on [`itops-svc-github-repo-acl`](https://github.com/team-telnyx/itops-svc-github-repo-acl) adding the `all-telnyx` team (preferred over `all-github` for new entries):

```yaml
# repos/<your-repo>.yml
teams:
  push:
    - all-telnyx
```

**What permission level do meta-dev.yml entries get?**
Squad teams receive **push** (write) access. Maintainers receive **maintain** access (push + manage non-admin settings like branch protection). If you need admin, add it via a per-repo override file (`repos/<repo-name>.yml`).

**What if I need a contractor/external person to have access?**
Use the `external-users` section in a per-repo definition file (`repos/<repo-name>.yml`) via PR. Use their GitHub username directly. Do NOT use the `users:` section — that requires SAML and won't work for non-org members.

---

## Questions?

Reach out in **#help-itops** on Slack or contact IT Operations directly.
