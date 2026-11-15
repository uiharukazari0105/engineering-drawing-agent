<script setup lang="ts">
import {
  DialogClose,
  DialogDescription,
  DialogRoot,
  DialogTitle,
} from "reka-ui";
import { Trash2, X } from "@lucide/vue";
import { Button } from "@/components/ui/button";
import { DialogContent } from "@/components/ui/dialog";

defineProps<{
  open: boolean;
  kind: "document" | "folder";
  name: string;
  affectedCount: number;
}>();

const emit = defineEmits<{
  "update:open": [value: boolean];
  confirm: [];
}>();
</script>

<template>
  <DialogRoot :open="open" @update:open="emit('update:open', $event)">
    <DialogContent>
      <div class="flex items-start justify-between gap-3 border-b border-border bg-secondary/55 p-3">
        <div>
          <DialogTitle class="text-[13px] font-semibold">
            删除{{ kind === "document" ? "图纸" : "文件夹" }}
          </DialogTitle>
          <DialogDescription class="mt-1 text-[10px] text-muted-foreground">
            {{ kind === "document" ? "该图纸将从当前工程中移除。" : "文件夹内图纸会移回未分类，不会被删除。" }}
          </DialogDescription>
        </div>
        <DialogClose as-child>
          <Button variant="ghost" size="icon" aria-label="关闭删除确认">
            <X :size="15" />
          </Button>
        </DialogClose>
      </div>
      <div class="grid gap-2 p-3 text-[11px]">
        <p>
          确认删除
          <strong class="font-mono text-foreground">“{{ name }}”</strong>
          吗？
        </p>
        <p v-if="kind === 'folder' && affectedCount" class="text-amber-800">
          文件夹内有 {{ affectedCount }} 份图纸，将移回未分类图纸。
        </p>
      </div>
      <div class="flex justify-end gap-1.5 border-t border-border bg-secondary/55 p-2.5">
        <DialogClose as-child>
          <Button variant="outline" size="sm">取消</Button>
        </DialogClose>
        <Button variant="destructive" size="sm" @click="emit('confirm')">
          <Trash2 :size="14" />
          确认删除
        </Button>
      </div>
    </DialogContent>
  </DialogRoot>
</template>
