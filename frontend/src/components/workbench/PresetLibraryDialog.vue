<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  CheckCircle2,
  FileWarning,
  LibraryBig,
  LoaderCircle,
  TriangleAlert,
  X,
} from "@lucide/vue";
import {
  DialogClose,
  DialogRoot,
  DialogTitle,
} from "reka-ui";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { DialogContent } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import type { PresetDrawing } from "@/types/api";

const props = defineProps<{
  open: boolean;
  presets: PresetDrawing[];
  loading?: boolean;
  busy?: string | null;
}>();

const emit = defineEmits<{
  "update:open": [value: boolean];
  load: [preset: PresetDrawing];
}>();

const selectedId = ref<string | null>(null);
const selected = computed(
  () => props.presets.find((preset) => preset.id === selectedId.value) ?? props.presets[0],
);

watch(
  () => props.open,
  (open) => {
    if (open && !selectedId.value) selectedId.value = props.presets[0]?.id ?? null;
  },
);

watch(
  () => props.presets,
  (presets) => {
    if (!selectedId.value) selectedId.value = presets[0]?.id ?? null;
  },
);

const categoryLabel = {
  correct: "正确",
  error: "错误",
  boundary: "边界",
} as const;
const partLabel = {
  plate: "板件",
  flange: "法兰",
  bracket: "支架",
  shaft: "轴",
} as const;
</script>

<template>
  <DialogRoot :open="open" @update:open="emit('update:open', $event)">
    <DialogContent class="!h-[min(760px,88vh)] !w-[min(1080px,calc(100vw-24px))] overflow-hidden p-0">
      <div class="flex h-12 items-center justify-between border-b border-border bg-secondary/55 px-3">
        <div class="flex items-center gap-2">
          <LibraryBig :size="16" class="text-primary" />
          <DialogTitle class="text-[13px] font-semibold">预设图纸库</DialogTitle>
          <Badge>{{ presets.length }} 份</Badge>
        </div>
        <DialogClose as-child>
          <Button variant="ghost" size="icon" aria-label="关闭预设图纸库">
            <X :size="15" />
          </Button>
        </DialogClose>
      </div>

      <div class="preset-layout grid h-[calc(100%-48px)] grid-cols-[300px_minmax(0,1fr)]">
        <div class="min-h-0 overflow-y-auto border-r border-border bg-secondary/20 p-2">
          <div v-if="loading" class="grid place-items-center p-8 text-muted-foreground">
            <LoaderCircle :size="20" class="animate-spin" />
          </div>
          <button
            v-for="preset in presets"
            :key="preset.id"
            type="button"
            :class="
              cn(
                'mb-1 grid w-full gap-1 rounded border border-transparent px-2.5 py-2 text-left hover:bg-accent',
                selected?.id === preset.id && 'border-border bg-card shadow-sm',
              )
            "
            @click="selectedId = preset.id"
          >
            <div class="flex items-center gap-1.5">
              <CheckCircle2 v-if="preset.category === 'correct'" :size="13" class="text-emerald-700" />
              <FileWarning v-else-if="preset.category === 'error'" :size="13" class="text-red-700" />
              <TriangleAlert v-else :size="13" class="text-amber-700" />
              <strong class="min-w-0 flex-1 truncate text-[10px]">{{ preset.name }}</strong>
              <span class="shrink-0 font-mono text-[8px] text-muted-foreground">
                {{ partLabel[preset.part_kind] }}
              </span>
              <Badge :variant="preset.category === 'correct' ? 'success' : preset.category === 'error' ? 'danger' : 'warning'">
                {{ categoryLabel[preset.category] }}
              </Badge>
            </div>
            <span class="line-clamp-2 text-[9px] text-muted-foreground">{{ preset.description }}</span>
          </button>
        </div>

        <div v-if="selected" class="grid min-h-0 grid-rows-[auto_1fr_auto]">
          <div class="flex items-start justify-between gap-3 border-b border-border px-3 py-2.5">
            <div>
              <h3 class="text-sm font-medium">{{ selected.name }}</h3>
              <p class="mt-0.5 text-[10px] text-muted-foreground">{{ selected.description }}</p>
            </div>
            <div class="flex shrink-0 gap-1">
              <Badge>{{ selected.id }}</Badge>
              <Badge variant="outline">{{ partLabel[selected.part_kind] }}</Badge>
              <Badge :variant="selected.category === 'correct' ? 'success' : selected.category === 'error' ? 'danger' : 'warning'">
                {{ categoryLabel[selected.category] }}
              </Badge>
            </div>
          </div>
          <iframe
            :key="selected.id"
            :src="`/api/presets/${selected.id}/preview#toolbar=0&navpanes=0`"
            class="h-full w-full bg-muted"
            :title="`${selected.name} PDF 预览`"
          />
          <div class="flex items-center justify-between gap-3 border-t border-border bg-secondary/35 px-3 py-2">
            <div class="flex flex-wrap gap-1">
              <span class="text-[9px] text-muted-foreground">预期问题</span>
              <Badge v-if="!selected.expected_issues.length" variant="success">无问题</Badge>
              <Badge v-for="issue in selected.expected_issues" :key="issue" variant="warning">
                {{ issue }}
              </Badge>
            </div>
            <Button
              size="sm"
              :disabled="Boolean(busy)"
              @click="emit('load', selected)"
            >
              <LoaderCircle v-if="busy === 'parse'" :size="14" class="animate-spin" />
              载入并解析
            </Button>
          </div>
        </div>
      </div>
    </DialogContent>
  </DialogRoot>
</template>

<style scoped>
@media (max-width: 820px) {
  .preset-layout {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: 180px minmax(0, 1fr);
  }
}
</style>
