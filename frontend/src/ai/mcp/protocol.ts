import type { McpToolRegistry } from "@/ai/mcp/registry";

export const MCP_PROTOCOL_VERSION = "2025-06-18";

export interface JsonRpcRequest {
  jsonrpc: "2.0";
  id?: string | number | null;
  method: string;
  params?: Record<string, unknown>;
}

export interface JsonRpcSuccess {
  jsonrpc: "2.0";
  id: string | number | null;
  result: unknown;
}

export interface JsonRpcFailure {
  jsonrpc: "2.0";
  id: string | number | null;
  error: {
    code: number;
    message: string;
  };
}

export type JsonRpcResponse = JsonRpcSuccess | JsonRpcFailure;

function success(id: JsonRpcRequest["id"], result: unknown): JsonRpcSuccess {
  return { jsonrpc: "2.0", id: id ?? null, result };
}

function failure(
  id: JsonRpcRequest["id"],
  code: number,
  message: string,
): JsonRpcFailure {
  return { jsonrpc: "2.0", id: id ?? null, error: { code, message } };
}

/**
 * Minimal MCP server boundary for tools/list and tools/call JSON-RPC methods.
 * A future HTTP or stdio transport can forward requests into this adapter.
 */
export class McpJsonRpcServer {
  constructor(
    private readonly registry: McpToolRegistry,
    private readonly serverInfo = {
      name: "edm-workbench",
      version: "1.0.0",
    },
  ) {}

  async handle(request: JsonRpcRequest): Promise<JsonRpcResponse> {
    if (request.jsonrpc !== "2.0" || typeof request.method !== "string") {
      return failure(request.id, -32600, "Invalid Request");
    }

    if (request.method === "initialize") {
      return success(request.id, {
        protocolVersion: MCP_PROTOCOL_VERSION,
        capabilities: { tools: { listChanged: false } },
        serverInfo: this.serverInfo,
      });
    }
    if (request.method === "ping") return success(request.id, {});
    if (request.method === "tools/list") {
      return success(request.id, { tools: this.registry.listTools() });
    }
    if (request.method === "tools/call") {
      const name = request.params?.name;
      const args = request.params?.arguments;
      if (typeof name !== "string") {
        return failure(request.id, -32602, "tools/call 需要字符串 name");
      }
      if (typeof args !== "object" || args === null || Array.isArray(args)) {
        return failure(request.id, -32602, "tools/call 需要对象 arguments");
      }
      try {
        const result = await this.registry.callTool(
          name,
          args as Record<string, unknown>,
        );
        return success(request.id, result);
      } catch (error) {
        return failure(
          request.id,
          -32603,
          error instanceof Error ? error.message : String(error),
        );
      }
    }
    return failure(request.id, -32601, `Method not found: ${request.method}`);
  }
}
