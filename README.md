# Physical Engineering 4-Phase Harness (`huylong-eng-harness`)

A domain-general, four-phase engineering agent harness for **Physical-Engineering's Last Exam (PLE)**. Built on top of the PLE `taskbridge` WebSocket protocol and an OpenAI-compatible streaming/MCP/compaction engine (`engine.py`), it pairs structured engineering execution with an independent safety audit loop, deterministic verification tools, and a local offline engineering reference library.

## Architecture

- **Shared bootstrap & short-task fast path (`<= SHORT_TASK_SEC`, default `600` s):** Connects to task MCP servers once (under a bounded bootstrap timeout, registering any partially connected tools cleanly) and shares tool handles and learned `EndpointCaps` across both short non-release smoke/MCP/cancel checks (`ENGINEER-FAST`, never intended to bypass audited release gates on full engineering tasks) and full 4-phase engineering tasks.
- **Full engineering tasks (up to 6-hour budget):** Uses phase-clamped monotonic deadlines (reserving a `DONE_RESERVE_SEC` buffer for final completion), phase-level fault containment, isolated delivery summaries, and structured verdict validation:
  1. **Phase 1 — Reconnaissance (`RECON`, read-only, ~10% budget):** Runs `scan_corpus_obligations`, `view_image`, and local knowledge tools to inventory active vs. superseded files, inspect visual drawings, and output a Dual-Mode **Engineering Execution Brief** (releasing phase message memory immediately afterward).
  2. **Phase 2 & 3 — Lead Design Engineer & Optimizer (`ENGINEER`, full tools, ~65% budget):** Computes via Python scripts in `/tmp/work/`, validates finite/converged hard safety and geometric invariants first, verifies deliverables with `inspect_xlsx_live`, `inspect_ifc_3d`, `scan_corpus_obligations`, and `view_image`, writes compliant native deliverables early in the exact formats/encodings required by the brief (binary `.xlsx`/`.docx`/`.pdf` or valid text-encoded IFC-SPF `.ifc`, ASCII `.dxf`, `.json`, `.csv`, `.yaml`), and optimizes requested objectives safely (re-verifying after any late edit).
  3. **Phase 4 — Independent Safety & Quality Audit (`AUDITOR`, fresh context in Round 1, independent session reused in Rounds 2–3, ~25% budget, up to `MAX_AUDIT_ROUNDS=3`):** Applies quantitative and forensic review to the final files and rechecks fixes. Each completed audit is prompted to end with one `hl-verdict` JSON block with `verdict` and `items`. A valid PASS ends the audit. An INCONCLUSIVE verdict also ends the audit and retains the latest deliverables for submission. The reader also recovers `OPEN` items from alternate JSON formats, blocking `OPEN` items from malformed blocks, and explicit FIX findings from legacy reports. Numbered critical or high-severity findings accompanying an explicit legacy FIX in the current round override a contradictory PASS block. Document verified project blockers in the evidence for a Mode B `HOLD` memo. Read-only audits use pre/post integrity checks over the workdir, applicable `/filesystem`, `/app/output` and `/app/tools/.apps_data`, and declared absolute output paths. Snapshots exclude Python bytecode and pytest caches and record skipped special files. If snapshot capture fails, restricted mode uses local read, image-view and knowledge tools for manual audit. Emergency critical fixes receive a recheck. Only a confirmed `REGRESSION:` attributable to the latest fix can restore an eligible earlier state. A state with known critical defects is ineligible, and a non-PASS or inconclusive recheck alone keeps the latest fix.

Auditors emit exactly `OPEN` or `RESOLVED` as each `hl-verdict` item status and put explanations in `summary`. The reader strips outer whitespace and one final period, then uppercases the status. It recognizes only exact `RESOLVED`, `CLOSED`, `FIXED`, `PASS`, `PASSED`, `VERIFIED`, `DONE`, `OK`, `N/A`, `NA`, and `NOT APPLICABLE` as closed. Any other value, including a status with an inline note, stays open.

## Deterministic Verification & Multimodal Tools (`audit_tools.py`, `engine.py`)

- **`view_image`:** Native multimodal visual inspection of raster drawings and PDF pages (rendering PDFs `<= 10 MB` locally via `pypdfium2` + Pillow off the event loop, with bounded isolated `/tmp` `pdftoppm` fallback for oversized files), count/byte budget enforcement at enqueue time, granular `413` single-image eviction, and automatic degradation on text-only endpoints.
- **`inspect_xlsx_live`:** Workspace-confined headless LibreOffice recalculation on a private `/tmp` snapshot: inventories original formulas (`ArrayFormula`/`DataTableFormula`) prior to conversion, detects uncached or lost formulas (including disappeared sheets), Excel error cells (`data_type == "e"`), hardcoded totals, runs an unperturbed stability control to exclude volatile formulas, and verifies per-sheet perturbation propagation under a monotonic deadline.
- **`inspect_ifc_3d`:** Workspace-confined IFC audit on a private `/tmp` snapshot hashed from the exact copied bytes: verifies bundled EXPRESS rules inside `ifcopenshell` before running validation from a private empty directory, checks project length units and full 2D profile curves (`IfcCompositeCurve`/`IfcTrimmedCurve`), tracks finite non-degenerate triangle mesh coverage (`geometry_status`), runs dual BVH clash checks (`clash_intersection_many` + `clash_collision_many(allow_touching=True)` with verified port/opening touching interfaces separated), checks global-and-local stacked-run clearance, resolves per-storey world FFL datums, and checks IFC4/IFC2X3 sprinkler obstructions. (`generator_script` re-execution is restricted to Engineer mode and blocked in read-only Auditor mode.)
- **`scan_corpus_obligations`:** Workspace-confined corpus inventory with explicit `inventory_complete`, `extraction_complete`, and per-file `extract_status` (including per-page PDF OCR checks and `partial` truncation tracking), bidirectional constraint register verification (path-first matching with ambiguity detection, verified active coverage, and clause-bounded signed-Decimal checking), and CSI MasterFormat `.docx` specification hygiene checks (strict OOXML `w:document/w:body` parsing, normalized `listed == cited` parity incl. `ISO/IEC`, merged prohibited-pattern checks, TOC cross-references, and submittal approval codes).

## Bundled Offline Knowledge Loader (`knowledge_loader.py`)

Domain-general engineering reference guides (`.md`) live under the relative `knowledge/` directory next to `serve.py`, resolved via:

```python
KNOWLEDGE_DIR = pathlib.Path(__file__).resolve().parent / "knowledge"
```

This maps cleanly to `/opt/harness/src/knowledge` inside the PLE serve container and works on Linux and Windows regardless of the current working directory.

- **Three local read-only tools:** `list_knowledge`, `search_knowledge`, and `read_knowledge` run inside the serve container with zero network calls and zero impact on the task container. All roles (`RECON`, `ENGINEER`, `AUDITOR`) can invoke them.
- **Security and resilience:** Strictly rejects path traversal (`..`, `/`, `\`, drive letters, absolute paths) and symlinks resolving outside `KNOWLEDGE_DIR`, and degrades gracefully if `knowledge/` is empty.

## Repository Layout

```text
submission.yaml      PLE entry configuration (model_api, install, serve, env)
serve.py             4-phase orchestrator, PhaseAgent, fault containment, and tool routing
audit_tools.py       Deterministic read-only verifiers (`inspect_xlsx_live`, `inspect_ifc_3d`, `scan_corpus_obligations`)
prompts.py           Dual-Mode system prompts for RECON, ENGINEER, AUDITOR, and compaction
knowledge_loader.py  Offline relative-path Markdown loader with section search and traversal guards
knowledge/           Bundled domain-general engineering reference handbooks (.md, <19 KB each)
engine.py            Resilient streaming, Retry-After backoff, multimodal `view_image`, caching, MCP, and compaction
taskbridge.py        PLE WebSocket protocol client/server plumbing
requirements.txt     Pinned Python dependencies (`openai`, `websockets`, `pillow`, `pypdfium2`)
tests/               Standalone offline unit tests (`unittest`)
LICENSE              Apache License 2.0
```

## Running Tests and Validation

### 1. Local Offline Unit Tests (No Docker Required)

Run directly inside this repository directory:

```bash
python -m unittest discover -s tests -v
```

### 2. PLE Kit Readiness Check

From the `ple-kit` repository directory (with Docker and the model proxy configured per `ple-kit/README.md`):

```bash
uv run python -m kit check ../hl-ple-harness
```

Add `--cancel-test` to exercise cancellation handling as well.

### 3. Dev-Set Evaluation

Run and score the public dev set from `ple-kit` (writes graded outputs to `../hl-ple-harness/artifacts/`):

```bash
uv run python eval/run.py ../hl-ple-harness
```

## License & Third-Party Licenses

Licensed under the Apache License 2.0. See [`LICENSE`](LICENSE) for details. Upstream protocol, engine, and agent-loop components (`taskbridge.py`, `engine.py`, `serve.py`) retain their original Apache 2.0 copyright notices.

Direct Python dependencies pinned in `requirements.txt` (all permissive licenses):
- `openai==3.26.1` — Apache-2.0
- `websockets==15.0.1` — BSD-3-Clause
- `pillow==11.1.0` — MIT-CMU
- `pypdfium2==4.30.0` — Apache-2.0 / BSD-3-Clause (with bundled PDFium third-party notices)
