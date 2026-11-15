import type {
  AssemblyCheckResult,
  CompareResult,
  EvidenceResult,
  Explanation,
  GeometryModel,
  Issue,
  MetaResponse,
  ModelValidation,
  Preference,
  PresetDrawing,
  TaskResponse,
  WorkflowResult,
} from "@/types/api";

const API_BASE = "/api";

interface LlmRuntimeConfig {
  base_url: string;
  api_key: string;
  model: string;
  vision_model?: string | null;
}

async function responseError(response: Response): Promise<Error> {
  const raw = await response.text();
  try {
    const payload = JSON.parse(raw) as { detail?: string; message?: string };
    const detail = payload.detail || payload.message;
    return new Error(detail ? `${detail}（HTTP ${response.status}）` : `请求失败（HTTP ${response.status}）`);
  } catch {
    return new Error(
      raw && !raw.trim().startsWith("<")
        ? `${raw}（HTTP ${response.status}）`
        : `服务暂时不可用（HTTP ${response.status}）`,
    );
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!response.ok) throw await responseError(response);
  return response.json() as Promise<T>;
}

function post<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export const workbenchApi = {
  getMeta: () => request<MetaResponse>("/meta"),
  getPresets: () => request<{ presets: PresetDrawing[] }>("/presets"),
  createTask: (body: {
    preference: Preference;
    budget: number;
    with_defect?: boolean;
    preset_id?: string;
  }) =>
    post<TaskResponse>("/tasks", body),
  createBlankTask: (budget: number) =>
    post<TaskResponse>("/tasks/blank", { budget }),
  getModel: (taskId: string) => request<GeometryModel>(`/tasks/${taskId}/model`),
  syncEditorModel: async (
    taskId: string,
    step: Blob,
    glb: Blob,
  ): Promise<{ task_id: string; state: string; model: GeometryModel }> => {
    const form = new FormData();
    form.append("step", step, "model.step");
    form.append("glb", glb, "model.glb");
    const response = await fetch(`${API_BASE}/tasks/${taskId}/model-sync`, {
      method: "POST",
      body: form,
    });
    if (!response.ok) throw await responseError(response);
    return response.json() as Promise<{
      task_id: string;
      state: string;
      model: GeometryModel;
    }>;
  },
  registerTask: (
    taskId: string,
    body: {
      spec?: Record<string, unknown> | null;
      params?: Record<string, number>;
      preset_id?: string | null;
      parse?: unknown;
      source_file?: string;
      budget?: number;
    },
  ) => post<{ task_id: string; registered: boolean; state: string }>(`/tasks/${taskId}/register`, body),
  fix: (
    taskId: string,
    body: {
      budget: number;
      mode: "A0" | "A1" | "A2";
      approved_issue_ids?: string[];
      llm_config?: LlmRuntimeConfig | null;
    },
  ) =>
    post<WorkflowResult>(`/tasks/${taskId}/fix`, body),
  updateParams: (taskId: string, params: Record<string, number>) =>
    post<{
      task_id: string;
      state: string;
      issues: Issue[];
      model: GeometryModel;
      validation: ModelValidation;
      params: Record<string, number>;
      spec: Record<string, unknown>;
    }>(`/tasks/${taskId}/params`, { params }),
  addCoaxialHole: (taskId: string, diameterMm: number) =>
    post<{
      task_id: string;
      state: string;
      feature: {
        id: string;
        kind: string;
        diameter_mm: number;
      };
      issues: Issue[];
      model: GeometryModel;
      validation: ModelValidation;
      params: Record<string, number>;
      spec: Record<string, unknown>;
      parse: TaskResponse["parse"];
    }>(`/tasks/${taskId}/features/coaxial-hole`, { diameter_mm: diameterMm }),
  applyFeature: (
    taskId: string,
    operation: string,
    parameters: Record<string, number>,
    featureId?: string | null,
  ) =>
    post<{
      task_id: string;
      state: string;
      feature: {
        id: string;
        operation: string;
        label: string;
        parameters: Record<string, number>;
      };
      issues: Issue[];
      model: GeometryModel;
      validation: ModelValidation;
      params: Record<string, number>;
      spec: Record<string, unknown>;
      parse: TaskResponse["parse"];
    }>(`/tasks/${taskId}/features/apply`, {
      operation,
      parameters,
      feature_id: featureId ?? null,
    }),
  checkAssembly: (taskIds: string[]) =>
    post<AssemblyCheckResult>("/projects/assembly/check", { task_ids: taskIds }),
  compare: (taskId: string) => request<CompareResult>(`/tasks/${taskId}/compare`),
  getReport: (taskId: string) =>
    request<Record<string, unknown>>(`/tasks/${taskId}/report`),
  evidence: (taskId: string) => post<EvidenceResult>(`/tasks/${taskId}/evidence`),
  explain: (taskId: string) => post<Explanation>(`/tasks/${taskId}/explain`),
  createFromDrawing: async (
    file: File,
    options: {
      preference: Preference;
      budget: number;
      autoThreshold?: number;
      llmConfig?: LlmRuntimeConfig | null;
    },
  ) => {
    const form = new FormData();
    form.append("file", file);
    form.append("preference", options.preference);
    form.append("budget", String(options.budget));
    form.append("auto_threshold", String(options.autoThreshold ?? 0.55));
    if (options.llmConfig) {
      form.append("llm_config", JSON.stringify(options.llmConfig));
    }
    const response = await fetch(`${API_BASE}/tasks/from-drawing`, {
      method: "POST",
      body: form,
    });
    if (!response.ok) throw await responseError(response);
    return response.json() as Promise<TaskResponse>;
  },
};
