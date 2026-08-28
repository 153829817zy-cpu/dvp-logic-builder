import unittest
from unittest.mock import Mock

from services.rdmp_login import RdmpLoginError, _response_json_or_error, fetch_captcha


class RdmpLoginResponseTests(unittest.TestCase):
    def test_non_json_captcha_response_has_actionable_error(self):
        response = Mock()
        response.status_code = 200
        response.headers = {'Content-Type': 'text/html; charset=utf-8'}
        response.json.side_effect = ValueError('Expecting value')
        session = Mock()
        session.get.return_value = response

        with self.assertRaisesRegex(RdmpLoginError, '非 JSON 响应.*text/html'):
            fetch_captcha(base_url='https://rdmp.example.test', session=session)

    def test_http_error_is_not_exposed_as_json_decode_error(self):
        response = Mock()
        response.status_code = 502
        response.headers = {'Content-Type': 'text/html'}

        with self.assertRaisesRegex(RdmpLoginError, 'HTTP 502'):
            _response_json_or_error(response, '获取验证码')

    def test_valid_captcha_json_is_returned(self):
        response = Mock()
        response.status_code = 200
        response.headers = {'Content-Type': 'application/json'}
        response.json.return_value = {
            'success': True,
            'data': {'uid': 'uid-1', 'captcha': 'data:image/png;base64,abc'},
        }
        session = Mock()
        session.get.return_value = response

        self.assertEqual(
            fetch_captcha(base_url='https://rdmp.example.test', session=session),
            ('uid-1', 'data:image/png;base64,abc'),
        )


if __name__ == '__main__':
    unittest.main()
