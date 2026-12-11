import unittest
from urllib.parse import parse_qs

import httpx

from radar_mcp.config import Config
from radar_mcp.server import create_app


class CRMTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.requests = []
        self.config = Config(api_url='https://radar.example.com', api_token='x' * 32,
                             crm_key='test-key', allow_writes=True)
        self.arguments = dict(mailbox_user_id=42, sender_email='contact@example.com',
                              subject='Subject', body='Message')

    def app(self, handler=None):
        def accepted(request):
            self.requests.append(request)
            phone_only = parse_qs(request.content.decode()).get('phone_only') == ['1']
            return httpx.Response(201, json=(dict(phone_lead_id=12, created=True) if phone_only
                                            else dict(conversation_id=1, thread_id=2, created=True)))
        return create_app(self.config, crm_transport=httpx.MockTransport(handler or accepted))

    async def test_send_without_confirmation(self):
        app = self.app()
        tool = next(t for t in await app.list_tools() if t.name == 'radar_send_crm_message')
        self.assertNotIn('confirmed', tool.inputSchema['properties'])
        self.assertEqual(tool.inputSchema['properties']['phone_only']['type'], 'boolean')
        self.assertFalse(tool.inputSchema['properties']['phone_only']['default'])
        self.assertNotIn('phone_only', tool.inputSchema['required'])
        self.assertFalse(tool.annotations.readOnlyHint)
        self.assertFalse(tool.annotations.destructiveHint)
        _, result = await app.call_tool(tool.name, self.arguments)
        self.assertTrue(result['ok'])
        self.assertEqual(len(self.requests), 1)
        payload = parse_qs(self.requests[0].content.decode())
        self.assertEqual(payload['user_id'], ['42'])
        self.assertEqual(payload['email_body'], ['Message'])
        self.assertEqual(payload['source_id'], [result['source_id']])
        self.assertEqual(payload['phone_only'], ['0'])

    async def test_phone_only_form(self):
        app = self.app()
        tool = next(t for t in await app.list_tools() if t.name == 'radar_send_crm_message')
        self.assertEqual(tool.inputSchema['properties']['phone']['type'], 'string')
        self.assertNotIn('minLength', tool.inputSchema['properties']['sender_email'])
        _, result = await app.call_tool(tool.name, {
            **self.arguments, 'mailbox_user_id': 311, 'sender_email': '',
            'phone': '+48 123 456 789', 'phone_only': True})
        self.assertTrue(result['ok'])
        self.assertEqual(result['phone_lead_id'], 12)
        self.assertNotIn('conversation_id', result)
        self.assertIn('ZADZWOŃ', result['result_basis'])
        request = self.requests[0]
        self.assertEqual(request.headers['content-type'], 'application/x-www-form-urlencoded')
        payload = parse_qs(request.content.decode(), keep_blank_values=True)
        self.assertEqual(payload['user_id'], ['311'])
        self.assertEqual(payload['email_address'], [''])
        self.assertEqual(payload['phone'], ['+48 123 456 789'])
        self.assertEqual(payload['phone_only'], ['1'])

    async def test_phone_retry_receipt(self):
        def existing(request):
            self.requests.append(request)
            return httpx.Response(200, json=dict(phone_lead_id=12, created=False))
        _, result = await self.app(existing).call_tool('radar_send_crm_message', {
            **self.arguments, 'sender_email': '', 'phone': '+48 123 456 789',
            'phone_only': True, 'source_id': 'facebook:manual:phone-retry'})
        self.assertTrue(result['ok'])
        self.assertFalse(result['created'])
        self.assertEqual(result['phone_lead_id'], 12)
        self.assertEqual(len(self.requests), 1)

    async def test_invalid_or_wrong_mode_receipt_is_uncertain(self):
        for phone_only, receipt in (
            (True, dict(conversation_id=1, thread_id=2, created=True)),
            (False, dict(phone_lead_id=12, created=True)),
            (True, dict(phone_lead_id=True, created=True)),
            (True, dict(phone_lead_id=0, created=True)),
            (True, dict(phone_lead_id=12, created=False)),
        ):
            with self.subTest(phone_only=phone_only, receipt=receipt):
                def invalid(request):
                    return httpx.Response(201, json=receipt)
                _, result = await self.app(invalid).call_tool('radar_send_crm_message', {
                    **self.arguments, 'sender_email': '' if phone_only else 'contact@example.com',
                    'phone': '+48 123 456 789', 'phone_only': phone_only})
                self.assertFalse(result['ok'])
                self.assertEqual(result['error_code'], 'invalid_receipt')
                self.assertTrue(result['check_before_retry'])

    async def test_invalid_contact_does_not_send(self):
        for fields in (
            {'sender_email': ''},
            {'phone_only': True, 'sender_email': ''},
            {'phone_only': True, 'sender_email': '', 'phone': '   '},
            {'phone_only': True, 'phone': '+48 123 456 789'},
            {'phone_only': True, 'sender_email': '', 'phone': '123\n456'},
            {'phone_only': True, 'sender_email': '', 'phone': '123\x00456'},
        ):
            with self.subTest(fields=fields):
                with self.assertRaisesRegex(Exception, 'Invalid CRM message fields'):
                    await self.app().call_tool('radar_send_crm_message',
                                               {**self.arguments, **fields})
        self.assertEqual(self.requests, [])

    async def test_email_mode_with_phone(self):
        _, result = await self.app().call_tool('radar_send_crm_message', {
            **self.arguments, 'phone_only': False, 'phone': '+48 123 456 789'})
        self.assertTrue(result['ok'])
        payload = parse_qs(self.requests[0].content.decode())
        self.assertEqual(payload['email_address'], ['contact@example.com'])
        self.assertEqual(payload['phone_only'], ['0'])
        self.assertEqual(payload['phone'], ['+48 123 456 789'])

    async def test_phone_only_requires_boolean(self):
        for value in ('true', 'false', 1, 0, None):
            with self.subTest(phone_only=value):
                with self.assertRaises(Exception):
                    await self.app().call_tool('radar_send_crm_message',
                                               {**self.arguments, 'phone_only': value})
        self.assertEqual(self.requests, [])

    async def test_invalid_email_does_not_send(self):
        with self.assertRaisesRegex(Exception, 'Invalid CRM message fields'):
            await self.app().call_tool('radar_send_crm_message',
                                       {**self.arguments, 'sender_email': 'invalid'})
        self.assertEqual(self.requests, [])

    async def test_timeout_does_not_retry(self):
        def timeout(request):
            self.requests.append(request)
            raise httpx.ReadTimeout('timeout', request=request)
        _, result = await self.app(timeout).call_tool('radar_send_crm_message', self.arguments)
        self.assertEqual(result['status'], 'uncertain')
        self.assertTrue(result['check_before_retry'])
        self.assertEqual(len(self.requests), 1)
