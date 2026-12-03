"""Bounded HTTP-only backend client. No automatic replay of payment requests."""

import json
from uuid import UUID
import httpx


class BackendError(Exception):
    def __init__(self, code="upstream_unavailable"):
        self.code = code
        super().__init__(code)


class BackendClient:
    def __init__(self, settings, *, transport=None):
        self.client = httpx.AsyncClient(
            base_url=settings.backend_url + "/api/internal/telegram/",
            headers={"Authorization": "Bearer " + settings.service_token},
            timeout=httpx.Timeout(10),
            follow_redirects=False,
            trust_env=False,
            transport=transport,
        )

    async def close(self):
        await self.client.aclose()

    async def request(self, route, payload, *, pdf=False):
        limit = 16 * 1024 * 1024 if pdf else 2 * 1024 * 1024
        try:
            async with self.client.stream("POST", route, json=payload) as response:
                if response.status_code not in (200, 201, 202):
                    code = {
                        400: "invalid_input",
                        401: "unauthorized",
                        403: "permission_denied",
                        404: "not_found",
                        409: "conflict",
                        429: "rate_limited",
                    }.get(response.status_code, "upstream_unavailable")
                    raise BackendError(code)
                content = bytearray()
                async for chunk in response.aiter_bytes():
                    content.extend(chunk)
                    if len(content) > limit:
                        raise BackendError("invalid_response")
                if pdf:
                    if (
                        response.headers.get("Content-Type", "").split(";")[0]
                        != "application/pdf"
                        or not content.startswith(b"%PDF-")
                        or not content.rstrip().endswith(b"%%EOF")
                    ):
                        raise BackendError("invalid_response")
                    return bytes(content)
                value = json.loads(content)
                if not isinstance(value, (dict, list)):
                    raise BackendError("invalid_response")
                return value
        except (httpx.HTTPError, ValueError, TypeError):
            raise BackendError("upstream_unavailable") from None

    async def user(self, route, user_id, chat_id, **values):
        if (
            type(user_id) is not int
            or type(chat_id) is not int
            or not 0 < user_id == chat_id
        ):
            raise BackendError("permission_denied")
        allowed = {
            "link/consume/",
            "contracts/",
            "extension-quote/",
            "extend/",
            "payments/",
            "documents/",
            "documents/download/",
        }
        if route not in allowed:
            raise BackendError("invalid_input")
        return await self.request(
            route,
            {"telegram_user_id": user_id, "chat_id": chat_id, **values},
            pdf=route == "documents/download/",
        )

    async def claim(self):
        return await self.request("notifications/claim/", {"limit": 20})

    async def result(self, notice_id, **values):
        identifier = UUID(str(notice_id))
        return await self.request(f"notifications/{identifier}/result/", values)
