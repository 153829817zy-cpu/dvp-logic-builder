import unittest
from unittest.mock import patch

import requests

import services.llm_invoke as llm_invoke


class LlmInvokeCircuitBreakerTests(unittest.TestCase):
    def setUp(self):
        llm_invoke._clear_network_failure()
        self.config = {
            'api_base': 'https://example.test/v1',
            'api_key': 'test-key',
            'model_name': 'test-model',
            'api_format': 'openai_chat',
        }
        self.messages = [{'role': 'user', 'content': 'test'}]

    def tearDown(self):
        llm_invoke._clear_network_failure()

    @patch('services.llm_invoke.requests.post', side_effect=requests.ConnectionError('DNS unavailable'))
    def test_network_failure_opens_short_circuit_for_following_calls(self, post):
        first = llm_invoke.invoke_llm_chat(self.config, self.messages, timeout=1)
        second = llm_invoke.invoke_llm_chat(self.config, self.messages, timeout=1)

        self.assertFalse(first['success'])
        self.assertIn('网络错误', first['error'])
        self.assertFalse(second['success'])
        self.assertIn('暂时不可达', second['error'])
        self.assertEqual(post.call_count, 1)

    @patch('services.llm_invoke.requests.post', side_effect=requests.ConnectionError('DNS unavailable'))
    def test_incomplete_config_does_not_open_network_circuit(self, post):
        result = llm_invoke.invoke_llm_chat({'api_base': ''}, self.messages)

        self.assertEqual(result['error'], '大模型配置不完整')
        self.assertEqual(post.call_count, 0)
        self.assertEqual(llm_invoke._network_circuit_error(), '')
