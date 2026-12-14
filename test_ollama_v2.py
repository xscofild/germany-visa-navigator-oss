import json
import socket
import unittest
from unittest.mock import MagicMock, patch

from visa_v2.local_ai import MAX_RESPONSE_BYTES, OllamaClient, OllamaError


SCHEMA = {
    'type': 'object',
    'properties': {'amount': {'type': 'number'}},
    'required': ['amount'],
    'additionalProperties': False,
}


class OllamaClientTests(unittest.TestCase):
    def test_transient_first_chat_can_retry_once_with_a_bounded_timeout(self):
        for error in ('timeout', 'http_500'):
            with self.subTest(error=error), patch('visa_v2.local_ai.http.client.HTTPConnection') as connection:
                first, second = MagicMock(), MagicMock()
                connection.side_effect = [first, second]
                good = second.getresponse.return_value.__enter__.return_value
                good.status = 200
                good.read.return_value = b'{"done":true,"message":{"content":"{\\"amount\\":1}"}}'
                if error == 'timeout':
                    first.getresponse.side_effect = TimeoutError()
                else:
                    first.getresponse.return_value.__enter__.return_value.status = 500
                client = OllamaClient(timeout=180)
                self.assertEqual(client.extract('Read the number.', 'Amount: 1', SCHEMA), {'amount': 1})
                self.assertEqual([call.kwargs['timeout'] for call in connection.call_args_list], [180, 60])
                self.assertEqual(first.request.call_args, second.request.call_args)
                first.close.assert_called_once()
                second.close.assert_called_once()

    def test_persistent_server_error_does_not_retry_for_each_document(self):
        client = OllamaClient()
        with patch('visa_v2.local_ai.http.client.HTTPConnection') as connection:
            connection.return_value.getresponse.return_value.__enter__.return_value.status = 500
            for value, calls in [(1, 2), (2, 3)]:
                with self.assertRaisesRegex(OllamaError, 'HTTP 500'):
                    client.extract('Read the number.', f'Amount: {value}', SCHEMA)
                self.assertEqual(connection.call_count, calls)

    def test_reject_untrusted_address_and_cloud_models(self):
        for endpoint in (
            'https://ollama.com',
            'http://192.168.0.2:11434',
            'http://caller@localhost:11434',
            'http://localhost:11434/api',
            'http://localhost:11434?x=1',
        ):
            with self.subTest(endpoint=endpoint), self.assertRaises(OllamaError):
                OllamaClient(endpoint=endpoint)
        for name in ('qwen3:cloud', 'qwen3-cloud:latest', 'host.example/model:1'):
            with self.subTest(name=name), self.assertRaises(OllamaError):
                OllamaClient(model=name)

    def test_public_dns_result_cannot_receive_document(self):
        with (
            patch('visa_v2.local_ai.socket.getaddrinfo', return_value=[
                (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('1.1.1.1', 11434)),
            ]),
            patch('visa_v2.local_ai.http.client.HTTPConnection') as connection,
        ):
            with self.assertRaises(OllamaError):
                OllamaClient(endpoint='http://ollama:11434').extract('Read the number.', 'Salary: 52 320', SCHEMA)
            connection.assert_not_called()

    def test_chat_uses_schema_without_following_redirect(self):
        client = OllamaClient(endpoint='http://localhost:11995', model='qwen3:4b', timeout=7)
        with patch('visa_v2.local_ai.http.client.HTTPConnection') as connection:
            http = connection.return_value
            response = http.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b'{"done":true,"message":{"content":"{\\"amount\\":52320}"}}'
            self.assertEqual(client.extract('Read the number.', 'Зарплата: 52 320', SCHEMA), {'amount': 52320})
            connection.assert_called_once_with('127.0.0.1', 11995, timeout=7)
            sent = json.loads(http.request.call_args.kwargs['body'])
            self.assertEqual(http.request.call_args.args, ('POST', '/api/chat'))
            self.assertEqual(sent['format'], SCHEMA)
            self.assertEqual(sent['messages'][1]['content'], 'Зарплата: 52 320')
            self.assertFalse(sent['stream'])
            http.request.reset_mock()
            response.status = 307
            with self.assertRaises(OllamaError):
                client.extract('Read the number.', 'Зарплата: 52 320', SCHEMA)
            self.assertEqual(http.request.call_count, 1)

    def test_malformed_overflowed_and_incomplete_results_are_rejected(self):
        results = (
            {'done': True, 'message': {'content': '{"amount":"52320"}'}},
            {'done': True, 'message': {'content': '{"amount":52320,"amount":100000}'}},
            {'done': True, 'message': {'content': '{"amount":1e9999}'}},
            {'done': True, 'message': {'content': '{"amount":Infinity}'}},
            {'done': True, 'done_reason': 'length', 'message': {'content': '{"amount":52320}'}},
        )
        client = OllamaClient()
        with patch('visa_v2.local_ai.http.client.HTTPConnection') as connection:
            response = connection.return_value.getresponse.return_value.__enter__.return_value
            response.status = 200
            for result in results:
                response.read.return_value = json.dumps(result).encode()
                with self.subTest(result=result), self.assertRaises(OllamaError):
                    client.extract('Read the number.', 'Salary: 52 320', SCHEMA)
            response.read.return_value = b' ' * (MAX_RESPONSE_BYTES + 1)
            with self.assertRaises(OllamaError):
                client.extract('Read the number.', 'Salary: 52 320', SCHEMA)


if __name__ == '__main__':
    unittest.main()
