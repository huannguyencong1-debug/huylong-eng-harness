# Physical Engineering 4-Phase Harness (`huylong-eng-harness`)

A domain-general, four-phase engineering agent harness for **Physical-Engineering's Last Exam (PLE)**. Built on top of the PLE `taskbridge` WebSocket protocol and an OpenAI-compatible streaming/MCP/compaction engine (`engine.py`), it pairs structured engineering execution with an independent fresh-context safety audit loop and a local offline engineering reference library.

## Architecture

- **Short-task fast path (`<= SHORT_TASK_SEC`, default `600` s):** Runs `engine.Agent(session).run()` directly in a single phase so smoke, MCP, and cancel checks finish rapidly.
- **Full engineering tasks (up to 6-hour budget):** Connects to task MCP servers once and shares tool handles and learned `EndpointCaps` across four coordinated phases, with phase-clamped deadlines, phase-level fault containment, and isolated delivery summaries:
  1. **Phase 1 — Reconnaissance (`RECON`, read-only, ~10% budget):** Runs `scan_corpus_obligations`, `view_image`, and local knowledge tools to inventory active vs. superseded files, build chronological revision/overlay tables, and output a Dual-Mode **Engineering Execution Brief**.
  2. **Phase 2 & 3 — Lead Design Engineer & Optimizer (`ENGINEER`, full tools, ~65% budget):** Computes via Python scripts in `/tmp/work/`, locks hard safety & geometric invariants first, verifies deliverables with `inspect_xlsx_live`, `inspect_ifc_3d`, `scan_corpus_obligations`, and `view_image`, writes compliant native binary deliverables early (`.xlsx`, `.docx`, `.pdf`, `.ifc`, `.dxf`), and optimizes objectives safely.
  3. **Phase 4 — Independent Safety & Forensic Quality Audit (`AUDITOR`, fresh context on Round 1 with cache-preserving independent session reuse on Rounds 2–3, read-only, ~25% budget, up to `MAX_AUDIT_ROUNDS=3`):** Applies Dual-Mode adversarial QA-QC (Lens A Quantitative/Geometry/Register/Spec + Lens B 5-Point Forensic Peer-Review Falsification) and returns `PASS` or prioritized fix items routed back to the Engineer.

## Deterministic Verification & Multimodal Tools (`audit_tools.py`, `engine.py`)

- **`view_image`:** Native multimodal visual inspection of raster drawings and rendered PDF pages (with normalized/pixel cropping and cache-safe image token accounting) plus automatic degradation on text-only endpoints.
- **`inspect_xlsx_live`:** Isolated headless LibreOffice recalculation, error/uncached-formula detection, hardcoded total detection, and per-sheet numeric perturbation propagation verification (`propagates == True`).
- **`inspect_ifc_3d`:** Clean re-execution of generator scripts, schema/profile validation, dual BVH mesh clash checks (`clash_intersection_many` + zero-gap `clash_collision_many(allow_touching=False)`), stacked-run XY-overlap headroom, full Z-envelopes, and sprinkler clearances.
- **`scan_corpus_obligations`:** Full-corpus revision & 6-pillar obligation crawler, bidirectional compliance-register recall/precision auditor, and CSI MasterFormat `.docx` specification hygiene checker.

## Bundled Offline Knowledge Loader (`knowledge_loader.py`)

Domain-general engineering reference guides (`.md`) live under the relative `knowledge/` directory next to `serve.py`, resolved via:

```python
KNOWLEDGE_DIR = pathlib.Path(__file__).resolve().parent / "knowledge"
```

This maps cleanly to `/opt/harness/src/knowledge` inside the PLE serve container and works on Linux and Windows regardless of the current working directory.

- **Three local read-only tools:** `list_knowledge`, `search_knowledge`, and `read_knowledge` run inside the serve container with zero network calls and zero impact on the task container. All three roles (`RECON`, `ENGINEER`, `AUDITOR`) can invoke them.
- **Security and resilience:** Strictly rejects path traversal (`..`, `/`, `\`, drive letters, absolute paths) and symlinks resolving outside `KNOWLEDGE_DIR`, and degrades gracefully if `knowledge/` is empty.

## Repository Layout

```text
submission.yaml      PLE entry configuration (model_api, install, serve, env)
serve.py             4-phase orchestrator, PhaseAgent, fault containment, and tool routing
audit_tools.py       Deterministic read-only verifiers (`inspect_xlsx_live`, `inspect_ifc_3d`, `scan_corpus_obligations`)
prompts.py           Lean Dual-Mode system prompts for RECON, ENGINEER, AUDITOR, and compaction
knowledge_loader.py  Offline relative-path Markdown loader with section search and traversal guards
knowledge/           Bundled domain-general engineering reference handbooks (.md, <19 KB each)
engine.py            Resilient streaming, Retry-After backoff, multimodal `view_image`, caching, MCP, and compaction
taskbridge.py        PLE WebSocket protocol client/server plumbing
requirements.txt     Pinned Python dependencies (`openai`, `websockets`, `pillow`)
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

## License

Licensed under the Apache License, Version 2.0. See [`LICENSE`](LICENSE) for details. Upstream protocol and engine components (`taskbridge.py`, `engine.py`) retain their original Apache 2.0 copyright notices.
