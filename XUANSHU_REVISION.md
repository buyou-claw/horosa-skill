# XuanShu Revision Record (`xuanshu-v057-hardening`)

## Base Release

- **Upstream Repository:** `https://github.com/Horace-Maxwell/horosa-skill`
- **Base Tag:** `v0.57.0`
- **Base Commit SHA (peeled):** `ebf15a7d3944c1ff0dc4823423f74d12ba4756c6`
- **Upstream App Version Mirrored:** `3.17.0` (`f35d2f1dda1b7016dfe8134652934c47f6cc3128`)
- **Contract Versions (verified in `v0.57.0`):**
  - `TOOL_ENVELOPE_SCHEMA_VERSION`: `0.8.0`
  - `AI_EXPORT_SETTINGS_VERSION`: `18` (`AI_EXPORT_SECTION_MIGRATION_VERSION = 18`)
  - `MIRRORED_UPSTREAM_AIEXPORT_VERSION`: `68` (matches `contracts/upstream_provenance.json`: `aiexport_settings_version = 68`, `skill_mirrored_version = 68`)
- **Branch:** `xuanshu-v057-hardening` (isolated git worktree; original `main` checkout and `%LOCALAPPDATA%\Horosa\runtime` remain untouched)

## Difference Audit (Why Changes Are Minimal)

Per the two-repo boundary rule, anything solvable in the commercial site Repo B stays in Repo B, and anything already present in `horosa-skill v0.57.0` is NOT duplicated or rewritten:

| Area | Status in `horosa-skill v0.57.0` | Action |
|---|---|---|
| Calculation algorithms & 119 technique truth values | Verified (`len(TOOL_DEFINITIONS) == 119`, `len(technique_provenance.json["tools"]) == 119`) | **Zero changes** |
| Atomic artifact replace + `sha256` / `file_size` + `degraded_from` / `degrade_reason` | Already implemented in `horosa_skill/reports/renderers.py` (`fsretry.replace`) | **Untouched**; added thin reusable `atomic_write_artifact` helper for non-report contract artifacts |
| `hecan` synthesis template | Already implemented in `horosa_skill/service/hecan_template.py` & `service/api/dispatch.py` | **Untouched**; added fail-closed `validate_hecan_contract` / `enforce_synthesis_filled` guard |
| Error code registry | Enforced at runtime by `_assert_registered_under_pytest` in `horosa_skill/errors.py` | **Untouched** (structured dict error codes returned by guard instead of mutating global `RECOVERY_TABLE`) |
| Knowledge registry | `35` domains (`3` hover domains = `121` entries + `32` helpdoc packs = `469` entries [`296` manual + `173` `bazi_pithy`] = `590` total entries) | **Untouched** |
| Engine vs upper-layer agent identity | Not separated in upstream envelope | Added `build_identity_envelope` & `validate_identity_separation` |

## Minimal Changes Summary

Only 3 new files are added on branch `xuanshu-v057-hardening`, plus 1 registry row in `docs/DOC_MAP.md` (0 existing source or contract files modified):

1. `horosa-skill/src/horosa_skill/xuanshu_contract.py` — Pure, non-invasive contract-hardening module:
   - `validate_hecan_contract` / `enforce_synthesis_filled`
   - `build_identity_envelope` / `validate_identity_separation`
   - `atomic_write_artifact` (reusing `horosa_skill.fsretry.replace` → `os.replace`)
2. `horosa-skill/tests/test_xuanshu_contract.py` — Unit tests (12 cases) verifying fail-closed contract errors (missing `synthesis_contract`, missing field, missing `technique_card`, mismatched chart coordinates, single-technique `all_clear` guard, empty citations), identity separation, atomic write `sha256`/`file_size`, degraded fallback markers, and `BaseException` propagation.
3. `XUANSHU_REVISION.md` — This revision & AGPL-3.0-only §13 compliance record.
4. `docs/DOC_MAP.md` — 1 row registering `XUANSHU_REVISION.md` for `verify_docs_sync.py::check_doc_map`.

Note: Upstream `README.md` / `README_EN.md` test count badges (`8322 passed`, `8821` total collected offline+live) are left untouched to preserve exact upstream release text; adding `test_xuanshu_contract.py` yields `+12` collected tests (`8833`).

## Algorithm & Truth Value Guarantee

- No files under `horosa-core-js/`, `contracts/`, `src/horosa_skill/engine/`, `src/horosa_skill/service/`, `src/horosa_skill/reports/`, `src/horosa_skill/exports/`, `src/horosa_skill/knowledge/`, `src/horosa_skill/surfaces/`, or `LICENSE` are modified.
- All 119 technique tool definitions and calculation truth values remain byte-for-byte identical to upstream `v0.57.0` (`ebf15a7d3944c1ff0dc4823423f74d12ba4756c6`).

## AGPL-3.0-only §13 Compliance Checklist

- [x] `LICENSE` preserved byte-for-byte (`GNU AFFERO GENERAL PUBLIC LICENSE`, Version 3) — SHA-256: `8486A10C4393CEE1C25392769DDD3B2D6C242D6EC7928E1414EFFF7DFB2F07EF`.
- [x] `pyproject.toml` and `manifest.json` retain `license = "AGPL-3.0-only"`.
- [x] Base tag (`v0.57.0`), base commit SHA (`ebf15a7d3944c1ff0dc4823423f74d12ba4756c6`), and revision diff summary recorded in this file.
- [x] Revision commit SHA recorded in the consuming Repo B footer / snapshot (`repo_a_v057_snapshot.json`) without self-referential hash rewriting.
- [ ] **Public fork / modified source URL (owner must publish before external SaaS launch):**
  - Upstream source: `https://github.com/Horace-Maxwell/horosa-skill`
  - Modified branch public source URL placeholder: `https://github.com/<OWNER_ORG_OR_USER>/horosa-skill/tree/xuanshu-v057-hardening`
