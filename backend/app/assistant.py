"""Ephemeral OpenAI-compatible chat proxy for the browser MCP assistant."""
from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field, SecretStr


class AssistantChatRequest(BaseModel):
    provider_id: str = Field(min_length=1, max_length=64)
    endpoint: str = Field(min_length=1, max_length=2048)
    api_key: SecretStr = Field(min_length=1, max_length=8192)
    model: str = Field(min_length=1, max_length=256)
    messages: list[dict[str, Any]] = Field(min_length=1, max_length=200)
    tools: list[dict[str, Any]] = Field(default_factory=list, max_length=64)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)


def resolve_chat_endpoint(endpoint: str) -> str:
    """Normalize a provider base URL or full chat-completions URL."""
    parsed = urlsplit(endpoint.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("模型端点必须是有效的 HTTP(S) URL")
    path = parsed.path.rstrip("/")
    if not path.endswith("/chat/completions"):
        if path.endswith("/v1"):
            path = f"{path}/chat/completions"
        else:
            path = f"{path}/v1/chat/completions"
    return urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, ""))


def _upstream_error(response: httpx.Response) -> str:
    try:
        payload = response.json()
        error = payload.get("error", payload) if isinstance(payload, dict) else payload
        if isinstance(error, dict):
            message = error.get("message") or error.get("detail")
        else:
            message = str(error)
    except Exception:
        message = response.text
    clean = str(message or "").strip()
    return clean[:800] if clean else f"HTTP {response.status_code}"


def _request_parts(
    req: AssistantChatRequest,
    *,
    stream: bool,
) -> tuple[str, dict[str, str], dict[str, Any]]:
    try:
        endpoint = resolve_chat_endpoint(req.endpoint)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    payload: dict[str, Any] = {
        "model": req.model,
        "messages": req.messages,
        "temperature": req.temperature,
        "stream": stream,
    }
    if req.tools:
        payload["tools"] = req.tools
        payload["tool_choice"] = "auto"
    headers = {
        "Authorization": f"Bearer {req.api_key.get_secret_value()}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream" if stream else "application/json",
    }
    return endpoint, headers, payload


async def forward_chat(req: AssistantChatRequest) -> dict[str, Any]:
    """Forward one tool-enabled chat turn without persisting the API key."""
    endpoint, headers, payload = _request_parts(req, stream=False)
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(90.0, connect=15.0),
            follow_redirects=True,
        ) as client:
            response = await client.post(endpoint, headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="模型服务请求超时") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"无法连接模型服务: {type(exc).__name__}",
        ) from exc

    if response.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail=f"{req.provider_id} 返回 {response.status_code}: {_upstream_error(response)}",
        )
    try:
        data = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="模型服务返回了非 JSON 响应") from exc
    if not isinstance(data, dict):
        raise HTTPException(status_code=502, detail="模型服务响应格式不正确")
    return data


async def open_chat_stream(
    req: AssistantChatRequest,
) -> tuple[httpx.AsyncClient, httpx.Response]:
    """Open an upstream SSE response and leave lifecycle ownership to the caller."""
    endpoint, headers, payload = _request_parts(req, stream=True)
    client = httpx.AsyncClient(
        timeout=httpx.Timeout(connect=15.0, read=180.0, write=30.0, pool=30.0),
        follow_redirects=True,
    )
    try:
        request = client.build_request("POST", endpoint, headers=headers, json=payload)
        response = await client.send(request, stream=True)
    except httpx.TimeoutException as exc:
        await client.aclose()
        raise HTTPException(status_code=504, detail="模型服务请求超时") from exc
    except httpx.HTTPError as exc:
        await client.aclose()
        raise HTTPException(
            status_code=502,
            detail=f"无法连接模型服务: {type(exc).__name__}",
        ) from exc

    if response.status_code >= 400:
        await response.aread()
        detail = _upstream_error(response)
        await response.aclose()
        await client.aclose()
        raise HTTPException(
            status_code=502,
            detail=f"{req.provider_id} 返回 {response.status_code}: {detail}",
        )
    return client, response
