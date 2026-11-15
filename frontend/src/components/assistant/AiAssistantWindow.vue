<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  ChevronLeft,
  CircuitBoard,
  GripVertical,
  LoaderCircle,
  Send,
  Settings2,
  Square,
  Trash2,
  X,
} from "@lucide/vue";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import AiChatMessage from "@/components/assistant/AiChatMessage.vue";
import AiProviderSettings from "@/components/assistant/AiProviderSettings.vue";
import { useAiAssistantStore } from "@/stores/aiAssistant";
import { useAiSettingsStore } from "@/stores/aiSettings";

const assistant = useAiAssistantStore();
const settings = useAiSettingsStore();
const panelRef = ref<HTMLElement | null>(null);
const scrollRef = ref<HTMLElement | null>(null);
const draft = ref("");
const position = ref({ x: 0, y: 82 });
let dragCleanup: (() => void) | null = null;

const providerName = computed(() => settings.activePreset.name);
const ready = computed(() => !settings.validationError());
const quickPrompts = [
  "检查当前图纸并说明主要风险",
  "把当前板厚改成 8 mm",
  "载入六螺栓圆形法兰",
];

function clampPosition() {
  const panel = panelRef.value;
  if (!panel) return;
  const rect = panel.getBoundingClientRect();
  const margin = 8;
  position.value = {
    x: Math.min(
      Math.max(margin, position.value.x),
      Math.max(margin, window.innerWidth - rect.width - margin),
    ),
    y: Math.min(
      Math.max(margin, position.value.y),
      Math.max(margin, window.innerHeight - Math.min(rect.height, 120) - margin),
    ),
  };
}

function initializePosition() {
  const width = Math.min(420, window.innerWidth - 16);
  position.value = {
    x: Math.max(8, window.innerWidth - width - 16),
    y: 82,
  };
}

function startDrag(event: PointerEvent) {
  if ((event.target as HTMLElement).closest("[data-no-drag]")) return;
  const panel = panelRef.value;
  if (!panel) return;
  const rect = panel.getBoundingClientRect();
  const offsetX = event.clientX - rect.left;
  const offsetY = event.clientY - rect.top;

  const move = (moveEvent: PointerEvent) => {
    const width = panel.offsetWidth;
    const height = panel.offsetHeight;
    position.value = {
      x: Math.max(
        8,
        Math.min(window.innerWidth - Math.min(width, 120) - 8, moveEvent.clientX - offsetX),
      ),
      y: Math.max(
        8,
        Math.min(window.innerHeight - Math.min(height, 80) - 8, moveEvent.clientY - offsetY),
      ),
    };
  };
  const stop = () => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", stop);
    dragCleanup = null;
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", stop, { once: true });
  dragCleanup = stop;
}

function scrollToBottom() {
  void nextTick(() => {
    if (scrollRef.value) scrollRef.value.scrollTop = scrollRef.value.scrollHeight;
  });
}

function submit() {
  const message = draft.value.trim();
  if (!message || assistant.busy) return;
  if (!ready.value) {
    assistant.settingsOpen = true;
    return;
  }
  draft.value = "";
  void assistant.sendMessage(message);
}

function usePrompt(prompt: string) {
  draft.value = prompt;
  void nextTick(() => submit());
}

watch(
  () => assistant.panelOpen,
  async (open) => {
    if (!open) return;
    await nextTick();
    if (!position.value.x && !position.value.y) initializePosition();
    clampPosition();
    scrollToBottom();
  },
);
watch(
  () => assistant.messages.length,
  scrollToBottom,
);
watch(
  () => assistant.liveActivities.length,
  scrollToBottom,
);

onMounted(() => {
  initializePosition();
  window.addEventListener("resize", clampPosition);
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", clampPosition);
  dragCleanup?.();
});
</script>

<template>
  <section
    v-if="assistant.panelOpen"
    ref="panelRef"
    class="ai-window"
    :style="{ left: `${position.x}px`, top: `${position.y}px` }"
    data-testid="ai-assistant-window"
  >
    <header class="ai-window-header" @pointerdown="startDrag">
      <GripVertical :size="14" class="shrink-0 text-muted-foreground" />
      <CircuitBoard :size="15" class="shrink-0 text-primary" />
      <div class="min-w-0 flex-1">
        <strong class="block truncate text-[11px] font-semibold">MCP 工程助手</strong>
        <span class="block truncate font-mono text-[8px] text-muted-foreground">
          {{ providerName }} · MCP TOOL RUNTIME
        </span>
      </div>
      <span
        class="size-2 rounded-full"
        :class="ready ? 'bg-emerald-600' : 'bg-amber-600'"
        :title="ready ? '连接参数就绪' : '连接参数未配置'"
      />
      <Button
        v-if="!assistant.settingsOpen"
        variant="ghost"
        size="icon"
        class="size-7"
        title="助手设置"
        data-no-drag
        @click="assistant.settingsOpen = true"
      >
        <Settings2 :size="14" />
      </Button>
      <Button
        variant="ghost"
        size="icon"
        class="size-7"
        title="清除会话"
        data-no-drag
        @click="assistant.clearConversation"
      >
        <Trash2 :size="13" />
      </Button>
      <Button
        variant="ghost"
        size="icon"
        class="size-7"
        title="关闭"
        data-no-drag
        @click="assistant.closePanel"
      >
        <X :size="15" />
      </Button>
    </header>

    <template v-if="assistant.settingsOpen">
      <div class="flex h-8 shrink-0 items-center gap-1 border-b border-border bg-secondary/35 px-2">
        <Button variant="ghost" size="sm" class="h-6 px-1.5 text-[9px]" @click="assistant.settingsOpen = false">
          <ChevronLeft :size="12" />返回会话
        </Button>
        <span class="ml-auto font-mono text-[8px] text-muted-foreground">LOCAL SETTINGS</span>
      </div>
      <AiProviderSettings class="min-h-0 flex-1" />
    </template>

    <template v-else>
      <div ref="scrollRef" class="min-h-0 flex-1 overflow-y-auto px-3 py-3">
        <div v-if="!assistant.messages.length" class="grid gap-3 py-5">
          <div class="grid justify-items-center gap-1 text-center">
            <span class="grid size-9 place-items-center rounded border border-border bg-secondary">
              <CircuitBoard :size="20" class="text-primary" />
            </span>
            <strong class="text-[11px] font-medium">等待工程指令</strong>
          </div>
          <div class="grid gap-1.5">
            <button
              v-for="prompt in quickPrompts"
              :key="prompt"
              type="button"
              class="rounded border border-border bg-card px-2.5 py-2 text-left text-[10px] text-muted-foreground hover:border-primary/60 hover:bg-accent hover:text-accent-foreground"
              @click="usePrompt(prompt)"
            >
              {{ prompt }}
            </button>
          </div>
        </div>

        <div v-else class="grid gap-4">
          <AiChatMessage
            v-for="message in assistant.messages"
            :key="message.id"
            :message="message"
          />
          <div
            v-for="activity in assistant.liveActivities.filter((item) => item.status === 'running')"
            :key="activity.callId"
            class="flex items-center gap-2 rounded border border-border bg-secondary/45 px-2 py-1.5 text-[9px]"
          >
            <LoaderCircle :size="12" class="animate-spin text-amber-700" />
            <span class="min-w-0 flex-1 truncate">{{ activity.summary }}</span>
            <Badge variant="outline" class="font-mono">{{ activity.name }}</Badge>
          </div>
          <div v-if="assistant.busy" class="flex items-center gap-2 text-[9px] text-muted-foreground">
            <LoaderCircle :size="12" class="animate-spin" />模型正在编排 MCP 工具
          </div>
        </div>
      </div>

      <div v-if="assistant.error" class="mx-3 mb-2 rounded border border-red-300 bg-red-50 px-2 py-1.5 text-[9px] text-red-800">
        {{ assistant.error }}
      </div>

      <form class="ai-composer" @submit.prevent="submit">
        <textarea
          v-model="draft"
          rows="2"
          class="min-h-12 flex-1 resize-none bg-transparent px-2 py-1.5 text-[10px] leading-5 outline-none"
          placeholder="输入图纸修改指令"
          :disabled="assistant.busy"
          @keydown.enter.exact.prevent="submit"
        />
        <Button
          v-if="assistant.busy"
          type="button"
          variant="outline"
          size="icon"
          class="size-8 shrink-0"
          title="停止"
          @click="assistant.cancel"
        >
          <Square :size="12" />
        </Button>
        <Button
          v-else
          type="submit"
          size="icon"
          class="size-8 shrink-0"
          :disabled="!draft.trim()"
          title="发送"
        >
          <Send :size="14" />
        </Button>
      </form>
      <footer class="flex items-center justify-between border-t border-border bg-secondary/30 px-2.5 py-1.5">
        <span class="font-mono text-[8px] text-muted-foreground">
          {{ settings.activeConfig.model || "NO MODEL" }}
        </span>
        <button
          type="button"
          class="flex items-center gap-1 text-[8px] text-muted-foreground hover:text-foreground"
          @click="assistant.settingsOpen = true"
        >
          <Settings2 :size="10" />连接参数
        </button>
      </footer>
    </template>
  </section>
</template>

<style scoped>
.ai-window {
  position: fixed;
  z-index: 70;
  display: flex;
  width: min(420px, calc(100vw - 16px));
  height: min(620px, calc(100vh - 32px));
  overflow: hidden;
  flex-direction: column;
  background: #f8f6f1;
  border: 1px solid #9f988d;
  border-radius: 6px;
  box-shadow:
    0 18px 50px rgb(37 38 32 / 22%),
    0 2px 8px rgb(37 38 32 / 12%);
}

.ai-window-header {
  display: flex;
  height: 44px;
  flex-shrink: 0;
  align-items: center;
  gap: 6px;
  padding: 0 8px;
  cursor: move;
  touch-action: none;
  background: #efebe4;
  border-bottom: 1px solid #b8b1a6;
  user-select: none;
}

.ai-composer {
  display: flex;
  flex-shrink: 0;
  align-items: flex-end;
  gap: 6px;
  margin: 0 10px 8px;
  padding: 3px;
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 4px;
}

.ai-composer:focus-within {
  border-color: var(--primary);
}
</style>
