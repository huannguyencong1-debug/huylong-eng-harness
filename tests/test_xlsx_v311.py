# Copyright 2026 Contributors
# SPDX-License-Identifier: Apache-2.0

import io
import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from openpyxl import Workbook

if __package__:
  from .test_harness import _run_embedded_script, audit_tools
else:
  from test_harness import _run_embedded_script, audit_tools


class WorkbookRoundSevenTests(unittest.TestCase):
  def assert_suspects(self, book, expected):
    discovery = 'lo_bin = shutil.which("libreoffice") or shutil.which("soffice")'
    script = audit_tools._XLSX_LIVE_SCRIPT.replace(discovery, "lo_bin = None", 1)
    self.assertNotEqual(script, audit_tools._XLSX_LIVE_SCRIPT)
    with tempfile.TemporaryDirectory() as tmp:
      path = Path(tmp) / "workbook.xlsx"
      book.save(path)
      result = _run_embedded_script(
          script, {"allowed_root": tmp, "path": str(path), "require_live_formulas": False},
      )
    actual = {detail.split(" (", 1)[0] for detail in result["hardcoded_total_suspects"]}
    self.assertEqual(actual, expected, result)
    self.assertEqual(result["hardcoded_total_count"], len(expected), result)

  def test_C02_total_named_detail_and_parameter_rows(self):
    book = Workbook()
    book.remove(book.active)
    for name, quantity, rate, label in (
        ("Price", "Qty", "Price", "Total station survey"),
        ("Nos", "Nos", "Unit Rate", "Total station survey"),
        ("Each", "Qty", "Each ($)", "Total harmonic distortion analyser"),
    ):
      sheet = book.create_sheet(name)
      sheet.append(["Description", quantity, rate, "Amount"])
      sheet.append(["Setting out", 1, 800, "=B2*C2"])
      sheet.append([label, 2, 450, "=B3*C3"])
      sheet.append(["Total Project Cost", None, None, "=SUM(D2:D3)"])
    sheet = book.create_sheet("Inputs")
    sheet.append(["Item", "Value"])
    sheet.append(["Wall height", 3])
    sheet.append(["Total floor area", 120])
    sheet = book.create_sheet("Design Data")
    sheet.append(["Description", "Value", "Unit"])
    sheet.append(["Design load", "=Inputs!B3*60", "W"])
    sheet.append(["Total connected load", 7600, "W"])
    sheet.append(["Safety factor", 1.25, "-"])
    self.assert_suspects(book, set())

  def test_C02_aggregate_and_typed_totals_remain_suspect(self):
    book = Workbook()
    book.remove(book.active)
    for name, total in (
        ("Sum", "=SUM(D2:D3)"), ("Subtotal", "=SUBTOTAL(9,D2:D3)"),
        ("Rounded", "=ROUND(SUM(D2:D3),2)"), ("Addition", "=D2+D3"),
    ):
      sheet = book.create_sheet(name)
      sheet.append(["Item", "Qty", "Rate", "Amount"])
      sheet.append(["A", 4, 25, 100])
      sheet.append(["B", 2, 4, 8])
      sheet.append(["Total installed cost", None, None, total])
    sheet = book.create_sheet("Typed")
    sheet.append(["Item", "Qty", "Rate", "Amount"])
    sheet.append(["A", 4, 25, 100])
    sheet.append(["B", 2, 4, 8])
    sheet.append(["Total installed cost", None, None, 108])
    sheet.append([])
    sheet.append(["Other work", 1, 12, "=B6*C6"])
    expected = {f"{name}!D{row}" for name in ("Sum", "Subtotal", "Rounded", "Addition") for row in (2, 3)}
    self.assert_suspects(book, expected | {"Typed!D4"})

  def test_C03_split_headers_and_project_metadata(self):
    book = Workbook()
    book.remove(book.active)
    for name, live in (("Typed", False), ("Live", True)):
      sheet = book.create_sheet(name)
      sheet.append(["Project name:", "Clinic", "Unit:", "USD"])
      sheet.append([])
      sheet.append(["Item", "Description", "Qty", "Material", None, "Labor", None, 2026])
      sheet.append([None, None, None, "Rate", "Amount", "Rate", "Amount"])
      for row, qty in enumerate((2, 3, 4), start=5):
        sheet.append([str(row), "Footing", qty, 4, f"=C{row}*D{row}" if live else qty * 4,
                      2, f"=C{row}*F{row}" if live else qty * 2])
      sheet.append([None, "Total", None, None, "=SUM(E5:E7)", None, "=SUM(G5:G7)"])
    self.assert_suspects(book, {f"Typed!{col}{row}" for col in ("E", "G") for row in (5, 6, 7)})

  def test_C03_header_below_parameter_block_and_numeric_row(self):
    book = Workbook()
    sheet = book.active
    sheet.append(["Parameter", "Value"])
    sheet.append(["Contingency", 0.1])
    sheet.append(["Escalation", 0.03])
    for _ in range(4, 11):
      sheet.append([])
    sheet.append(["Work", "Unit of measure", "Qty", "USD/unit", "Ext"])
    sheet.append(["Site area clearing", "item", 1, 1200, 1200])
    sheet.append(["Excavation", "m3", 40, 12.5, 500])
    sheet.append(["Backfill", "m3", 30, 8, 240])
    sheet.append(["Total", None, None, None, "=SUM(E12:E14)"])
    self.assert_suspects(book, {"Sheet!E12", "Sheet!E13", "Sheet!E14"})

  def test_C06_hard_timeout_cleans_only_its_workspace_and_always_exits(self):
    payload = audit_tools._XLSX_LIVE_SCRIPT.removeprefix(audit_tools._COMMON_PAYLOAD_HELPERS)
    prelude = payload.split("\ntry:\n    import openpyxl", 1)[0]
    for cleanup_fails in (False, True):
      with self.subTest(cleanup_fails=cleanup_fails), tempfile.TemporaryDirectory() as tmp:
        owned = Path(tmp) / "hl_xlsx_owned"
        other = Path(tmp) / "hl_xlsx_other"
        owned.mkdir()
        other.mkdir()
        (owned / "book.xlsx").touch()
        (other / "keep.xlsx").touch()
        alarm_handlers = {}
        signal = SimpleNamespace(SIGALRM=14, ITIMER_REAL=0, signal=alarm_handlers.__setitem__, setitimer=mock.Mock())
        hard_exit = mock.Mock(side_effect=SystemExit(0))
        process = mock.Mock()
        output = []
        namespace = {"json": json, "sys": sys, "os": SimpleNamespace(_exit=hard_exit), "emit": output.append}
        with (
            mock.patch.dict(sys.modules, {"signal": signal}),
            mock.patch.object(sys, "argv", ["audit", '{"path": "workbook.xlsx"}']),
            mock.patch.object(sys, "stdout", io.StringIO()),
            mock.patch.object(time, "monotonic", return_value=1000),
        ):
          exec(prelude, namespace)
          namespace["xlsx_temp_dir"] = SimpleNamespace(name=str(owned))
          namespace["active_lo_process"] = process
          remove = mock.Mock(wraps=shutil.rmtree, side_effect=OSError if cleanup_fails else None)
          namespace["shutil"] = SimpleNamespace(rmtree=remove)
          with self.assertRaises(SystemExit):
            alarm_handlers[signal.SIGALRM](signal.SIGALRM, None)
        hard_exit.assert_called_once_with(0)
        process.kill.assert_called_once_with()
        remove.assert_called_once_with(str(owned), ignore_errors=True)
        self.assertEqual(output[0]["status"], "timed_out")
        self.assertEqual(owned.exists(), cleanup_fails)
        self.assertTrue((other / "keep.xlsx").is_file())
