import type {
  LlmChatResponse,
  LlmMessage,
  LlmProvider,
  LlmToolCall,
} from "@/ai/types";
import type { ChatTransport, ProviderRuntimeConfig } from "@/ai/transports/types";

interface ToolCallAccumulator {
  index: number;
  id?: string;
  name?: string;
  arguments: string;
}

export class OpenAiCompatibleProvider implements LlmProvider {
  constructor(
    readonly id: string,
    private readonly config: ProviderRuntimeConfig,
    private readonly transport: ChatTransport,
  ) {}

  async chat(
    request: Parameters<LlmProvider["chat"]>[0],
    signal?: AbortSignal,
    onTextDelta?: (text: string) => void,
  ): Promise<LlmChatResponse> {
    let content = "";
    let usage: Record<string, unknown> | undefined;
    const calls = new Map<number, ToolCallAccumulator>();

    for await (const delta of this.transport.stream(
      this.config,
      { ...request, model: this.config.model },
      signal,
    )) {
      if (delta.type === "text") {
        content += delta.text;
        onTextDelta?.(delta.text);
      } else if (delta.type === "tool_call") {
        const current = calls.get(delta.index) ?? {
          index: delta.index,
          arguments: "",
        };
        if (delta.id) current.id = delta.id;
        if (delta.name) current.name = delta.name;
        if (delta.argumentsDelta) current.arguments += delta.argumentsDelta;
        calls.set(delta.index, current);
      } else if (delta.type === "usage") {
        usage = delta.usage;
      }
    }

    const normalized: LlmMessage = {
      role: "assistant",
      content: content || null,
    };
    const toolCalls: LlmToolCall[] = [...calls.values()]
      .filter((call) => call.name)
      .sort((left, right) => left.index - right.index)
      .map((call, index) => ({
        id: call.id || `tool-${Date.now()}-${index}`,
        type: "function",
        function: {
          name: call.name ?? "",
          arguments: call.arguments || "{}",
        },
      }));
    if (toolCalls.length) normalized.tool_calls = toolCalls;
    if (!normalized.content && !toolCalls.length) {
      throw new Error("模型流未返回文本或工具调用");
    }
    return { message: normalized, usage };
  }
}
