"""OpenRouter routing and namespaced-model compatibility without paid requests."""
import os
import json
from email.message import Message
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import openai_api as api


class OpenRouterTests(unittest.TestCase):
    def test_json_mode_mentions_json_in_actual_input_and_keeps_token_cap(self):
        calls = []
        class Response:
            headers = Message()
            headers['Content-Type'] = 'application/json'
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, *args): return b'{"status":"completed"}'
        class Opener:
            def open(self, req, **kwargs):
                calls.append(json.loads(req.data))
                return Response()
        with patch.object(api, 'opener_for', return_value=Opener()):
            api.request('fake-key', 'https://openrouter.ai/api/v1', 'responses',
                        {'input': '{}', 'text': {'format': {'type': 'json_object'}}, 'max_output_tokens': 128})
        self.assertIn('JSON', calls[0]['input'])
        self.assertEqual(calls[0]['max_output_tokens'], 128)

    def test_openrouter_base_uses_api_prefix(self):
        for value in ['https://openrouter.ai', 'https://openrouter.ai/v1',
                      'https://openrouter.ai/api', 'https://openrouter.ai/api/v1/responses']:
            self.assertEqual(api.normalize_base(value), 'https://openrouter.ai/api/v1')
        self.assertEqual(api.normalize_base('https://example.com/v1'), 'https://example.com/v1')

    def test_system_proxy_only_applies_to_openrouter(self):
        with patch.dict(os.environ, {'OPENAI_PROXY': ''}), patch.object(api, 'ProxyHandler') as proxy:
            api.opener_for('https://openrouter.ai/api/v1')
            proxy.assert_called_once_with()
            proxy.reset_mock()
            self.assertIs(api.opener_for('https://agi.tongji.edu.cn/v1'), api.DIRECT)
            self.assertIs(api.opener_for(), api.DIRECT)
            proxy.assert_not_called()

    def test_explicit_proxy_overrides_system(self):
        with patch.dict(os.environ, {'OPENAI_PROXY': 'http://127.0.0.1:9999'}), patch.object(api, 'ProxyHandler') as proxy:
            api.opener_for('https://openrouter.ai/api/v1')
            proxy.assert_called_once_with({'http': 'http://127.0.0.1:9999', 'https': 'http://127.0.0.1:9999'})

    def test_gpt_namespace_preserves_model_id_and_reasoning(self):
        entry = api.describe({'id': 'openai/gpt-6.2-sol'})
        self.assertEqual(entry['id'], 'openai/gpt-6.2-sol')
        self.assertTrue(entry['capabilities']['responses'])
        self.assertTrue(entry['capabilities']['reasoning'])
        response = {'status': 'completed', 'output': [{'type': 'message', 'content': [
            {'type': 'output_text', 'text': '{"ok":true}'}]}]}
        with patch.object(api, 'request', return_value=response) as request:
            api.respond('fake-key', 'https://openrouter.ai/api/v1',
                        {'model': entry['id'], 'effort': 'high'}, 'test', {})
        body = request.call_args.args[3]
        self.assertEqual(body['model'], entry['id'])
        self.assertEqual(body['reasoning']['effort'], 'high')


if __name__ == '__main__':
    unittest.main()
