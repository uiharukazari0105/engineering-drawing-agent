import { computed, ref } from "vue";
import { defineStore } from "pinia";
import { LocalMcpToolSource, McpToolRegistry } from "@/ai/mcp/registry";
import { createWorkbenchDrawingCapability } from "@/ai/adapters/workbenchDrawingCapability";
import { createDrawingTools } from "@/ai/tools/drawingTools";
import { createLlmProvider } from "@/ai/providers/factory";
import { McpAssistantOrchestrator } from "@/ai/orchestrator";
import type { ToolActivity } from "@/ai/types";
import { useAiSettingsStore } from "@/stores/aiSettings";
import { useWorkbenchStore } from "@/stores/workbench";

export interface AiChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  createdAt: string;
  activities?: ToolActivity[];
  streaming?: boolean;
}

const SYSTEM_PROMPT = `你是工程图纸建模工作台中的 MCP 调度助手。
你必须遵守以下边界：
1. 修改或载入图纸前，先调用 drawing_inspect_context 读取当前参数、问题和分析范围。
2. 只能调用已提供的 MCP 工具，不能虚构参数 ID、图纸 ID 或建模结果。
3. 修改参数时使用 drawing_update_parameters；切换零件族时先调用 drawing_list_presets，再调用 drawing_load_preset。
4. 用户要求在阶梯轴上创建同心贯穿孔时，必须使用 drawing_add_coaxial_hole，不要声称不支持。
5. 用户要求从零建模时，先调用 drawing_create_blank_entity，再选择 base_* 基础体。
6. 拉伸、放样、回转、横向孔、沉孔、圆角、倒角、抽壳和孔阵列使用 drawing_apply_feature。
7. 使用 drawing_apply_feature 前，必须从 drawing_inspect_context 的 featureOperations 中读取 operation 和字段 ID，不得虚构字段。
8. 通孔必须显式读取 axis 字段：0=X、1=Y、2=Z、3=所选面法向，并确认偏移与 normal_x/normal_y/normal_z。不得无依据假定孔轴。
9. 当用户说“执行”“开始”“继续”“跑一遍”“修复”“审查”“验证”或表达要启动/完成修复闭环时，必须调用 drawing_run_repair，并遵守 A1/A2 人工确认规则；禁止只回复文字或只改参数而不调用 drawing_run_repair。注意：drawing_update_parameters、drawing_add_coaxial_hole、drawing_apply_feature 会把旧修复记录与回归对比清空；只要本次任务目标是“审查/修复/验证”，在完成参数修改后必须继续调用 drawing_run_repair，不得停在只改参数的状态。
10. 后端会执行事务校验、CadQuery 重建和规则审查。若工具返回错误，应解释原因并给出可执行修正。
11. 不得声称系统已支持任意曲面、螺纹、装配约束或完整二维图到 CAD 的通用理解。
12. 用简体中文简洁回答。涉及修改时，明确列出改了哪些特征以及验证结果。`;

function makeId(prefix: string) {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function messageError(error: unknown) {
  return error instanceof Error ? error.message : String(error);
}

export const useAiAssistantStore = defineStore(
  "ai-assistant",
  () => {
    const settings = useAiSettingsStore();
    const workbench = useWorkbenchStore();
    const panelOpen = ref(false);
    const settingsOpen = ref(false);
    const busy = ref(false);
    const error = ref<string | null>(null);
    const messages = ref<AiChatMessage[]>([]);
    const liveActivities = ref<ToolActivity[]>([]);
    let abortController: AbortController | null = null;

    const canSend = computed(
      () => !busy.value && !settings.validationError(),
    );

    function openPanel() {
      panelOpen.value = true;
      if (settings.validationError()) settingsOpen.value = true;
    }

    function closePanel() {
      panelOpen.value = false;
    }

    function togglePanel() {
      if (panelOpen.value) closePanel();
      else openPanel();
    }

    function upsertActivity(activity: ToolActivity) {
      const index = liveActivities.value.findIndex(
        (item) => item.callId === activity.callId,
      );
      if (index >= 0) liveActivities.value[index] = activity;
      else liveActivities.value.push(activity);
    }

    async function sendMessage(content: string) {
      const prompt = content.trim();
      if (!prompt || busy.value) return;
      const configError = settings.validationError();
      if (configError) {
        error.value = configError;
        settingsOpen.value = true;
        return;
      }

      const history = messages.value
        .filter((message) => message.content.trim())
        .slice(-20)
        .map((message) => ({ role: message.role, content: message.content }));
      messages.value.push({
        id: makeId("user"),
        role: "user",
        content: prompt,
        createdAt: new Date().toISOString(),
      });
      busy.value = true;
      error.value = null;
      liveActivities.value = [];
      abortController = new AbortController();
      let streamMessageId: string | null = null;
      const applyTextDelta = (text: string) => {
        if (!streamMessageId) {
          streamMessageId = makeId("assistant");
          messages.value.push({
            id: streamMessageId,
            role: "assistant",
            content: "",
            createdAt: new Date().toISOString(),
            streaming: true,
          });
        }
        const index = messages.value.findIndex(
          (message) => message.id === streamMessageId,
        );
        if (index >= 0) {
          const current = messages.value[index]!;
          messages.value[index] = {
            ...current,
            content: current.content + text,
            streaming: true,
          };
        }
      };

      try {
        const capability = createWorkbenchDrawingCapability(workbench);
        const registry = new McpToolRegistry().mount(
          new LocalMcpToolSource("edm-drawing", createDrawingTools(capability)),
        );
        const provider = createLlmProvider(settings.activeConfig);
        const orchestrator = new McpAssistantOrchestrator();
        const result = await orchestrator.run({
          provider,
          registry,
          systemPrompt: SYSTEM_PROMPT,
          history,
          userMessage: prompt,
          signal: abortController.signal,
          temperature: settings.temperature,
          onTextDelta: applyTextDelta,
          onToolActivity: upsertActivity,
        });
        const content =
          result.assistantText ||
          (result.activities.length
            ? "图纸操作已执行，请查看当前模型与参数检查结果。"
            : "模型未返回文本结果。");
        const streamIndex = messages.value.findIndex(
          (message) => message.id === streamMessageId,
        );
        if (streamIndex >= 0) {
          messages.value[streamIndex] = {
            ...messages.value[streamIndex]!,
            content,
            activities: result.activities,
            streaming: false,
          };
        } else {
          messages.value.push({
            id: makeId("assistant"),
            role: "assistant",
            content,
            createdAt: new Date().toISOString(),
            activities: result.activities,
            streaming: false,
          });
        }
      } catch (caught) {
        if (caught instanceof DOMException && caught.name === "AbortError") {
          error.value = "请求已取消";
        } else {
          error.value = messageError(caught);
        }
      } finally {
        for (let index = 0; index < messages.value.length; index += 1) {
          if (messages.value[index]?.streaming) {
            messages.value[index] = {
              ...messages.value[index]!,
              streaming: false,
            };
          }
        }
        busy.value = false;
        abortController = null;
      }
    }

    function cancel() {
      abortController?.abort();
    }

    function clearConversation() {
      if (busy.value) abortController?.abort();
      messages.value = [];
      liveActivities.value = [];
      error.value = null;
    }

    return {
      panelOpen,
      settingsOpen,
      busy,
      error,
      messages,
      liveActivities,
      canSend,
      openPanel,
      closePanel,
      togglePanel,
      sendMessage,
      cancel,
      clearConversation,
    };
  },
  {
    persist: {
      key: "edm-ai-chat-v1",
      storage: localStorage,
      pick: ["messages"],
      serializer: {
        serialize: (state) =>
          JSON.stringify({
            messages: ((state.messages as AiChatMessage[] | undefined) ?? []).slice(-80),
          }),
        deserialize: (value) => JSON.parse(value) as { messages: AiChatMessage[] },
      },
    },
  },
);
