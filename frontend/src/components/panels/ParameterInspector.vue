<script setup lang="ts">
import { computed, ref } from "vue";
import { Check, FileText, Pencil, X } from "@lucide/vue";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type {
  DrawingUnderstanding,
  MetaResponse,
  ParsedField,
  TaskResponse,
} from "@/types/api";

const props = defineProps<{
  task: TaskResponse | null;
  meta: MetaResponse | null;
  busy?: string | null;
}>();

const emit = defineEmits<{
  "update:param": [payload: { id: string; value: number }];
}>();

const fields = computed(() => props.task?.parse.fields ?? []);
const understanding = computed<DrawingUnderstanding | null>(
  () => props.task?.parse.drawing?.understanding ?? null,
);
const featureSummary = computed(() => {
  const counts = new Map<string, number>();
  for (const feature of understanding.value?.features ?? []) {
    counts.set(feature.kind, (counts.get(feature.kind) ?? 0) + 1);
  }
  return [...counts.entries()].map(([kind, count]) => `${kind} ×${count}`);
});
const modeLabel: Record<string, string> = {
  A0: "A0 全自动",
  A1: "A1 辅助",
  A2: "A2 手动",
};
const sourceLabel: Record<string, string> = {
  drawing: "图纸",
  user: "人工",
  inferred: "推断",
  blueprint: "蓝图",
};
const editingId = ref<string | null>(null);
const editValue = ref(0);

function confidenceTone(field: ParsedField) {
  if (field.confidence < 0.55) return "danger";
  if (field.confidence < 0.85) return "warning";
  return "success";
}

function startEdit(field: ParsedField) {
  if (props.busy) return;
  editingId.value = field.id;
  editValue.value = field.value;
}

function saveEdit() {
  if (!editingId.value || !Number.isFinite(editValue.value)) return;
  emit("update:param", { id: editingId.value, value: editValue.value });
  editingId.value = null;
}
</script>

<template>
  <div v-if="!task" class="grid min-h-[138px] content-center justify-items-center gap-2 p-5 text-center">
    <span class="grid size-8 place-items-center rounded border border-border bg-muted text-muted-foreground">
      <FileText :size="18" />
    </span>
    <strong class="text-xs font-medium">等待参数证据</strong>
    <span class="max-w-sm text-[10px] text-muted-foreground">
      解析后将列出尺寸来源、置信度与自动化档位。
    </span>
  </div>

  <div v-else class="grid gap-2">
    <div class="flex flex-wrap items-center gap-1.5">
      <Badge :variant="task.parse.overall_mode === 'A2' ? 'danger' : task.parse.overall_mode === 'A1' ? 'warning' : 'success'">
        {{ modeLabel[task.parse.overall_mode] }}
      </Badge>
      <Badge v-if="task.parse.pending.length" variant="warning">
        待确认 {{ task.parse.pending.length }}
      </Badge>
      <Badge variant="outline">{{ task.source_file ? "DRAWING" : "BLUEPRINT" }}</Badge>
      <Badge v-if="task.analysis" variant="info">规则包 {{ task.analysis.rule_pack }}</Badge>
    </div>

    <details
      v-if="task.analysis"
      class="rounded border border-border bg-secondary/35 px-2.5 py-2 text-[9px] text-muted-foreground"
    >
      <summary class="cursor-pointer font-medium text-foreground">
        分析范围：{{ task.analysis.domain }}
      </summary>
      <div class="mt-2 grid gap-1.5">
        <p>约束来源：{{ task.analysis.constraint_sources.join("、") }}</p>
        <p>支持特征：{{ task.analysis.supported_features.join("、") }}</p>
        <p>假设：{{ task.analysis.assumptions.join("、") }}</p>
        <ul class="grid gap-0.5">
          <li v-for="limitation in task.analysis.limitations" :key="limitation">
            · {{ limitation }}
          </li>
        </ul>
      </div>
    </details>

    <details
      v-if="understanding"
      open
      class="rounded border border-border bg-card px-2.5 py-2 text-[9px] text-muted-foreground"
    >
      <summary class="cursor-pointer font-medium text-foreground">通用工程图理解</summary>
      <div class="mt-2 grid gap-2">
        <div class="flex flex-wrap items-center gap-1.5">
          <Badge variant="info">
            {{ understanding.classification.family }}
            {{ Math.round(understanding.classification.confidence * 100) }}%
          </Badge>
          <Badge :variant="understanding.automation.can_auto_model ? 'success' : 'warning'">
            {{ understanding.automation.can_auto_model ? "可自动建模" : "需确认后建模" }}
          </Badge>
          <Badge :variant="understanding.fusion?.model_used ? 'success' : 'outline'">
            {{ understanding.fusion?.model_used ? "规则 + 多模态" : "确定性解析" }}
          </Badge>
          <Badge
            v-if="task.parse.drawing?.llm"
            :variant="
              task.parse.drawing.llm.vision_used
                ? 'success'
                : task.parse.drawing.llm.vision_available
                  ? 'warning'
                  : 'outline'
            "
          >
            {{
              task.parse.drawing.llm.vision_used
                ? `视觉模型 ${task.parse.drawing.llm.model ?? "已参与"}`
                : task.parse.drawing.llm.vision_available
                  ? "视觉模型未产出，已降级"
                  : "未配置视觉模型"
            }}
          </Badge>
          <span>IR {{ understanding.schema }}</span>
        </div>
        <div
          v-if="understanding.fusion?.model_used"
          class="flex flex-wrap gap-1 rounded border border-border bg-secondary/30 p-2"
        >
          <Badge variant="success">一致 {{ understanding.fusion.agreements.length }}</Badge>
          <Badge :variant="understanding.fusion.conflicts.length ? 'danger' : 'outline'">
            冲突 {{ understanding.fusion.conflicts.length }}
          </Badge>
          <Badge variant="outline">模型补充 {{ understanding.fusion.model_only.length }}</Badge>
          <span class="basis-full">模型负责语义候选，规则与几何内核负责最终裁决。</span>
        </div>
        <div
          v-if="understanding.fusion?.conflicts.length"
          class="rounded border border-red-300 bg-red-50 p-2 text-red-900"
        >
          <strong>跨模态证据冲突</strong>
          <p v-for="conflict in understanding.fusion.conflicts" :key="conflict.field">
            · {{ conflict.field }}：规则 {{ conflict.deterministic.value }} / 模型 {{ conflict.model.value }}
          </p>
        </div>
        <div class="grid grid-cols-4 gap-1 rounded border border-border bg-secondary/30 p-2 text-center">
          <span><b class="block font-mono text-foreground">{{ understanding.summary.page_count }}</b>页</span>
          <span><b class="block font-mono text-foreground">{{ understanding.summary.view_count }}</b>视图</span>
          <span><b class="block font-mono text-foreground">{{ understanding.summary.dimension_count }}</b>尺寸</span>
          <span><b class="block font-mono text-foreground">{{ understanding.summary.feature_count }}</b>特征</span>
          <span><b class="block font-mono text-foreground">{{ understanding.summary.line_count }}</b>线段</span>
          <span><b class="block font-mono text-foreground">{{ understanding.summary.circle_count }}</b>圆</span>
          <span><b class="block font-mono text-foreground">{{ understanding.summary.contour_count }}</b>轮廓</span>
        </div>
        <div v-if="understanding.dimensions.length" class="grid gap-1">
          <strong class="text-foreground">尺寸语义</strong>
          <div class="flex max-h-24 flex-wrap gap-1 overflow-y-auto">
            <Badge
              v-for="dimension in understanding.dimensions.slice(0, 20)"
              :key="dimension.id"
              variant="outline"
            >
              {{ dimension.raw }} · {{ dimension.kind }} · {{ Math.round(dimension.confidence * 100) }}%
            </Badge>
          </div>
        </div>
        <div v-if="featureSummary.length">
          <strong class="text-foreground">特征候选</strong>
          <p>{{ featureSummary.join("；") }}</p>
        </div>
        <div v-if="understanding.classification.evidence.length">
          <strong class="text-foreground">分类证据</strong>
          <p>{{ understanding.classification.evidence.join("；") }}</p>
        </div>
        <div v-if="understanding.automation.blockers.length" class="text-amber-800">
          <strong>自动建模阻断原因</strong>
          <p v-for="blocker in understanding.automation.blockers" :key="blocker">· {{ blocker }}</p>
        </div>
        <div v-if="understanding.family_candidates.length > 1" class="flex flex-wrap gap-1">
          <Badge
            v-for="candidate in understanding.family_candidates"
            :key="candidate.family"
            variant="outline"
          >
            {{ candidate.family }} {{ Math.round(candidate.confidence * 100) }}%
          </Badge>
        </div>
        <div v-if="understanding.technical_notes.length">
          <strong class="text-foreground">技术要求</strong>
          <p>{{ understanding.technical_notes.join("；") }}</p>
        </div>
      </div>
    </details>

    <div
      v-if="task.parse.notes.length"
      class="flex items-start gap-2 rounded border border-amber-300 bg-amber-50 px-2.5 py-2 text-[10px] text-amber-900"
    >
      <span class="h-full w-0.5 self-stretch bg-current" />
      <div class="grid gap-0.5">
        <span v-for="note in task.parse.notes" :key="note">{{ note }}</span>
      </div>
    </div>

    <div v-if="fields.length" class="property-list">
      <div
        v-for="field in fields"
        :key="field.id"
        class="grid gap-1 border-b border-border px-1 py-2.5 hover:bg-secondary/35"
      >
        <div class="flex min-w-0 flex-wrap items-center gap-2">
          <span class="min-w-0 flex-1 truncate font-mono text-[10px] font-medium">{{ field.id }}</span>
          <div class="inline-flex items-center gap-1">
            <template v-if="editingId === field.id">
              <input
                v-model.number="editValue"
                type="number"
                step="0.01"
                class="h-7 w-24 rounded border border-primary bg-card px-1.5 font-mono text-[10px] outline-none"
                @keydown.enter="saveEdit"
                @keydown.esc="editingId = null"
              />
              <Button size="icon" class="size-6" title="保存参数" @click="saveEdit">
                <Check :size="12" />
              </Button>
              <Button variant="ghost" size="icon" class="size-6" title="取消" @click="editingId = null">
                <X :size="12" />
              </Button>
            </template>
            <template v-else>
              <strong class="font-mono text-xs">{{ field.value }}</strong>
              <Button
                variant="ghost"
                size="icon"
                class="size-6"
                :disabled="Boolean(busy)"
                title="编辑参数"
                @click="startEdit(field)"
              >
                <Pencil :size="11" />
              </Button>
            </template>
          </div>
          <Badge :variant="field.needs_confirm ? 'warning' : 'default'">
            {{ field.needs_confirm ? "需确认" : field.status }}
          </Badge>
        </div>
        <div class="flex items-center gap-3 text-[9px] text-muted-foreground">
          <span class="font-mono">CONF {{ field.confidence.toFixed(2) }}</span>
          <span>{{ sourceLabel[field.source] ?? field.source }}</span>
          <Badge :variant="confidenceTone(field)">{{ field.mode }}</Badge>
          <span class="h-1 w-10 overflow-hidden rounded bg-muted">
            <span
              class="block h-full"
              :class="{
                'bg-emerald-600': field.confidence >= 0.85,
                'bg-amber-600': field.confidence >= 0.55 && field.confidence < 0.85,
                'bg-red-600': field.confidence < 0.55,
              }"
              :style="{ width: `${Math.round(field.confidence * 100)}%` }"
            />
          </span>
        </div>
      </div>
    </div>

    <div v-if="meta" class="flex justify-between font-mono text-[9px] text-muted-foreground">
      <span>自动阈值</span>
      <span>HI {{ meta.thresholds.high }} / LO {{ meta.thresholds.low }}</span>
    </div>
  </div>
</template>
