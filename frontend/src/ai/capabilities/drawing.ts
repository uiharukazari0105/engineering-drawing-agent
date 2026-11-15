import type { GeometryModel, Issue, PresetDrawing } from "@/types/api";

export interface DrawingParameterSnapshot {
  id: string;
  value: number;
  confidence: number;
  status: string;
  source: string;
  dependsOn: string[];
}

export interface DrawingSnapshot {
  id: string;
  title: string;
  partKind: string | null;
  parameters: DrawingParameterSnapshot[];
  geometry: GeometryModel | null;
  issues: Issue[];
  analysis: Record<string, unknown> | null;
  pendingParameters: string[];
  featureOperations: Array<{
    id: string;
    label: string;
    group: string;
    description: string;
    fields: Array<{
      id: string;
      label: string;
      default: number;
      min: number;
      max: number;
      step: number;
      integer?: boolean;
    }>;
  }>;
}

export interface DrawingMutationResult {
  applied: boolean;
  parameters: Record<string, number>;
  snapshot: DrawingSnapshot | null;
}

export interface DrawingCapability {
  inspect: () => Promise<{
    active: DrawingSnapshot | null;
    openDocuments: Array<{ id: string; title: string }>;
  }>;
  listPresets: () => Promise<PresetDrawing[]>;
  createBlankBody: () => Promise<DrawingMutationResult>;
  updateParameters: (parameters: Record<string, number>) => Promise<DrawingMutationResult>;
  addCoaxialHole: (diameterMm: number) => Promise<DrawingMutationResult>;
  applyFeature: (
    operation: string,
    parameters: Record<string, number>,
    featureId?: string | null,
  ) => Promise<DrawingMutationResult>;
  loadPreset: (presetId: string) => Promise<DrawingMutationResult>;
  runRepair: () => Promise<DrawingMutationResult>;
}
