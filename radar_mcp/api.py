import httpx


class RadarAPI:
    def __init__(self, config, *, transport=None):
        self.config = config
        self.transport = transport

    async def call(self, operation, arguments):
        return await self._post('/api/v1/integrations/radar/' + operation, arguments)

    async def pcuse(self, prompt):
        if not self.config.fbai_admin_password:
            raise RuntimeError('FBAI_ADMIN_PASSWORD is required for send_pcuse_prompt.')
        if not self.config.pcuse_admin_password:
            raise RuntimeError('PCUSE_ADMIN_PASSWORD is required for send_pcuse_prompt.')
        if not self.config.fbai_base_url:
            raise RuntimeError('FBAI_BASE_URL is required for send_pcuse_prompt.')
        async with httpx.AsyncClient(timeout=httpx.Timeout(30, connect=5),
                follow_redirects=False, transport=self.transport) as client:
            try:
                login = await client.post(self.config.fbai_base_url + '/api/v1/auth/login',
                    json={'username': 'admin', 'password': self.config.fbai_admin_password})
                if not login.is_success:
                    raise RuntimeError(f'FBAI login failed (HTTP {login.status_code}): {login.text[:1000]}')
                auth = await client.get(self.config.fbai_base_url + '/api/v1/auth/me')
                if not auth.is_success:
                    raise RuntimeError(f'FBAI session check failed (HTTP {auth.status_code}): {auth.text[:1000]}')
                try:
                    auth_data = auth.json()
                except ValueError:
                    raise RuntimeError('FBAI /api/v1/auth/me returned invalid JSON; prompt was not submitted.') from None
                csrf = auth_data.get('csrf') if isinstance(auth_data, dict) else None
                if not isinstance(csrf, str) or not csrf:
                    raise RuntimeError('FBAI /api/v1/auth/me did not return a CSRF token.')
            except httpx.RequestError as exc:
                raise RuntimeError(f'FBAI unavailable before prompt submission: {type(exc).__name__}.') from None
            try:
                response = await client.post(self.config.fbai_base_url + '/api/v1/pcuse',
                    headers={'Content-Type': 'text/plain; charset=utf-8', 'X-CSRF-Token': csrf,
                        'X-Admin-Password': self.config.pcuse_admin_password},
                    content=prompt.encode('utf-8'))
            except httpx.RequestError as exc:
                raise RuntimeError(f'FBAI request failed during prompt submission ({type(exc).__name__}); outcome may be unknown. Check PCUse state before retrying.') from None
        if not response.is_success:
            raise RuntimeError(f'FBAI returned HTTP {response.status_code}: {response.text[:1000]}')
        try:
            result = response.json()
        except ValueError:
            raise RuntimeError(f'FBAI returned invalid JSON (HTTP {response.status_code}): {response.text[:1000]}') from None
        if not isinstance(result, dict):
            raise RuntimeError(f'FBAI returned an unexpected response (HTTP {response.status_code}): {response.text[:1000]}')
        return result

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
