import { computed, ref } from "vue";
import { defineStore } from "pinia";
import {
  getProviderPreset,
  PROVIDER_PRESETS,
  type ProviderId,
} from "@/ai/providers/catalog";
import type { ProviderRuntimeConfig } from "@/ai/transports/types";

type ProviderValues = Record<ProviderId, string>;

function createProviderValues(select: (provider: (typeof PROVIDER_PRESETS)[number]) => string) {
  return Object.fromEntries(
    PROVIDER_PRESETS.map((provider) => [provider.id, select(provider)]),
  ) as ProviderValues;
}

export const useAiSettingsStore = defineStore(
  "ai-settings",
  () => {
    const providerId = ref<ProviderId>("deepseek");
    const endpoints = ref<ProviderValues>(
      createProviderValues((provider) => provider.endpoint),
    );
    const models = ref<ProviderValues>(
      createProviderValues((provider) => provider.model),
    );
    const visionModels = ref<ProviderValues>(
      createProviderValues((provider) => provider.visionModel),
    );
    const apiKeys = ref<ProviderValues>(
      createProviderValues(() => ""),
    );
    const temperature = ref(0.2);

    const activePreset = computed(() => getProviderPreset(providerId.value));
    const activeConfig = computed<ProviderRuntimeConfig>(() => ({
      providerId: providerId.value,
      endpoint: endpoints.value[providerId.value].trim(),
      apiKey: apiKeys.value[providerId.value].trim(),
      model: models.value[providerId.value].trim(),
      visionModel: visionModels.value[providerId.value].trim() || undefined,
      temperature: temperature.value,
    }));

    function selectProvider(value: ProviderId) {
      providerId.value = value;
    }

    function resetActiveProvider() {
      const preset = activePreset.value;
      endpoints.value[providerId.value] = preset.endpoint;
      models.value[providerId.value] = preset.model;
      visionModels.value[providerId.value] = preset.visionModel;
    }

    function validationError() {
      const config = activeConfig.value;
      if (!config.endpoint) return "请填写模型端点";
      if (!config.apiKey) return "请填写 API Key";
      if (!config.model) return "请填写模型名称";
      try {
        const url = new URL(config.endpoint);
        if (!["http:", "https:"].includes(url.protocol)) {
          return "模型端点只支持 HTTP 或 HTTPS";
        }
      } catch {
        return "模型端点格式无效";
      }
      return null;
    }

    return {
      providerId,
      endpoints,
      models,
      visionModels,
      apiKeys,
      temperature,
      activePreset,
      activeConfig,
      selectProvider,
      resetActiveProvider,
      validationError,
    };
  },
  {
    persist: {
      key: "edm-ai-settings-v1",
      storage: localStorage,
      pick: ["providerId", "endpoints", "models", "visionModels", "apiKeys", "temperature"],
    },
  },
);
