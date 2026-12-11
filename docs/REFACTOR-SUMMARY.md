# Refactor Summary

## What Changed

### Before: Monolithic Inline Script
- **1,664 lines** of bash inside a single `run: |` block
- All logic in one place: config parsing, API calls, state management, GraphQL, permission resolution, diffing, reporting
- `set -euo pipefail` causing silent crashes on non-zero returns
- Hand-rolled YAML parsing with grep/sed/awk
- GraphQL aliases prone to collisions (e.g., `api-gateway` vs `api_gateway`)
- No tests, no modularity, no way to run locally

### After: Modular Script + Libraries
- **Main script:** ~150 lines (`scripts/sync.sh`)
- **Libraries:** 8 files in `scripts/lib/`
  - `api.sh` — GitHub API helpers with rate-limit handling
  - `config.sh` — Config and mappings loader
  - `state.sh` — State cache management
  - `targets.sh` — Determine which repos to sync
  - `graphql.sh` — Batch-prefetch meta-dev.yml (with fixed alias collisions)
  - `permissions.sh` — YAML parsing, permission helpers
  - `repo_sync.sh` — Per-repo sync logic
  - `report.sh` — Health report generation
- **No `set -e`** — explicit error handling only
- **Positional GraphQL aliases** (`r0`, `r1`, ...) — no collisions
- **Testable locally** — just source the scripts

## Key Improvements

| Issue | Old | New |
|-------|-----|-----|
| `set -e` crashes | Silent failures on grep/jq returns | Explicit `|| return 1` only where needed |
| YAML parsing | grep/sed/awk, fragile | Same (kept for now) but isolated in `permissions.sh` |
| GraphQL aliases | `repo_name` → collision if name has `-` or `_` | `r0`, `r1`, ... positional with lookup array |
| Blast radius | Bug kills entire sync | Early exits save state, can resume |
| Local testing | Must run in GHA | `./scripts/sync.sh` locally |
| Readability | Scroll through 1600 lines | Each file ~200-500 lines, single responsibility |

## Testing Plan

### 1. Single Repo Test
```yaml
# Trigger via workflow_dispatch
repo: "itops-svc-github-repo-acl"
dry_run: true
```

### 2. Small Batch Test
```yaml
# Sync 5-10 repos with known edge cases
repo: ""  # empty = full org
dry_run: true
```

### 3. Compare Outputs
Run both `sync.yml` (prod) and `sync-dev.yml` on same repo, compare:
- Teams added/removed
- Users added/removed
- State file entries

### 4. Full Org Dry Run
```yaml
dry_run: true
force_full: true
```

### 5. Production Cutover
Once validated:
1. Update `sync.yml` to use `scripts/sync.sh` instead of inline script
2. Monitor first scheduled run
3. Remove inline script from history (optional)

## Files Changed

```
scripts/
  sync.sh           # NEW: main orchestrator (~150 lines)
  lib/
    api.sh          # NEW: API helpers
    config.sh       # NEW: config loading
    state.sh        # NEW: state management
    targets.sh      # NEW: target determination
    graphql.sh      # NEW: GraphQL batching
    permissions.sh  # NEW: permission parsing
    repo_sync.sh    # NEW: per-repo sync
    report.sh       # NEW: health reports

.github/workflows/
  sync-dev.yml      # NEW: dev workflow (dispatch only)

docs/
  REFACTOR.md       # NEW: full refactor plan
  REFACTOR-SUMMARY.md # NEW: this file
```

## Known Limitations (Future Work)

1. **YAML parsing still grep-based** — Should migrate to `yq` for proper parsing
2. **No parallel processing** — Still sequential repo processing (could parallelize later)
3. **State file in repo** — Could move to external storage (S3, database)
4. **No dedicated tests** — Should add bats-core tests for each library
