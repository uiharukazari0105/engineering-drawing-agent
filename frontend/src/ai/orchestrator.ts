import type { McpToolRegistry } from "@/ai/mcp/registry";
import type {
  LlmMessage,
  LlmProvider,
  LlmToolCall,
  McpToolResult,
  ToolActivity,
} from "@/ai/types";

export interface AssistantRunOptions {
  provider: LlmProvider;
  registry: McpToolRegistry;
  systemPrompt: string;
  history: Array<{ role: "user" | "assistant"; content: string }>;
  userMessage: string;
  signal?: AbortSignal;
  maxRounds?: number;
  temperature?: number;
  onTextDelta?: (text: string) => void;
  onToolActivity?: (activity: ToolActivity) => void;
}

export interface AssistantRunResult {
  assistantText: string;
  activities: ToolActivity[];
  usage: Record<string, unknown>[];
}

function parseToolArguments(call: LlmToolCall) {
  try {
    const parsed = JSON.parse(call.function.arguments || "{}");
    if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
      throw new Error("工具参数必须是 JSON 对象");
    }
    return parsed as Record<string, unknown>;
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    throw new Error(`工具 ${call.function.name} 参数解析失败: ${message}`);
  }
}

function toolMessage(callId: string, result: McpToolResult): LlmMessage {
  return {
    role: "tool",
    tool_call_id: callId,
    content: result.content.map((item) => item.text).join("\n"),
  };
}

export class McpAssistantOrchestrator {
  async run(options: AssistantRunOptions): Promise<AssistantRunResult> {
    const messages: LlmMessage[] = [
      { role: "system", content: options.systemPrompt },
      ...options.history.map((message) => ({
        role: message.role,
        content: message.content,
      })),
      { role: "user", content: options.userMessage },
    ];
    const tools = options.registry.toOpenAiTools();
    const activities: ToolActivity[] = [];
    const texts: string[] = [];
    const usage: Record<string, unknown>[] = [];
    const maxRounds = options.maxRounds ?? 4;

    for (let round = 0; round < maxRounds; round += 1) {
      const response = await options.provider.chat(
        {
          model: "selected-by-provider",
          messages,
          tools,
          temperature: options.temperature ?? 0.2,
        },
        options.signal,
        options.onTextDelta,
      );
      if (response.usage) usage.push(response.usage);
      const assistant = response.message;
      messages.push(assistant);
      if (assistant.content?.trim()) texts.push(assistant.content.trim());

      const calls = assistant.tool_calls ?? [];
      if (!calls.length) {
        return {
          assistantText: texts.join("\n\n"),
          activities,
          usage,
        };
      }

      for (const call of calls) {
        const baseActivity: ToolActivity = {
          callId: call.id,
          name: call.function.name,
          args: {},
          status: "running",
          summary: "正在执行 MCP 工具",
        };
        let args: Record<string, unknown> = {};
        try {
          args = parseToolArguments(call);
          baseActivity.args = args;
          options.onToolActivity?.({ ...baseActivity });
          const result = await options.registry.callTool(
            call.function.name,
            args,
            options.signal,
          );
          const activity: ToolActivity = {
            ...baseActivity,
            status: result.isError ? "error" : "ok",
            summary: result.summary ?? call.function.name,
            error: result.content
              .map((item) => item.text)
              .join("\n")
              .slice(0, 400),
          };
          activities.push(activity);
          options.onToolActivity?.(activity);
          messages.push(toolMessage(call.id, result));
        } catch (error) {
          const message = error instanceof Error ? error.message : String(error);
          const activity: ToolActivity = {
            ...baseActivity,
            status: "error",
            summary: "工具调用失败",
            error: message,
          };
          activities.push(activity);
          options.onToolActivity?.(activity);
          messages.push({
            role: "tool",
            tool_call_id: call.id,
            content: message,
          });
        }
      }
    }

    return {
      assistantText:
        texts.join("\n\n") ||
        "模型连续请求工具但未给出结论，请缩小修改范围后重试。",
      activities,
      usage,
    };
  }
}
