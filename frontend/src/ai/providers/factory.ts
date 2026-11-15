import { OpenAiCompatibleProvider } from "@/ai/providers/openAiCompatible";
import type { ProviderRuntimeConfig } from "@/ai/transports/types";
import { LocalProxyTransport } from "@/ai/transports/localProxy";
import type { ChatTransport } from "@/ai/transports/types";

export function createLlmProvider(
  config: ProviderRuntimeConfig,
  transport: ChatTransport = new LocalProxyTransport(),
) {
  if (!config.endpoint.trim()) throw new Error("请填写模型端点");
  if (!config.model.trim()) throw new Error("请填写模型名称");
  if (!config.apiKey.trim()) throw new Error("请填写 API Key");
  return new OpenAiCompatibleProvider(config.providerId, config, transport);
}
