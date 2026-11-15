export type JsonSchemaType =
  | "object"
  | "array"
  | "string"
  | "number"
  | "integer"
  | "boolean"
  | "null";

export interface JsonSchema {
  type?: JsonSchemaType;
  title?: string;
  description?: string;
  properties?: Record<string, JsonSchema>;
  required?: string[];
  additionalProperties?: boolean | JsonSchema;
  items?: JsonSchema;
  enum?: Array<string | number | boolean | null>;
  minimum?: number;
  maximum?: number;
  minLength?: number;
  maxLength?: number;
}

export interface McpToolAnnotations {
  title?: string;
  readOnlyHint?: boolean;
  destructiveHint?: boolean;
  idempotentHint?: boolean;
  openWorldHint?: boolean;
}

export interface McpToolDescriptor {
  name: string;
  description: string;
  inputSchema: JsonSchema;
  annotations?: McpToolAnnotations;
}

export interface McpToolContent {
  type: "text";
  text: string;
}

export interface McpToolResult {
  content: McpToolContent[];
  structuredContent?: unknown;
  isError?: boolean;
  summary?: string;
  error?: string;
}

export interface McpToolDefinition<
  TArgs extends Record<string, unknown> = Record<string, unknown>,
  TResult = unknown,
> extends McpToolDescriptor {
  execute: (args: TArgs, signal?: AbortSignal) => Promise<TResult>;
  summarize?: (result: TResult, args: TArgs) => string;
}

export interface McpToolSource {
  readonly name: string;
  listTools: () => McpToolDescriptor[];
  callTool: (
    name: string,
    args: Record<string, unknown>,
    signal?: AbortSignal,
  ) => Promise<McpToolResult>;
}

export interface LlmToolCall {
  id: string;
  type: "function";
  function: {
    name: string;
    arguments: string;
  };
}

export type LlmMessageRole = "system" | "user" | "assistant" | "tool";

export interface LlmMessage {
  role: LlmMessageRole;
  content: string | null;
  tool_calls?: LlmToolCall[];
  tool_call_id?: string;
}

export interface OpenAiToolDefinition {
  type: "function";
  function: {
    name: string;
    description: string;
    parameters: JsonSchema;
  };
}

export interface LlmChatRequest {
  model: string;
  messages: LlmMessage[];
  tools?: OpenAiToolDefinition[];
  temperature?: number;
}

export interface LlmChatResponse {
  message: LlmMessage;
  usage?: Record<string, unknown>;
}

export type LlmStreamDelta =
  | { type: "text"; text: string }
  | {
      type: "tool_call";
      index: number;
      id?: string;
      name?: string;
      argumentsDelta?: string;
    }
  | { type: "usage"; usage: Record<string, unknown> }
  | { type: "done" };

export interface LlmProvider {
  readonly id: string;
  chat: (
    request: LlmChatRequest,
    signal?: AbortSignal,
    onTextDelta?: (text: string) => void,
  ) => Promise<LlmChatResponse>;
}

export interface ToolActivity {
  callId: string;
  name: string;
  args: Record<string, unknown>;
  status: "running" | "ok" | "error";
  summary: string;
  error?: string;
}
