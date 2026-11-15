<script setup lang="ts">
import { ref } from "vue";
import {
  Cable,
  Eye,
  EyeOff,
  KeyRound,
  Link2,
  RotateCcw,
  Server,
  ShieldCheck,
} from "@lucide/vue";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { PROVIDER_PRESETS } from "@/ai/providers/catalog";
import { useAiSettingsStore } from "@/stores/aiSettings";

const settings = useAiSettingsStore();
const showKey = ref(false);
</script>

<template>
  <div class="grid gap-4 overflow-y-auto p-3">
    <section class="grid gap-2">
      <div class="flex items-center justify-between">
        <strong class="text-[11px] font-medium">模型提供商</strong>
        <Badge variant="outline">OPENAI COMPATIBLE</Badge>
      </div>
      <div class="grid grid-cols-2 gap-1.5">
        <button
          v-for="provider in PROVIDER_PRESETS"
          :key="provider.id"
          type="button"
          class="flex min-w-0 items-center gap-2 rounded border px-2 py-2 text-left transition-colors"
          :class="
            settings.providerId === provider.id
              ? 'border-primary bg-accent text-accent-foreground'
              : 'border-border bg-card hover:bg-secondary'
          "
          @click="settings.selectProvider(provider.id)"
        >
          <span class="grid size-7 shrink-0 place-items-center overflow-hidden rounded-[3px] border border-border bg-white">
            <img
              v-if="provider.iconPath"
              :src="provider.iconPath"
              alt=""
              class="size-5 object-contain"
              draggable="false"
            />
            <Cable v-else :size="15" class="text-primary" />
          </span>
          <span class="min-w-0">
            <span class="block truncate text-[10px] font-medium">{{ provider.name }}</span>
            <span class="block truncate font-mono text-[8px] text-muted-foreground">
              {{ provider.custom ? "CUSTOM URL" : provider.model }}
            </span>
          </span>
        </button>
      </div>
    </section>

    <section class="grid gap-2.5">
      <label class="grid gap-1">
        <span class="flex items-center gap-1.5 text-[10px] font-medium">
          <Link2 :size="12" />模型端点
          <Badge v-if="settings.activePreset.custom" variant="warning">必填</Badge>
        </span>
        <input
          v-model="settings.endpoints[settings.providerId]"
          type="url"
          spellcheck="false"
          class="h-8 rounded border border-border bg-card px-2 font-mono text-[10px] outline-none focus:border-primary"
          placeholder="https://example.com/v1/chat/completions"
        />
      </label>

      <div class="grid grid-cols-[minmax(0,1fr)_minmax(0,126px)] gap-2">
        <label class="grid min-w-0 gap-1">
          <span class="flex items-center gap-1.5 text-[10px] font-medium">
            <Server :size="12" />模型名称
          </span>
          <input
            v-model="settings.models[settings.providerId]"
            :list="`models-${settings.providerId}`"
            spellcheck="false"
            class="h-8 rounded border border-border bg-card px-2 font-mono text-[10px] outline-none focus:border-primary"
            placeholder="model-name"
          />
          <datalist :id="`models-${settings.providerId}`">
            <option v-for="model in settings.activePreset.models" :key="model" :value="model" />
          </datalist>
        </label>
        <label class="grid min-w-0 gap-1">
          <span class="text-[10px] font-medium">温度</span>
          <div class="flex h-8 min-w-0 max-w-full items-center gap-1 overflow-hidden rounded border border-border bg-card px-1.5">
            <input
              v-model.number="settings.temperature"
              type="range"
              min="0"
              max="1"
              step="0.1"
              class="block w-0 min-w-0 max-w-full flex-1 accent-[var(--primary)]"
            />
            <span class="w-7 shrink-0 text-right font-mono text-[8px]">
              {{ settings.temperature.toFixed(1) }}
            </span>
          </div>
        </label>
      </div>

      <label class="grid gap-1">
        <span class="flex items-center gap-1.5 text-[10px] font-medium">
          <Eye :size="12" />视觉模型
          <Badge variant="outline">PNG / PDF 解析</Badge>
        </span>
        <input
          v-model="settings.visionModels[settings.providerId]"
          :list="`vision-models-${settings.providerId}`"
          spellcheck="false"
          class="h-8 rounded border border-border bg-card px-2 font-mono text-[10px] outline-none focus:border-primary"
          placeholder="留空则尝试使用主模型"
        />
        <datalist :id="`vision-models-${settings.providerId}`">
          <option
            v-for="model in settings.activePreset.visionModels"
            :key="model"
            :value="model"
          />
        </datalist>
      </label>

      <label class="grid gap-1">
        <span class="flex items-center gap-1.5 text-[10px] font-medium">
          <KeyRound :size="12" />API Key
        </span>
        <div class="flex">
          <input
            v-model="settings.apiKeys[settings.providerId]"
            :type="showKey ? 'text' : 'password'"
            autocomplete="off"
            spellcheck="false"
            class="h-8 min-w-0 flex-1 rounded-l border border-r-0 border-border bg-card px-2 font-mono text-[10px] outline-none focus:border-primary"
            placeholder="sk-..."
          />
          <Button
            variant="outline"
            size="icon"
            class="size-8 rounded-l-none border-l-0"
            :title="showKey ? '隐藏 Key' : '显示 Key'"
            @click="showKey = !showKey"
          >
            <EyeOff v-if="showKey" :size="13" />
            <Eye v-else :size="13" />
          </Button>
        </div>
      </label>
    </section>

    <div class="flex items-start gap-2 rounded border border-emerald-700/25 bg-emerald-50 px-2.5 py-2 text-[9px] text-emerald-900">
      <ShieldCheck :size="14" class="mt-0.5 shrink-0" />
      <span>Key 仅保存在当前浏览器 localStorage。请求经本机后端即时转发，不写入数据库、工程 ZIP 或日志。</span>
    </div>

    <p v-if="settings.activePreset.note" class="border-l-2 border-amber-600 pl-2 text-[9px] text-muted-foreground">
      {{ settings.activePreset.note }}
    </p>

    <div class="flex items-center justify-between border-t border-border pt-2">
      <Button variant="ghost" size="sm" @click="settings.resetActiveProvider">
        <RotateCcw :size="12" />恢复默认端点
      </Button>
      <Badge :variant="settings.validationError() ? 'warning' : 'success'">
        {{ settings.validationError() ? "待配置" : "连接参数完整" }}
      </Badge>
    </div>
  </div>
</template>
