# Copyright 2026 Contributors
# SPDX-License-Identifier: Apache-2.0

import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

if __package__:
  from .test_harness import _run_embedded_script, audit_tools
else:
  from test_harness import _run_embedded_script, audit_tools


class WorkbookAuditTests(unittest.TestCase):
  def audit_static(self, book):
    discovery = 'lo_bin = shutil.which("libreoffice") or shutil.which("soffice")'
    self.assertIn(discovery, audit_tools._XLSX_LIVE_SCRIPT)
    script = audit_tools._XLSX_LIVE_SCRIPT.replace(discovery, "lo_bin = None", 1)
    with tempfile.TemporaryDirectory() as tmp:
      path = Path(tmp) / "workbook.xlsx"
      book.save(path)
      return _run_embedded_script(
          script, {"allowed_root": tmp, "path": str(path), "require_live_formulas": False},
      )

  def assert_suspects(self, book, expected):
    result = self.audit_static(book)
    actual = {detail.split(" (", 1)[0] for detail in result["hardcoded_total_suspects"]}
    self.assertEqual(actual, expected, result)
    self.assertEqual(result["hardcoded_total_count"], len(expected), result)

  def test_A07_result_headers_and_quantity_times_rate(self):
    book = Workbook()
    book.remove(book.active)
    expected = set()
    for name, header in (("Snake amount", "amount_usd"), ("Snake total", "line_total"),
                         ("Cost label", "Cost"), ("Snake cost", "total_cost"),
                         ("Blank header", None), ("Live amount", "Cost"),
                         ("Unrelated numbers", None)):
      sheet = book.create_sheet(name)
      sheet.append(["Item", "Qty", "Unit Cost", header, "Factor A", "Factor B"])
      for row, qty, rate in ((2, 3, 0.1), (3, 4, 1.5), (4, 5, 2)):
        if name == "Live amount":
          value = f"=B{row}*C{row}"
        elif name == "Unrelated numbers":
          value = 40
        else:
          value = round(qty * rate, 2) if header is None else 40
          expected.add(f"{name}!D{row}")
        sheet.append([f"Line {row}", qty, rate, value, 20, 2])
      sheet.append(["Total", None, "=SUM(C2:C4)", "=SUM(D2:D4)"])
    self.assert_suspects(book, expected)

  def test_A08_aggregate_forms_and_label_scope(self):
    book = Workbook()
    book.remove(book.active)
    expected = set()
    for name, label, total, at_top, live in (
        ("Addition", "Total", "=$D$2+D4", False, False),
        ("List", "Total", "=SUM($D$2,D4)", False, False),
        ("Currency", "Total (USD)", "=SUM(D2:D4)", False, False),
        ("Subtotal", "Sub-total", "=SUM(D2:D4)", False, False),
        ("Above", "Total", "=SUM(D3:D5)", True, False),
        ("Live", "Sub-total", "=SUM(D2,D4)", False, True),
        ("Unrelated label", "Calibration", "=SUM(D2:D4)", False, False),
    ):
      sheet = book.create_sheet(name)
      sheet.append(["Item", "Quantity", "Rate", "Amount"])
      if at_top:
        sheet.append([label, None, None, total])
      first = 3 if at_top else 2
      for row in range(first, first + 3):
        sheet.append([f"Line {row}", row, 5, f"=B{row}*C{row}" if live else row * 5])
      if not at_top:
        sheet.append([label, None, None, total])
      if not live and name != "Unrelated label":
        rows = (2, 4) if name in {"Addition", "List"} else range(first, first + 3)
        expected.update(f"{name}!D{row}" for row in rows)
    subtotal = book["Subtotal"]
    subtotal.append(["Line 5", 6, 2, "=B6*C6"])
    subtotal.append(["Subtotal", None, None, "=SUM(D6:D6)"])
    subtotal.append(["Grand total", None, None, "=D5+D7"])
    self.assert_suspects(book, expected)

  def test_A09_measured_inputs_parameters_and_typed_total(self):
    book = Workbook()
    book.remove(book.active)
    for header in ("Qty", "Quantity", "Total Area (m2)", "Total_length", "Parameter"):
      sheet = book.create_sheet()
      sheet.append(["Item", header, "Rate", "Amount"])
      sheet.append(["A", "=2*5", 5, "=B2*C2"])
      sheet.append(["B", 3, 2, "=B3*C3"])
      sheet.append(["C", 4, 1.5, "=B4*C4"])
      sheet.append(["Total", "=SUM(B2:B4)", None, "=SUM(D2:D4)"])
    params = book.create_sheet("Parameters")
    params.append(["Parameter", "Value"])
    params.append(["Total amount", 350])
    params.append(["Unit cost", 20])
    params.append(["Total amount", 500])
    result = book.create_sheet("Typed quantity total")
    result.append(["Item", "Qty", "Rate", "Amount"])
    result.append(["Line 1", 10, 20, "=B2*C2"])
    result.append(["Line 2", 20, 10, "=B3*C3"])
    result.append(["Total", 30, None, "=SUM(D2:D3)"])
    result.append(["Budget check", "=IF(D4<Parameters!B4,1,0)"])
    self.assert_suspects(book, {"Typed quantity total!B4"})

  def test_B05_result_expression_headers(self):
    for header in ("Amount (Qty x Rate)", "Line Total = Qty * Unit Price",
                   "Cost (Area \u00d7 Rate)", "Value = Qty * Rate"):
      with self.subTest(header=header):
        book = Workbook()
        sheet = book.active
        sheet.append(["Item", "Qty", "Rate", header, "Total Area (m2)"])
        sheet.append(["A", 10, 5.5, 58, "=B2*2"])
        sheet.append(["B", 3, 2, 6, 6])
        sheet.append(["C", 4, 1.5, "=B4*C4", 8])
        sheet.append(["Total", None, None, "=SUM(D2:D4)", "=SUM(E2:E4)"])
        self.assert_suspects(book, {"Sheet!D2", "Sheet!D3"})

  def test_B05_header_row_below_titles(self):
    for header_row in (4, 10):
      with self.subTest(header_row=header_row):
        book = Workbook()
        sheet = book.active
        sheet.append(["Bill of Quantities"])
        sheet.append(["Currency: USD"])
        for _ in range(3, header_row):
          sheet.append([])
        sheet.append(["Description", "Qty", "Unit Price", "Amount", "Area"])
        first = header_row + 1
        sheet.append(["A", 3, 5, 16, 3])
        sheet.append(["B", 4, 2, f"=B{first + 1}*C{first + 1}", f"=B{first + 1}+1"])
        sheet.append(["Total", None, None, f"=SUM(D{first}:D{first + 1})",
                      f"=SUM(E{first}:E{first + 1})"])
        self.assert_suspects(book, {f"Sheet!D{first}"})

  def test_B05_total_label_suffixes_and_input_description(self):
    for label in ("Total Project Cost", "TOTAL DIRECT COST", "Total ($)",
                  "Total Cost (excl. VAT)", "Subtotal materials",
                  "Sub-total phase 1", "Grand Total after allowances", "Totalizer setting"):
      with self.subTest(label=label):
        book = Workbook()
        sheet = book.active
        sheet.append(["Item", "Qty", "Rate", "Amount"])
        sheet.append(["A", 10, 5.5, 60])
        sheet.append(["B", 3, 2, 8])
        sheet.append(["C", 4, 1.5, 10])
        sheet.append([label, None, None, "=SUM(D2:D4)"])
        inputs = book.create_sheet("Inputs")
        inputs.append(["Description", "Value"])
        inputs.append(["Unit rate", 8])
        inputs.append(["Total amount", 500])
        expected = set() if label == "Totalizer setting" else {f"Sheet!D{row}" for row in range(2, 5)}
        self.assert_suspects(book, expected)

  def test_B05_product_evidence_needs_a_strict_majority(self):
    book = Workbook()
    sheet = book.active
    sheet.append(["Item", "Qty", "Rate", "Extension", "Budget", "Supplier Quote"])
    sheet.append(["A", 1, 10, 10, 10, 10])
    sheet.append(["B", 2, 20, 40, 41, 40])
    sheet.append(["C", 3, 30, 90, 92, 92])
    sheet.append(["D", 4, 40, 163, 163, 163])
    sheet.append(["Total", None, None, "=SUM(D2:D5)", "=SUM(E2:E5)", "=SUM(F2:F5)"])
    self.assert_suspects(book, {f"Sheet!D{row}" for row in range(2, 6)})

  def test_B05_total_prefix_in_a_detail_description_preserves_inputs(self):
    book = Workbook()
    sheet = book.active
    sheet.append(["Description", "Qty", "Unit Price", "Amount"])
    sheet.append(["Survey", 4, 25, "=B2*C2"])
    sheet.append(["Total station hire", 2, 40, "=B3*C3"])
    sheet.append(["Total Project Cost", None, None, "=SUM(D2:D3)"])
    self.assert_suspects(book, set())
