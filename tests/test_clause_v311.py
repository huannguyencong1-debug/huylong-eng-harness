# Copyright 2026 Contributors
# SPDX-License-Identifier: Apache-2.0

import unittest

if __package__:
  from .test_harness import audit_tools
else:
  from test_harness import audit_tools


class TestClauseV311(unittest.TestCase):
  def assert_citation(self, text, clause, value, error=None):
    register = [{"document": "criteria.txt", "clause": clause, "value": value}]
    result = audit_tools.audit_register_rows(register, {"criteria.txt": text})
    self.assertEqual(result["rows_verified"], int(error is None), result["precision_findings"])
    if error:
      self.assertIn(error, result["precision_counts_by_code"])

  def test_integer_heading_and_numeric_lookalikes(self):
    criteria = (
        "Design Basis\n[p.2] 4 LOADS\nLive load 100 psf.\n"
        "5 Structural Steel\nYield strength 50 ksi.\n"
        "6 MM THICK\nUse 125 psf.\n"
        "9:IN SITU CONCRETE\nStrength 4000 psi.\n"
    )
    self.assert_citation(criteria, "4", "100 psf")
    self.assert_citation(criteria, "5", "50 ksi")
    self.assert_citation(criteria, "9", "4000 psi")
    self.assert_citation(criteria, "4", "50 ksi", "CROSS_CLAUSE_VALUE_MISMATCH")
    for clause in ("6", "7", "25", "A"):
      with self.subTest(clause=clause):
        self.assert_citation(criteria, clause, "125 psf", "CLAUSE_NOT_FOUND")

  def test_decimal_clause_bounds_adjacent_and_parent_sections(self):
    criteria = (
        "3.0 GEOMETRY\nSpan is 18 m.\n"
        "3.1 Loads\nFloor 100 psf; roof 25 psf.\n"
        "3.1.1 Snow\nSnow surcharge 30 psf.\n"
        "3.2 Steel\n50 ksi.\n"
        "4 MATERIALS\nStrength is 65 ksi.\n"
    )
    self.assert_citation(criteria, "3.1", "100 psf; 25 psf")
    self.assert_citation(criteria, "3.1", "30 psf")
    self.assert_citation(criteria, "3.1.1", "30 psf")
    self.assert_citation(criteria, "3.2", "50 ksi")
    for clause, value in (
        ("3.1", "18 m"), ("3.1", "50 ksi"), ("3.1.1", "100 psf"),
        ("3.1.1", "50 ksi"), ("3.2", "30 psf"), ("3.2", "65 ksi"),
    ):
      with self.subTest(clause=clause, value=value):
        self.assert_citation(criteria, clause, value, "CROSS_CLAUSE_VALUE_MISMATCH")

  def test_keyword_and_last_item_do_not_borrow_values(self):
    for next_heading in ("Clause 5. Steel", "Section 5 Steel", "1.5 Steel", "\nSTRUCTURAL STEEL"):
      with self.subTest(next_heading=next_heading):
        criteria = (
            "1.4 Loads\n"
            "1. Floor load 100 psf.\n"
            "2. Roof load 25 psf.\n"
            f"{next_heading}\n"
            "Yield strength 50 ksi.\n"
        )
        reference = "5" if next_heading.startswith(("Clause", "Section")) else next_heading.strip()
        if next_heading.startswith("1.5"):
          reference = "1.5"
        self.assert_citation(criteria, "2", "25 psf")
        self.assert_citation(criteria, reference, "50 ksi")
        self.assert_citation(criteria, "2", "50 ksi", "CROSS_CLAUSE_VALUE_MISMATCH")
        if reference == "5":
          self.assert_citation(criteria, "5", "25 psf", "CROSS_CLAUSE_VALUE_MISMATCH")

  def test_item_keeps_indented_children(self):
    criteria = (
        "4. Concrete: 4000 psi.\n"
        "5. Structural steel:\n"
        "   (1) Wide flange: 50 ksi.\n"
        "   (2) HSS: 55 ksi.\n"
        "6. Roof snow: 25 psf.\n"
    )
    self.assert_citation(criteria, "5", "50 ksi; 55 ksi")
    self.assert_citation(criteria, "4", "50 ksi", "CROSS_CLAUSE_VALUE_MISMATCH")
    self.assert_citation(criteria, "5", "25 psf", "CROSS_CLAUSE_VALUE_MISMATCH")

  def test_decimal_reference_on_its_own_line_and_wrapped_heading(self):
    inline = (
        "Earlier material required 3250 psi.\n"
        "Concrete shall comply with 3.2 and shall be 4000 psi minimum.\n"
        "Next material requires 6000 psi.\n"
    )
    self.assert_citation(inline, "3.2", "4000 psi")
    for value in ("3250 psi", "6000 psi"):
      with self.subTest(value=value):
        self.assert_citation(inline, "3.2", value, "CROSS_CLAUSE_VALUE_MISMATCH")
    self.assert_citation("Section\n3.2 Concrete\n[p.4]\nStrength 4000 psi.", "Section 3.2", "4000 psi")

  def test_decimal_labels_are_bounded_but_measurements_are_not_headings(self):
    criteria = (
        "3.1:Concrete\n"
        "1.5 m clearance for forklifts.\n"
        "Minimum strength 4000 psi.\n"
        "3.2) Steel\n"
        "Yield 50 ksi. Comply with 3.1 and use 65 ksi where specified.\n"
        "3.3. Roof Loads\n"
        "Roof snow 25 psf.\n"
    )
    self.assert_citation(criteria, "3.1", "4000 psi")
    self.assert_citation(criteria, "3.2", "50 ksi")
    self.assert_citation(criteria, "3.3", "25 psf")
    for clause, value in (("3.1", "50 ksi"), ("3.1", "65 ksi"), ("3.2", "25 psf")):
      with self.subTest(clause=clause, value=value):
        self.assert_citation(criteria, clause, value, "CROSS_CLAUSE_VALUE_MISMATCH")

  def test_D04_clause_stays_open_for_tables_notes_and_list_items(self):
    criteria = (
        "3.2 Concrete\nTable 1 - Minimum strengths\nNOTE 1 Guidance\n"
        "Note 2: Exposure class controls.\n1 Footings\n2 LAYERS OF REBAR\n"
        "Use 4000 psi.\n3.2.1 Slabs\nUse 4500 psi.\n"
        "3.3 Steel\nYield 50 ksi.\n4 Roof loads\nUse 25 psf.\n"
    )
    for clause, value in (("3.2", "4000 psi"), ("3.2", "4500 psi")):
      with self.subTest(clause=clause, value=value):
        self.assert_citation(criteria, clause, value)
    for clause, value in (("3.2", "50 ksi"), ("3.3", "25 psf"), ("3.2.1", "4000 psi")):
      with self.subTest(clause=clause, value=value):
        self.assert_citation(criteria, clause, value, "CROSS_CLAUSE_VALUE_MISMATCH")
    table = "3.2 Concrete\nTable 1 - Minimum strengths\nFootings 4000 psi.\n3.3 Steel\nYield 50 ksi.\n"
    self.assert_citation(table, "Table 1", "4000 psi")
    self.assert_citation(table, "Table 1", "50 ksi", "CROSS_CLAUSE_VALUE_MISMATCH")

  def test_D05_heading_syntax_and_reference_priority(self):
    cases = (
        ("M47", "5 anchors shall be provided.\nMinimum strength 4000 psi.",
         "5", "4000 psi", "CLAUSE_NOT_FOUND"),
        ("M54", "Section 3.2 Concrete\nUse 4000 psi.\n3.3 Steel\nSteel follows Section 3.2 at 50 ksi.",
         "Section 3.2", "50 ksi", "CROSS_CLAUSE_VALUE_MISMATCH"),
        ("M57", "Section 3.2 Concrete\nUse 4000 psi.\n3.3 Steel refers to Section 3.2 at 50 ksi.",
         "Section 3.2", "50 ksi", "CROSS_CLAUSE_VALUE_MISMATCH"),
        ("M59", "Section 4 Concrete\nUse 4000 psi.\n5 Steel\nSteel follows Section 4 at 50 ksi.",
         "4", "50 ksi", "CROSS_CLAUSE_VALUE_MISMATCH"),
        ("M61", "3.2 Concrete\nSection 3.8-1 reference\nUse 4000 psi.\n3.3 Steel\nYield 50 ksi.",
         "3.2", "4000 psi", None),
        ("M62", "3.1\nLOADS\nFloor 100 psf.\n3.2\nSTEEL\nYield 50 ksi.",
         "3.1", "100 psf", None),
    )
    for mutant, criteria, clause, value, error in cases:
      with self.subTest(mutant=mutant):
        self.assert_citation(criteria, clause, value, error)
