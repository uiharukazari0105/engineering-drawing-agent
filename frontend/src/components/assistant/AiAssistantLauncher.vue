<script setup lang="ts">
import { CircuitBoard } from "@lucide/vue";
import { useAiAssistantStore } from "@/stores/aiAssistant";
import { useAiSettingsStore } from "@/stores/aiSettings";

const assistant = useAiAssistantStore();
const settings = useAiSettingsStore();
</script>

<template>
  <button
    type="button"
    class="ai-launcher"
    :class="{ 'ai-launcher-open': assistant.panelOpen }"
    aria-label="打开 MCP 智能助手"
    title="MCP 智能助手"
    data-testid="ai-assistant-launcher"
    @click="assistant.togglePanel"
  >
    <CircuitBoard :size="18" />
    <span
      class="absolute -right-0.5 -top-0.5 size-2 rounded-full border border-card"
      :class="settings.validationError() ? 'bg-amber-600' : 'bg-emerald-600'"
    />
  </button>
</template>

<style scoped>
.ai-launcher {
  position: fixed;
  right: 16px;
  bottom: calc(var(--dock-height-current, 40px) + 16px);
  z-index: 45;
  display: grid;
  width: 36px;
  height: 36px;
  place-items: center;
  border: 1px solid #9ca9ad;
  border-radius: 5px;
  background: #f8f6f1;
  color: #345f73;
  box-shadow: 0 3px 12px rgb(37 38 32 / 14%);
  transition:
    background-color 120ms ease,
    color 120ms ease,
    transform 120ms ease;
}

.ai-launcher:hover,
.ai-launcher-open {
  background: #345f73;
  color: #fff;
  border-color: #345f73;
}

.ai-launcher:active {
  transform: translateY(1px);
}
</style>
