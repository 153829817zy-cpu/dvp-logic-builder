import unittest
from unittest.mock import Mock, patch

from services.rdmp_client import RdmpAuthenticationError, RdmpClient


class RdmpClientAuthenticationTests(unittest.TestCase):
    def test_rdmp_business_timeout_message_is_auth_error(self):
        self.assertTrue(RdmpClient._is_auth_error({
            'code': 10001,
            'message': '登录已超时，请您重新登录',
        }))

    def test_auth_error_fails_fast_when_token_cannot_be_renewed(self):
        response = Mock(status_code=200)
        response.json.return_value = {'code': 10001, 'message': '用户未登录'}
        client = RdmpClient('http://rdmp.test', 'expired-token')

        with patch('services.rdmp_client.requests.request', return_value=response), \
             patch.object(client, '_try_renew_token', return_value=False):
            with self.assertRaises(RdmpAuthenticationError):
                client.list_crf_projects()


if __name__ == '__main__':
    unittest.main()
