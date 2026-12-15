"""Read the local magpie gateway catalogue. Never read upstream credentials."""
from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .llm_service import LLMRequestError

APP_TOKEN = "magpie-dai-pns"


def local_url() -> str:
    root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    try:
        settings = json.loads((root / "magpie" / "settings.json").read_text(encoding="utf-8-sig"))
        port = int(settings["port"])
        if not 1 <= port <= 65535:
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        port = 3425
    return f"http://127.0.0.1:{port}/v1"


def validate_url(url: str) -> str:
    try:
        parts = urlsplit(url.strip().rstrip("/"))
        if (parts.scheme == "http" and parts.hostname in {"127.0.0.1", "localhost", "::1"}
                and parts.port and parts.username is None and not parts.query
                and not parts.fragment and parts.path in ("", "/v1")):
            return f"http://{parts.netloc}/v1"
    except ValueError:
        pass
    raise LLMRequestError("请输入本机 Magpie 网关地址，例如 http://127.0.0.1:3425/v1。")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def gateway_open(request, timeout):
    return build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=timeout)


def models(url: str) -> list[str]:
    base = validate_url(url)
    headers = {"Accept": "application/json", "Authorization": f"Bearer {APP_TOKEN}"}

    def fetch(endpoint):
        try:
            with gateway_open(Request(endpoint, headers=headers), 5) as response:
                data = json.load(response)
            if isinstance(data, dict):
                return data
        except (OSError, ValueError) as exc:
            raise LLMRequestError(f"请启动 Magpie 并检查网关端口。{exc}") from exc
        raise LLMRequestError("无法识别网关返回的内容。")

    if fetch(base.removesuffix("/v1") + "/api/hello").get("name") != "magpie":
        raise LLMRequestError("该端口没有运行 Magpie，请检查地址。")
    catalog = fetch(base + "/models").get("data") or []
    ids = list(dict.fromkeys(item["id"] for item in catalog
                             if isinstance(item, dict) and item.get("kind", "chat") == "chat"
                             and isinstance(item.get("id"), str) and item["id"].strip()))
    if not ids:
        raise LLMRequestError("没有可用模型，请在 Magpie 中启用供应商或路由组。")
    return ids
