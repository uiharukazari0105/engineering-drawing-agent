export type ProviderId = "deepseek" | "yuanbao" | "qwen" | "custom";

export interface ProviderPreset {
  id: ProviderId;
  name: string;
  iconPath?: string;
  endpoint: string;
  model: string;
  models: string[];
  visionModel: string;
  visionModels: string[];
  custom: boolean;
  note?: string;
}

export const PROVIDER_PRESETS: ProviderPreset[] = [
  {
    id: "deepseek",
    name: "DeepSeek",
    iconPath: "/provider-icons/deepseek.png",
    endpoint: "https://api.deepseek.com/v1/chat/completions",
    model: "deepseek-chat",
    models: ["deepseek-chat", "deepseek-reasoner"],
    visionModel: "",
    visionModels: [],
    custom: false,
    note: "DeepSeek 文本模型用于 MCP 与修复规划；PNG 读图请在“视觉模型”中填写可接收图片的兼容模型。",
  },
  {
    id: "yuanbao",
    name: "腾讯元宝 / 混元",
    iconPath: "/provider-icons/yuanbao.png",
    endpoint: "https://api.hunyuan.cloud.tencent.com/v1/chat/completions",
    model: "hunyuan-turbos-latest",
    models: ["hunyuan-turbos-latest", "hunyuan-t1-latest"],
    visionModel: "",
    visionModels: [],
    custom: false,
    note: "请使用腾讯云支持 OpenAI 兼容调用的 API Key；PNG 读图需填写账号已开通的混元视觉模型。",
  },
  {
    id: "qwen",
    name: "通义千问",
    iconPath: "/provider-icons/qwen.png",
    endpoint: "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
    model: "qwen-plus",
    models: ["qwen-plus", "qwen-max", "qwen-turbo"],
    visionModel: "qwen-vl-plus",
    visionModels: ["qwen-vl-plus", "qwen-vl-max-latest"],
    custom: false,
  },
  {
    id: "custom",
    name: "自定义端点",
    endpoint: "",
    model: "",
    models: [],
    visionModel: "",
    visionModels: [],
    custom: true,
    note: "需要提供 OpenAI Chat Completions 兼容端点，并支持 function/tool calling。",
  },
];

export function getProviderPreset(providerId: ProviderId) {
  return (
    PROVIDER_PRESETS.find((provider) => provider.id === providerId) ??
    PROVIDER_PRESETS[0]!
  );
}
