export type Preference = "auto" | "assisted" | "manual";
export type BusyState =
  | "parse"
  | "fix"
  | "export"
  | "explain"
  | "params"
  | "feature"
  | "sync"
  | "assembly"
  | null;
export type AutoMode = "A0" | "A1" | "A2";
export type IssueLayer = "geometric" | "drawing_model" | "design_intent";
export type Severity = "low" | "medium" | "high";

export interface MetaResponse {
  llm_available: boolean;
  cadquery_available: boolean;
  thresholds: {
    high: number;
    low: number;
  };
}

export interface ParsedField {
  id: string;
  value: number;
  confidence: number;
  status: string;
  source: string;
  mode: AutoMode;
  needs_confirm: boolean;
}

export interface DrawingUnderstanding {
  schema: "engineering-drawing-ir/v1" | string;
  summary: {
    page_count: number;
    view_count: number;
    dimension_count: number;
    feature_count: number;
    line_count: number;
    circle_count: number;
    contour_count: number;
    overall_confidence: number;
  };
  classification: {
    family: string;
    confidence: number;
    evidence: string[];
  };
  automation: {
    can_auto_model: boolean;
    requires_confirmation: boolean;
    blockers: string[];
  };
  family_candidates: Array<{
    family: string;
    confidence: number;
    evidence: string[];
  }>;
  dimensions: Array<{
    id: string;
    raw: string;
    kind: string;
    nominal: number;
    unit: string;
    count: number;
    confidence: number;
  }>;
  features: Array<{ id: string; kind: string; confidence: number }>;
  technical_notes: string[];
  fusion?: {
    strategy: string;
    model_used: boolean;
    agreements: string[];
    conflicts: Array<{
      field: string;
      deterministic: { value: unknown; confidence: number };
      model: { value: unknown; confidence: number };
    }>;
    model_only: string[];
    deterministic_only: string[];
  };
  model_semantics?: {
    drawing_type: string;
    unit: string;
    views: Array<Record<string, unknown>>;
  };
}

export interface ParseResult {
  overall_mode: AutoMode;
  pending: string[];
  notes: string[];
  drawing:
    | (Record<string, unknown> & {
        understanding?: DrawingUnderstanding;
        llm?: {
          vision_requested: boolean;
          vision_available: boolean;
          vision_used: boolean;
          model?: string | null;
        };
      })
    | null;
  fields: ParsedField[];
}

export interface Issue {
  id: string;
  code: string;
  layer: IssueLayer;
  severity: Severity;
  confidence: number;
  location: Record<string, unknown>;
  evidence: string[];
  fixable: boolean;
  constraint_id?: string | null;
  fix_hint?: Record<string, unknown> | null;
}

export interface TaskResponse {
  task_id: string;
  state: string;
  parse: ParseResult;
  issues: Issue[];
  source_file?: string;
  spec?: Record<string, unknown>;
  preset?: PresetDrawing | null;
  analysis?: AnalysisScope;
}

export interface AnalysisScope {
  rule_pack: string;
  domain: string;
  supported_features: string[];
  constraint_sources: string[];
  deterministic_checks: string[];
  assumptions: string[];
  limitations: string[];
}

export interface PresetDrawing {
  id: string;
  name: string;
  category: "correct" | "error" | "boundary";
  description: string;
  expected_issues: string[];
  part_kind: "plate" | "flange" | "bracket" | "shaft";
}

export interface FixChange {
  param: string;
  old: number;
  new: number;
}

export interface FixRecord {
  fix_id: string;
  issue_id: string;
  changes: FixChange[];
  affected_features: string[];
  affected_constraints: string[];
  regression_passed: boolean;
  rolled_back: boolean;
  budget_used: number;
  model_rebuilt?: boolean;
  geometry_valid?: boolean;
  validation_evidence?: string[];
  source?: "deterministic" | "llm-candidate" | string;
  note: string;
}

export interface PendingConfirmation {
  issue: string;
  reason: string;
  confidence?: number;
  detail?: string;
}

export interface WorkflowResult {
  task_id: string;
  state: "DONE" | "STOPPED" | string;
  auto_mode: string;
  issues: Issue[];
  fixes: FixRecord[];
  pending_confirmation: PendingConfirmation[];
  budget: { used: number; total: number };
  resolved: number;
  remaining: string[];
  final_issues_total: number;
  final_values: Record<string, number>;
  final_validation?: ModelValidation;
  spec?: Record<string, unknown>;
  llm_plan?: {
    attempted: boolean;
    candidate_count: number;
    accepted_count: number;
  };
}

export interface ModelValidation {
  valid: boolean;
  kernel_available: boolean;
  kernel_checked: boolean;
  issues: Array<{ code: string; message: string; details?: Record<string, unknown> }>;
  summary: GeometryModel | null;
}

export interface GeometryHole {
  id: string;
  x: number;
  y: number;
  d: number | null;
}

export type GeometryPartKind =
  | "plate"
  | "flange"
  | "bracket"
  | "shaft"
  | "construction";

export interface EditorModelAsset {
  revision: number;
  updated_at: string;
  source: "chili3d" | string;
  hole_count: number;
  step_url: string;
  glb_url: string;
}

export interface GeometryModel {
  buildable?: boolean;
  part_kind?: GeometryPartKind;
  kernel: string;
  bbox: { length: number; width: number; height: number };
  volume: number;
  hole_count: number;
  holes: GeometryHole[];
  hole_diameters?: number[];
  note?: string;
  outer_diameter?: number;
  inner_diameter?: number;
  base_thickness?: number;
  wall_thickness?: number;
  diameters?: number[];
  segment_lengths?: number[];
  coaxial_hole_diameter?: number;
  feature_operations?: string[];
  feature_details?: Array<{
    id?: string;
    operation: string;
    parameters: Record<string, number>;
  }>;
  editor_model?: EditorModelAsset;
}

export interface ParamComparison {
  param: string;
  before: number;
  after: number;
  delta: number;
}

export interface CompareResult {
  task_id: string;
  changed_params: ParamComparison[];
  resolved: string[];
  remaining: string[];
  before_issue_count: number;
  after_issue_count: number;
}

export interface Explanation {
  source: "llm" | "rules" | string;
  summary: string;
  changes: string;
  explanation: string;
}

export interface EvidenceResult {
  verification?: {
    all_ok: boolean;
  };
  [key: string]: unknown;
}

export interface AssemblyFinding {
  code: string;
  severity: "warning" | "error";
  message: string;
  evidence: string[];
}

export interface AssemblyCheckResult {
  passed: boolean;
  findings: AssemblyFinding[];
  parts: GeometryModel[];
  tolerances?: {
    position_mm: number;
    thickness_mm: number;
  };
}

export interface ToastItem {
  id: string;
  tone: "ok" | "warn" | "err";
  title: string;
  description?: string;
}
