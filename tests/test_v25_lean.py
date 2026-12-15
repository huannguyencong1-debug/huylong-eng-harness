# Copyright 2026 Contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for V2.5 lean retry, transport resilience, and PASS parsing."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import email.utils
from pathlib import Path
import sys
import types
import unittest
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent.parent
if str(HARNESS_DIR) not in sys.path:
  sys.path.insert(0, str(HARNESS_DIR))

import engine  # noqa: E402
import serve  # noqa: E402


class _FakeSession:
  """Minimal session stub for testing engine and serve resilience."""

  def __init__(self, remaining: float | None = 3600.0) -> None:
    self.workdir = "/app"
    self.instruction = "Deliver compliant engineering outputs."
    self.mcp_servers: list[dict[str, object]] = []
    self.limits: dict[str, object] = {}
    self.final_message = ""
    self.logs: list[str] = []
    self._remaining = remaining

  def time_left(self) -> float | None:
    return self._remaining

  async def log(self, msg: str) -> None:
    self.logs.append(msg)

  async def usage(self, model: str, inp: int, out: int, cached: int) -> None:
    del model, inp, out, cached


def _make_status_error(status_code: int, retry_after: str | None = None):
  """Creates an APIStatusError compatible with both real and stubbed openai."""
  headers = {"Retry-After": retry_after} if retry_after is not None else {}
  resp = types.SimpleNamespace(
      status_code=status_code,
      headers=headers,
      request=types.SimpleNamespace(url="http://localhost:4000/v1"),
  )
  try:
    exc = engine.openai.APIStatusError(
        f"HTTP {status_code}", response=resp, body={}
    )
  except TypeError:
    exc = engine.openai.APIStatusError(f"HTTP {status_code}")
    exc.status_code = status_code
    exc.response = resp
  return exc


class TestV25RetryAndTransport(unittest.TestCase):
  """Verifies 12-attempt Retry-After and mid-stream transport resilience."""

  def test_retry_defaults(self) -> None:
    self.assertEqual(engine.RETRY_MAX_ATTEMPTS, 12)
    self.assertEqual(engine.RETRY_MAX_WAIT_SEC, 180)
    self.assertEqual(len(engine.RETRY_WAITS), 12)

  def test_parse_retry_after_seconds_and_http_date(self) -> None:
    exc_sec = _make_status_error(429, "42")
    self.assertEqual(engine._parse_retry_after(exc_sec), 42.0)

    exc_cap = _make_status_error(429, "999")
    self.assertEqual(
        engine._parse_retry_after(exc_cap), float(engine.RETRY_MAX_WAIT_SEC)
    )

    future = datetime.now(timezone.utc) + timedelta(seconds=25)
    hdr = email.utils.format_datetime(future, usegmt=True)
    exc_dt = _make_status_error(429, hdr)
    parsed = engine._parse_retry_after(exc_dt)
    self.assertIsNotNone(parsed)
    assert parsed is not None
    self.assertTrue(15.0 <= parsed <= 30.0)

  def test_complete_retries_429_and_connection_error(self) -> None:
    session = _FakeSession()
    agent = engine.Agent(session)
    agent.messages = [{"role": "user", "content": "hi"}]
    err_429 = _make_status_error(429, "2")

    ok_reply = engine.Reply()
    ok_reply.text = "recovered"
    ok_reply.finish = "stop"

    calls = 0

    async def fake_stream(messages, tool_choice, reserve, head=None):
      del messages, tool_choice, reserve, head
      nonlocal calls
      calls += 1
      if calls == 1:
        raise err_429
      if calls == 2:
        raise ConnectionResetError("incomplete chunked read")
      return ok_reply

    slept: list[float] = []

    async def fake_sleep(sec: float) -> None:
      slept.append(sec)

    with (
        mock.patch.object(agent, "stream", side_effect=fake_stream),
        mock.patch.object(engine.asyncio, "sleep", side_effect=fake_sleep),
    ):
      reply = asyncio.run(agent.complete())

    self.assertEqual(reply.text, "recovered")
    self.assertEqual(calls, 3)
    self.assertEqual(len(slept), 2)

  def test_stream_keeps_completed_reply_on_trailing_transport_drop(self) -> None:
    session = _FakeSession()
    agent = engine.Agent(session)
    agent.messages = [{"role": "user", "content": "hi"}]

    class _DroppingStream:
      def __init__(self) -> None:
        self._step = 0

      def __aiter__(self):
        return self

      async def __anext__(self):
        self._step += 1
        if self._step == 1:
          delta = types.SimpleNamespace(
              content="done",
              tool_calls=None,
              reasoning_content=None,
              reasoning=None,
              model_extra={},
          )
          choice = types.SimpleNamespace(delta=delta, finish_reason="stop")
          return types.SimpleNamespace(choices=[choice], usage=None)
        raise ConnectionResetError("trailing close")

    async def fake_create(**kwargs):
      del kwargs
      return _DroppingStream()

    fake_client = types.SimpleNamespace(
        chat=types.SimpleNamespace(
            completions=types.SimpleNamespace(create=fake_create)
        )
    )
    with mock.patch.object(engine, "client", fake_client):
      reply = asyncio.run(agent.stream(agent.messages, "auto", 10.0))

    self.assertEqual(reply.finish, "stop")
    self.assertEqual(reply.text, "done")

  def test_use_responses_refuses_google_cloud_models(self) -> None:
    session = _FakeSession()
    agent = engine.Agent(session)
    with mock.patch.object(engine, "MODEL_API", "google-cloud/gemini-4-neon"):
      self.assertFalse(
          agent.use_responses("Only supported in /v1/responses endpoint")
      )
      self.assertFalse(agent.responses)


class TestV25PassVerdictAndPhaseResilience(unittest.TestCase):
  """Verifies clean PASS parsing without over-triggering and phase recovery."""

  def test_pass_verdict_accepts_standalone_and_clean_summary(self) -> None:
    self.assertTrue(serve._is_pass_verdict("PASS"))
    self.assertTrue(serve._is_pass_verdict("**PASS.**"))
    self.assertTrue(
        serve._is_pass_verdict(
            "All deliverables verified on disk. Units and margins hold.\n\n"
            "**Verdict: PASS**"
        )
    )
    self.assertFalse(
        serve._is_pass_verdict(
            "FIX ITEMS:\n1. Update safety factor.\nVerdict: PASS"
        )
    )
    self.assertFalse(
        serve._is_pass_verdict(
            "1. [CRITICAL-SAFETY] Shear capacity fails.\nPASS"
        )
    )
    self.assertFalse(
        serve._is_pass_verdict("Example format:\n```\nPASS\n```\nFix item 1.")
    )
    self.assertFalse(serve._is_pass_verdict("Verdict: FIX\n1. Recalculate."))

  def test_solve_survives_recon_and_auditor_transient_failures(self) -> None:
    session = _FakeSession(remaining=7200.0)
    calls: list[str] = []

    async def fake_run_phase(
        self,
        system_prompt,
        user_prompt,
        *,
        continue_existing=False,
        update_final_message=False,
        max_turns=None,
    ):
      del system_prompt, user_prompt, continue_existing, max_turns
      calls.append(self.role_name)
      if self.role_name == "RECON":
        raise engine.StreamCut("transient recon drop")
      if self.role_name == "ENGINEER":
        if update_final_message:
          self._raw_session.final_message = "Delivered compliant output."
        return "Delivered compliant output."
      if self.role_name.startswith("AUDITOR"):
        raise engine.StreamCut("transient auditor drop")
      return ""

    with mock.patch.object(serve.PhaseAgent, "run_phase", fake_run_phase):
      out = asyncio.run(serve.solve(session))

    self.assertEqual(out, "Delivered compliant output.")
    self.assertEqual(calls, ["RECON", "ENGINEER", "AUDITOR-1"])


if __name__ == "__main__":
  unittest.main()
