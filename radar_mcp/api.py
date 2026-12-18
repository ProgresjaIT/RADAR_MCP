import httpx


class RadarAPI:
    def __init__(self, config, *, transport=None):
        self.config = config
        self.transport = transport

    async def call(self, operation, arguments):
        return await self._post('/api/v1/integrations/radar/' + operation, arguments)

    async def pcuse(self, body):
        password = self.config.pcuse_admin_password
        if not password:
            raise RuntimeError('PCUSE_ADMIN_PASSWORD is required for radar_pcuse.')
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10),
                    follow_redirects=False, transport=self.transport) as client:
                headers = {'Authorization': 'Bearer ' + self.config.api_token}
                auth = await client.get(self.config.api_url + '/api/v1/auth/me', headers=headers)
                auth.raise_for_status()
                csrf = auth.json().get('csrf')
                if not isinstance(csrf, str) or not csrf:
                    raise RuntimeError('RADAR API did not return a CSRF token.')
                response = await client.post(self.config.api_url + '/api/v1/pcuse',
                    headers={**headers, 'Content-Type': 'text/plain', 'X-CSRF-Token': csrf,
                        'X-Admin-Password': password}, content=body)
        except httpx.HTTPError:
            raise RuntimeError('RADAR API unavailable; outcome may be unknown. Check state before retrying.') from None
        return {'status_code': response.status_code, 'body': response.text}

    async def _post(self, path, arguments):
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10),
                    follow_redirects=False, transport=self.transport) as client:
                response = await client.post(
                    self.config.api_url + path,
                    headers={'Authorization': 'Bearer ' + self.config.api_token}, json=arguments)
        except httpx.HTTPError:
            raise RuntimeError('RADAR API unavailable; outcome may be unknown. Check state before retrying a write.') from None
        if response.status_code != 200:
            try:
                error = response.json()
            except ValueError:
                error = None
            if (response.status_code < 500 and isinstance(error, dict)
                    and error.get('code') == 'radar_api_error' and isinstance(error.get('error'), str)):
                raise ValueError(error['error'])
            raise RuntimeError(f'RADAR API failed (HTTP {response.status_code}); check state before retrying a write.')
        try:
            result = response.json()
            if not isinstance(result, dict):
                raise ValueError()
        except ValueError:
            raise RuntimeError('Invalid RADAR API response; check state before retrying a write.') from None
        return result
