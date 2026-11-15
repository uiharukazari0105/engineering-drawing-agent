<script setup lang="ts">
import { computed } from "vue";
import { CheckCircle2, CircleX, SquareTerminal, UserRound, Wrench } from "@lucide/vue";
import { Badge } from "@/components/ui/badge";
import { renderMarkdown } from "@/lib/markdown";
import type { AiChatMessage } from "@/stores/aiAssistant";

const props = defineProps<{
  message: AiChatMessage;
}>();

const renderedContent = computed(() =>
  props.message.role === "assistant"
    ? renderMarkdown(props.message.content)
    : "",
);
</script>

<template>
  <article
    class="grid gap-1.5"
    :class="message.role === 'user' ? 'justify-items-end' : 'justify-items-stretch'"
  >
    <div class="flex items-center gap-1.5 text-[9px] text-muted-foreground">
      <UserRound v-if="message.role === 'user'" :size="11" />
      <SquareTerminal v-else :size="11" />
      <span>{{ message.role === "user" ? "USER" : "MCP AGENT" }}</span>
      <span class="font-mono">
        {{ new Date(message.createdAt).toLocaleTimeString("zh-CN", { hour12: false }) }}
      </span>
    </div>
    <div
      class="max-w-[92%] break-words rounded px-2.5 py-2 text-[11px] leading-5"
      :class="
        message.role === 'user'
          ? 'whitespace-pre-wrap border border-primary/25 bg-accent text-accent-foreground'
          : 'border border-border bg-card'
      "
    >
      <div
        v-if="message.role === 'assistant'"
        class="markdown-body"
        v-html="renderedContent"
      />
      <template v-else>{{ message.content }}</template>
      <span
        v-if="message.streaming"
        class="ml-0.5 inline-block h-3 w-1.5 animate-pulse bg-primary align-text-bottom"
        aria-label="正在生成"
      />
    </div>

    <div v-if="message.activities?.length" class="grid gap-1">
      <div
        v-for="activity in message.activities"
        :key="activity.callId"
        class="flex min-w-0 items-center gap-1.5 rounded border border-border bg-secondary/45 px-2 py-1.5 text-[9px]"
        :title="activity.error"
      >
        <CheckCircle2 v-if="activity.status === 'ok'" :size="11" class="shrink-0 text-emerald-700" />
        <CircleX v-else-if="activity.status === 'error'" :size="11" class="shrink-0 text-red-700" />
        <Wrench v-else :size="11" class="shrink-0 text-amber-700" />
        <span class="min-w-0 flex-1 truncate">{{ activity.summary }}</span>
        <Badge variant="outline" class="font-mono">{{ activity.name }}</Badge>
      </div>
    </div>
  </article>
</template>

<style scoped>
.markdown-body {
  overflow-wrap: anywhere;
  overflow-x: auto;
}

.markdown-body :deep(> :first-child) {
  margin-top: 0;
}

.markdown-body :deep(> :last-child) {
  margin-bottom: 0;
}

.markdown-body :deep(p) {
  margin: 0.45em 0;
}

.markdown-body :deep(h1),
.markdown-body :deep(h2),
.markdown-body :deep(h3),
.markdown-body :deep(h4) {
  margin: 0.8em 0 0.35em;
  font-weight: 600;
  line-height: 1.35;
}

.markdown-body :deep(h1) {
  font-size: 1.25em;
}

.markdown-body :deep(h2) {
  font-size: 1.15em;
}

.markdown-body :deep(h3),
.markdown-body :deep(h4) {
  font-size: 1.05em;
}

.markdown-body :deep(ul),
.markdown-body :deep(ol) {
  margin: 0.4em 0;
  padding-left: 1.45em;
}

.markdown-body :deep(ul) {
  list-style: disc;
}

.markdown-body :deep(ol) {
  list-style: decimal;
}

.markdown-body :deep(li) {
  margin: 0.18em 0;
}

.markdown-body :deep(code) {
  border: 1px solid var(--border);
  border-radius: 3px;
  background: var(--secondary);
  padding: 0.08em 0.3em;
  font-family: var(--font-mono);
  font-size: 0.92em;
}

.markdown-body :deep(pre) {
  max-width: 100%;
  overflow-x: auto;
  margin: 0.55em 0;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: #2f3538;
  padding: 0.65em 0.75em;
  color: #f4f2ec;
}

.markdown-body :deep(pre code) {
  border: 0;
  background: transparent;
  padding: 0;
  color: inherit;
}

.markdown-body :deep(blockquote) {
  margin: 0.55em 0;
  border-left: 2px solid var(--primary);
  background: var(--secondary);
  padding: 0.35em 0.65em;
  color: var(--muted-foreground);
}

.markdown-body :deep(a) {
  color: var(--primary);
  text-decoration: underline;
  text-underline-offset: 2px;
}

.markdown-body :deep(table) {
  width: 100%;
  margin: 0.55em 0;
  border-collapse: collapse;
  font-size: 0.92em;
}

.markdown-body :deep(th),
.markdown-body :deep(td) {
  border: 1px solid var(--border);
  padding: 0.3em 0.45em;
  text-align: left;
}

.markdown-body :deep(th) {
  background: var(--secondary);
  font-weight: 600;
}

.markdown-body :deep(hr) {
  margin: 0.8em 0;
  border: 0;
  border-top: 1px solid var(--border);
}
</style>
