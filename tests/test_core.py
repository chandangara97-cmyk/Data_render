"""Fast regression tests that do not require the MinerU model runtime."""
import unittest

import truescan
from mineru_scan import table_rows


class FormattingTests(unittest.TestCase):
    def test_amount_round_trip(self):
        value, fmt = truescan.typed('1,234.00')
        self.assertEqual(value, 1234.0)
        self.assertEqual(truescan.show(value, fmt), '1,234.00')

    def test_indian_amount_round_trip(self):
        value, fmt = truescan.typed('12,34,567.89')
        self.assertEqual(truescan.show(value, fmt), '12,34,567.89')

    def test_negative_amount_round_trip(self):
        value, fmt = truescan.typed('(1,234.50)')
        self.assertEqual(value, -1234.5)
        self.assertEqual(truescan.show(value, fmt), '(1,234.50)')


class MinerUTableTests(unittest.TestCase):
    def test_basic_table(self):
        markup = '<table><tr><th>Name</th><th>Amount</th></tr><tr><td>A</td><td>10</td></tr></table>'
        self.assertEqual(table_rows(markup), [['Name', 'Amount'], ['A', '10']])

    def test_rowspan_and_colspan(self):
        markup = ('<table><tr><td rowspan="2">Group</td><td colspan="2">Totals</td></tr>'
                  '<tr><td>Current</td><td>Previous</td></tr></table>')
        self.assertEqual(table_rows(markup), [
            ['Group', 'Totals', ''],
            ['', 'Current', 'Previous'],
        ])


if __name__ == '__main__':
    unittest.main()
