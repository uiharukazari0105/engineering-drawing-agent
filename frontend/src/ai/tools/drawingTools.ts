import type { McpToolDefinition } from "@/ai/types";
import type {
  DrawingCapability,
  DrawingMutationResult,
} from "@/ai/capabilities/drawing";
import { FEATURE_OPERATION_IDS } from "@/editor/featureCatalog";

export function createDrawingTools(
  capability: DrawingCapability,
): McpToolDefinition[] {
  return [
    {
      name: "drawing_inspect_context",
      description:
        "读取当前图纸、参数证据、几何、审查问题和分析边界。修改图纸前必须先调用。",
      inputSchema: {
        type: "object",
        properties: {},
        additionalProperties: false,
      },
      annotations: {
        title: "读取当前图纸",
        readOnlyHint: true,
        destructiveHint: false,
        idempotentHint: true,
        openWorldHint: false,
      },
      execute: () => capability.inspect(),
      summarize: (result) => {
        const value = result as Awaited<ReturnType<DrawingCapability["inspect"]>>;
        return value.active ? `读取 ${value.active.title}` : "当前没有活动图纸";
      },
    },
    {
      name: "drawing_list_presets",
      description:
        "列出预设零件族与正确、错误、边界图纸。用于切换或演示不同结构。",
      inputSchema: {
        type: "object",
        properties: {},
        additionalProperties: false,
      },
      annotations: {
        title: "列出预设图纸",
        readOnlyHint: true,
        destructiveHint: false,
        idempotentHint: true,
        openWorldHint: false,
      },
      execute: () => capability.listPresets(),
      summarize: (result) => `读取 ${(result as unknown[]).length} 份预设图纸`,
    },
    {
      name: "drawing_create_blank_entity",
      description:
        "从零创建一个空白参数化实体。创建后先使用基础体特征（base_box、base_cylinder、base_sphere、base_cone、base_loft 或 base_ring）。",
      inputSchema: {
        type: "object",
        properties: {},
        additionalProperties: false,
      },
      annotations: {
        title: "创建空白实体",
        readOnlyHint: false,
        destructiveHint: false,
        idempotentHint: false,
        openWorldHint: false,
      },
      execute: () => capability.createBlankBody(),
      summarize: (result) => {
        const value = result as DrawingMutationResult;
        return value.applied ? "空白实体已创建" : "空白实体创建失败";
      },
    },
    {
      name: "drawing_update_parameters",
      description:
        "事务式修改当前图纸参数。参数 ID 必须来自 drawing_inspect_context；后端会传播派生值、重建模型并拒绝非法几何。",
      inputSchema: {
        type: "object",
        properties: {
          parameters: {
            type: "object",
            description: "参数 ID 到新数值的映射",
            additionalProperties: { type: "number" },
          },
        },
        required: ["parameters"],
        additionalProperties: false,
      },
      annotations: {
        title: "修改图纸参数",
        readOnlyHint: false,
        destructiveHint: false,
        idempotentHint: true,
        openWorldHint: false,
      },
      execute: (args) => {
        const parameters = args.parameters as Record<string, number>;
        return capability.updateParameters(parameters);
      },
      summarize: (result) => {
        const value = result as DrawingMutationResult;
        if (!value.applied) return "参数未应用";
        return `已更新 ${Object.keys(value.parameters).length} 个参数。旧的修复记录与回归对比已失效：若任务目标是审查修复，必须继续调用 drawing_run_repair 生成新的修复记录，否则工作台 LOG/VER/RUN 面板会是空的。`;
      },
    },
    {
      name: "drawing_load_preset",
      description:
        "把指定预设载入为活动图纸。preset_id 必须来自 drawing_list_presets。",
      inputSchema: {
        type: "object",
        properties: {
          preset_id: {
            type: "string",
            description: "预设图纸 ID",
            minLength: 1,
          },
        },
        required: ["preset_id"],
        additionalProperties: false,
      },
      annotations: {
        title: "载入预设图纸",
        readOnlyHint: false,
        destructiveHint: false,
        idempotentHint: false,
        openWorldHint: false,
      },
      execute: async (args) => {
        const result = await capability.loadPreset(String(args.preset_id));
        return result;
      },
      summarize: (result) => {
        const value = result as DrawingMutationResult;
        return value.snapshot ? `已载入 ${value.snapshot.title}` : "预设未载入";
      },
    },
    {
      name: "drawing_add_coaxial_hole",
      description:
        "在当前阶梯轴轴线上创建或更新一个贯穿整轴的同轴圆孔。仅适用于 shaft 类型，直径单位为 mm。",
      inputSchema: {
        type: "object",
        properties: {
          diameter_mm: {
            type: "number",
            description: "同轴孔直径，单位 mm",
            minimum: 0.1,
            maximum: 1000,
          },
        },
        required: ["diameter_mm"],
        additionalProperties: false,
      },
      annotations: {
        title: "创建同轴贯穿孔",
        readOnlyHint: false,
        destructiveHint: false,
        idempotentHint: true,
        openWorldHint: false,
      },
      execute: (args) => capability.addCoaxialHole(Number(args.diameter_mm)),
      summarize: (result, args) => {
        const value = result as DrawingMutationResult;
        return value.applied
          ? `已创建 D${String(args.diameter_mm)} 同轴贯穿孔`
          : "同轴孔未应用";
      },
    },
    {
      name: "drawing_apply_feature",
      description:
        "给当前实体应用声明式建模特征。先调用 drawing_inspect_context 读取 active.featureOperations 中各操作的字段；parameters 必须使用对应字段 ID。支持拉伸凸台、放样、回转、孔、沉孔、圆角、倒角、抽壳和多类孔阵列。",
      inputSchema: {
        type: "object",
        properties: {
          operation: {
            type: "string",
            description: "特征操作 ID",
            enum: [...FEATURE_OPERATION_IDS],
          },
          parameters: {
            type: "object",
            description: "特征字段 ID 到数值的映射",
            additionalProperties: { type: "number" },
          },
          feature_id: {
            type: "string",
            description: "可选。传入特征历史中的 ID 时更新该实例；省略时创建新特征实例。",
          },
        },
        required: ["operation", "parameters"],
        additionalProperties: false,
      },
      annotations: {
        title: "应用参数化特征",
        readOnlyHint: false,
        destructiveHint: false,
        idempotentHint: true,
        openWorldHint: false,
      },
      execute: (args) =>
        capability.applyFeature(
          String(args.operation),
          args.parameters as Record<string, number>,
          typeof args.feature_id === "string" ? args.feature_id : null,
        ),
      summarize: (result, args) => {
        const value = result as DrawingMutationResult;
        return value.applied
          ? `已应用 ${String(args.operation)}`
          : "特征未应用";
      },
    },
    {
      name: "drawing_run_repair",
      description:
        "运行现有审查修复闭环并生成修复记录与回归对比。A1 可能请求确认，A2 不会自动修改；每轮仍会重建并验证实体。当用户说“执行”“开始”“继续”“跑一遍”“修复”“审查”“验证”等启动词时，必须调用本工具完成闭环，不要只回复文字或只改参数。",
      inputSchema: {
        type: "object",
        properties: {},
        additionalProperties: false,
      },
      annotations: {
        title: "执行审查修复",
        readOnlyHint: false,
        destructiveHint: false,
        idempotentHint: false,
        openWorldHint: false,
      },
      execute: () => capability.runRepair(),
      summarize: (result) => {
        const value = result as DrawingMutationResult;
        return value.applied ? "审查修复闭环已执行" : "修复仍在等待人工确认";
      },
    },
  ];
}
