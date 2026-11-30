import type {
  JsonSchema,
  McpToolDefinition,
  McpToolDescriptor,
  McpToolResult,
  McpToolSource,
  OpenAiToolDefinition,
} from "@/ai/types";

function typeMatches(schema: JsonSchema, value: unknown) {
  if (!schema.type) return true;
  if (schema.type === "null") return value === null;
  if (schema.type === "object") {
    return typeof value === "object" && value !== null && !Array.isArray(value);
  }
  if (schema.type === "array") return Array.isArray(value);
  if (schema.type === "integer") return Number.isInteger(value);
  if (schema.type === "number") {
    return typeof value === "number" && Number.isFinite(value);
  }
  return typeof value === schema.type;
}

function validateValue(schema: JsonSchema, value: unknown, path: string) {
  if (!typeMatches(schema, value)) {
    throw new Error(`${path} 数据类型不符合 ${schema.type}`);
  }
  if (schema.enum && !schema.enum.includes(value as string | number | boolean | null)) {
    throw new Error(`${path} 必须是 ${schema.enum.join(" / ")} 之一`);
  }
  if (schema.type === "number" || schema.type === "integer") {
    const number = value as number;
    if (schema.minimum !== undefined && number < schema.minimum) {
      throw new Error(`${path} 不能小于 ${schema.minimum}`);
    }
    if (schema.maximum !== undefined && number > schema.maximum) {
      throw new Error(`${path} 不能大于 ${schema.maximum}`);
    }
  }
  if (schema.type === "string" && typeof value === "string") {
    if (schema.minLength !== undefined && value.length < schema.minLength) {
      throw new Error(`${path} 长度不能小于 ${schema.minLength}`);
    }
    if (schema.maxLength !== undefined && value.length > schema.maxLength) {
      throw new Error(`${path} 长度不能大于 ${schema.maxLength}`);
    }
  }
  if (schema.type === "object" && typeof value === "object" && value !== null) {
    validateObject(schema, value as Record<string, unknown>, path);
  }
  if (schema.type === "array" && Array.isArray(value) && schema.items) {
    value.forEach((item, index) => validateValue(schema.items!, item, `${path}[${index}]`));
  }
}

function validateObject(
  schema: JsonSchema,
  value: Record<string, unknown>,
  path: string,
) {
  for (const required of schema.required ?? []) {
    if (!(required in value)) throw new Error(`${path}.${required} 为必填项`);
  }
  for (const [key, item] of Object.entries(value)) {
    const childSchema = schema.properties?.[key];
    if (childSchema) {
      validateValue(childSchema, item, `${path}.${key}`);
      continue;
    }
    if (schema.additionalProperties === false) {
      throw new Error(`${path}.${key} 不是允许的参数`);
    }
    if (typeof schema.additionalProperties === "object") {
      validateValue(schema.additionalProperties, item, `${path}.${key}`);
    }
  }
}

function descriptorOf(definition: McpToolDefinition): McpToolDescriptor {
  return {
    name: definition.name,
    description: definition.description,
    inputSchema: definition.inputSchema,
    annotations: definition.annotations,
  };
}

export class LocalMcpToolSource implements McpToolSource {
  private readonly definitions = new Map<string, McpToolDefinition>();

  constructor(
    readonly name: string,
    definitions: McpToolDefinition[],
  ) {
    for (const definition of definitions) {
      if (this.definitions.has(definition.name)) {
        throw new Error(`MCP 工具重复注册: ${definition.name}`);
      }
      this.definitions.set(definition.name, definition);
    }
  }

  listTools() {
    return [...this.definitions.values()].map(descriptorOf);
  }

  async callTool(
    name: string,
    args: Record<string, unknown>,
    signal?: AbortSignal,
  ): Promise<McpToolResult> {
    const definition = this.definitions.get(name);
    if (!definition) {
      return {
        content: [{ type: "text", text: `未注册 MCP 工具: ${name}` }],
        isError: true,
        summary: `工具 ${name} 不存在`,
      };
    }
    try {
      validateValue(definition.inputSchema, args, "arguments");
      const result = await definition.execute(args, signal);
      const summary = definition.summarize?.(result, args) ?? "工具执行完成";
      return {
        content: [
          { type: "text", text: summary },
          { type: "text", text: JSON.stringify(result, null, 2) },
        ],
        structuredContent: result,
        isError: false,
        summary,
      };
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      return {
        content: [{ type: "text", text: message }],
        isError: true,
        summary: definition.annotations?.title ?? definition.name,
        error: message,
      };
    }
  }
}

export class McpToolRegistry {
  private readonly sources = new Map<string, McpToolSource>();
  private readonly toolSource = new Map<string, McpToolSource>();

  mount(source: McpToolSource) {
    if (this.sources.has(source.name)) {
      throw new Error(`MCP 工具源重复挂载: ${source.name}`);
    }
    const descriptors = source.listTools();
    for (const descriptor of descriptors) {
      if (this.toolSource.has(descriptor.name)) {
        throw new Error(`MCP 工具名冲突: ${descriptor.name}`);
      }
    }
    this.sources.set(source.name, source);
    descriptors.forEach((descriptor) => this.toolSource.set(descriptor.name, source));
    return this;
  }

  listTools() {
    return [...this.sources.values()].flatMap((source) => source.listTools());
  }

  toOpenAiTools(): OpenAiToolDefinition[] {
    return this.listTools().map((tool) => ({
      type: "function",
      function: {
        name: tool.name,
        description: `${tool.description}${
          tool.annotations?.readOnlyHint ? "\n该工具只读取数据。" : "\n该工具可能修改当前工程。"
        }`,
        parameters: tool.inputSchema,
      },
    }));
  }

  async callTool(
    name: string,
    args: Record<string, unknown>,
    signal?: AbortSignal,
  ): Promise<McpToolResult> {
    const source = this.toolSource.get(name);
    if (!source) {
      return {
        content: [{ type: "text", text: `未知 MCP 工具: ${name}` }],
        isError: true,
        summary: `工具 ${name} 不存在`,
      };
    }
    return source.callTool(name, args, signal);
  }
}
