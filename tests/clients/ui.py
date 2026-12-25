"""The pages over plain HTTP: what a browser sends (form posts, cookies), without a browser.

Redirects are not followed, so a test sees each answer. Request bodies and cookies are not
attached to the report: they carry passwords and session tokens.
"""

from urllib.parse import unquote

import allure
import httpx

from tests.utils import evidence
from tests.utils.aaa import request_title
from tests.utils.environment import check_request


class UiClient:
    def __init__(
        self, base_url: str, timeout_s: float, target_env: str, token: str | None = None
    ) -> None:
        self._client = httpx.Client(base_url=base_url, timeout=timeout_s, trust_env=False)
        if token:
            self._client.cookies.set("session", token, path="/ui")
        self._target_env = target_env

    def close(self) -> None:
        self._client.close()

    def get(self, path: str) -> httpx.Response:
        return self._send("GET", path)

    def post(
        self,
        path: str,
        data: dict[str, str] | None = None,
        files: dict[str, tuple[str, bytes]] | None = None,
    ) -> httpx.Response:
        return self._send("POST", path, data, files)

    def request(self, method: str, path: str) -> httpx.Response:
        return self._send(method, path)

    def _send(
        self,
        method: str,
        path: str,
        data: dict[str, str] | None = None,
        files: dict[str, tuple[str, bytes]] | None = None,
    ) -> httpx.Response:
        with allure.step(request_title(method, path)):
            check_request(self._target_env, method, path)
            response = self._client.request(method, path, data=data, files=files)
            answer = f"{response.status_code} {response.headers.get('location', '')}\n"
            evidence.record_http(f"{method} {path}", answer + response.text)
        return response


def flash_of(response: httpx.Response) -> str:
    """The one-shot message a redirect carries, as "level|text"; "" when there is none."""
    return unquote(response.cookies.get("flash", "").strip('"'))
