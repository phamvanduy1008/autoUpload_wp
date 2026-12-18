import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from auto_upload.content.product_assets import match_photos
from auto_upload.credentials import move_credentials
from auto_upload.pricing import calculate_prices


class MemoryVault:
    def __init__(self, reject=False):
        self.values = {}
        self.reject = reject

    def set_password(self, service, key, value):
        self.values[service, key] = value

    def get_password(self, service, key):
        return None if self.reject else self.values.get((service, key))


class WorkspaceUtilitiesTest(unittest.TestCase):
    def test_vault_confirmation_precedes_plaintext_removal(self):
        source = "# Settings\r\nGEMINI_API_KEY='testing'\r\nGEMINI_MODEL=demo\r\n"
        with TemporaryDirectory() as temp, patch.dict(os.environ, GEMINI_API_KEY="testing"):
            path = Path(temp)/".env"
            path.write_bytes(source.encode())
            with self.assertRaises(ValueError):
                move_credentials(path, MemoryVault(reject=True), "", "")
            self.assertEqual(path.read_bytes(), source.encode())
            self.assertEqual(move_credentials(path, MemoryVault(), "", ""), 1)
            self.assertEqual(path.read_bytes(), b"# Settings\r\nGEMINI_MODEL=demo\r\n")
            self.assertNotIn("GEMINI_API_KEY",os.environ)

    def test_match_requires_unique_exact_sku(self):
        with TemporaryDirectory() as temp:
            for filename in ("A.png","A.jpg","B.png","LongC.png"):
                (Path(temp)/filename).touch()
            self.assertEqual(match_photos(temp,["A","B","C"]),{"B":Path(temp)/"B.png"})

    def test_formula_uses_wholesale_and_rounds_up(self):
        data=[{"Mã sản phẩm":"A","Giá quy đổi (VND)":{"Đơn giá sỉ":18900}},
              {"Mã sản phẩm":"B","Giá quy đổi (VND)":{"Giá bán lẻ đề xuất":20000}}]
        self.assertEqual(calculate_prices(data,30,5000),({"A":25000},["B"]))
