# Sync Workflow Refactor Plan

## Current State

**1,664 lines of inline bash** inside a single GitHub Actions workflow step. Everything — config parsing, API helpers, state management, repo listing, GraphQL batching, YAML parsing, permission diffing, health reporting, state persistence — is in one monolithic `run: |` block.

### What It Does (functional summary)

1. **Parse config** — reads `config.yml` for mode (union/authoritative), default permissions, org name, skip flags, service accounts
2. **API helpers** — `gh_api()` and `gh_api_write()` with rate-limit detection, sleep-and-retry
3. **State management** — loads `state/last-sync.json` from repo (via GitHub Contents API), tracks per-repo hashes to skip unchanged repos
4. **Load mappings** — `mappings/users.json` (Okta→GitHub username), `mappings/teams.json` (squad name→team slug)
5. **Determine targets** — based on trigger type:
   - `workflow_dispatch` with repo → single repo
   - `repository_dispatch` → single repo from payload
   - `push` → detect changed files, targeted sync or full org
   - `schedule` → weekly full org sweep
6. **Build repo list** — for full syncs: REST paginated listing of all org repos (2700+), filtered by visibility (skip public/private)
7. **Optimization layers** — pushed_at timestamp skip, input-hash skip, desired-state hash skip (3 layers of caching to avoid redundant API calls)
8. **GraphQL batch prefetch** — batch-fetch `meta-dev.yml` content for up to 2700+ repos via GraphQL (50 per batch)
9. **Per-repo sync loop** — for each repo:
   - Check meta-dev.yml (from cache or REST fallback)
   - Compute input hash, compare to state
   - Parse `meta-dev.yml` for squad, primary/secondary maintainer (grep+sed, no YAML parser)
   - Resolve squad→team via `mappings/teams.json`
   - Resolve maintainer→GitHub user via `mappings/users.json`
   - Apply defaults from `_default.yml` + `_default-{visibility}.yml` (hand-rolled YAML parser)
   - Apply per-repo overrides from `repos/{name}.yml` (same hand-rolled parser)
   - Compute desired-state hash, compare to state cache
   - Fetch current permissions (teams + collaborators, paginated)
   - Diff desired vs current → apply changes (PUT/DELETE)
   - In authoritative mode: remove undeclared teams/users
   - Handle edge cases: renamed repos, deleted repos, service accounts with SSO issues, external collaborators
10. **Health report** — generate markdown report of issues (missing meta-dev, unmapped squads, etc.)
11. **State persistence** — merge state updates, commit to repo (direct push or PR fallback)

### Core Problems

| Problem | Impact |
|---------|--------|
| **`set -euo pipefail` landmines** | Any unguarded grep/jq/cat in a pipeline silently kills the script. We've fixed 3 instances, likely more lurking. |
| **No YAML parser** | meta-dev.yml and repo override files are parsed with grep+sed+awk. Fragile, can't handle multi-line values, comments in wrong places, etc. |
| **Giant blast radius** | A bug anywhere kills the entire sync for all 2700+ repos. No partial progress saved. |
| **No tests** | Can't validate changes without running against production. |
| **GraphQL alias collisions** | 3 known repo name pairs produce duplicate aliases (e.g., `api-gateway` / `api_gateway`). Will cause batch errors. |
| **Duplicated YAML parsing** | The `_default.yml` parser and `repos/*.yml` parser are nearly identical blocks (~40 lines each). |
| **Duplicated rate-limit logic** | `gh_api`, `gh_api_write`, and the GraphQL section each have their own rate-limit handling. |
| **No error recovery** | If the script dies mid-sync, no state is saved. The next run starts from scratch. |
| **Monolithic step** | GHA logs show everything as one step — no way to see which phase is slow or failing. |

## Proposed Architecture

### Split into standalone script + workflow shell

```
.github/workflows/sync.yml     ← thin workflow: checkout, install deps, call script
scripts/sync.sh                 ← main orchestrator (200-300 lines)
scripts/lib/
  api.sh                        ← gh_api, gh_api_write, rate-limit handling
  config.sh                     ← parse config.yml, load mappings
  state.sh                      ← load/save state cache
  targets.sh                    ← determine target repos (push/dispatch/schedule/full)
  graphql.sh                    ← batch-prefetch meta-dev.yml
  repo_sync.sh                  ← per-repo sync logic (the main loop body)
  permissions.sh                ← parse desired state from meta-dev/defaults/overrides
  report.sh                     ← health report generation
```

### Key Changes

#### 1. Drop `set -e`, use explicit error handling
- Replace `set -euo pipefail` with `set -uo pipefail` (keep `-u` for unset var safety)
- Add explicit `|| { echo "error..."; exit 1; }` where failures should be fatal
- Non-fatal operations (grep for headers, jq on optional fields) just work without `|| true` hacks

#### 2. Use `yq` for YAML parsing
- GitHub runners have `yq` available (or install via `pip`/binary)
- Replaces all grep+sed+awk YAML parsing with proper structured access
- Example: `yq '.squad' meta-dev.yml` instead of `grep -E '^[[:space:]]*squad:' | head -1 | sed ...`

#### 3. Fix GraphQL alias collisions
- Append a counter to aliases: `repo_name_1`, `repo_name_2` instead of just `repo_name`
- Or use positional aliases: `r0`, `r1`, `r2`, ... with a lookup array

#### 4. Trap-based state saving
- `trap save_state EXIT` — even if the script crashes, partial state is saved
- Reduces "start from scratch" on the next run

#### 5. Split workflow into multiple steps
- Step 1: Checkout + install deps
- Step 2: Determine targets
- Step 3: Prefetch (GraphQL batch)
- Step 4: Sync repos
- Step 5: Save state + report
- Each step has its own log section in GHA UI

#### 6. Dev branch workflow
- Create a separate `sync-dev.yml` triggered by `workflow_dispatch` only
- Points to `scripts/sync.sh` on the dev branch
- Can test without affecting the production weekly schedule

## Implementation Plan

### Phase 1: Scaffold (no behavior change)
1. Create `dev/refactor` branch
2. Add `sync-dev.yml` workflow (dispatch-only, points to scripts/)
3. Extract API helpers → `scripts/lib/api.sh`
4. Extract config parsing → `scripts/lib/config.sh`
5. Verify: `sync-dev.yml` runs identically to current `sync.yml` on a single repo

### Phase 2: Core extraction
6. Extract state management → `scripts/lib/state.sh`
7. Extract target determination → `scripts/lib/targets.sh`
8. Extract GraphQL batching → `scripts/lib/graphql.sh` (fix alias collisions here)
9. Extract permission parsing → `scripts/lib/permissions.sh`
10. Extract per-repo sync → `scripts/lib/repo_sync.sh`
11. Extract health report → `scripts/lib/report.sh`

### Phase 3: Improvements
12. Drop `set -e`, add explicit error handling
13. Add `yq` for YAML parsing (with fallback to current grep if yq unavailable)
14. Add trap-based state saving
15. Split workflow into multiple steps

### Phase 4: Validate + merge
16. Run full org sync on dev branch, compare output to production
17. Run targeted sync, incremental sync, dry-run — verify all modes
18. Merge to main, retire inline script

## Testing Strategy

- **Single repo:** `workflow_dispatch` with specific repo name
- **Dry run:** Always test with `dry_run: true` first
- **Diff output:** Compare dev branch output to most recent successful production run
- **Known edge cases:** repos with alias collisions, renamed repos, repos without meta-dev.yml
