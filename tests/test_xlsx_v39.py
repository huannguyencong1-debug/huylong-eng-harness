import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from tests.test_harness import _run_embedded_script, audit_tools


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
