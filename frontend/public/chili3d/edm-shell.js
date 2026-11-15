(() => {
  const startedAt = Date.now();
  const params = new URLSearchParams(window.location.search);
  const boot = window.__EDM_CHILI_BOOT__ || {};
  const sourceUrl = boot.sourceUrl ?? params.get("url");
  const documentName = boot.documentName ?? params.get("name");
  const autostart = boot.autostart ?? (params.get("autostart") !== "0");
  let readySent = false;
  let startRequested = false;
  let documentNamed = false;
  let syncInFlight = false;
  let hookedDocument = null;

  const isVisible = (element) => {
    const rect = element.getBoundingClientRect();
    const style = window.getComputedStyle(element);
    return (
      rect.width > 0 &&
      rect.height > 0 &&
      style.display !== "none" &&
      style.visibility !== "hidden"
    );
  };

  const notifyReady = (detail = {}) => {
    if (readySent) return;
    readySent = true;
    window.parent?.postMessage(
      { type: "edm-chili-ready", ...detail },
      window.location.origin,
    );
  };

  const notifyError = (message) => {
    window.parent?.postMessage(
      { type: "edm-chili-error", message },
      window.location.origin,
    );
  };

  const requestNewDocument = () => {
    if (!autostart || startRequested) return;
    const button = Array.from(document.querySelectorAll("button")).find(
      (item) => isVisible(item) && item.textContent?.trim() === "新建文档",
    );
    if (!button) return;
    startRequested = true;
    button.click();
  };

  const importSource = async () => {
    if (!sourceUrl || !window.app?.importFiles) return;
    const response = await fetch(sourceUrl, { credentials: "same-origin" });
    if (!response.ok) {
      throw new Error(`图纸模型加载失败 (${response.status})`);
    }
    const blob = await response.blob();
    const pathName = new URL(sourceUrl, window.location.origin).pathname;
    const fileName = pathName.split("/").pop() || "model.step";
    const file = new File([blob], fileName, {
      type: response.headers.get("content-type") || "application/step",
    });
    await window.app.importFiles([file]);
  };

  const notifySyncError = (message) => {
    window.parent?.postMessage(
      { type: "edm-chili-sync-error", message },
      window.location.origin,
    );
  };

  const exportCurrentModel = async (source = "manual") => {
    if (syncInFlight) return;
    const app = window.app;
    const document = app?._activeView?.document;
    const VisualNode = window.Chili3dCore?.VisualNode;
    if (!app?.dataExchange?.export || !document || !VisualNode) {
      notifySyncError("当前没有可同步的 Chili3D 文档");
      return;
    }
    const nodes = document.modelManager
      .findNodes(() => true)
      .filter((node) => node instanceof VisualNode);
    if (!nodes.length) {
      notifySyncError("Chili3D 文档中没有可导出的模型");
      return;
    }

    syncInFlight = true;
    window.parent?.postMessage(
      { type: "edm-chili-syncing", source },
      window.location.origin,
    );
    try {
      const [stepData, glbData] = await Promise.all([
        app.dataExchange.export(".step", nodes),
        app.dataExchange.export(".glb", nodes),
      ]);
      if (!stepData || !glbData) {
        throw new Error("STEP 或 GLB 导出为空");
      }
      const stepBlob = new Blob(stepData, { type: "application/step" });
      const glbBlob = new Blob(glbData, { type: "model/gltf-binary" });
      if (!stepBlob.size || !glbBlob.size) {
        throw new Error("STEP 或 GLB 文件为空");
      }
      const [step, glb] = await Promise.all([
        stepBlob.arrayBuffer(),
        glbBlob.arrayBuffer(),
      ]);
      window.parent?.postMessage(
        {
          type: "edm-chili-model-export",
          source,
          savedAt: new Date().toISOString(),
          step,
          glb,
        },
        window.location.origin,
        [step, glb],
      );
    } catch (error) {
      notifySyncError(
        error instanceof Error ? error.message : String(error),
      );
    } finally {
      syncInFlight = false;
    }
  };

  const installSaveHook = () => {
    const document = window.app?._activeView?.document;
    if (!document || document === hookedDocument) return;
    if (document.__edmModelSyncHooked) {
      hookedDocument = document;
      return;
    }
    const save = document.save?.bind(document);
    if (!save) return;
    try {
      document.save = async (...args) => {
        const result = await save(...args);
        window.setTimeout(() => void exportCurrentModel("save"), 250);
        return result;
      };
      Object.defineProperty(document, "__edmModelSyncHooked", {
        value: true,
        configurable: false,
        enumerable: false,
      });
      hookedDocument = document;
    } catch {
      // Manual synchronization remains available if the document is sealed.
    }
  };

  window.addEventListener("message", (event) => {
    if (event.origin !== window.location.origin) return;
    if (event.data?.type === "edm-request-model-sync") {
      void exportCurrentModel("manual");
    }
  });
  window.setInterval(installSaveHook, 700);

  let importStarted = false;
  const timer = window.setInterval(async () => {
    const app = document.querySelector("chili3d-main-window");
    const activeCanvas = Array.from(document.querySelectorAll("canvas")).some(
      (canvas) => isVisible(canvas) && canvas.clientWidth > 200,
    );
    const hasActiveDocument = Boolean(window.app?._activeView) && activeCanvas;
    if (app && !hasActiveDocument) requestNewDocument();
    if (hasActiveDocument && !documentNamed && window.app?._activeView?.document) {
      window.app._activeView.document.name =
        documentName || (sourceUrl ? "当前图纸模型" : "EDM 工程");
      documentNamed = true;
    }

    if (
      app &&
      hasActiveDocument &&
      !importStarted &&
      !readySent
    ) {
      importStarted = true;
      try {
        await importSource();
        notifyReady({ imported: Boolean(sourceUrl) });
      } catch (error) {
        notifyError(error instanceof Error ? error.message : String(error));
      }
    }

    if (Date.now() - startedAt < 30000) {
      const dialog = document.querySelector("dialog[open]");
      if (dialog?.textContent?.includes("更新日志")) {
        const closeButton = Array.from(dialog.querySelectorAll("button")).find(
          (button) => button.textContent?.trim() === "关闭",
        );
        closeButton?.click();
      }
    }

    if (
      (readySent || Date.now() - startedAt >= 45000) &&
      Date.now() - startedAt >= 30000
    ) {
      window.clearInterval(timer);
    }
  }, 350);
})();
