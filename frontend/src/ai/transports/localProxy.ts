import type { LlmStreamDelta } from "@/ai/types";
import type { ChatTransport, ProviderRuntimeConfig } from "@/ai/transports/types";

interface ProxyErrorPayload {
  detail?: string;
  message?: string;
  error?: {
    message?: string;
  };
}

interface OpenAiChunk {
  choices?: Array<{
    delta?: {
      content?: string | null;
      tool_calls?: Array<{
        index?: number;
        id?: string;
        function?: {
          name?: string;
          arguments?: string;
        };
      }>;
    };
    message?: {
      content?: string | null;
      tool_calls?: Array<{
        index?: number;
        id?: string;
        function?: {
          name?: string;
          arguments?: string;
        };
      }>;
    };
  }>;
  usage?: Record<string, unknown>;
  error?: {
    message?: string;
  };
}

function parseProxyError(raw: string, status: number) {
  try {
    const payload = JSON.parse(raw) as ProxyErrorPayload;
    return (
      payload.detail ||
      payload.message ||
      payload.error?.message ||
      `模型请求失败（HTTP ${status}）`
    );
  } catch {
    return raw && !raw.trim().startsWith("<")
      ? raw.slice(0, 500)
      : `模型请求失败（HTTP ${status}）`;
  }
}

function parseDataEvent(data: string): LlmStreamDelta[] {
  if (!data || data === "[DONE]") {
    return data === "[DONE]" ? [{ type: "done" }] : [];
  }
  let chunk: OpenAiChunk;
  try {
    chunk = JSON.parse(data) as OpenAiChunk;
  } catch {
    return [];
  }
  if (chunk.error?.message) throw new Error(chunk.error.message);

  const deltas: LlmStreamDelta[] = [];
  const choice = chunk.choices?.[0];
  const body = choice?.delta ?? choice?.message;
  if (body?.content) deltas.push({ type: "text", text: body.content });
  for (const [fallbackIndex, call] of (body?.tool_calls ?? []).entries()) {
    deltas.push({
      type: "tool_call",
      index: call.index ?? fallbackIndex,
      ...(call.id ? { id: call.id } : {}),
      ...(call.function?.name ? { name: call.function.name } : {}),
      ...(call.function?.arguments
        ? { argumentsDelta: call.function.arguments }
        : {}),
    });
  }
  if (chunk.usage) deltas.push({ type: "usage", usage: chunk.usage });
  return deltas;
}

export class LocalProxyTransport implements ChatTransport {
  constructor(private readonly proxyPath = "/api/assistant/chat/stream") {}

  async *stream(
    config: ProviderRuntimeConfig,
    request: Parameters<ChatTransport["stream"]>[1],
    signal?: AbortSignal,
  ): AsyncGenerator<LlmStreamDelta> {
    const response = await fetch(this.proxyPath, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        provider_id: config.providerId,
        endpoint: config.endpoint,
        api_key: config.apiKey,
        model: request.model,
        messages: request.messages,
        tools: request.tools ?? [],
        temperature: request.temperature ?? config.temperature,
      }),
      signal,
    });

    if (!response.ok) {
      throw new Error(parseProxyError(await response.text(), response.status));
    }

    const contentType = response.headers.get("content-type") ?? "";
    if (!contentType.includes("text/event-stream")) {
      const payload = (await response.json()) as OpenAiChunk;
      for (const delta of parseDataEvent(JSON.stringify(payload))) yield delta;
      yield { type: "done" };
      return;
    }
    if (!response.body) throw new Error("模型服务没有返回可读取的流");

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let completed = false;

    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      buffer = buffer.replace(/\r\n/g, "\n");
      let boundary = buffer.indexOf("\n\n");
      while (boundary >= 0) {
        const event = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const data = event
          .split("\n")
          .filter((line) => line.startsWith("data:"))
          .map((line) => line.slice(5).trimStart())
          .join("\n");
        for (const delta of parseDataEvent(data)) {
          yield delta;
          if (delta.type === "done") {
            completed = true;
            break;
          }
        }
        if (completed) break;
        boundary = buffer.indexOf("\n\n");
      }
      if (completed || done) break;
    }
    reader.releaseLock();
    if (!completed) yield { type: "done" };
  }
}
