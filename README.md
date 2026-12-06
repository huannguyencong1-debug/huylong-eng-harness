# Physical Engineering 4-Phase Harness (`huylong-eng-harness`)

A domain-general, four-phase engineering agent harness for **Physical-Engineering's Last Exam (PLE)**. Built on top of the PLE `taskbridge` WebSocket protocol and an OpenAI-compatible streaming/MCP/compaction engine (`engine.py`), it pairs structured engineering execution with an independent fresh-context safety audit loop and a local offline engineering reference library.

## Architecture

- **Short-task fast path (`<= SHORT_TASK_SEC`, default `600` s):** Runs `engine.Agent(session).run()` directly in a single phase so smoke, MCP, and cancel checks finish rapidly.
- **Full engineering tasks (up to 6-hour budget):** Connects to task MCP servers once and shares tool handles across four coordinated phases, with phase-clamped deadlines and isolated delivery summaries:
  1. **Phase 1 — Reconnaissance (`RECON`, read-only, ~10% budget):** Inventories `/app`, available Python libraries, and MCP tools, then outputs a structured **Engineering Execution Brief** (deliverables manifest, unit system and governing codes, hard safety gates, optimization objective, and verification plan).
  2. **Phase 2 & 3 — Lead Design Engineer & Optimizer (`ENGINEER`, full tools, ~68% budget):** Performs all calculations in reproducible Python scripts under `/tmp/work/`, satisfies 100% of hard safety and feasibility gates first, writes compliant native binary deliverables early (`.xlsx`, `.docx`, `.pdf`, `.ifc`, `.dxf`), and runs constrained programmatic optimization without regressing any safety gate.
  3. **Phase 4 — Independent Safety & Quality Audit (`AUDITOR`, fresh context, read-only, ~22% budget, up to `MAX_AUDIT_ROUNDS` fix loops):** Starts from a clean conversation with no write permissions, independently re-checks deliverable paths, file parsing, spreadsheet formulas, units, and hard safety constraints on disk, and returns either `PASS` or prioritized fix items routed back to the Engineer.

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
serve.py             4-phase orchestrator, PhaseAgent, tool filtering, and knowledge tools
prompts.py           Domain-general system prompts for RECON, ENGINEER, AUDITOR, and compaction
knowledge_loader.py  Offline relative-path Markdown loader with section search and traversal guards
knowledge/           Bundled domain-general engineering reference handbooks (.md)
engine.py            Streaming, prompt caching, Responses/Chat Completions, MCP, and compaction engine
taskbridge.py        PLE WebSocket protocol client/server plumbing
requirements.txt     Pinned Python dependencies (`openai`, `websockets`)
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
