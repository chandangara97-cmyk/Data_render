import sys
import types
import unittest
from unittest.mock import patch

import scan_bridge


class FakePdf:
    def __init__(self, path=None):
        self.path = path
        self.imported = []
        self.closed = False

    @classmethod
    def new(cls):
        return cls("new")

    def __len__(self):
        return 3

    def import_pages(self, source, indices):
        self.imported = list(indices)

    def save(self, path):
        self.saved_path = path

    def close(self):
        self.closed = True


class BatchScanTest(unittest.TestCase):
    def test_scanned_pages_are_batched_once_and_restored_to_source_order(self):
        pdfium = types.SimpleNamespace(PdfDocument=FakePdf)
        text = types.SimpleNamespace(read=lambda path: [
            [{"cells": ["text page 1"]}], None, [{"cells": ["text page 3"]}]
        ])
        calls = []

        def scan(path):
            calls.append(path)
            return [[{"cells": ["ocr page 2"]}]]

        with patch.dict(sys.modules, {"pypdfium2": pdfium, "textlayer": text}), \
             patch.object(scan_bridge.mineru_scan, "scan", side_effect=scan):
            result = scan_bridge.pages("sample.pdf")

        self.assertEqual(len(calls), 1)
        self.assertEqual(result[0][0]["cells"][0], "text page 1")
        self.assertEqual(result[1][0]["cells"][0], "ocr page 2")
        self.assertEqual(result[2][0]["cells"][0], "text page 3")
        self.assertEqual(scan_bridge.PROGRESS, {"done": 3, "total": 3})


if __name__ == "__main__":
    unittest.main()
