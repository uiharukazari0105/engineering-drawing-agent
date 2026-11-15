<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { CloudUpload, ExternalLink, LoaderCircle, RefreshCw, X } from "@lucide/vue";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";

const props = defineProps<{
  open: boolean;
  sourceUrl?: string | null;
  documentName?: string | null;
}>();

const emit = defineEmits<{
  "update:open": [value: boolean];
  "model-sync": [
    payload: {
      step: Blob;
      glb: Blob;
      savedAt: string;
      source: "save" | "manual";
    },
  ];
}>();

const iframe = ref<HTMLIFrameElement | null>(null);
const frameKey = ref(0);
const loading = ref(true);
const error = ref<string | null>(null);
const syncing = ref(false);
const syncStatus = ref("");
const frameSrc = computed(() => {
  const query = new URLSearchParams({ autostart: "1" });
  if (props.sourceUrl) query.set("url", props.sourceUrl);
  if (props.documentName) query.set("name", props.documentName);
  return `/chili3d/workspace.html?${query.toString()}`;
});
const externalHref = computed(() => frameSrc.value);

function reload() {
  loading.value = true;
  error.value = null;
  frameKey.value += 1;
}

function close() {
  emit("update:open", false);
}

function requestModelSync() {
  if (syncing.value || !iframe.value?.contentWindow) return;
  syncing.value = true;
  syncStatus.value = "正在导出 STEP / GLB";
  iframe.value.contentWindow.postMessage(
    { type: "edm-request-model-sync" },
    window.location.origin,
  );
}

function onMessage(event: MessageEvent) {
  if (event.origin !== window.location.origin) return;
  if (event.data?.type === "edm-chili-ready") {
    loading.value = false;
    error.value = null;
  }
  if (event.data?.type === "edm-chili-error") {
    loading.value = false;
    error.value = String(event.data.message ?? "CAD 内核加载失败");
  }
  if (event.data?.type === "edm-chili-syncing") {
    syncing.value = true;
    syncStatus.value = "正在导出 STEP / GLB";
  }
  if (event.data?.type === "edm-chili-model-export") {
    const step = event.data.step;
    const glb = event.data.glb;
    if (!(step instanceof ArrayBuffer) || !(glb instanceof ArrayBuffer)) {
      syncing.value = false;
      syncStatus.value = "";
      error.value = "Chili3D 返回的模型文件无效";
      return;
    }
    emit("model-sync", {
      step: new Blob([step], { type: "application/step" }),
      glb: new Blob([glb], { type: "model/gltf-binary" }),
      savedAt: String(event.data.savedAt ?? new Date().toISOString()),
      source: event.data.source === "manual" ? "manual" : "save",
    });
    syncing.value = false;
    syncStatus.value = "模型已提交到工作台";
  }
  if (event.data?.type === "edm-chili-sync-error") {
    syncing.value = false;
    syncStatus.value = "";
    error.value = String(event.data.message ?? "Chili3D 模型导出失败");
  }
}

watch(
  () => [props.open, props.sourceUrl, props.documentName] as const,
  ([open]) => {
    if (open) {
      loading.value = true;
      error.value = null;
      frameKey.value += 1;
    }
  },
);

onMounted(() => window.addEventListener("message", onMessage));
onBeforeUnmount(() => window.removeEventListener("message", onMessage));
</script>

<template>
  <section v-if="open" class="freeform-workspace" data-testid="freeform-cad-workspace">
    <header class="freeform-header">
      <div class="flex min-w-0 items-center gap-2">
        <strong class="text-[12px] font-semibold">自由建模</strong>
        <Badge variant="outline">CHILI3D</Badge>
        <Badge variant="info">OPENCASCADE / WASM</Badge>
      </div>
      <div class="ml-auto flex shrink-0 items-center gap-1">
        <span v-if="syncStatus" class="mr-1 font-mono text-[8px] text-muted-foreground">
          {{ syncStatus }}
        </span>
        <Button
          size="sm"
          variant="outline"
          class="h-7 gap-1 px-2 text-[9px]"
          :disabled="syncing || loading"
          title="将当前 Chili3D 模型同步回工作台"
          @click="requestModelSync"
        >
          <LoaderCircle v-if="syncing" :size="12" class="animate-spin" />
          <CloudUpload v-else :size="12" />
          同步模型
        </Button>
        <Button
          variant="ghost"
          size="icon"
          class="size-7"
          title="重新加载 CAD 内核"
          @click="reload"
        >
          <RefreshCw :size="13" />
        </Button>
        <a
          class="inline-flex h-7 items-center gap-1 rounded border border-border px-2 text-[9px] text-muted-foreground hover:bg-accent"
          :href="externalHref"
          target="_blank"
          rel="noopener noreferrer"
        >
          <ExternalLink :size="12" />
          新窗口
        </a>
        <Button variant="ghost" size="icon" class="size-7" title="关闭" @click="close">
          <X :size="15" />
        </Button>
      </div>
    </header>

    <div class="relative min-h-0 flex-1 bg-[#202427]">
      <iframe
        :key="frameKey"
        ref="iframe"
        :src="frameSrc"
        class="size-full border-0"
        title="Chili3D 自由参数化建模工作区"
      />
      <div
        v-if="loading"
        class="absolute inset-0 grid place-items-center bg-[#e7e3dc] text-[11px] text-muted-foreground"
      >
        <div class="grid justify-items-center gap-2">
          <LoaderCircle :size="22" class="animate-spin text-primary" />
          <span>正在加载 OpenCascade / Chili3D</span>
        </div>
      </div>
      <div
        v-if="error"
        class="absolute inset-x-4 bottom-4 rounded border border-red-300 bg-red-50 px-3 py-2 text-[10px] text-red-800"
      >
        {{ error }}
      </div>
    </div>

    <footer class="flex items-center justify-between border-t border-border bg-secondary/55 px-3 py-1.5">
      <span class="font-mono text-[8px] text-muted-foreground">
        AGPL-3.0 · Chili3D 0.8.0 · OCCT WASM
      </span>
      <span class="font-mono text-[8px] text-muted-foreground">
        LOCAL INDEXEDDB WORKSPACE
      </span>
    </footer>
  </section>
</template>

<style scoped>
.freeform-workspace {
  position: fixed;
  inset: 0;
  z-index: 95;
  display: flex;
  min-width: 320px;
  flex-direction: column;
  background: var(--background);
}

.freeform-header {
  display: flex;
  min-height: 44px;
  flex-shrink: 0;
  align-items: center;
  gap: 8px;
  border-bottom: 1px solid #aaa49a;
  background: #f1eee7;
  padding: 0 8px 0 12px;
}
</style>
