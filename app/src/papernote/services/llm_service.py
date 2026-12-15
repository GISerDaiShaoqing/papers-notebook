from __future__ import annotations

import json
from dataclasses import dataclass

from PySide6.QtCore import QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkReply, QNetworkRequest


class LLMRequestError(RuntimeError):
    """Raised when an OpenAI-compatible chat endpoint cannot answer."""


@dataclass(frozen=True, slots=True)
class LLMPreferences:
    base_url: str
    model: str
    api_key: str = ""
    magpie: bool = False


def _chat_endpoint(base_url: str) -> str:
    url = base_url.strip().rstrip("/")
    if not url:
        raise LLMRequestError("请先配置 API 地址。")
    if url.endswith("/chat/completions"):
        return url
    if url.endswith(("/v1", "/v4")):
        return f"{url}/chat/completions"
    return f"{url}/v1/chat/completions"


def start_chat(
    manager: QNetworkAccessManager,
    preferences: LLMPreferences,
    messages: list[dict],
    timeout: float = 180.0,
) -> QNetworkReply:
    """Start one turn. The caller owns the reply and can abort it immediately."""
    if not preferences.model.strip():
        raise LLMRequestError("请先配置模型名称。")

    payload = json.dumps(
        {
            "model": preferences.model.strip(),
            "messages": messages,
            **({} if preferences.magpie else {"temperature": 0.2}),
            "stream": False,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    key = preferences.api_key
    endpoint = _chat_endpoint(preferences.base_url)
    redirects = QNetworkRequest.RedirectPolicy.SameOriginRedirectPolicy
    if preferences.magpie:
        from .magpie import APP_TOKEN, validate_url
        endpoint = validate_url(preferences.base_url) + "/chat/completions"
        key = APP_TOKEN
        redirects = QNetworkRequest.RedirectPolicy.ManualRedirectPolicy
        manager.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
    request = QNetworkRequest(QUrl(endpoint))
    request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute, redirects)
    request.setTransferTimeout(int(timeout * 1000))
    request.setRawHeader(b"Content-Type", b"application/json")
    request.setRawHeader(b"Accept", b"application/json")
    if key:
        request.setRawHeader(b"Authorization", f"Bearer {key}".encode("utf-8"))
    return manager.post(request, payload)


def chat_result(reply: QNetworkReply, preferences: LLMPreferences) -> str:
    status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
    body = bytes(reply.readAll())
    if status is not None and not 200 <= status < 300:
        detail = body[:1200].decode("utf-8", errors="replace")
        raise LLMRequestError(f"模型服务返回 HTTP {status}: {detail}")
    if reply.error() != QNetworkReply.NetworkError.NoError:
        tip = "请先启动 Magpie 并检查网关端口。" if preferences.magpie else ""
        raise LLMRequestError(f"无法连接模型服务。{tip}{reply.errorString()}")
    try:
        result = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise LLMRequestError(f"模型服务返回了无法读取的响应：{exc}") from exc

    choices = result.get("choices") or []
    if not choices:
        raise LLMRequestError("模型服务的响应中没有 choices。")
    content = (choices[0].get("message") or {}).get("content", "")
    if isinstance(content, list):
        content = "".join(
            str(part.get("text", "")) if isinstance(part, dict) else str(part)
            for part in content
        )
    text = str(content or "").strip()
    if not text:
        raise LLMRequestError("模型服务返回了空内容。")
    return text
