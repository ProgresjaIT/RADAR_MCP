import re
from typing import Annotated
from urllib.parse import urlencode
from uuid import uuid4

import httpx
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError, field_validator


NAME = 'radar_send_crm_message'
INSTRUCTIONS = '''For CRM messages, show mailbox ID, sender email, subject and full body before sending; require explicit human approval.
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
    sender_email: Annotated[str, Field(min_length=3, max_length=254)]
    subject: Annotated[str, Field(min_length=1, max_length=998)]
    body: Annotated[str, Field(min_length=1, max_length=100000)]
    confirmed: StrictBool
    source_id: Annotated[str, Field(min_length=20, max_length=512,
        pattern=r'^facebook:manual:[A-Za-z0-9._:-]+$')] | None = None

    @field_validator('sender_email')
    @classmethod
    def email(cls, value):
        if len(value.split('@')[0]) > 64 or not EMAIL.fullmatch(value):
            raise ValueError('Invalid sender email')
        return value

    @field_validator('subject', 'body', 'source_id')
    @classmethod
    def text(cls, value, info):
        if value is not None and (not value.strip() or '\x00' in value
                or (info.field_name != 'body' and any(c in value for c in '\r\n'))):
            raise ValueError('Invalid message text')
        return value


async def send(config, arguments, *, transport=None):
    try:
        message = Message.model_validate(arguments)
    except ValidationError:
        raise ValueError('Invalid CRM message fields') from None
    if not message.confirmed:
        raise ValueError('Show all message fields and obtain explicit human approval before sending')
    source_id = message.source_id or 'facebook:manual:' + uuid4().hex
    base = {'mailbox_user_id': message.mailbox_user_id, 'source_id': source_id}

    def failure(code, status='failed', http_status=None):
        return {**base, 'ok': False, 'status': status, 'error_code': code,
                'http_status': http_status, 'check_before_retry': status == 'uncertain'}

    if not config.crm_key:
        return failure('configuration')
    payload = {'user_id': str(message.mailbox_user_id), 'email_address': message.sender_email,
               'email_subject': message.subject, 'email_body': message.body,
               'source_id': source_id, 'phone_only': '0'}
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
    try:
        receipt = response.json()
        if (not isinstance(receipt, dict)
                or any(type(receipt.get(k)) is not int or not 0 < receipt[k] <= 9223372036854775807
                       for k in ('conversation_id', 'thread_id'))
                or receipt.get('created') is not (status == 201)):
            raise ValueError()
    except (ValueError, TypeError):
        return failure('invalid_receipt', 'uncertain', status)
    return {**base, 'ok': True, **{k: receipt[k] for k in ('conversation_id', 'thread_id', 'created')},
            'result_basis': 'LeadProgress accepted the conversation; no reply email was sent.'}
