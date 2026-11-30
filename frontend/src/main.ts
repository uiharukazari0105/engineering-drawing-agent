import { createApp } from "vue";
import { createPinia } from "pinia";
import piniaPluginPersistedstate from "pinia-plugin-persistedstate";
import App from "./App.vue";
import "@/assets/styles/main.css";

const pinia = createPinia();
pinia.use(piniaPluginPersistedstate);

// 一次性清理历史版本残留的 Service Worker 与 CacheStorage。
// 旧版本曾注册 SW 并缓存静态资源，导致页面持续显示旧逻辑；这里从页面侧
// 直接注销所有 SW 并清空缓存，然后自动刷新一次，避免陷入 SW 缓存死循环。
async function cleanLegacyServiceWorker() {
  if (!("serviceWorker" in navigator)) return;
  if (sessionStorage.getItem("edm-sw-cleanup-done")) return;

  const registrations = await navigator.serviceWorker.getRegistrations();
  if (!registrations.length && !navigator.serviceWorker.controller) return;

  await Promise.all(registrations.map((registration) => registration.unregister()));
  if ("caches" in window) {
    const keys = await caches.keys();
    await Promise.all(keys.map((key) => caches.delete(key)));
  }
  sessionStorage.setItem("edm-sw-cleanup-done", "1");
  window.location.reload();
}

if (import.meta.env.PROD) {
  void cleanLegacyServiceWorker();
}

createApp(App).use(pinia).mount("#app");
