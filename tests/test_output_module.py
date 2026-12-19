# tests.test_output_module
#
# MIT License
#
# Copyright (c) 2026 Mr. Walls
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
#


"""Test harness for output modules.

This module tests the internal output components and their helpers.

1. Test the field helpers of create_licenses_table (output.tables).
2. Test the column order of create_summary_table (output.tables).

"""

from . import unittest

# MARK: Test Classes
from ._test_output_tables import (
    CreateLicensesTableHelperTests,  # noqa: F401 -- Import as part of test API
    CreateSummaryTableTests,  # noqa: F401 -- Import as part of test API
)

if __name__ == "__main__":
    # Run tests with unittest
    unittest.main(verbosity=2)


class CSVFormulaGuardTests(unittest.TestCase):
    """Tests for the CSV formula-injection guard (see GHI #490)."""

    def test_formula_shaped_cells_get_prefixed(self) -> None:
        from piplicenses.output._csv import CSVPrettyTable

        table = CSVPrettyTable(["Name", "Author"])
        table.add_row(["example", '=HYPERLINK("http://evil", "x")'])
        table.add_row(["pkg", "+cmd|'/c calc'!A0"])
        table.add_row(["pkg2", "-2+3+cmd|'/c calc'!A0"])
        table.add_row(["pkg3", "@SUM(1+1)"])
        result = table.get_string()
        self.assertIn("'=HYPERLINK", result)
        self.assertIn("'+cmd", result)
        self.assertIn("'-2+3", result)
        self.assertIn("'@SUM", result)

    def test_tab_prefix_guarded_at_helper_level(self) -> None:
        # prettytable expands leading tabs into spaces before cells reach
        # the CSV quoting pass, so the tab leg is covered at the helper
        # boundary rather than through a table row.
        from piplicenses.output._csv import _sanitize_cell_value

        self.assertEqual(
            _sanitize_cell_value("\tWEBSERVICE(x)"), "'\tWEBSERVICE(x)"
        )

    def test_carriage_return_prefix_guarded(self) -> None:
        # OWASP lists the carriage return next to the tab for this problem.
        from piplicenses.output._csv import _sanitize_cell_value

        self.assertEqual(
            _sanitize_cell_value("\rWEBSERVICE(x)"), "'\rWEBSERVICE(x)"
        )

    def test_normal_cells_unchanged(self) -> None:
        from piplicenses.output._csv import CSVPrettyTable

        table = CSVPrettyTable(["Name", "License"])
        table.add_row(["example", "MIT"])
        table.add_row(["dash-middle", "Apache-2.0"])
        table.add_row(["plus-in-middle", "a+b"])
        result = table.get_string()
        self.assertIn('"MIT"', result)
        self.assertIn('"Apache-2.0"', result)
        self.assertIn('"a+b"', result)
        self.assertNotIn("'=HYPERLINK", result)

    def test_formula_cells_still_quote_escaped(self) -> None:
        from piplicenses.output._csv import CSVPrettyTable

        table = CSVPrettyTable(["Name", "Author"])
        table.add_row(["example", '=HYPERLINK("http://evil","say ""hi""")'])
        result = table.get_string()
        self.assertIn("'=HYPERLINK", result)
        self.assertIn('""hi""', result)
