"""Tests for Windows DPAPI-encrypted browser-style API credential vault."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import api_vault
import app


class ApiVaultTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.vault_file = Path(self.temp.name) / "api_vault.dpapi"
        self.patcher = patch.object(api_vault, "_vault_path", return_value=self.vault_file)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.temp.cleanup()

    def test_save_list_resolve_and_delete_credentials(self):
        self.assertEqual(api_vault.list_entries(), [])
        saved = api_vault.save_entry("main", "https://openrouter.ai/api/v1", "test-demo-key-secret-1234567890", "OpenRouter 主力")
        self.assertTrue(api_vault.is_token(saved["token"]))
        self.assertEqual(saved["base_url"], "https://openrouter.ai/api/v1")
        self.assertNotIn("secret-1234567890", saved["key_hint"])
        self.assertTrue(self.vault_file.is_file())
        # Raw file bytes must be encrypted on Windows (plaintext key never on disk)
        self.assertNotIn(b"secret-1234567890", self.vault_file.read_bytes())

        listed = api_vault.list_entries()
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["token"], saved["token"])

        resolved = app.validate_key(saved["token"], "https://openrouter.ai/api/v1")
        self.assertEqual(resolved, "test-demo-key-secret-1234567890")

        # Bound URL mismatch must reject to prevent sending key to wrong host
        with self.assertRaises(ValueError):
            app.validate_key(saved["token"], "https://evil.example.com/v1")

        self.assertTrue(api_vault.delete_entry(saved["id"]))
        self.assertEqual(api_vault.list_entries(), [])
        with self.assertRaises(ValueError):
            api_vault.resolve(saved["token"], "https://openrouter.ai/api/v1")


if __name__ == "__main__":
    unittest.main()
