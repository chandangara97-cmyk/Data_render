import unittest
from unittest.mock import patch
import mineru_scan


class ScannerAdapterTests(unittest.TestCase):
    def test_html_table_expands_cells_and_spans(self):
        rows = mineru_scan.table_rows(
            '<table><tr><th rowspan="2">Name</th><th>2026</th></tr>'
            '<tr><td>1250</td></tr></table>'
        )
        self.assertEqual(rows[0], ['Name', '2026'])
        self.assertEqual(rows[1], ['Name', '1250'])

    def test_scan_preserves_page_and_table_rows(self):
        items = [
            {'type': 'text', 'page_idx': 0, 'text': 'Balance Sheet'},
            {'type': 'table', 'page_idx': 1,
             'table_body': '<table><tr><td>Wages</td><td>500</td></tr></table>'}
        ]
        with patch.object(mineru_scan, 'as_pdf', return_value='dummy.pdf'), \
             patch.object(mineru_scan, 'run_mineru', return_value=(items, 2)):
            pages = mineru_scan.scan('dummy.pdf')
        self.assertEqual(len(pages), 2)
        self.assertEqual(pages[0][0]['cells'], ['Balance Sheet'])
        self.assertEqual(pages[1][0]['cells'], ['Wages', '500'])


if __name__ == '__main__':
    unittest.main()
