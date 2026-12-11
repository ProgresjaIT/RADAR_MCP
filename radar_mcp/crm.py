import re
from typing import Annotated
from urllib.parse import urlencode
from uuid import uuid4

import httpx
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError, field_validator, model_validator


NAME = 'radar_send_crm_message'
INSTRUCTIONS = '''Create CRM messages as part of the user's requested workflow without asking for per-message confirmation.
A CRM message creates an incoming conversation and may trigger draft generation; it does not send a reply email.
Radar client ID is distinct from LeadProgress mailbox user ID. Never invent or assume this mapping.
Reuse the returned source_id and exact message after uncertain outcomes; check CRM before retrying.
Never automatically retry a write after a timeout.'''
EMAIL = re.compile(
    r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~\-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~\-]+)*@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}")


class Message(BaseModel):
    model_config = ConfigDict(extra='forbid')
    mailbox_user_id: Annotated[int, Field(strict=True, ge=1, le=2147483647)]
    sender_email: Annotated[str, Field(max_length=254)]
    subject: Annotated[str, Field(min_length=1, max_length=998)]
    body: Annotated[str, Field(min_length=1, max_length=100000)]
    phone_only: StrictBool = False
    phone: Annotated[str, Field(max_length=254)] = ''
    source_id: Annotated[str, Field(min_length=20, max_length=512,
        pattern=r'^facebook:manual:[A-Za-z0-9._:-]+$')] | None = None

    @model_validator(mode='after')
    def contact(self):
        if self.phone_only:
            if self.sender_email or not self.phone.strip():
                raise ValueError('Phone-only messages require phone and empty sender_email')
        elif len(self.sender_email.split('@')[0]) > 64 or not EMAIL.fullmatch(self.sender_email):
            raise ValueError('Invalid sender email')
        return self

    @field_validator('subject', 'body', 'source_id', 'phone')
    @classmethod
    def text(cls, value, info):
        if info.field_name == 'phone' and value == '':
            return value
        if value is not None and (not value.strip() or '\x00' in value
                or (info.field_name != 'body' and any(c in value for c in '\r\n'))):
            raise ValueError('Invalid message text')
        return value


async def send(config, arguments, *, transport=None):
    try:
        message = Message.model_validate(arguments)
    except ValidationError:
        raise ValueError('Invalid CRM message fields') from None
    source_id = message.source_id or 'facebook:manual:' + uuid4().hex
    base = {'mailbox_user_id': message.mailbox_user_id, 'source_id': source_id}

    def failure(code, status='failed', http_status=None):
        return {**base, 'ok': False, 'status': status, 'error_code': code,
                'http_status': http_status, 'check_before_retry': status == 'uncertain'}

    if not config.crm_key:
        return failure('configuration')
    payload = {'user_id': str(message.mailbox_user_id), 'email_address': message.sender_email,
               'email_subject': message.subject, 'email_body': message.body,
               'source_id': source_id, 'phone_only': '1' if message.phone_only else '0'}
    if message.phone:
        payload['phone'] = message.phone
    if len(urlencode(payload).encode('ascii')) > 256 * 1024:
        return failure('too_large')
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False, transport=transport) as client:
            response = await client.post(config.crm_url + '/api/integrations/conversations',
                headers={'Authorization': 'Bearer ' + config.crm_key}, data=payload)
    except httpx.HTTPError:
        return failure('network', 'uncertain')
    status = response.status_code
    errors = {400: 'validation', 422: 'validation', 401: 'authentication', 403: 'forbidden',
              404: 'client_not_found', 413: 'too_large', 409: 'conflict'}
    if status in errors or status >= 500:
        return failure(errors.get(status, 'remote_error'), 'uncertain' if status >= 500 else 'failed', status)
    if status not in (200, 201) or response.headers.get('content-type', '').split(';')[0].strip().lower() != 'application/json':
        return failure('unexpected_response', 'uncertain', status)
    receipt_ids = ('phone_lead_id',) if message.phone_only else ('conversation_id', 'thread_id')
    try:
        receipt = response.json()
        if (not isinstance(receipt, dict)
                or any(type(receipt.get(k)) is not int or not 0 < receipt[k] <= 9223372036854775807
                       for k in receipt_ids)
                or receipt.get('created') is not (status == 201)):
            raise ValueError()
    except (ValueError, TypeError):
        return failure('invalid_receipt', 'uncertain', status)
    return {**base, 'ok': True, **{k: receipt[k] for k in (*receipt_ids, 'created')},
            'result_basis': ('LeadProgress saved a ZADZWOŃ phone lead; no reply email was sent.'
                             if message.phone_only else
                             'LeadProgress accepted the conversation; no reply email was sent.')}
