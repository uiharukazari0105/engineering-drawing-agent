<script setup lang="ts">
import { Box, FilePlus2, FolderOpen, LibraryBig } from "@lucide/vue";
import { Button } from "@/components/ui/button";

const emit = defineEmits<{
  create: [];
  createBody: [];
  presets: [];
}>();

withDefaults(
  defineProps<{
    hasDocuments?: boolean;
  }>(),
  { hasDocuments: false },
);
</script>

<template>
  <section class="grid min-h-[520px] place-items-center rounded-md border border-dashed border-border bg-secondary/20 px-6 py-12 text-center">
    <div class="grid max-w-md justify-items-center gap-4">
      <span class="grid size-14 place-items-center rounded-full border border-border bg-card text-muted-foreground">
        <FolderOpen :size="26" />
      </span>
      <div class="grid gap-1.5">
        <h2 class="text-base font-medium">
          {{ hasDocuments ? "当前没有打开的图纸" : "当前工程还没有图纸" }}
        </h2>
        <p class="text-[11px] leading-relaxed text-muted-foreground">
          {{ hasDocuments
            ? "图纸仍保存在资源管理器中，选择一份图纸即可重新打开。"
            : "请先从资源管理器拖入工程图纸，或通过“文件 → 打开图纸”创建第一份图纸。" }}
        </p>
      </div>
      <div class="flex flex-wrap justify-center gap-1.5">
        <Button @click="emit('create')">
          <FilePlus2 :size="14" />
         创建第一份图纸
        </Button>
        <Button variant="outline" @click="emit('createBody')">
          <Box :size="14" />
          新建参数化实体
        </Button>
        <Button variant="outline" @click="emit('presets')">
          <LibraryBig :size="14" />
          打开预设图纸库
        </Button>
      </div>
    </div>
  </section>
</template>
