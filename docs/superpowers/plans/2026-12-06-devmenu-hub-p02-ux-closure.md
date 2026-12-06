# DevMenu Hub P0.2 — UX Closure

Mission: user request in this session; correct the existing uncommitted P0.2 in place, no commit/push or personal application changes.

Design: keep manifest `tags` immutable in the catalogue. Add optional `personal_tags` to schema 1 cards, reusing tag validation (16 × 48, whitespace normalization, casefold deduplication). Absence remains absent on read/save; no automatic migration. Browser shows the union, with source labels, and uses that same union for search/filter. A multiline optional field in Manage edits only personal tags. Empty clears them. Add a visible button opening static manifest/register/restart/select help. No new endpoint, dependency, executable browser input or backend.

Approach: extend the existing presentation store and dialog. Overriding manifest tags would erase their provenance; a separate persistence file or endpoint would add unnecessary machinery. The requested mission authorizes this bounded implementation directly.

## Tasks

1. Store/API: failing tests for personal tag create/update/clear/reload, strict validation and atomic failure, old P0.1/P0.2 data preservation, immutable registry/catalogue, register preservation. Implement optional field in config.py; use existing PUT /api/cards. Run targeted configuration/API/registration tests.
2. UI: extend browser smoke first for no-tag legacy cards, edit/reload/search/filter/delete, immutable manifest tags, literal hostile tags, blocked save during pending control and help without control/config mutations. Then implement union helper, source labels, optional multiline editor and integrated help. Run desktop/mobile smoke and inspect screenshots.
3. Documentation/verification: update contract and validation report; run canonical make check (at least existing 385 tests), Ruff/format, mypy, JS syntax, browser smoke and git diff --check; read-only independent review. No Rust changes; Clippy not applicable.

## Review focus

- Optional empty personal field must not prevent form submission or erase immutable manifest tags.
- Legacy absent fields and personal tags with commas must round-trip; no implicit rewriting at startup.
- Invalid or oversized tag lists must preserve both files; technical fields remain rejected.
- Search/filter must consume exactly displayed tags, including after reload/edit/removal.
- Pending controls must keep their node, disabled state and result when opening help/managing tags.

## Progress

Inspection: cards already render `catalog.tags`; historical registries lack this optional field. Manifest-only tags/edit prohibition are intentional P0.2 limitations. Personal tag editing and graphical registration help were unimplemented. Canonical check is Makefile check (Ruff, mypy, pytest).

Task 1 complete: baseline 385 tests PASS. Personal tag persistence/API regressions first failed (unknown field / HTTP 400), then targeted configuration/API/registration 120 PASS. Optional field preserves old data shape; registry remains unchanged. Additional regressions cover total size, invalid existing data, registration preserving personal tags and forbidden manifest tag edits.

Task 2 complete: browser regression first failed on missing input, then desktop/mobile PASS. Union/render/search/filter and literal hostile tags verified; optional field can be emptied, initial selection remains valid, commas persist. Static Add help covers complete manifest and register/restart/select flow.

Independent review: three Important findings reproduced then fixed in one correction pass: aggregate maxlength truncation (valid 16×48 emoji paste / invalid 17×48 ASCII paste), mixed-source Unicode equality (Straße/STRASSE, sigma), closing Manage during delayed PUT exposing controls before rerender. Each browser regression observed RED then final GREEN; HTTP Unicode metadata regression RED then covered by full suite. Existing response now supplies read-only casefold identity metadata; no new endpoint/storage. Close/Escape and repeated submission guarded during save. Help clarified custom serve port and absent-unit registration; general guide updated. No deferred findings.

Task 3 complete: make check PASS, 405 tests (385 historical + 20), 80.41% coverage, Ruff and mypy (25 source files); 39-file formatter check, script lint, two JS syntax checks, desktop/mobile browser smoke and inspected captures, git diff --check and cached diff check PASS. Clippy NOT RUN: Python-only repository. Windows Chrome native, actual mobile devices, real systemd/personal application controls and remote CI NOT RUN. See docs/hub-p02-ux-closure.md for actual commands/limitations. All changes remain uncommitted in the requested checkout; no publication.
