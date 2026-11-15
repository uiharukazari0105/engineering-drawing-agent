import type { LlmChatRequest, LlmStreamDelta } from "@/ai/types";

export interface ProviderRuntimeConfig {
  providerId: string;
  endpoint: string;
  apiKey: string;
  model: string;
  visionModel?: string;
  temperature: number;
}

export interface ChatTransport {
  stream: (
    config: ProviderRuntimeConfig,
    request: LlmChatRequest,
    signal?: AbortSignal,
  ) => AsyncGenerator<LlmStreamDelta>;
}
