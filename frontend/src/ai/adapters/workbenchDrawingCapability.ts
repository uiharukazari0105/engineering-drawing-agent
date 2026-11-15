import type { useWorkbenchStore } from "@/stores/workbench";
import type {
  DrawingCapability,
  DrawingMutationResult,
  DrawingSnapshot,
} from "@/ai/capabilities/drawing";
import { FEATURE_OPERATIONS } from "@/editor/featureCatalog";

type WorkbenchStore = ReturnType<typeof useWorkbenchStore>;

function specParameters(spec: Record<string, unknown> | null) {
  const params = (spec?.params ?? {}) as Record<string, {
    value?: unknown;
    depends_on?: unknown;
    evidence?: Array<{
      confidence?: unknown;
      source?: unknown;
      status?: unknown;
    }>;
  }>;
  return Object.entries(params).map(([id, parameter]) => {
    const evidence = parameter.evidence?.[0];
    return {
      id,
      value: Number(parameter.value),
      confidence: Number(evidence?.confidence ?? 0),
      status: String(evidence?.status ?? "unknown"),
      source: String(evidence?.source ?? "unknown"),
      dependsOn: Array.isArray(parameter.depends_on)
        ? parameter.depends_on.map(String)
        : [],
    };
  });
}

function snapshot(workbench: WorkbenchStore): DrawingSnapshot | null {
  const document = workbench.activeDocument;
  if (!document) return null;
  const kind = (document.spec as { kind?: unknown } | null)?.kind;
  return {
    id: document.id,
    title: document.title,
    partKind: typeof kind === "string" ? kind : null,
    parameters: specParameters(document.spec),
    geometry: document.geometry,
    issues: workbench.issues,
    analysis: (document.task.analysis as Record<string, unknown> | undefined) ?? null,
    pendingParameters: document.task.parse.pending,
    featureOperations: FEATURE_OPERATIONS.map((operation) => ({
      id: operation.id,
      label: operation.label,
      group: operation.group,
      description: operation.description,
      fields: operation.fields,
    })),
  };
}

function mutationResult(
  workbench: WorkbenchStore,
  applied: boolean,
  parameters: Record<string, number>,
): DrawingMutationResult {
  return {
    applied,
    parameters,
    snapshot: snapshot(workbench),
  };
}

export function createWorkbenchDrawingCapability(
  workbench: WorkbenchStore,
): DrawingCapability {
  return {
    async inspect() {
      return {
        active: snapshot(workbench),
        openDocuments: workbench.openDocuments.map((document) => ({
          id: document.id,
          title: document.title,
        })),
      };
    },

    async listPresets() {
      if (!workbench.presetLibrary.length) await workbench.loadPresets();
      if (!workbench.presetLibrary.length) {
        throw new Error(workbench.error ?? "预设图纸库不可用");
      }
      return [...workbench.presetLibrary];
    },

    async createBlankBody() {
      await workbench.createBlankBody();
      if (workbench.error) throw new Error(workbench.error);
      return mutationResult(workbench, Boolean(workbench.activeDocument), {});
    },

    async updateParameters(parameters) {
      if (!workbench.activeDocument) throw new Error("请先打开一份图纸");
      const applied = await workbench.updateParams(parameters);
      if (!applied) throw new Error(workbench.error ?? "参数未通过模型重建与几何校验");
      return mutationResult(workbench, applied, parameters);
    },

    async addCoaxialHole(diameterMm) {
      if (!workbench.activeDocument) throw new Error("请先打开一份图纸");
      const applied = await workbench.addCoaxialHole(diameterMm);
      if (!applied) throw new Error(workbench.error ?? "同轴孔未通过几何校验");
      return mutationResult(workbench, true, {
        "shaft.hole_d": diameterMm,
      });
    },

    async applyFeature(operation, parameters, featureId) {
      if (!workbench.activeDocument) throw new Error("请先打开一份图纸");
      const applied = await workbench.applyFeature(operation, parameters, featureId);
      if (!applied) throw new Error(workbench.error ?? "特征未通过几何校验");
      return mutationResult(workbench, true, parameters);
    },

    async loadPreset(presetId) {
      if (!workbench.presetLibrary.length) await workbench.loadPresets();
      const preset = workbench.presetLibrary.find((item) => item.id === presetId);
      if (!preset) throw new Error(`预设图纸不存在: ${presetId}`);
      await workbench.createPresetTask(preset);
      if (workbench.error) throw new Error(workbench.error);
      return mutationResult(workbench, true, {});
    },

    async runRepair() {
      if (!workbench.activeDocument) throw new Error("请先打开一份图纸");
      await workbench.runFix();
      if (workbench.error) throw new Error(workbench.error);
      const applied =
        workbench.result?.state === "DONE" ||
        Boolean(workbench.result?.fixes.some((fix) => !fix.rolled_back));
      return mutationResult(workbench, applied, {});
    },
  };
}
