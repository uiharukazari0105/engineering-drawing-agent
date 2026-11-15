import pytest

from app.assistant import AssistantChatRequest, _request_parts, resolve_chat_endpoint


def test_resolve_chat_endpoint_accepts_base_and_full_urls():
    assert resolve_chat_endpoint("https://api.deepseek.com") == (
        "https://api.deepseek.com/v1/chat/completions"
    )
    assert resolve_chat_endpoint("https://api.deepseek.com/v1") == (
        "https://api.deepseek.com/v1/chat/completions"
    )
    assert resolve_chat_endpoint(
        "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
    ) == "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"


def test_assistant_chat_request_requires_key_and_message():
    with pytest.raises(ValueError):
        AssistantChatRequest(
            provider_id="custom",
            endpoint="https://example.com/v1",
            api_key="",
            model="test",
            messages=[{"role": "user", "content": "hello"}],
        )
    with pytest.raises(ValueError):
        AssistantChatRequest(
            provider_id="custom",
            endpoint="https://example.com/v1",
            api_key="secret",
            model="test",
            messages=[],
        )


def test_stream_request_uses_sse_and_stream_flag():
    request = AssistantChatRequest(
        provider_id="deepseek",
        endpoint="https://api.deepseek.com/v1",
        api_key="secret",
        model="deepseek-chat",
        messages=[{"role": "user", "content": "hello"}],
        tools=[],
    )
    endpoint, headers, payload = _request_parts(request, stream=True)
    assert endpoint == "https://api.deepseek.com/v1/chat/completions"
    assert headers["Accept"] == "text/event-stream"
    assert payload["stream"] is True
