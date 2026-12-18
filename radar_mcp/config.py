import os
from dataclasses import dataclass
from urllib.parse import urlsplit


def validate_token(value, name, minimum=1):
    if len(value) < minimum or not value.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in value):
        raise ValueError(f'{name}: invalid token')
    return value


def validate_url(value, *, origin=False):
    try:
        parsed = urlsplit(value)
        parsed.port
        local = parsed.hostname in ('localhost', '127.0.0.1', '::1')
        if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
                or (parsed.scheme != 'https' and not (local and parsed.scheme == 'http'))
                or (origin and parsed.path) or any(c.isspace() for c in value)):
            raise ValueError()
    except ValueError:
        raise ValueError('Use an HTTPS URL (HTTP is allowed only on loopback), without credentials or query parameters') from None
    return value


@dataclass(frozen=True)
class Config:
    api_url: str
    api_token: str
    crm_url: str = 'https://leadprogressai.app'
    crm_key: str = ''
    allow_writes: bool = False
    fbai_base_url: str = ''
    fbai_admin_password: str = ''
    pcuse_admin_password: str = ''

    def __post_init__(self):
        validate_token(self.api_token, 'RADAR_API_TOKEN', 32)
        validate_url(self.api_url, origin=True)
        validate_url(self.crm_url, origin=True)
        if self.fbai_base_url:
            validate_url(self.fbai_base_url, origin=True)
        if urlsplit(self.crm_url).scheme != 'https':
            raise ValueError('CRM_BASE_URL requires HTTPS')
        if self.crm_key:
            validate_token(self.crm_key, 'CRM_INTEGRATION_API_KEY')

    @classmethod
    def from_env(cls):
        return cls(
            api_url=os.getenv('RADAR_API_URL', 'http://127.0.0.1:6767').rstrip('/'),
            api_token=os.getenv('RADAR_API_TOKEN', ''),
            crm_url=os.getenv('CRM_BASE_URL', 'https://leadprogressai.app').rstrip('/'),
            crm_key=os.getenv('CRM_INTEGRATION_API_KEY', ''),
            allow_writes=os.getenv('RADAR_MCP_ALLOW_WRITES') == '1',
            fbai_base_url=os.getenv('FBAI_BASE_URL', os.getenv('RADAR_API_URL', 'http://127.0.0.1:6767')).rstrip('/'),
            fbai_admin_password=os.getenv('FBAI_ADMIN_PASSWORD', ''),
            pcuse_admin_password=os.getenv('PCUSE_ADMIN_PASSWORD', ''),
        )
