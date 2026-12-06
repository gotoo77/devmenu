# DevMenu Hub P0.2 Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans; track steps below. No commit or publication is authorized.

**Goal:** Explicitly register portable systemd manifests and browse a tagged local catalogue while preserving P0.1 controls.

**Architecture:** Extend the trusted registry validator and immutable Service metadata. A dedicated registration module validates the complete resulting registry and uses an exclusive local directory lock around read/validate/atomic write. Filter and reorder existing DOM cards without rerendering operations.

**Tech Stack:** Python 3.11+ standard library, existing atomic_write, plain JavaScript/CSS, pytest and existing optional Playwright smoke.

**Spec:** `/mnt/i/devmenu_hub_p02_codex_ar_v02.md` (user supplied).

## Global Constraints

- Start from clean qualified main f542bed; branch feat/devmenu-hub-p02 in the requested checkout.
- No new runtime dependency, backend, process manager, hot reload, personal config changes, or application control.
- Preserve P0.1 schema 1, cards bytes, security, CI matrix and coverage threshold.
- Register requires exactly --dry-run or --apply; no overwrite/update or implicit init.
- Validate 32 services and serialized 65536 UTF-8 bytes before atomic write.
- No commit, push, merge, tag or publication.

## Review Focus

- Concurrent processes must not lose accepted registrations; test competing CLI processes and an occupied lock.
- Unicode byte expansion can exceed the full registry limit; test a valid input file whose proposed serialization is too large.
- Legacy absent tags and normalized duplicate tags must compare identically without rewriting files.
- Hidden pending cards must preserve DOM identity, disabled controls and success/error results; browser regression.
- init after registration must refuse rather than reset the registry or cards; CLI regression.

### Task 1: Registry metadata and explicit registration

Files: config.py, new registration.py, cli.py, tests/test_hub_registration.py.
Consumes parse_registry/read_json/atomic_write; produces Service.tags tuple, parse_manifest(data) -> Service and register_manifest(directory, manifest_path, apply=bool) -> str.

- [x] Write and run failing tests for tags, strict manifests, modes, missing/corrupt registries, collisions across both backends, no-op, limits, atomic failure, concurrent processes, cards preservation and init refusal.
- [x] Implement shared validation, transaction and CLI. Tags: at most 16 strings, 48 characters each; collapse spaces and casefold deduplicate preserving first spelling.
- [x] Run targeted tests; all PASS with no real systemd or personal file writes.

### Task 2: Catalogue filters without control state loss

Files: assets/app.js, index.html, style.css; test_hub_http.py; existing browser smoke pair.
Consumes catalogue tags; produces local name/description/category/tag search, category/tag filters, custom/name/category sorting and reset.

- [x] Add API test and failing browser scenarios for metadata, text safety, all filters, sorting, empty/reset, configuration preservation and pending controls.
- [x] Implement DOM hiding/reordering, tag text rendering, bounded accessible filter controls, no new requests.
- [x] Run HTTP tests and browser smoke; PASS.

### Task 3: Third service, integration notes and packaging

Files: examples/hub/.devmenu-hub.json, docs/hub.md, docs/hub-p02.md, MANIFEST.in, wheel/browser smoke.

- [x] Demonstrate two-service running Hub -> register third generic manifest -> stop first HTTP server -> start second -> catalogue -> select -> generic fake-controller actions, without controller changes.
- [x] Document exact manifest contract, compatibility, lock scope/recovery, commands, PotoPlanner observed entrypoint/port/prerequisites and proposed roadmap.
- [x] Package example and docs; inspect wheel/sdist contents.
- [x] Run uv sync, canonical make check, formatter, build, Twine, wheel smoke, script checks, browser smoke and diff checks. Record actual platform limits and final review.

## Progress

Preflight: clean main/origin main f542bed confirmed against remote; PR #1 merged with squash f542bed and CI run 47638308076 on 1ae691a, 13 successes. uv sync PASS; baseline make check PASS, 340 tests (78.96% coverage).

Final remote read-only confirmation: existing main push run 47642829705 on f542bed completed SUCCESS as well. No P0.2 remote execution or publication.

Ruling: use requested checkout and feature branch, no extra worktree or approval gate; supplied mission already authorizes implementation. Keep changes uncommitted as explicitly required.

Final review: independent read-only reviewer; no critical finding. Important findings corrected with failing regressions then passing tests: canonical LF byte accounting (explicit optional newline in atomic_write), compact valid no-op, legacy duplicate endpoint readability with collision validation scoped to registration, cp1252 output/invalid Unicode rejection, hidden completion feedback surviving status refresh. Browser smoke now exercises two real HTTP server instances. Corrupt configuration restoration guidance and installed manifest reference corrected too. No deferred findings.

Final validation: 385 tests PASS (80.28%); Ruff/mypy/format PASS; build wheel/sdist, Twine, installed wheel smoke, archive contents, Chromium desktop/mobile and third-service chain PASS. Windows/macOS native, real PotoPlanner/systemd and remote P0.2 CI NOT RUN; excluded operational work is documented in hub-p02.md. Clippy NOT RUN: Python repository, no Cargo/Rust changes. See docs/hub-p02-validation.md for exact commands and evidence.
