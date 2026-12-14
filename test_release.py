import json
import os
import secrets
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from visa_v2.app import create_app
from visa_v2.local_ai import OllamaClient, OllamaError


class ReleaseTests(unittest.TestCase):
    def test_missing_secret_fails_closed(self):
        for flag in (None, '0', 'false', '1'):
            with self.subTest(flag=flag), patch.dict(os.environ, {} if flag is None else {'VISA_V2_REQUIRE_AUTH': flag}, clear=True):
                with self.assertRaises(RuntimeError):
                    create_app()

    def test_whitespace_is_not_a_password(self):
        with self.assertRaises(RuntimeError):
            create_app(password=' ' * 32)

    def test_reject_remote_model(self):
        with self.assertRaises(OllamaError):
            OllamaClient(endpoint='https://example.invalid')

    def test_default_auth(self):
        secret = secrets.token_urlsafe(32)
        with TestClient(create_app(password=secret), base_url='http://127.0.0.1') as client:
            self.assertEqual(client.get('/api/workspace').status_code, 401)
            self.assertEqual(client.get('/api/workspace', auth=('family', secret)).status_code, 200)

    def test_demo_contract(self):
        from uat_v2 import examples, ROOT
        expected = json.loads((ROOT / 'uat_expected_v2.json').read_text(encoding='utf-8'))
        self.assertEqual(set(examples()), set(expected['documents']))

