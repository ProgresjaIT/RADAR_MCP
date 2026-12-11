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
            return httpx.Response(201, json=dict(conversation_id=1, thread_id=2, created=True))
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

    async def test_phone_only_modes(self):
        for value, expected in ((True, '1'), (False, '0')):
            with self.subTest(phone_only=value):
                _, result = await self.app().call_tool('radar_send_crm_message',
                                                       {**self.arguments, 'phone_only': value})
                self.assertTrue(result['ok'])
                payload = parse_qs(self.requests[-1].content.decode())
                self.assertEqual(payload['phone_only'], [expected])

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
