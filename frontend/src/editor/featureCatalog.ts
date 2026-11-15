export type FeatureGroup = "base" | "create" | "modify" | "finish" | "pattern";

export interface FeatureField {
  id: string;
  label: string;
  default: number;
  min: number;
  max: number;
  step: number;
  integer?: boolean;
  options?: Array<{ value: number; label: string }>;
}

export interface FeatureOperationDefinition {
  id: string;
  label: string;
  group: FeatureGroup;
  icon:
    | "box"
    | "loft"
    | "revolve"
    | "center-hole"
    | "cross-hole"
    | "counterbore"
    | "fillet"
    | "chamfer"
    | "shell"
    | "linear-pattern"
    | "circular-pattern";
  description: string;
  fields: FeatureField[];
}

function field(
  id: string,
  label: string,
  defaultValue: number,
  options: Partial<Omit<FeatureField, "id" | "label" | "default">> = {},
): FeatureField {
  return {
    id,
    label,
    default: defaultValue,
    min: options.min ?? 0.01,
    max: options.max ?? 10000,
    step: options.step ?? 1,
    integer: options.integer,
  };
}

export const FEATURE_GROUP_LABELS: Record<FeatureGroup, string> = {
  base: "基础体",
  create: "创建",
  modify: "切除",
  finish: "修饰",
  pattern: "阵列",
};

export const FEATURE_OPERATIONS: FeatureOperationDefinition[] = [
  {
    id: "base_box",
    label: "长方体",
    group: "base",
    icon: "box",
    description: "从空白实体创建参数化长方体。",
    fields: [
      field("width", "宽度 X", 80, { min: 1 }),
      field("depth", "深度 Y", 60, { min: 1 }),
      field("height", "高度 Z", 24, { min: 0.5 }),
      field("x_offset", "X 偏移", 0, { min: -5000, max: 5000 }),
      field("y_offset", "Y 偏移", 0, { min: -5000, max: 5000 }),
      field("z_offset", "Z 偏移", 0, { min: -5000, max: 5000 }),
    ],
  },
  {
    id: "base_cylinder",
    label: "圆柱",
    group: "base",
    icon: "revolve",
    description: "从空白实体创建沿 Z 轴的参数化圆柱。",
    fields: [
      field("diameter", "直径", 50, { min: 0.5 }),
      field("height", "高度", 80, { min: 0.5 }),
      field("x_offset", "X 偏移", 0, { min: -5000, max: 5000 }),
      field("y_offset", "Y 偏移", 0, { min: -5000, max: 5000 }),
      field("z_offset", "Z 偏移", 0, { min: -5000, max: 5000 }),
    ],
  },
  {
    id: "base_sphere",
    label: "球体",
    group: "base",
    icon: "circular-pattern",
    description: "从空白实体创建参数化球体。",
    fields: [
      field("diameter", "直径", 60, { min: 0.5 }),
      field("x_offset", "X 偏移", 0, { min: -5000, max: 5000 }),
      field("y_offset", "Y 偏移", 0, { min: -5000, max: 5000 }),
      field("z_offset", "Z 偏移", 0, { min: -5000, max: 5000 }),
    ],
  },
  {
    id: "base_cone",
    label: "圆锥",
    group: "base",
    icon: "loft",
    description: "从空白实体创建上下直径可变的圆锥或圆台。",
    fields: [
      field("bottom_diameter", "底部直径", 60, { min: 0.5 }),
      field("top_diameter", "顶部直径", 20, { min: 0.1 }),
      field("height", "高度", 80, { min: 0.5 }),
      field("x_offset", "X 偏移", 0, { min: -5000, max: 5000 }),
      field("y_offset", "Y 偏移", 0, { min: -5000, max: 5000 }),
      field("z_offset", "Z 偏移", 0, { min: -5000, max: 5000 }),
    ],
  },
  {
    id: "base_loft",
    label: "矩形放样",
    group: "base",
    icon: "loft",
    description: "从两个不同尺寸的矩形截面创建参数化放样实体。",
    fields: [
      field("bottom_width", "底部宽度 X", 80, { min: 0.5 }),
      field("bottom_depth", "底部深度 Y", 60, { min: 0.5 }),
      field("top_width", "顶部宽度 X", 32, { min: 0.1 }),
      field("top_depth", "顶部深度 Y", 24, { min: 0.1 }),
      field("height", "放样高度", 50, { min: 0.5 }),
      field("x_offset", "X 偏移", 0, { min: -5000, max: 5000 }),
      field("y_offset", "Y 偏移", 0, { min: -5000, max: 5000 }),
      field("z_offset", "Z 偏移", 0, { min: -5000, max: 5000 }),
    ],
  },
  {
    id: "base_ring",
    label: "回转环",
    group: "base",
    icon: "revolve",
    description: "从空白实体创建带中心孔的回转环。",
    fields: [
      field("outer_diameter", "外径", 60, { min: 1 }),
      field("inner_diameter", "内径", 30, { min: 0.1 }),
      field("height", "高度", 30, { min: 0.5 }),
      field("x_offset", "X 偏移", 0, { min: -5000, max: 5000 }),
      field("y_offset", "Y 偏移", 0, { min: -5000, max: 5000 }),
      field("z_offset", "Z 偏移", 0, { min: -5000, max: 5000 }),
    ],
  },
  {
    id: "extrude_boss",
    label: "拉伸凸台",
    group: "create",
    icon: "box",
    description: "在实体顶面创建矩形拉伸凸台，并与原实体布尔并集。",
    fields: [
      field("width", "宽度 X", 24, { min: 1 }),
      field("depth", "深度 Y", 18, { min: 1 }),
      field("height", "高度 Z", 12, { min: 0.5 }),
      field("x_offset", "X 偏移", 0, { min: -5000, max: 5000 }),
      field("y_offset", "Y 偏移", 0, { min: -5000, max: 5000 }),
    ],
  },
  {
    id: "loft_boss",
    label: "圆形放样",
    group: "create",
    icon: "loft",
    description: "以两个不同直径的圆截面沿 Z 向放样，形成锥形过渡凸台。",
    fields: [
      field("bottom_diameter", "底部直径", 28, { min: 1 }),
      field("top_diameter", "顶部直径", 14, { min: 0.5 }),
      field("height", "放样高度", 20, { min: 0.5 }),
      field("x_offset", "X 偏移", 0, { min: -5000, max: 5000 }),
      field("y_offset", "Y 偏移", 0, { min: -5000, max: 5000 }),
    ],
  },
  {
    id: "revolve_boss",
    label: "回转环",
    group: "create",
    icon: "revolve",
    description: "在顶面创建带中心孔的圆形回转凸台。",
    fields: [
      field("outer_diameter", "外径", 34, { min: 1 }),
      field("inner_diameter", "内径", 16, { min: 0.5 }),
      field("height", "高度", 12, { min: 0.5 }),
      field("x_offset", "X 偏移", 0, { min: -5000, max: 5000 }),
      field("y_offset", "Y 偏移", 0, { min: -5000, max: 5000 }),
    ],
  },
  {
    id: "center_hole",
    label: "中心通孔",
    group: "modify",
    icon: "center-hole",
    description: "按显式 X/Y/Z 轴向创建贯穿实体的圆孔。",
    fields: [
      field("diameter", "孔径", 10, { min: 0.2 }),
      {
        ...field("axis", "贯穿轴向", 2, { min: 0, max: 3, integer: true }),
        options: [
          { value: 0, label: "X 轴" },
          { value: 1, label: "Y 轴" },
          { value: 2, label: "Z 轴" },
          { value: 3, label: "所选面法向" },
        ],
      },
      field("normal_x", "法向 X", 0, { min: -1, max: 1, step: 0.01 }),
      field("normal_y", "法向 Y", 0, { min: -1, max: 1, step: 0.01 }),
      field("normal_z", "法向 Z", 1, { min: -1, max: 1, step: 0.01 }),
      field("x_offset", "X 偏移", 0, { min: -5000, max: 5000 }),
      field("y_offset", "Y 偏移", 0, { min: -5000, max: 5000 }),
      field("z_offset", "Z 偏移", 0, { min: -5000, max: 5000 }),
    ],
  },
  {
    id: "cross_hole",
    label: "横向贯穿孔",
    group: "modify",
    icon: "cross-hole",
    description: "沿 X 轴创建贯穿实体的横向圆孔。",
    fields: [
      field("diameter", "孔径", 5, { min: 0.2 }),
      field("z_offset", "距底面高度", 20, { min: 0 }),
    ],
  },
  {
    id: "counterbore",
    label: "沉孔",
    group: "modify",
    icon: "counterbore",
    description: "从顶面创建贯穿小孔和上部扩孔。",
    fields: [
      field("diameter", "通孔径", 6, { min: 0.2 }),
      field("counterbore_diameter", "沉孔直径", 12, { min: 0.5 }),
      field("depth", "沉孔深度", 4, { min: 0.2 }),
      field("x_offset", "X 偏移", 0, { min: -5000, max: 5000 }),
      field("y_offset", "Y 偏移", 0, { min: -5000, max: 5000 }),
    ],
  },
  {
    id: "fillet",
    label: "圆角",
    group: "finish",
    icon: "fillet",
    description: "对可用的竖直或顶面边创建恒定半径圆角。",
    fields: [field("radius", "半径", 2, { min: 0.1, max: 100, step: 0.5 })],
  },
  {
    id: "chamfer",
    label: "倒角",
    group: "finish",
    icon: "chamfer",
    description: "对可用的竖直或顶面边创建等距倒角。",
    fields: [field("distance", "距离", 1, { min: 0.1, max: 100, step: 0.5 })],
  },
  {
    id: "shell",
    label: "抽壳",
    group: "finish",
    icon: "shell",
    description: "移除顶面并保留指定壁厚的壳体。",
    fields: [field("thickness", "壁厚", 2, { min: 0.1, max: 100, step: 0.5 })],
  },
  {
    id: "linear_hole_pattern",
    label: "线性孔阵列",
    group: "pattern",
    icon: "linear-pattern",
    description: "沿 X 方向创建等间距贯穿孔阵列。",
    fields: [
      field("diameter", "孔径", 4, { min: 0.2 }),
      field("count", "数量", 4, { min: 2, max: 100, integer: true }),
      field("spacing", "间距", 16, { min: 0.5 }),
      field("y_offset", "Y 偏移", 0, { min: -5000, max: 5000 }),
    ],
  },
  {
    id: "circular_hole_pattern",
    label: "圆周孔阵列",
    group: "pattern",
    icon: "circular-pattern",
    description: "围绕中心创建等角度贯穿孔阵列。",
    fields: [
      field("diameter", "孔径", 4, { min: 0.2 }),
      field("count", "数量", 6, { min: 2, max: 100, integer: true }),
      field("radius", "分布半径", 20, { min: 0.5 }),
    ],
  },
];

export const FEATURE_OPERATION_IDS = FEATURE_OPERATIONS.map((operation) => operation.id);

export function getFeatureOperation(id: string) {
  return FEATURE_OPERATIONS.find((operation) => operation.id === id);
}
