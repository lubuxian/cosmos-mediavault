// Light-dismiss fallback for browsers lacking <dialog closedby="any">
(function installDialogLightDismissFallback() {
  if ("closedBy" in HTMLDialogElement.prototype) return;
  document.addEventListener("DOMContentLoaded", () => {
    for (const dialog of document.querySelectorAll('dialog[closedby="any"]')) {
      let pressedOutside = false;
      const isOutside = (e) => {
        const rect = dialog.getBoundingClientRect();
        return (
          e.clientX < rect.left ||
          e.clientX > rect.right ||
          e.clientY < rect.top ||
          e.clientY > rect.bottom
        );
      };
      dialog.addEventListener("pointerdown", (e) => {
        pressedOutside = isOutside(e);
      });
      dialog.addEventListener("pointerup", (e) => {
        if (pressedOutside && isOutside(e)) dialog.close();
        pressedOutside = false;
      });
    }
  });
})();

function mediaVaultApp() {
  return {
    site: { name: "空影", owner_name: "虚空光影", slogan: "个人IP历史素材管理平台 · 保持好奇 披荆斩棘", default_theme: "light", show_brand_watermark: true, branding_versions: {} },
    theme: "light",
    appVersion: "2.0.0",
    updateInfo: null,
    updateChecking: false,
    updateApplying: false,
    updateRestarting: false,
    brandingUploading: { avatar: false, banner: false, logo: false },
    showBanner: true,
    audioPluginEnabled: true,
    packagingPluginEnabled: true,
    isMobileClient: typeof window !== "undefined" && (
      /iPhone|iPad|iPod|Android|Mobile|HarmonyOS/i.test(navigator.userAgent || "") ||
      (navigator.maxTouchPoints > 1 && /Mac/i.test(navigator.platform || navigator.userAgent || "")) ||
      (window.matchMedia && window.matchMedia("(pointer: coarse)").matches && window.innerWidth <= 1366)
    ),
    isPhonePortrait: typeof window !== "undefined" && window.innerWidth < 640 && window.innerHeight > window.innerWidth,
    isCompactViewport: typeof window !== "undefined" && window.innerWidth < 768,
    showMobileMoreControls: false,
    showMobileMoreCats: false,
    showAiMobileStats: false,
    markDraft: { assetId: null, inTime: null },
    categories: [],
    stats: {},
    clientConfig: {
      mac_helper_url: "http://127.0.0.1:18923",
      is_mac_server: false,
      has_processing_libs: true,
    },
    macHelper: { online: false, fcp_installed: false, root_mounted: false },
    fcpDupAlert: { filename: "", library: "", event: "", keywords: [] },
    clientEnv: { online: false, source: "", os_name: "", arch: "", ffmpeg: false, ffprobe: false, asr_engine: "none", install_commands: {} },
    clientInstallState: { running: false, message: "", timer: null },
    helperInstallState: { open: false, downloaded: false, polling: false, connected: false, checking: false, copied: false, timer: null, reason: "" },

    showDirTree: true,
    dirTree: [],
    dirSearchQuery: "",
    showAiDrawer: false,
    aiDrawerWidth: 430,
    aiDrawerResizing: false,
    aiStatus: {
      model: "gemini-3.5-flash-lite",
      pricing: { hint: "" },
      usage: { prompt_tokens: 0, output_tokens: 0, total_tokens: 0, estimated_cost_usd: 0 },
      notice: null,
      counts: {},
      semantic: { total_active: 0, indexed_count: 0, pending_count: 0, stale_count: 0, coverage_pct: 0 },
      asr_engine: "none",
    },
    aiChatInput: "",
    aiChatLoading: false,
    aiChatMessages: [],

    filters: {
      categoryId: null,
      status: "approved",
      q: "",
      semanticSearch: true,
      tag: "",
      dirLevel1: "",
      dirLevel2: "",
      favoriteOnly: false,
      hasNotesOnly: false,
      sort: "newest",
      page: 1,
      pageSize: 36,
    },
    viewMode: "grid",
    cardSize: "md",
    collections: [],
    activeCollection: "",
    longScrollZoom: false,
    hoverPreview: {
      assetId: null,
      scopeKey: "",
      dragging: false,
      ready: false,
      ratio: 0,
      currentTime: 0,
      duration: 0,
      hoverTimer: null,
      resumeTimer: null,
      lastSeekAt: 0,
    },
    loading: false,
    _assetsReqSeq: 0,
    _liveSyncSignature: "",
    _liveSyncTimer: null,
    _liveSyncInFlight: false,
    _liveSyncLastAt: 0,
    _pendingLiveReload: false,
    assets: [],
    topTags: [],
    totalAssets: 0,
    selectMode: false,
    selectedIds: [],
    batchTargetCategoryId: null,
    modalProxyRunning: false,
    modalVideoTime: 0,
    modalVideoDuration: 0,
    modalFcpImporting: false,
    modalSkim: {
      active: false,
      dragging: false,
      ratio: 0,
      time: 0,
      lastSeekAt: 0,
      resumeTimer: null,
    },

    activeAsset: null,
    playOriginal: false,
    videoError: "",
    editForm: { summary: "", tagsStr: "", user_notes: "", is_favorite: false },

    // Import & Live Job State
    importForm: {
      categoryId: 1,
      subfolder: "",
      enableProxy: true,
      enableAi: true,
      selectedPaths: [],
      manualPathsText: "",
    },
    currentJob: null,
    browserJobRunning: false,
    macJobQueue: [],
    jobCancelRequested: false,
    jobRollbackOnCancel: false,
    jobAbortController: null,
    activeMacWorkerConfig: null,
    settingsTab: "general",
    settingsSaving: false,
    jobCancelDialogState: { title: "", createdCount: 0, pendingCount: 0, queuedJobsCount: 0, canRollback: false, busy: false },
    activeJobSource: "server",
    jobHistory: [],
    showJobDock: false,
    jobCollapsed: false,
    jobPollTimer: null,
    modalJobBannerMsg: "",
    modalJobBannerType: "info",
    modalJobBannerTimer: null,
    modalAiRunning: false,
    modalAsrRunning: false,
    dismissedJobId: "",
    lastSeenJobId: "",
    lastSeenCompleted: 0,
    lastRefreshedDoneJobId: "",
    lastIncrementalAt: 0,

    // Category Form
    catDragId: null,
    catDragOverId: null,
    catForm: {
      id: null,
      name: "",
      description: "",
      folder_match: "",
      scan_videos: true,
      scan_images: false,
      scan_mode: "deep",
      thumb_mode: "single",
      enable_proxy: true,
      enable_ai: true,
      ai_prompt_hint: "",
      enable_quality_check: false,
      sort_order: 100,
    },

    // Settings & Cache State
    settingsForm: {
      site: {
        name: "空影",
        owner_name: "虚空光影",
        slogan: "个人IP历史素材管理平台 · 保持好奇 披荆斩棘",
        default_theme: "light",
        show_brand_watermark: true,
      },
      ai: {
        mode: "gemini",
        auto_fallback_model: true,
        gemini: { api_key: "", model: "gemini-3.5-flash-lite", base_url: "https://generativelanguage.googleapis.com/v1beta", use_batch_api: false },
        openai_compat: { base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1", api_key: "", model: "qwen-vl-plus" },
        prompts: { image_vision: "", video_vision: "", chat_assistant: "", include_voice_in_vision: false },
      },
      asr: {
        enabled: true,
        engine: "auto",
        model_size: "small",
        head_seconds: 30,
        tail_seconds: 30,
        silence_db_threshold: -42.0,
        min_voiced_ratio: 0.03,
        skip_vision_when_voice_clear: false,
        negative_keywords: ["不行", "没用", "废了", "重拍", "再来一条", "重来", "算了"],
        positive_keywords: ["好的", "可以", "过了", "保一条", "漂亮", "行"],
      },
      scanner: {
        path_stopwords: [],
      },
      storage: { proxy_max_gb: 50 },
      paths: { mounts: [] },
      audio_plugin: {
        enabled: true,
        default_scope: "all",
        multi_channel_enabled: false,
        local_root: "",
        ai_mode: "global",
        custom_ai: { provider: "gemini", base_url: "https://generativelanguage.googleapis.com/v1beta", api_key: "", model: "gemini-3.5-flash-lite" },
        music_model_clip: "lyria-3-clip-preview",
        music_model_full: "lyria-3.5",
        freesound_api_key: "",
        jamendo_client_id: "",
      },
      packaging_plugin: {
        enabled: true,
        auto_cache_cleanup_hours: 12,
        max_cache_mb: 400,
      },
    },
    asrWordsForm: { positiveStr: "好的, 可以, 过了, 保一条, 漂亮, 行", negativeStr: "不行, 没用, 废了, 重拍, 再来一条, 重来, 算了" },
    scannerStopwordsStr: "",
    activePromptTab: "image_vision",
    defaultAiPrompts: { image_vision: "", video_vision: "", chat_assistant: "", include_voice_in_vision: false },
    settingsMeta: {
      gemini_masked: "",
      gemini_from_env: false,
      openai_masked: "",
      audio_custom_key_masked: "",
      freesound_masked: "",
      jamendo_masked: "",
      audio_vault_rel: "data/audio_vault",
      audio_vault_writable: false,
    },
    audioVaultScanStatus: { running: false, message: "" },
    _audioVaultScanTimer: null,
    availableModels: [],
    modelFetchMsg: "",
    modelFetchLoading: false,
    modelProbeResults: [],
    modelProbeMsg: "",
    modelProbeLoading: false,
    cacheStats: {},
    cacheActionLoading: "",
    cacheActionBanner: { type: "", message: "" },
    envCheckLoading: false,
    envCheckBanner: { type: "", message: "" },
    aiTestMsg: "",
    aiTestMsgOk: true,
    aiTestLoading: false,

    toast: { visible: false, message: "", type: "info", timer: null },

    get totalPages() {
      return Math.max(1, Math.ceil(this.totalAssets / this.filters.pageSize));
    },

    get isCollectionShelfActive() {
      return (
        this.viewMode === "collections" &&
        !this.activeCollection &&
        !this.filters.q.trim() &&
        !this.filters.tag
      );
    },

    get activeCollectionObj() {
      if (!this.activeCollection) return null;
      return this.collections.find((c) => c.name === this.activeCollection) || null;
    },

    get activeDirChildren() {
      if (!this.dirTree.length) return [];
      const target = this.filters.dirLevel1
        ? this.dirTree.find((d) => d.name === this.filters.dirLevel1)
        : (this.dirTree.length === 1 ? this.dirTree[0] : null);
      return target ? (target.children || []) : [];
    },

    get activeDirL1Name() {
      if (this.filters.dirLevel1) return this.filters.dirLevel1;
      return this.dirTree.length === 1 ? this.dirTree[0].name : "";
    },

    get filteredDirTree() {
      const q = (this.dirSearchQuery || "").trim().toLowerCase();
      if (!q) return this.dirTree;
      return this.dirTree.filter(
        (d) =>
          (d.name || "").toLowerCase().includes(q) ||
          (d.children || []).some((c) => (c.name || "").toLowerCase().includes(q))
      );
    },

    get activeCategoryObj() {
      if (this.filters.categoryId === null) return null;
      return this.categories.find((c) => c.id === this.filters.categoryId) || null;
    },

    get currentPendingCount() {
      const cat = this.activeCategoryObj;
      return cat ? (cat.pending_count ?? 0) : (this.stats.pending_count ?? 0);
    },

    get currentRejectedCount() {
      const cat = this.activeCategoryObj;
      return cat ? (cat.rejected_count ?? 0) : (this.stats.rejected_count ?? 0);
    },

    get portraitSecondaryCategories() {
      return this.categories;
    },

    get isSecondaryCategoryActive() {
      return Boolean(
        this.filters.categoryId !== null &&
        this.portraitSecondaryCategories.some((c) => c.id === this.filters.categoryId)
      );
    },

    get hasSecondaryFilterActive() {
      return Boolean(
        this.filters.status !== "approved" ||
        this.selectMode ||
        this.showDirTree ||
        this.filters.tag ||
        this.filters.dirLevel1
      );
    },

    updateViewportMode() {
      const w = typeof window !== "undefined" ? window.innerWidth : 1280;
      const h = typeof window !== "undefined" ? window.innerHeight : 800;
      this.isPhonePortrait = w < 640 && h > w;
      this.isCompactViewport = w < 768;
    },

    async init() {
      this.updateViewportMode();
      window.addEventListener("resize", () => this.updateViewportMode());
      window.addEventListener("orientationchange", () => setTimeout(() => this.updateViewportMode(), 120));

      let savedTheme = "light";
      try {
        savedTheme = localStorage.getItem("mv_theme") || "light";
      } catch (_) {}
      this.applyTheme(savedTheme, false);

      try {
        const b = localStorage.getItem("qs_show_banner");
        if (b !== null) this.showBanner = b === "1";
        const dt = localStorage.getItem("qs_show_dir_tree");
        if (dt !== null) this.showDirTree = dt === "1";
        else if (this.isPhonePortrait) this.showDirTree = false;
        const ad = localStorage.getItem("qs_show_ai_drawer");
        if (ad !== null) this.showAiDrawer = ad === "1";
        const cs = localStorage.getItem("qs_card_size");
        if (cs && ["sm", "md", "lg", "xl"].includes(cs)) this.cardSize = cs;
        const dw = Number(localStorage.getItem("qs_ai_drawer_width"));
        if (dw >= 340 && dw <= 920) this.aiDrawerWidth = dw;
        else if (window.innerWidth >= 768 && window.innerWidth < 1280) this.aiDrawerWidth = Math.min(560, Math.round(window.innerWidth * 0.55));
        const st = localStorage.getItem("qs_show_ai_stats");
        this.showAiMobileStats = st === "1";
        this.dismissedJobId = localStorage.getItem("qs_dismissed_job_id") || "";
        this.jobCollapsed = localStorage.getItem("qs_job_collapsed") === "1";
        const rawChat = localStorage.getItem("qs_ai_chat_history");
        if (rawChat) {
          const parsed = JSON.parse(rawChat);
          if (Array.isArray(parsed)) this.aiChatMessages = parsed.slice(-20);
        }
      } catch (_) {}

      await this.loadBootstrap();
      if (this.categories.length) {
        this.importForm.categoryId = this.categories[0].id;
        this.onImportCategoryChange();
      }
      await this.reloadData();
      this.checkMacHelper(false);
      this.checkClientEnv(false);
      this.fetchAiStatus();
      this.pollJobOnce();
      this.startLiveSync();
      setTimeout(() => this.checkAppUpdate(false), 2500);
    },

    applyTheme(t, persist = true) {
      const next = t === "dark" ? "dark" : "light";
      this.theme = next;
      document.documentElement.setAttribute("data-theme", next);
      const meta = document.querySelector('meta[name="color-scheme"]');
      if (meta) meta.content = next;
      if (persist) {
        try { localStorage.setItem("mv_theme", next); } catch (_) {}
      }
    },

    toggleTheme() {
      this.applyTheme(this.theme === "dark" ? "light" : "dark", true);
    },

    brandingUrl(slot) {
      const ver = (this.site && this.site.branding_versions && this.site.branding_versions[slot]) || 1;
      return `/api/branding/${slot}?v=${ver}`;
    },

    async uploadBranding(slot, evt) {
      const file = evt?.target?.files?.[0];
      if (!file) return;
      this.brandingUploading[slot] = true;
      try {
        const fd = new FormData();
        fd.append("file", file);
        const resp = await fetch(`/api/settings/branding/${slot}`, { method: "POST", body: fd });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          this.showToast(data.detail || "上传外观图片失败", "error");
          return;
        }
        if (!this.site.branding_versions) this.site.branding_versions = {};
        this.site.branding_versions[slot] = data.version;
        this.showToast("外观图片已更新");
      } finally {
        this.brandingUploading[slot] = false;
        if (evt?.target) evt.target.value = "";
      }
    },

    async resetBranding(slot) {
      this.brandingUploading[slot] = true;
      try {
        const resp = await fetch(`/api/settings/branding/${slot}`, { method: "DELETE" });
        const data = await resp.json().catch(() => ({}));
        if (resp.ok) {
          if (!this.site.branding_versions) this.site.branding_versions = {};
          this.site.branding_versions[slot] = data.version;
          this.showToast("已恢复默认空影外观");
        }
      } finally {
        this.brandingUploading[slot] = false;
      }
    },

    async copyWechatId(wxId, label) {
      const ok = await this.copyTextToClipboard(wxId);
      if (ok) {
        this.showToast(`已复制 ${label} 微信号：${wxId}`);
      } else {
        this.showToast(`${label} 微信号：${wxId}`);
      }
    },

    async checkAppUpdate(notify = true) {
      if (this.updateChecking) return;
      this.updateChecking = true;
      try {
        const resp = await fetch("/api/system/check-update");
        const data = await resp.json().catch(() => ({}));
        this.updateInfo = data;
        if (notify) {
          this.showToast(data.message || "已完成版本检查", data.reachable === false ? "error" : "info");
        }
      } catch (_) {
        if (notify) this.showToast("版本检查失败，请检查网络连接", "error");
      } finally {
        this.updateChecking = false;
      }
    },

    async waitForRestartAndReload(previousPid, targetVersion) {
      this.updateRestarting = true;
      await new Promise((r) => setTimeout(r, 700));
      let sawDisconnect = false;
      for (let i = 0; i < 35; i += 1) {
        try {
          const resp = await fetch(`/api/health?_t=${Date.now()}`, { cache: "no-store" });
          if (resp.ok) {
            const data = await resp.json().catch(() => ({}));
            const pidChanged = previousPid && data.pid && Number(data.pid) !== Number(previousPid);
            const versionMatched = !targetVersion || data.version === targetVersion;
            if (data.status === "ok" && (pidChanged || (sawDisconnect && versionMatched))) {
              this.showToast(`已成功切换至 v${data.version || targetVersion}，正在刷新页面...`);
              setTimeout(() => {
                window.location.replace(`${window.location.pathname}?updated=${Date.now()}`);
              }, 350);
              return true;
            }
          } else {
            sawDisconnect = true;
          }
        } catch (_) {
          sawDisconnect = true;
        }
        await new Promise((r) => setTimeout(r, 600));
      }
      this.updateRestarting = false;
      this.showToast("服务重启耗时较长，请稍后手动刷新页面或重新打开空影", "error");
      return false;
    },

    async applyAppUpdate() {
      if (this.updateApplying || this.updateRestarting) return;
      if (!confirm("确定立即从 GitHub（或加速镜像）拉取最新源码更新本工具吗？（您的素材库与个人配置完全保留不受影响）")) return;
      this.updateApplying = true;
      let reloading = false;
      try {
        const resp = await fetch("/api/system/apply-update", { method: "POST" });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok || !data.ok) {
          this.showToast(data.message || data.detail || "在线更新失败", "error");
          return;
        }
        if (data.version) this.appVersion = data.version;
        if (data.restarting) {
          this.showToast(`正在自动重启服务以应用 v${data.version || ""} 更新...`);
          reloading = await this.waitForRestartAndReload(data.previous_pid, data.version);
        } else {
          this.showToast(data.message || "更新完成，重启或刷新页面生效");
          await this.checkAppUpdate(false);
        }
      } finally {
        if (!reloading) {
          this.updateApplying = false;
        }
      }
    },

    async restartAppService() {
      if (this.updateRestarting || this.updateApplying) return;
      this.updateRestarting = true;
      let reloading = false;
      try {
        const resp = await fetch("/api/system/restart", { method: "POST" });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok || !data.ok) {
          this.showToast(data.message || data.detail || "重启服务失败", "error");
          return;
        }
        this.showToast(data.message || "正在重启服务应用更新...");
        reloading = await this.waitForRestartAndReload(data.previous_pid, data.version);
      } finally {
        if (!reloading) {
          this.updateRestarting = false;
        }
      }
    },

    toggleBanner(val) {
      this.showBanner = val;
      try {
        localStorage.setItem("qs_show_banner", val ? "1" : "0");
      } catch (_) {}
    },

    showToast(message, type = "info") {
      if (this.toast.timer) clearTimeout(this.toast.timer);
      this.toast.message = message;
      this.toast.type = type;
      this.toast.visible = true;
      this.$nextTick(() => {
        const el = this.$refs.globalToast;
        if (el && typeof el.showPopover === "function") {
          try {
            if (el.matches(":popover-open")) el.hidePopover();
            el.showPopover();
          } catch (_) {}
        }
      });
      this.toast.timer = setTimeout(() => {
        this.toast.visible = false;
        const el = this.$refs.globalToast;
        if (el && typeof el.hidePopover === "function") {
          const prevActive = document.activeElement;
          try {
            if (el.matches(":popover-open")) el.hidePopover();
          } catch (_) {}
          // Prevent Popover API focus-restoration from yanking focus back to searchInput
          if (document.activeElement !== prevActive && document.activeElement === this.$refs.searchInput) {
            this.$refs.searchInput.blur();
          }
        }
      }, 3600);
    },

    toggleDirTree() {
      this.showDirTree = !this.showDirTree;
      try {
        localStorage.setItem("qs_show_dir_tree", this.showDirTree ? "1" : "0");
      } catch (_) {}
    },

    toggleAiStats() {
      this.showAiMobileStats = !this.showAiMobileStats;
      try { localStorage.setItem("qs_show_ai_stats", this.showAiMobileStats ? "1" : "0"); } catch (_) {}
    },

    toggleAiDrawer() {
      this.showAiDrawer = !this.showAiDrawer;
      try {
        localStorage.setItem("qs_show_ai_drawer", this.showAiDrawer ? "1" : "0");
      } catch (_) {}
      if (this.showAiDrawer) {
        this.fetchAiStatus();
        if (!this.clientEnv.online) {
          this.checkClientEnv(false);
        }
      }
    },

    async loadBootstrap() {
      const resp = await fetch("/api/bootstrap");
      const data = await resp.json();
      this.site = data.site || this.site;
      if (data.version) this.appVersion = data.version;
      if (this.site && this.site.name) {
        document.title = this.site.name === "空影"
          ? "空影 · 个人IP历史素材管理平台 · koshow"
          : `${this.site.name} · 空影 (koshow)`;
      }
      try {
        if (!localStorage.getItem("mv_theme") && this.site?.default_theme) {
          this.applyTheme(this.site.default_theme, false);
        }
      } catch (_) {}
      this.categories = data.categories || [];
      this.stats = data.stats || {};
      this.clientConfig = data.client || this.clientConfig;
      if (data.audio_plugin !== undefined) {
        this.audioPluginEnabled = Boolean(data.audio_plugin.enabled);
      }
      if (data.packaging_plugin !== undefined) {
        this.packagingPluginEnabled = Boolean(data.packaging_plugin.enabled);
      }
      if (data.sync_signature) {
        this._liveSyncSignature = data.sync_signature;
      }
      if (data.ai_usage) {
        this.aiStatus.usage = data.ai_usage;
      }
      if (data.ai_model_notice !== undefined) {
        this.aiStatus.notice = data.ai_model_notice;
      }
      if (data.model_pricing) {
        this.aiStatus.pricing = data.model_pricing;
      }
      if (this.clientConfig.ai_model) {
        this.aiStatus.model = this.clientConfig.ai_model;
      }
      if (this.clientConfig.asr_engine) {
        this.aiStatus.asr_engine = this.clientConfig.asr_engine;
      }
    },

    startLiveSync() {
      if (this._liveSyncTimer) {
        clearInterval(this._liveSyncTimer);
      }
      this._liveSyncTimer = setInterval(() => this.checkLiveSync(false), 6000);
      if (!this._liveSyncListenersBound) {
        this._liveSyncListenersBound = true;
        document.addEventListener("visibilitychange", () => {
          if (document.visibilityState === "visible") {
            this.checkLiveSync(true);
          }
        });
        window.addEventListener("focus", () => {
          this.checkLiveSync(true);
        });
      }
    },

    async checkLiveSync(fromFocus = false) {
      if (this._liveSyncInFlight) return;
      if (document.visibilityState !== "visible") return;
      if (this.browserJobRunning || this.jobPollTimer) return;
      const now = Date.now();
      if (fromFocus && now - this._liveSyncLastAt < 2000) return;

      const isUserBusy = Boolean(
        this.isAssetDialogOpen() ||
        this.hoverPreview.assetId ||
        this.hoverPreview.dragging ||
        this.selectMode ||
        this.selectedIds.length
      );

      this._liveSyncInFlight = true;
      this._liveSyncLastAt = now;
      try {
        const resp = await fetch("/api/sync/pulse", { cache: "no-store" });
        if (!resp.ok) return;
        const data = await resp.json().catch(() => null);
        if (!data || !data.signature) return;

        if (!this._liveSyncSignature) {
          this._liveSyncSignature = data.signature;
          return;
        }

        if (data.signature !== this._liveSyncSignature) {
          this._liveSyncSignature = data.signature;
          await this.loadBootstrap();

          if (!isUserBusy) {
            this._pendingLiveReload = false;
            await this.reloadData({ silent: true });
          } else {
            this._pendingLiveReload = true;
          }
        } else if (this._pendingLiveReload && !isUserBusy) {
          this._pendingLiveReload = false;
          await this.reloadData({ silent: true });
        }
      } catch (_) {
        // Silent ignore transient LAN hiccups during background sync
      } finally {
        this._liveSyncInFlight = false;
      }
    },

    async fetchAiStatus() {
      try {
        const resp = await fetch("/api/ai/status");
        if (resp.ok) {
          const data = await resp.json();
          this.aiStatus = data;
        }
      } catch (_) {}
    },

    async dismissAiModelNotice() {
      await fetch("/api/settings/dismiss-model-notice", { method: "POST" });
      this.aiStatus.notice = null;
    },

    isAssetDialogOpen() {
      return Boolean(this.$refs.assetDialog && this.$refs.assetDialog.open);
    },

    effectiveAsrEngine() {
      if (this.clientEnv.online && this.clientEnv.asr_engine && this.clientEnv.asr_engine !== "none") {
        return `Mac 本机 · ${this.clientEnv.asr_engine}`;
      }
      if (this.aiStatus.asr_engine && this.aiStatus.asr_engine !== "none") {
        return this.aiStatus.asr_engine;
      }
      return "未安装引擎";
    },

    shouldUseMacCompute() {
      return Boolean(!this.clientConfig.is_mac_server && this.clientEnv.online && this.clientEnv.ffmpeg && this.clientEnv.ffprobe);
    },

    async retryAiForAssets(assetIds = null, force = false) {
      const inModal =
        this.isAssetDialogOpen() &&
        Array.isArray(assetIds) &&
        this.activeAsset &&
        assetIds.includes(this.activeAsset.id);
      if (inModal) {
        if (this.modalJobBannerTimer) clearTimeout(this.modalJobBannerTimer);
        this.modalAiRunning = true;
        this.modalJobBannerType = "running";
        this.modalJobBannerMsg = "正在抽帧并调用视觉模型识别画面...";
      }
      this.activeJobSource = "server";
      const resp = await fetch("/api/jobs/retry-ai", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ asset_ids: assetIds, force }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        this.modalAiRunning = false;
        const errMsg = data.detail || "启动 AI 识图任务失败";
        if (inModal) {
          this.modalJobBannerType = "error";
          this.modalJobBannerMsg = errMsg;
        } else {
          this.showToast(errMsg, "error");
        }
        return;
      }
      this.dismissedJobId = "";
      try { localStorage.removeItem("qs_dismissed_job_id"); } catch (_) {}
      if (!inModal) {
        this.setJobCollapsed(false);
        this.showJobDock = true;
        this.showToast("已启动 AI 识图任务");
      }
      this.startJobPolling();
    },

    async runAsrForAssets(assetIds = null, force = false) {
      const inModal =
        this.isAssetDialogOpen() &&
        Array.isArray(assetIds) &&
        this.activeAsset &&
        assetIds.includes(this.activeAsset.id);
      if (inModal) {
        if (this.modalJobBannerTimer) clearTimeout(this.modalJobBannerTimer);
        this.modalAsrRunning = true;
        this.modalJobBannerType = "running";
        this.modalJobBannerMsg = "正在抽取首尾音轨进行本地语音转写...";
      }
      const useHelperAsr =
        (!this.aiStatus.asr_engine || this.aiStatus.asr_engine === "none") &&
        this.clientEnv.online &&
        this.clientEnv.asr_engine &&
        this.clientEnv.asr_engine !== "none";
      if (useHelperAsr) {
        await this.runBrowserMacAsr(assetIds, force, inModal);
        return;
      }
      const targetUrl = "/api/jobs/run-asr";
      const payload = { asset_ids: assetIds, force };
      const fetchOpts = {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      };

      let resp;
      let data = {};
      try {
        resp = await fetch(targetUrl, fetchOpts);
        data = await resp.json().catch(() => ({}));
      } catch (_) {
        resp = { ok: false };
      }
      if (!resp.ok || data.ok === false) {
        this.modalAsrRunning = false;
        const errMsg = data.detail || data.error || "启动语音转写失败（请确认 Mac 本机助手在线）";
        if (inModal) {
          this.modalJobBannerType = "error";
          this.modalJobBannerMsg = errMsg;
        } else {
          this.showToast(errMsg, "error");
        }
        return;
      }
      this.activeJobSource = useHelperAsr ? "helper" : "server";
      this.dismissedJobId = "";
      try { localStorage.removeItem("qs_dismissed_job_id"); } catch (_) {}
      if (!inModal) {
        this.setJobCollapsed(false);
        this.showJobDock = true;
        this.showToast(useHelperAsr ? "已由 Mac 本机 mlx-whisper 启动语音转写" : "已启动本地语音转写任务");
      }
      this.startJobPolling();
    },

    async rebuildSemanticIndex(force = false) {
      this.activeJobSource = "server";
      const resp = await fetch("/api/jobs/rebuild-embeddings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ force }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        this.showToast(data.detail || "启动语义索引构建失败", "error");
        return;
      }
      this.dismissedJobId = "";
      try { localStorage.removeItem("qs_dismissed_job_id"); } catch (_) {}
      this.setJobCollapsed(false);
      this.showJobDock = true;
      this.showToast("已启动增量语义索引构建");
      this.startJobPolling();
    },

    async sendAiChat(preset = "") {
      const msg = (preset || this.aiChatInput || "").trim();
      if (!msg || this.aiChatLoading) return;
      if (!preset) this.aiChatInput = "";
      this.aiChatMessages.push({ role: "user", content: msg, assets: [] });
      this.saveChatHistory();
      this.aiChatLoading = true;
      this.$nextTick(() => {
        const el = this.$refs.aiChatScroll;
        if (el) el.scrollTop = el.scrollHeight;
      });
      try {
        const history = this.aiChatMessages
          .slice(-9, -1)
          .map((m) => ({ role: m.role, content: m.content }));
        const resp = await fetch("/api/ai/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message: msg, history }),
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          this.aiChatMessages.push({ role: "assistant", content: `⚠️ 调用失败：${data.detail || "未知错误"}`, assets: [] });
        } else {
          this.aiChatMessages.push({
            role: "assistant",
            content: data.reply || "",
            assets: data.assets || [],
            usage: data.usage || null,
            model: data.model || "",
          });
          if (data.ai_usage) this.aiStatus.usage = data.ai_usage;
          if (data.switched_from) {
            await this.fetchAiStatus();
            await this.loadBootstrap();
          }
        }
      } catch (err) {
        this.aiChatMessages.push({ role: "assistant", content: "⚠️ 网络请求异常，请检查本地服务或代理。", assets: [] });
      } finally {
        this.aiChatLoading = false;
        this.saveChatHistory();
        this.$nextTick(() => {
          const el = this.$refs.aiChatScroll;
          if (el) el.scrollTop = el.scrollHeight;
        });
      }
    },

    saveChatHistory() {
      try {
        // Keep max 20 messages & store only slim asset stubs to bound localStorage cache
        const slim = this.aiChatMessages.slice(-20).map((m) => ({
          role: m.role,
          content: m.content,
          model: m.model || "",
          usage: m.usage || null,
          assets: Array.isArray(m.assets)
            ? m.assets.slice(0, 6).map((a) => ({
                id: a.id,
                filename: a.filename,
                duration: a.duration,
                semantic_path: a.semantic_path || a.dir_level1 || "",
                thumb_paths: Array.isArray(a.thumb_paths) ? a.thumb_paths.slice(0, 3) : [],
                summary: a.summary || "",
                voice_note: a.voice_note || "",
                tags: Array.isArray(a.tags) ? a.tags.slice(0, 6) : [],
                category_name: a.category_name || "",
                status: a.status || "approved",
                source_path: a.source_path || "",
                mount_id: a.mount_id || "",
                relative_path: a.relative_path || "",
                width: a.width || 1920,
                height: a.height || 1080,
                fps: a.fps || 30,
                has_audio: Boolean(a.has_audio),
                media_type: a.media_type || "video",
                proxy_path: a.proxy_path || "",
                user_notes: a.user_notes || "",
              }))
            : [],
        }));
        this.aiChatMessages = slim;
        localStorage.setItem("qs_ai_chat_history", JSON.stringify(slim));
      } catch (_) {}
    },

    clearAiChat() {
      this.aiChatMessages = [];
      try { localStorage.removeItem("qs_ai_chat_history"); } catch (_) {}
    },

    async resetAiUsage() {
      if (!confirm("确定清零 AI Token 累计统计与调用明细吗？不会影响素材库数据。")) return;
      const resp = await fetch("/api/ai/reset-usage", { method: "POST" });
      if (resp.ok) {
        const data = await resp.json();
        this.aiStatus.usage = data.usage;
        this.showToast("已清零 Token 累计统计");
      }
    },

    setCardSize(sz) {
      if (!["sm", "md", "lg", "xl"].includes(sz)) return;
      this.cardSize = sz;
      try { localStorage.setItem("qs_card_size", sz); } catch (_) {}
    },

    thumbUrl(relPath, asset = null) {
      if (!relPath) return "";
      const ver = asset && asset.updated_at ? `?v=${encodeURIComponent(asset.updated_at)}` : "";
      return `/api/media/thumb/${relPath}${ver}`;
    },

    async saveAssetToMobile(asset, variant = "original") {
      if (!asset || !asset.id) return;
      const dlUrl = `/api/media/download/${asset.id}?variant=${encodeURIComponent(variant)}`;
      const isImg = asset.media_type === "image";
      const fileSize = Number(asset.file_size || 0);
      const tryNativeShare =
        window.isSecureContext &&
        typeof navigator.share === "function" &&
        typeof navigator.canShare === "function" &&
        (isImg || variant === "proxy" || fileSize <= 60 * 1024 * 1024);

      if (tryNativeShare) {
        try {
          this.showToast("正在准备媒体文件，请在弹出菜单选择「存储到照片」...");
          const resp = await fetch(dlUrl);
          if (resp.ok) {
            const blob = await resp.blob();
            const extName = variant === "proxy" ? `${asset.filename.replace(/\.[^.]+$/, "")}_720p.mp4` : asset.filename;
            const file = new File([blob], extName, { type: blob.type || (isImg ? "image/jpeg" : "video/mp4") });
            if (navigator.canShare({ files: [file] })) {
              await navigator.share({ files: [file], title: extName });
              return;
            }
          }
        } catch (err) {
          if (err && err.name === "AbortError") return;
        }
      }

      const link = document.createElement("a");
      link.href = dlUrl;
      link.setAttribute("download", asset.filename || "media");
      link.style.display = "none";
      document.body.appendChild(link);
      link.click();
      setTimeout(() => link.remove(), 500);
      this.showToast(
        isImg
          ? "已开始下载原图（iPhone/iPad 也可直接长按大图选择「存储到照片」）"
          : "已开始下载视频：下载完成后在浏览器下载列表点「存储视频」即可存入相册"
      );
    },

    gridTemplateStyle() {
      const minW = { sm: 220, md: 290, lg: 400, xl: 540 }[this.cardSize] || 290;
      return `grid-template-columns: repeat(auto-fill, minmax(min(100%, ${minW}px), 1fr));`;
    },

    toggleSelectMode() {
      this.selectMode = !this.selectMode;
      this.selectedIds = [];
      if (this.selectMode && this.categories.length) {
        const curCatId = this.filters.categoryId;
        const other = this.categories.find((c) => c.id !== curCatId);
        this.batchTargetCategoryId = other ? other.id : this.categories[0].id;
      }
    },

    toggleSelectAsset(id) {
      const idx = this.selectedIds.indexOf(id);
      if (idx === -1) this.selectedIds.push(id);
      else this.selectedIds.splice(idx, 1);
    },

    selectAllVisible() {
      const visibleIds = this.assets.map((a) => a.id);
      this.selectedIds = [...new Set([...this.selectedIds, ...visibleIds])];
    },

    clearSelection() {
      this.selectedIds = [];
    },

    onCardClick(asset) {
      if (this.selectMode) {
        this.toggleSelectAsset(asset.id);
        return;
      }
      this.openAssetModal(asset);
    },

    scrollRibbon(el, delta) {
      if (!el) return;
      el.scrollBy({ left: delta, behavior: "smooth" });
    },

    startResizeAiDrawer(e) {
      e.preventDefault();
      this.aiDrawerResizing = true;
      const startX = e.clientX;
      const startW = this.aiDrawerWidth;
      const maxW = Math.min(920, Math.round(window.innerWidth * 0.88));
      const onMove = (ev) => {
        const next = Math.max(340, Math.min(maxW, startW + (startX - ev.clientX)));
        this.aiDrawerWidth = next;
      };
      const onUp = () => {
        this.aiDrawerResizing = false;
        try { localStorage.setItem("qs_ai_drawer_width", String(this.aiDrawerWidth)); } catch (_) {}
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onUp);
      };
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onUp);
    },

    // FCP-Style Hover Skimmer & Auto Muted Card Preview
    cardPreviewSrc(asset) {
      if (!asset || asset.media_type !== "video") return "";
      if (asset.proxy_path) return `/api/media/proxy/${asset.proxy_path}`;
      return `/api/media/original/${asset.id}`;
    },

    blurSearchIfFocused() {
      const inp = this.$refs.searchInput;
      if (inp && document.activeElement === inp) {
        inp.blur();
      }
    },

    startCardHover(asset, scopeKey = null) {
      if (!asset || asset.media_type !== "video") return;
      this.blurSearchIfFocused();
      const key = scopeKey || String(asset.id);
      if (this.hoverPreview.scopeKey === key) return;
      this.stopCardHover();
      this.hoverPreview.hoverTimer = setTimeout(() => {
        this.hoverPreview.assetId = scopeKey ? null : asset.id;
        this.hoverPreview.scopeKey = key;
        this.hoverPreview.dragging = false;
        this.hoverPreview.ready = false;
        this.hoverPreview.ratio = 0;
        this.hoverPreview.currentTime = 0;
        this.hoverPreview.duration = Number(asset.duration || 0);
      }, 120);
    },

    stopCardHover() {
      if (this.hoverPreview.hoverTimer) {
        clearTimeout(this.hoverPreview.hoverTimer);
        this.hoverPreview.hoverTimer = null;
      }
      if (this.hoverPreview.resumeTimer) {
        clearTimeout(this.hoverPreview.resumeTimer);
        this.hoverPreview.resumeTimer = null;
      }
      this.hoverPreview.assetId = null;
      this.hoverPreview.scopeKey = "";
      this.hoverPreview.dragging = false;
      this.hoverPreview.ready = false;
      this.hoverPreview.ratio = 0;
    },

    moveCardSkimmer(e, asset, scopeKey = null) {
      const key = scopeKey || String(asset?.id || "");
      if (!asset || asset.media_type !== "video" || this.hoverPreview.scopeKey !== key || this.hoverPreview.dragging) return;
      const stage = e.currentTarget;
      const rect = stage.getBoundingClientRect();
      if (!rect.width) return;
      const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
      this.hoverPreview.ratio = ratio;

      const vid = stage.querySelector("video.card-hover-video");
      if (!vid) return;
      const dur = vid.duration || Number(asset.duration || 0);
      if (!dur || !Number.isFinite(dur)) return;

      this.hoverPreview.duration = dur;
      this.hoverPreview.currentTime = ratio * dur;

      const now = performance.now();
      if (now - this.hoverPreview.lastSeekAt >= 45 && !vid.seeking) {
        this.hoverPreview.lastSeekAt = now;
        try {
          vid.pause();
          vid.currentTime = ratio * dur;
        } catch (_) {}
      }

      if (this.hoverPreview.resumeTimer) clearTimeout(this.hoverPreview.resumeTimer);
      this.hoverPreview.resumeTimer = setTimeout(() => {
        if (this.hoverPreview.scopeKey === key && !this.hoverPreview.dragging && vid.paused) {
          vid.play().catch(() => {});
        }
      }, 260);
    },

    scrubCardToRatio(e, asset) {
      const bar = e.currentTarget;
      const rect = bar.getBoundingClientRect();
      if (!rect.width) return;
      const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
      this.hoverPreview.ratio = ratio;
      const stage = bar.closest(".media-stage");
      const vid = stage ? stage.querySelector("video.card-hover-video") : null;
      const dur = (vid && vid.duration && Number.isFinite(vid.duration)) ? vid.duration : Number(asset?.duration || 0);
      if (dur > 0) {
        this.hoverPreview.duration = dur;
        this.hoverPreview.currentTime = ratio * dur;
      }
      if (vid && vid.duration && Number.isFinite(vid.duration)) {
        try {
          vid.currentTime = ratio * vid.duration;
        } catch (_) {}
      }
    },

    startScrubDrag(e, asset, scopeKey = null) {
      if (!asset || asset.media_type !== "video") return;
      this.blurSearchIfFocused();
      const key = scopeKey || String(asset.id);
      if (this.hoverPreview.scopeKey !== key) {
        this.stopCardHover();
        this.hoverPreview.assetId = scopeKey ? null : asset.id;
        this.hoverPreview.scopeKey = key;
        this.hoverPreview.duration = Number(asset.duration || 0);
      }
      this.hoverPreview.dragging = true;
      if (this.hoverPreview.resumeTimer) {
        clearTimeout(this.hoverPreview.resumeTimer);
        this.hoverPreview.resumeTimer = null;
      }
      try { e.currentTarget.setPointerCapture(e.pointerId); } catch (_) {}
      const stage = e.currentTarget.closest(".media-stage");
      const vid = stage ? stage.querySelector("video.card-hover-video") : null;
      if (vid) {
        try { vid.pause(); } catch (_) {}
      }
      this.scrubCardToRatio(e, asset);
    },

    moveScrubDrag(e, asset) {
      if (!this.hoverPreview.dragging) return;
      this.scrubCardToRatio(e, asset);
    },

    endScrubDrag(e, asset) {
      if (!this.hoverPreview.dragging) return;
      this.hoverPreview.dragging = false;
      try { e.currentTarget.releasePointerCapture(e.pointerId); } catch (_) {}
      const stage = e.currentTarget.closest(".media-stage");
      const vid = stage ? stage.querySelector("video.card-hover-video") : null;
      if (vid && vid.paused) {
        vid.play().catch(() => {});
      }
    },

    onHoverVideoTimeUpdate(vid, asset, scopeKey = null) {
      const key = scopeKey || String(asset?.id || "");
      if (!vid || this.hoverPreview.scopeKey !== key || this.hoverPreview.dragging) return;
      const dur = vid.duration || Number(asset.duration || 0);
      if (dur > 0 && Number.isFinite(dur) && !vid.paused) {
        this.hoverPreview.duration = dur;
        this.hoverPreview.currentTime = vid.currentTime;
        this.hoverPreview.ratio = Math.max(0, Math.min(1, vid.currentTime / dur));
      }
    },

    async purgeAllRejected() {
      const resp = await fetch("/api/assets/rejected", { method: "DELETE" });
      const data = await resp.json().catch(() => ({}));
      if (resp.ok) {
        this.showToast(`已清空 ${data.deleted_count || 0} 条已剔除记录（释放缓存 ${this.formatBytes(data.freed_bytes || 0)}，原片未受影响）`);
        await this.loadBootstrap();
        await this.reloadData();
      } else {
        this.showToast(data.detail || "清空失败", "error");
      }
    },

    async deleteSingleAsset(asset) {
      if (!confirm(`确定移出「${asset.filename}」的入库记录吗？\n\n仅移除素材库记录与缓存，绝不会触碰硬盘或 NAS 原文件。`)) {
        return;
      }
      const resp = await fetch(`/api/assets/${asset.id}`, { method: "DELETE" });
      const data = await resp.json().catch(() => ({}));
      if (resp.ok) {
        this.showToast("已移出库记录（原片未受影响）");
        await this.loadBootstrap();
        await this.reloadData();
      } else {
        this.showToast(data.detail || "移出失败", "error");
      }
    },

    isLongScroll(asset) {
      return Boolean(
        asset &&
        asset.media_type === "image" &&
        Number(asset.width) > 0 &&
        Number(asset.height) > 0 &&
        Number(asset.width) / Number(asset.height) >= 4.0
      );
    },

    aspectRatioLabel(asset) {
      const w = Number(asset?.width || 0);
      const h = Number(asset?.height || 0);
      if (!w || !h) return "";
      return (w / h).toFixed(1) + ":1";
    },

    importCategoryIsImageOnly() {
      const cat = this.categories.find((c) => c.id === this.importForm.categoryId);
      return Boolean(cat && cat.scan_images && !cat.scan_videos);
    },

    toggleLongScrollZoom() {
      this.longScrollZoom = !this.longScrollZoom;
      if (this.longScrollZoom) {
        this.$nextTick(() => {
          const el = this.$refs.scrollPanStage;
          if (el) el.scrollLeft = el.scrollWidth;
        });
      }
    },

    openCollection(colName) {
      this.activeCollection = colName || "";
      this.filters.dirLevel1 = colName || "";
      this.filters.dirLevel2 = "";
      this.filters.page = 1;
      this.filters.sort = "filename_asc";
      this.reloadData();
    },

    exitCollection() {
      this.activeCollection = "";
      this.filters.dirLevel1 = "";
      this.filters.dirLevel2 = "";
      this.filters.page = 1;
      this.reloadData();
    },

    selectCollectionSubAlbum(subName) {
      this.filters.dirLevel2 = subName || "";
      this.filters.page = 1;
      this.reloadData();
    },

    async macRevealFolder(sampleAsset) {
      if (!sampleAsset) return;
      await this._callMacHelper(
        "/reveal",
        {
          source_path: sampleAsset.source_path,
          mount_id: sampleAsset.mount_id,
          relative_path: sampleAsset.relative_path,
          reveal_folder: true,
        },
        "已在访达中打开卷册目录"
      );
    },

    selectCategory(catId) {
      this.filters.categoryId = catId;
      this.filters.hasNotesOnly = false;
      this.filters.favoriteOnly = false;
      this.filters.page = 1;
      this.activeCollection = "";
      this.selectedIds = [];
      this.showMobileMoreCats = false;
      this.filters.dirLevel1 = "";
      this.filters.dirLevel2 = "";
      const cat = this.categories.find((c) => c.id === catId);
      if (cat && cat.thumb_mode === "original_thumb") {
        this.viewMode = "collections";
        this.filters.sort = "filename_asc";
      } else {
        if (this.viewMode === "collections") {
          this.viewMode = "grid";
        }
        if (this.filters.sort === "filename_asc") this.filters.sort = "newest";
      }
      this.reloadData();
    },

    setStatusTab(st) {
      this.filters.status = st;
      this.filters.page = 1;
      this.activeCollection = "";
      this.selectedIds = [];
      if (st === "pending_review" || st === "rejected") {
        this.filters.hasNotesOnly = false;
        this.filters.favoriteOnly = false;
        this.viewMode = "grid";
      }
      this.reloadData();
    },

    toggleNotesView() {
      const next = !this.filters.hasNotesOnly;
      this.filters.hasNotesOnly = next;
      this.filters.favoriteOnly = false;
      this.filters.status = "approved";
      this.filters.page = 1;
      this.selectedIds = [];
      this.activeCollection = "";
      if (next) {
        this.filters.categoryId = null;
        this.filters.dirLevel1 = "";
        this.filters.dirLevel2 = "";
        this.filters.tag = "";
        this.viewMode = "grid";
      }
      this.reloadData();
    },

    toggleFavoritesView() {
      const next = !this.filters.favoriteOnly;
      this.filters.favoriteOnly = next;
      this.filters.hasNotesOnly = false;
      this.filters.status = "approved";
      this.filters.page = 1;
      this.selectedIds = [];
      this.activeCollection = "";
      if (next) {
        this.filters.categoryId = null;
        this.filters.dirLevel1 = "";
        this.filters.dirLevel2 = "";
        this.filters.tag = "";
        this.viewMode = "grid";
      }
      this.reloadData();
    },

    resetFilters() {
      this.filters.categoryId = null;
      this.filters.status = "approved";
      this.filters.q = "";
      this.filters.tag = "";
      this.filters.dirLevel1 = "";
      this.filters.dirLevel2 = "";
      this.filters.favoriteOnly = false;
      this.filters.hasNotesOnly = false;
      this.filters.sort = "newest";
      this.filters.page = 1;
      this.activeCollection = "";
      this.selectedIds = [];
      this.viewMode = "grid";
      this.reloadData();
    },

    selectDirLevel(l1, l2) {
      this.filters.dirLevel1 = l1 || "";
      this.filters.dirLevel2 = l2 || "";
      if (this.viewMode === "collections") {
        this.activeCollection = l1 || "";
      }
      this.filters.page = 1;
      this.reloadData();
    },

    submitSearch() {
      this.filters.page = 1;
      this.blurSearchIfFocused();
      if (document.activeElement && typeof document.activeElement.blur === "function") {
        document.activeElement.blur();
      }
      this.reloadData();
    },

    async reloadData({ silent = false } = {}) {
      if (!silent) this.loading = true;
      try {
        await Promise.all([
          this.fetchAssets(),
          this.fetchTags(),
          this.fetchTree(),
          this.fetchCollections(),
        ]);
      } finally {
        if (!silent) this.loading = false;
      }
    },

    async fetchCollections() {
      if (this.viewMode !== "collections") {
        this.collections = [];
        return;
      }
      const params = new URLSearchParams({
        status: this.filters.status,
        favorite_only: String(this.filters.favoriteOnly),
        has_notes_only: String(this.filters.hasNotesOnly),
      });
      if (this.filters.categoryId !== null) params.set("category_id", String(this.filters.categoryId));
      const resp = await fetch(`/api/collections?${params.toString()}`);
      if (resp.ok) {
        const data = await resp.json();
        this.collections = data.collections || [];
      }
    },

    async fetchTree() {
      const params = new URLSearchParams({ status: this.filters.status });
      if (this.filters.categoryId !== null) params.set("category_id", String(this.filters.categoryId));
      const resp = await fetch(`/api/tree?${params.toString()}`);
      if (resp.ok) {
        const data = await resp.json();
        this.dirTree = data.tree || [];
      }
    },

    async fetchAssets() {
      const reqSeq = ++this._assetsReqSeq;
      const params = new URLSearchParams({
        status: this.filters.status,
        q: this.filters.q,
        semantic: String(this.filters.semanticSearch !== false),
        tag: this.filters.tag,
        dir_level1: this.filters.dirLevel1,
        dir_level2: this.filters.dirLevel2,
        favorite_only: String(this.filters.favoriteOnly),
        has_notes_only: String(this.filters.hasNotesOnly),
        sort: this.filters.sort,
        page: String(this.filters.page),
        page_size: String(this.filters.pageSize),
      });
      if (this.filters.categoryId !== null) {
        params.set("category_id", String(this.filters.categoryId));
      }
      const resp = await fetch(`/api/assets?${params.toString()}`);
      const data = await resp.json();
      if (reqSeq !== this._assetsReqSeq) return;
      this.assets = data.items || [];
      this.totalAssets = data.total || 0;
    },

    async fetchTags() {
      const params = new URLSearchParams({ status: this.filters.status });
      if (this.filters.categoryId !== null) params.set("category_id", String(this.filters.categoryId));
      const resp = await fetch(`/api/tags?${params.toString()}`);
      const data = await resp.json();
      this.topTags = data.items || [];
    },

    // Manual Curated Import & Live Progress Table
    // ==================================================================
    async openImportModal() {
      if (this.filters.categoryId) {
        this.importForm.categoryId = this.filters.categoryId;
      } else if (this.categories.length && !this.importForm.categoryId) {
        this.importForm.categoryId = this.categories[0].id;
      }
      this.onImportCategoryChange();
      this.$refs.importDialog.showModal();
      if (!this.isMobileClient || this.clientConfig.is_mac_server) {
        await this.checkClientEnv(false);
      }
    },

    async checkClientEnv(notify = false) {
      this.envCheckLoading = true;
      if (notify) {
        this.envCheckBanner = { type: "running", message: "正在检测本机 FFmpeg 与 Whisper 环境..." };
      }
      const urls = [
        { url: `${this.clientConfig.mac_helper_url}/env/check`, source: "helper", opts: { mode: "cors" } },
      ];
      if (this.clientConfig.is_mac_server || location.hostname === "127.0.0.1" || location.hostname === "localhost") {
        urls.push({ url: "/api/system/env-check", source: "server", opts: {} });
      }
      try {
        for (const target of urls) {
          try {
            const resp = await fetch(target.url, { ...target.opts, signal: AbortSignal.timeout(4000) });
            if (resp.ok) {
              const data = await resp.json();
              this.clientEnv = { online: true, source: target.source, ...data };
              if (target.source === "helper") this.macHelper.online = true;
              if (notify) {
                const asrTxt = data.asr_engine && data.asr_engine !== "none" ? `语音引擎: ${data.asr_engine}` : "未安装本地 Whisper";
                const okMsg = `环境检测完成（FFmpeg: ${data.ffmpeg ? "就绪" : "缺失"} · FFprobe: ${data.ffprobe ? "就绪" : "缺失"} · ${asrTxt}）`;
                this.envCheckBanner = { type: "success", message: okMsg };
                this.showToast(okMsg);
              }
              return;
            }
          } catch (_) {}
        }
        this.clientEnv = {
          online: false,
          source: "",
          os_name: navigator.platform || "",
          arch: "",
          ffmpeg: false,
          ffprobe: false,
          asr_engine: "none",
          install_commands: {
            mac: "bash scripts/install_mac_deps.sh",
            windows: "powershell -ExecutionPolicy Bypass -File scripts\\install_windows_deps.ps1",
          },
        };
        if (notify) {
          const errMsg = "未连接到本机助手且当前服务端非本机 Mac，请启动本机助手后再检测";
          this.envCheckBanner = { type: "error", message: errMsg };
          this.showToast(errMsg, "error");
        }
      } finally {
        this.envCheckLoading = false;
      }
    },

    async copyTextToClipboard(text) {
      const value = String(text || "");
      if (!value) return false;
      if (navigator.clipboard && window.isSecureContext) {
        try {
          await navigator.clipboard.writeText(value);
          return true;
        } catch (_) {}
      }
      try {
        const openDialogs = document.querySelectorAll("dialog[open]");
        const host = openDialogs.length ? openDialogs[openDialogs.length - 1] : document.body;
        const ta = document.createElement("textarea");
        ta.value = value;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.top = "0";
        ta.style.left = "0";
        ta.style.opacity = "0";
        ta.style.pointerEvents = "none";
        host.appendChild(ta);
        ta.focus({ preventScroll: true });
        ta.select();
        ta.setSelectionRange(0, value.length);
        const ok = document.execCommand("copy");
        ta.remove();
        return Boolean(ok);
      } catch (_) {
        return false;
      }
    },

    getHelperOneLineInstallCmd() {
      return `curl -fsSL ${window.location.origin}/api/helper/install.sh | bash`;
    },

    async copyHelperOneLineCmd() {
      const cmd = this.getHelperOneLineInstallCmd();
      const ok = await this.copyTextToClipboard(cmd);
      if (ok) {
        this.helperInstallState.copied = true;
        setTimeout(() => {
          this.helperInstallState.copied = false;
        }, 2000);
        this.showToast("已复制一键安装命令到剪贴板，打开「终端」粘贴回车即可自动安装");
      } else {
        this.showToast("浏览器限制自动复制，请点击左侧灰框全选后按 ⌘C 复制", "error");
      }
    },

    downloadHelperInstaller() {
      const link = document.createElement("a");
      link.href = `/api/helper/installer.zip?_t=${Date.now()}`;
      link.download = "安装本机算力助手.zip";
      link.style.display = "none";
      document.body.appendChild(link);
      link.click();
      setTimeout(() => link.remove(), 400);
      this.helperInstallState.downloaded = true;
      this.showToast("已开始下载一键安装包，请解压后双击里面的安装文件");
    },

    async checkHelperInsideInstallModal(notify = false) {
      this.helperInstallState.checking = true;
      try {
        const alive = await this.checkMacHelper(false);
        if (alive) {
          this.helperInstallState.connected = true;
          this.helperInstallState.polling = false;
          if (this.helperInstallState.timer) {
            clearInterval(this.helperInstallState.timer);
            this.helperInstallState.timer = null;
          }
          await this.checkClientEnv(false);
          if (this.$refs.settingsDialog?.open) {
            await this.fetchCacheStats();
          }
          this.showToast("本机算力助手已上线就绪！");
          setTimeout(() => {
            if (this.$refs.helperInstallDialog?.open && this.helperInstallState.connected) {
              this.closeHelperInstallModal();
            }
          }, 1500);
          return true;
        }
        if (notify) {
          this.showToast("暂未检测到本机助手，请确认已完成安装包运行", "error");
        }
        return false;
      } finally {
        this.helperInstallState.checking = false;
      }
    },

    openHelperInstallModal(reason = "") {
      if (this.helperInstallState.timer) {
        clearInterval(this.helperInstallState.timer);
        this.helperInstallState.timer = null;
      }
      this.helperInstallState = {
        open: true,
        downloaded: false,
        polling: true,
        connected: false,
        checking: false,
        copied: false,
        timer: null,
        reason: reason || "这台 MacBook 尚未连接本机算力助手。只需点击下方下载并运行一次，以后就能直接调用本机 FFmpeg 转码、Whisper 语音转写，以及导入 Final Cut Pro。",
      };
      const dlg = this.$refs.helperInstallDialog;
      if (dlg && !dlg.open) {
        dlg.showModal();
      }
      this.helperInstallState.timer = setInterval(() => {
        if (!this.$refs.helperInstallDialog?.open) {
          this.closeHelperInstallModal();
          return;
        }
        this.checkHelperInsideInstallModal(false);
      }, 2000);
    },

    closeHelperInstallModal() {
      if (this.helperInstallState.timer) {
        clearInterval(this.helperInstallState.timer);
        this.helperInstallState.timer = null;
      }
      this.helperInstallState.open = false;
      this.helperInstallState.polling = false;
      const dlg = this.$refs.helperInstallDialog;
      if (dlg && dlg.open) {
        dlg.close();
      }
    },

    async copyInstallCmd() {
      if (!this.clientEnv.online && !this.clientConfig.is_mac_server) {
        await this.copyHelperOneLineCmd();
        return;
      }
      const isWin = /win/i.test(this.clientEnv.os_name || navigator.platform || "");
      const cmds = this.clientEnv.install_commands || {};
      const text = isWin
        ? (cmds.windows || "winget install -e --id Gyan.FFmpeg; pip install faster-whisper")
        : (cmds.mac || this.getHelperOneLineInstallCmd());
      const ok = await this.copyTextToClipboard(text);
      if (ok) {
        this.showToast("已复制一键安装命令到剪贴板");
      } else {
        this.showToast("浏览器限制自动复制，请手动复制该命令", "error");
      }
    },

    async triggerClientInstall() {
      if (!this.clientEnv.online && !this.clientConfig.is_mac_server) {
        this.openHelperInstallModal("当前页面未检测到本机助手，请先在这台 Mac 上完成本机算力助手安装，即可启用 FFmpeg 转码与本地 Whisper 语音转写。");
        return;
      }
      const useHelper = this.clientEnv.source === "helper";
      const postUrl = useHelper ? `${this.clientConfig.mac_helper_url}/env/install` : "/api/system/env-install";
      const statusUrl = useHelper ? `${this.clientConfig.mac_helper_url}/env/install-status` : "/api/system/env-install-status";
      const fetchOpts = useHelper ? { mode: "cors" } : {};

      this.clientInstallState = { running: true, message: "正在下发安装指令...", timer: null };
      try {
        const resp = await fetch(postUrl, { method: "POST", ...fetchOpts });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          this.clientInstallState.running = false;
          this.clientInstallState.message = data.detail || data.error || "触发安装失败";
          return;
        }
        this.clientInstallState.message = data.message || "后台正在安装依赖...";
        const poll = setInterval(async () => {
          try {
            const stResp = await fetch(statusUrl, fetchOpts);
            const st = await stResp.json();
            this.clientInstallState.message = st.message || "";
            if (!st.running) {
              clearInterval(poll);
              this.clientInstallState.running = false;
              await this.checkClientEnv(false);
              await this.loadBootstrap();
              await this.fetchAiStatus();
              this.showToast(st.ok ? "客户端算力依赖安装完成" : (st.message || "安装结束"), st.ok ? "info" : "error");
            }
          } catch (_) {
            clearInterval(poll);
            this.clientInstallState.running = false;
          }
        }, 2000);
      } catch (_) {
        this.clientInstallState = { running: false, message: "无法触发安装（请先唤醒本机助手）", timer: null };
      }
    },

    onImportCategoryChange() {
      const cat = this.categories.find((c) => c.id === this.importForm.categoryId);
      if (cat) {
        this.importForm.enableProxy = Boolean(cat.enable_proxy);
        this.importForm.enableAi = Boolean(cat.enable_ai);
      }
    },

    async pickViaFinder(kind) {
      const helperEp = kind === "files" ? "/pick-files" : "/pick-folder";
      const serverEp = kind === "files" ? "/api/picker/files" : "/api/picker/folder";
      let paths = null;

      // Try local Mac helper first (works both locally and when browsing from Synology NAS!)
      try {
        const resp = await fetch(`${this.clientConfig.mac_helper_url}${helperEp}`, { method: "POST", mode: "cors" });
        if (resp.ok) {
          const data = await resp.json();
          this.macHelper.online = true;
          if (data.cancelled) return;
          paths = data.paths || [];
        }
      } catch (_) {}

      // Fallback to Mac server's own picker if running locally
      if (paths === null && this.clientConfig.is_mac_server) {
        try {
          const resp = await fetch(serverEp, { method: "POST" });
          if (resp.ok) {
            const data = await resp.json();
            if (data.cancelled) return;
            paths = data.paths || [];
          }
        } catch (_) {}
      }

      if (paths === null) {
        this.showToast("未检测到本机助手，请先点击右上角「唤醒本机助手」或手动粘贴路径", "error");
        return;
      }

      for (const p of paths) {
        if (p && !this.importForm.selectedPaths.includes(p)) {
          this.importForm.selectedPaths.push(p);
        }
      }
    },

    async submitImportPaths() {
      const manual = this.importForm.manualPathsText
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean);
      const allPaths = [...new Set([...this.importForm.selectedPaths, ...manual])];
      if (!allPaths.length) {
        this.showToast("请先挑选文件或文件夹", "error");
        return;
      }

      const useMacCompute = this.shouldUseMacCompute();
      if (!useMacCompute && !this.clientConfig.has_processing_libs) {
        if (this.clientEnv.online && (!this.clientEnv.ffmpeg || !this.clientEnv.ffprobe)) {
          this.showToast("本机助手已连接，但当前 Mac 缺少 FFmpeg 或 FFprobe 组件，请先点击上方「⚡ 一键补装缺失依赖」", "error");
        } else {
          this.showToast("当前 NAS 容器为纯轻量展示端，请先启动 Mac 本机助手后重试", "error");
        }
        return;
      }

      const payload = {
        category_id: this.importForm.categoryId,
        paths: allPaths,
        subfolder: this.importForm.subfolder,
        enable_proxy: this.importForm.enableProxy,
        enable_ai: this.importForm.enableAi,
      };
      if (useMacCompute) {
        await this.runBrowserMacImport(allPaths, payload);
        return;
      }

      const targetUrl = "/api/import/paths";
      const fetchOpts = {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      };

      let resp;
      let data = {};
      try {
        resp = await fetch(targetUrl, fetchOpts);
        data = await resp.json().catch(() => ({}));
      } catch (_) {
        resp = { ok: false };
      }
      if (!resp.ok || data.ok === false) {
        this.showToast(data.detail || data.error || "提交导入失败", "error");
        return;
      }
      this.activeJobSource = "server";
      this.importForm.selectedPaths = [];
      this.importForm.manualPathsText = "";
      this.$refs.importDialog.close();
      this.dismissedJobId = "";
      try { localStorage.removeItem("qs_dismissed_job_id"); } catch (_) {}
      this.setJobCollapsed(false);
      this.startJobPolling();
    },

    _archiveBrowserJob() {
      if (!this.currentJob) return;
      const entry = {
        job_id: this.currentJob.job_id,
        title: this.currentJob.title,
        status: this.currentJob.status,
        total: this.currentJob.total,
        completed: this.currentJob.completed,
        errors: this.currentJob.errors,
        started_at: this.currentJob.started_at,
        finished_at: this.currentJob.finished_at,
        current_stage_label: this.currentJob.current_stage_label,
        recent_logs: (this.currentJob.recent_logs || []).slice(0, 15),
      };
      this.jobHistory = [entry, ...this.jobHistory.filter((h) => h.job_id !== entry.job_id)].slice(0, 10);
    },

    async _runMacProcessOneAndIngest(processBody, helperBase, signal = null) {
      const procResp = await fetch(`${helperBase}/compute/process-one`, {
        method: "POST",
        mode: "cors",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(processBody),
        signal,
      });
      const procData = await procResp.json().catch(() => ({}));
      if (!procResp.ok || !procData.ok) {
        throw new Error(procData.error || "Mac 本机处理失败");
      }

      const fd = new FormData();
      fd.append("meta_json", JSON.stringify(procData.meta));

      for (const t of procData.thumbs || []) {
        const tResp = await fetch(`${helperBase}/compute/artifact/${t.artifact_id}?cleanup=1`, { mode: "cors", signal });
        if (tResp.ok) {
          const blob = await tResp.blob();
          fd.append("thumbs", blob, t.name);
        }
      }
      if (procData.proxy && procData.proxy.artifact_id) {
        const pResp = await fetch(`${helperBase}/compute/artifact/${procData.proxy.artifact_id}?cleanup=1`, { mode: "cors", signal });
        if (pResp.ok) {
          const pBlob = await pResp.blob();
          fd.append("proxy", pBlob, procData.proxy.name);
        }
      }

      this.currentJob.current_stage_label = processBody.enable_ai
        ? "正在回传 NAS 入库并调用 AI 识图..."
        : "正在回传 NAS 入库...";
      const ingResp = await fetch("/api/worker/ingest-asset", { method: "POST", body: fd });
      const ingData = await ingResp.json().catch(() => ({}));
      if (!ingResp.ok || !ingData.ok) {
        throw new Error(ingData.detail || "NAS 入库失败");
      }
      return { procData, ingData };
    },

    _formatQueuedJobTitle(fnName, args) {
      if (fnName === "runBrowserMacImport") {
        const cnt = Array.isArray(args?.[0]) ? args[0].length : 0;
        return `排队：Mac 扫描与入库${cnt ? ` (${cnt} 项)` : ""}`;
      }
      if (fnName === "runBrowserMacAsr") return "排队：Mac 本地语音转写";
      if (fnName === "runBrowserMacProxy") return "排队：Mac 生成 720p 代理";
      if (fnName === "runBrowserMacRebuildThumbs") return "排队：Mac 重建缩略图";
      return "排队：Mac 后台任务";
    },

    _enqueueMacJob(fnName, args) {
      const qid = "q_" + Date.now() + "_" + Math.random().toString(36).slice(2, 6);
      const title = this._formatQueuedJobTitle(fnName, args);
      this.macJobQueue.push({ id: qid, fnName, args, title });
      if (fnName === "runBrowserMacImport") {
        this.importForm.selectedPaths = [];
        this.importForm.manualPathsText = "";
        try { this.$refs.importDialog.close(); } catch (_) {}
      }
      this.showToast(`已加入队列：前面还有 ${this.macJobQueue.length} 个任务，当前任务完成后自动开始`);
    },

    removeQueuedMacJob(id) {
      const idx = this.macJobQueue.findIndex((q) => q.id === id);
      if (idx === -1) return;
      const removed = this.macJobQueue.splice(idx, 1)[0];
      this.showToast(`已移除排队任务：${removed?.title || "后台任务"}`);
    },

    removePendingJobItem(key) {
      if (!this.currentJob || !Array.isArray(this.currentJob.pending_items)) return;
      const idx = this.currentJob.pending_items.findIndex((it) => it.key === key);
      if (idx === -1) return;
      const [removed] = this.currentJob.pending_items.splice(idx, 1);
      const completed = Number(this.currentJob.completed || 0);
      this.currentJob.total = Math.max(completed, Number(this.currentJob.total || 0) - 1);
      if (!Array.isArray(this.currentJob.recent_logs)) {
        this.currentJob.recent_logs = [];
      }
      this.currentJob.recent_logs.unshift({
        file: removed?.label || "待处理素材",
        stage: "skipped",
        label: "已从队列移除",
      });
      this.currentJob.recent_logs = this.currentJob.recent_logs.slice(0, 50);
      this.showToast(`已移除待处理素材：${removed?.label || ""}`);
    },

    hasActiveOrQueuedJobs() {
      const active = Boolean(this.currentJob && (this.currentJob.status === "running" || this.currentJob.status === "queued"));
      return active || (Array.isArray(this.macJobQueue) && this.macJobQueue.length > 0);
    },

    openJobCancelDialog() {
      const job = this.currentJob;
      const createdIds = Array.isArray(job?.created_asset_ids) ? job.created_asset_ids : [];
      const pendingItems = Array.isArray(job?.pending_items) ? job.pending_items : [];
      this.jobCancelDialogState = {
        title: job?.title || "当前任务队列",
        createdCount: createdIds.length,
        pendingCount: pendingItems.length,
        queuedJobsCount: Array.isArray(this.macJobQueue) ? this.macJobQueue.length : 0,
        canRollback: Boolean(job?.can_rollback && createdIds.length > 0),
        busy: false,
      };
      const dlg = this.$refs.jobCancelDialog;
      if (dlg && !dlg.open) dlg.showModal();
    },

    closeJobCancelDialog() {
      const dlg = this.$refs.jobCancelDialog;
      if (dlg && dlg.open) dlg.close();
    },

    async confirmGlobalCancelJobs(rollbackImported = false) {
      if (this.jobCancelDialogState.busy) return;
      this.jobCancelDialogState.busy = true;
      this.macJobQueue = [];
      this.jobCancelRequested = true;
      this.jobRollbackOnCancel = Boolean(rollbackImported);

      try {
        if (this.browserJobRunning) {
          if (this.currentJob) {
            this.currentJob.pending_items = [];
            this.currentJob.current_stage_label = "正在终止并清理队列...";
          }
          try {
            this.jobAbortController?.abort();
          } catch (_) {}
          this.closeJobCancelDialog();
          this.showToast("正在终止全部任务...");
          return;
        }
        const resp = await fetch("/api/jobs/cancel", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ rollback_imported: Boolean(rollbackImported) }),
        });
        const data = await resp.json().catch(() => ({}));
        this.closeJobCancelDialog();
        if (this.jobPollTimer) {
          clearInterval(this.jobPollTimer);
          this.jobPollTimer = null;
        }
        await this.pollJobOnce();
        this.currentJob = null;
        this.macJobQueue = [];
        this.showJobDock = false;
        this.dismissedJobId = "";
        try { localStorage.removeItem("qs_dismissed_job_id"); } catch (_) {}
        await Promise.all([this.loadBootstrap(), this.reloadData({ silent: true }), this.fetchAiStatus()]);
        if (rollbackImported && Number(data.removed_count || 0) > 0) {
          this.showToast(`已终止任务并撤回本次新入库的 ${data.removed_count} 条素材`);
        } else {
          this.showToast("已终止全部任务并清空队列");
        }
      } catch (_) {
        this.showToast("终止任务请求发送失败，请重试", "error");
      } finally {
        this.jobCancelDialogState.busy = false;
      }
    },

    _initMacJobExecution() {
      this.jobCancelRequested = false;
      this.jobRollbackOnCancel = false;
      this.jobAbortController = new AbortController();
      return this.jobAbortController.signal;
    },

    async _finalizeCancelledMacJob() {
      if (!this.currentJob) return;
      this.currentJob.pending_items = [];
      this.currentJob.status = "cancelled";
      this.currentJob.current_stage = "cancelled";
      const createdIds = Array.isArray(this.currentJob.created_asset_ids) ? this.currentJob.created_asset_ids : [];
      let removedCount = 0;
      let toastMsg = "已由用户终止全部任务";
      if (this.jobRollbackOnCancel && this.currentJob.can_rollback && createdIds.length > 0) {
        try {
          const resp = await fetch("/api/jobs/rollback-imported", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ asset_ids: createdIds }),
          });
          const data = await resp.json().catch(() => ({}));
          removedCount = Number(data.removed_count || 0);
        } catch (_) {}
        toastMsg = `已终止任务并撤回本次新入库的 ${removedCount} 条素材`;
      } else {
        const kept = Number(this.currentJob.processed || 0);
        toastMsg = kept > 0
          ? `已终止任务（保留本次已入库的 ${kept} 条）`
          : "已由用户终止全部任务";
      }
      this.currentJob.current_stage_label = toastMsg;
      this.currentJob.finished_at = new Date().toISOString();
      this._archiveBrowserJob();
      this.currentJob = null;
      this.macJobQueue = [];
      this.showJobDock = false;
      this.dismissedJobId = "";
      try { localStorage.removeItem("qs_dismissed_job_id"); } catch (_) {}
      this.showToast(toastMsg);
      await Promise.all([this.loadBootstrap(), this.reloadData({ silent: true }), this.fetchAiStatus()]);
    },

    _finishMacJobCleanup() {
      this.browserJobRunning = false;
      this.jobAbortController = null;
      this.activeMacWorkerConfig = null;
      if (this.jobCancelRequested) {
        this.macJobQueue = [];
        this.jobCancelRequested = false;
        this.jobRollbackOnCancel = false;
      } else {
        this._drainMacJobQueue();
      }
    },

    _drainMacJobQueue() {
      if (this.browserJobRunning || !this.macJobQueue.length) return;
      const next = this.macJobQueue.shift();
      setTimeout(() => {
        if (this.browserJobRunning) {
          this.macJobQueue.unshift(next);
          return;
        }
        this[next.fnName](...next.args);
      }, 600);
    },

    async runBrowserMacImport(allPaths, payload) {
      if (this.browserJobRunning) {
        return this._enqueueMacJob("runBrowserMacImport", Array.from(arguments));
      }
      if (this.jobPollTimer) {
        clearInterval(this.jobPollTimer);
        this.jobPollTimer = null;
      }
      const abortSignal = this._initMacJobExecution();
      this.browserJobRunning = true;
      this.activeJobSource = "server";
      this.importForm.selectedPaths = [];
      this.importForm.manualPathsText = "";
      this.$refs.importDialog.close();
      this.dismissedJobId = "";
      try { localStorage.removeItem("qs_dismissed_job_id"); } catch (_) {}
      this.setJobCollapsed(false);
      this.showJobDock = true;

      const helperBase = this.clientConfig.mac_helper_url;
      this.currentJob = {
        job_id: "mac_" + Date.now(),
        title: "Mac 本机算力扫描与入库",
        status: "running",
        total: 0,
        completed: 0,
        processed: 0,
        skipped: 0,
        errors: 0,
        current_file: "",
        current_stage: "discovering",
        current_stage_label: "正在同步规则并扫描本地目录...",
        pending_items: [],
        created_asset_ids: [],
        can_rollback: true,
        recent_logs: [],
        started_at: new Date().toISOString(),
        finished_at: "",
        error_message: "",
      };

      try {
        const cfgResp = await fetch("/api/worker/config", { signal: abortSignal });
        if (!cfgResp.ok) throw new Error("读取本地配置失败");
        const cfgData = await cfgResp.json();
        this.activeMacWorkerConfig = cfgData.config;
        const cat = (cfgData.categories || []).find((c) => Number(c.id) === Number(payload.category_id));
        if (!cat) throw new Error("未找到目标分类");

        const discResp = await fetch(`${helperBase}/compute/discover`, {
          method: "POST",
          mode: "cors",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            paths: allPaths,
            category: cat,
            config: cfgData.config,
            subfolder: payload.subfolder || "",
          }),
          signal: abortSignal,
        });
        const discData = await discResp.json().catch(() => ({}));
        if (!discResp.ok || !discData.ok) {
          throw new Error(discData.error || "Mac 本机扫描目录失败");
        }

        const items = discData.items || [];
        const skippedNonMedia = Number(discData.skipped_non_media || 0);
        this.currentJob.total = items.length;
        this.currentJob.pending_items = items.map((it, i) => ({
          key: `imp_${it.path || it.filename}_${i}`,
          label: it.filename || it.path || `第 ${i + 1} 项`,
          _item: it,
        }));
        if (skippedNonMedia > 0) {
          this.currentJob.recent_logs.unshift({
            file: `已自动过滤 ${skippedNonMedia} 个非媒体文件（PDF/文档等）`,
            stage: "skipped",
            label: "已忽略",
          });
        }
        if (items.length === 0) {
          this.currentJob.status = "completed";
          this.currentJob.current_stage = "completed";
          this.currentJob.current_stage_label = "未发现可导入的匹配媒体文件";
          this.currentJob.finished_at = new Date().toISOString();
          this._archiveBrowserJob();
          this.showToast("未发现可导入的匹配媒体文件");
          return;
        }

        let stepIdx = 0;
        while (this.currentJob.pending_items.length > 0) {
          if (this.jobCancelRequested) break;
          const entry = this.currentJob.pending_items.shift();
          const item = entry._item;
          this.currentJob.current_file = item.filename;
          this.currentJob.current_stage = "processing";
          this.currentJob.current_stage_label =
            item.media_type === "image"
              ? "Mac 本机正在生成高清缩略图..."
              : "Mac 本机正在抽帧、质检、转码与语音分析...";

          try {
            const { procData, ingData } = await this._runMacProcessOneAndIngest(
              {
                path: item.path,
                subfolder: item.subfolder,
                category: cat,
                config: this.activeMacWorkerConfig || cfgData.config,
                enable_proxy: payload.enable_proxy,
                enable_ai: payload.enable_ai,
                force: false,
              },
              helperBase,
              abortSignal
            );

            this.currentJob.completed += 1;
            this.currentJob.processed += 1;
            const createdCid = Number(ingData.asset_id || ingData.item?.id || 0);
            if (ingData.is_new && createdCid > 0 && !this.currentJob.created_asset_ids.includes(createdCid)) {
              this.currentJob.created_asset_ids.push(createdCid);
            }
            const lbl = ingData.ai_tagged
              ? "AI识图完成"
              : (procData.meta?.voice_verdict === "negative" ? "口播判废" : "已入库");
            this.currentJob.recent_logs.unshift({ file: item.filename, stage: "done", label: lbl });
            this.currentJob.recent_logs = this.currentJob.recent_logs.slice(0, 50);
          } catch (err) {
            if (err?.name === "AbortError" || this.jobCancelRequested) {
              break;
            }
            this.currentJob.completed += 1;
            this.currentJob.errors += 1;
            const errMsg = String(err?.message || err || "处理失败").slice(0, 60);
            this.currentJob.recent_logs.unshift({ file: item.filename, stage: "error", label: errMsg });
            this.currentJob.recent_logs = this.currentJob.recent_logs.slice(0, 50);
          }

          stepIdx += 1;
          if (!this.jobCancelRequested && (stepIdx % 6 === 0 || this.currentJob.pending_items.length === 0)) {
            await Promise.all([this.loadBootstrap(), this.reloadData({ silent: true }), this.fetchAiStatus()]);
          }
        }

        if (this.jobCancelRequested) {
          await this._finalizeCancelledMacJob();
          return;
        }

        this.currentJob.status = "completed";
        this.currentJob.current_stage = "completed";
        this.currentJob.current_stage_label =
          `全部完成（成功 ${this.currentJob.processed}，失败 ${this.currentJob.errors}）`;
        this.currentJob.finished_at = new Date().toISOString();
        this._archiveBrowserJob();
        this.showToast(`导入完成：成功 ${this.currentJob.processed} 个，失败 ${this.currentJob.errors} 个`);
      } catch (err) {
        if (err?.name === "AbortError" || this.jobCancelRequested) {
          await this._finalizeCancelledMacJob();
          return;
        }
        const msg = String(err?.message || err || "Mac 本机算力导入异常");
        this.currentJob.status = "failed";
        this.currentJob.current_stage = "failed";
        this.currentJob.error_message = msg;
        this.currentJob.current_stage_label = `失败: ${msg}`;
        this.currentJob.finished_at = new Date().toISOString();
        this._archiveBrowserJob();
        this.showToast(msg, "error");
      } finally {
        this._finishMacJobCleanup();
      }
    },

    async runBrowserMacAsr(assetIds = null, force = false, inModal = false) {
      if (this.browserJobRunning) {
        return this._enqueueMacJob("runBrowserMacAsr", Array.from(arguments));
      }
      if (this.jobPollTimer) {
        clearInterval(this.jobPollTimer);
        this.jobPollTimer = null;
      }
      const abortSignal = this._initMacJobExecution();
      this.browserJobRunning = true;
      this.dismissedJobId = "";
      try { localStorage.removeItem("qs_dismissed_job_id"); } catch (_) {}
      if (!inModal) {
        this.setJobCollapsed(false);
        this.showJobDock = true;
      }

      const helperBase = this.clientConfig.mac_helper_url;
      this.currentJob = {
        job_id: "mac_asr_" + Date.now(),
        title: "Mac 本机 mlx-whisper 口播转写",
        status: "running",
        total: 0,
        completed: 0,
        processed: 0,
        skipped: 0,
        errors: 0,
        current_file: "",
        current_stage: "asr",
        current_stage_label: "正在获取待转写视频列表...",
        pending_items: [],
        created_asset_ids: [],
        can_rollback: false,
        recent_logs: [],
        started_at: new Date().toISOString(),
        finished_at: "",
        error_message: "",
      };

      try {
        const candResp = await fetch("/api/worker/asr-candidates", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ asset_ids: assetIds, force }),
          signal: abortSignal,
        });
        const candData = await candResp.json().catch(() => ({}));
        if (!candResp.ok || !candData.ok) {
          throw new Error(candData.detail || "获取待转写视频失败");
        }
        const items = candData.items || [];
        this.currentJob.total = items.length;
        this.currentJob.pending_items = items.map((it, i) => ({
          key: `asr_${it.id || i}_${i}`,
          label: it.filename || it.source_path || `第 ${i + 1} 项`,
          _item: it,
        }));

        while (this.currentJob.pending_items.length > 0) {
          if (this.jobCancelRequested) break;
          const entry = this.currentJob.pending_items.shift();
          const asset = entry._item;
          this.currentJob.current_file = asset.filename;
          this.currentJob.current_stage_label = "Mac mlx-whisper 正在提取首尾音轨并转写...";
          if (inModal) {
            this.modalJobBannerType = "running";
            this.modalJobBannerMsg = `正在转写 ${asset.filename}...`;
          }
          try {
            const asrResp = await fetch(`${helperBase}/compute/asr-one`, {
              method: "POST",
              mode: "cors",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ asset, asr: candData.asr || {} }),
              signal: abortSignal,
            });
            const asrData = await asrResp.json().catch(() => ({}));
            if (asrData.skipped) {
              this.currentJob.completed += 1;
              this.currentJob.skipped += 1;
              this.currentJob.recent_logs.unshift({ file: asset.filename, stage: "skipped", label: asrData.reason || "跳过" });
              continue;
            }
            if (!asrResp.ok || !asrData.ok) {
              throw new Error(asrData.error || "Mac 语音转写失败");
            }
            const res = asrData.result || {};
            const postResp = await fetch("/api/worker/asr-result", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                asset_id: asset.id,
                voice_note: res.voice_note || "",
                voice_tail: res.voice_tail || "",
                voice_verdict: res.voice_verdict || "silent",
                voice_keywords: res.voice_keywords || [],
                matched_word: res.matched_word || "",
              }),
            });
            if (!postResp.ok) throw new Error("回传转写结果失败");
            this.currentJob.completed += 1;
            this.currentJob.processed += 1;
            const lbl = res.voice_verdict === "negative"
              ? `口播判废（${res.matched_word || "重拍"}）`
              : (res.voice_note || res.voice_tail ? `Mac ${res.engine || "mlx"} 转写完成` : "静音/完成分析");
            this.currentJob.recent_logs.unshift({ file: asset.filename, stage: "done", label: lbl });
          } catch (err) {
            if (err?.name === "AbortError" || this.jobCancelRequested) {
              break;
            }
            this.currentJob.completed += 1;
            this.currentJob.errors += 1;
            this.currentJob.recent_logs.unshift({ file: asset.filename, stage: "error", label: String(err?.message || err).slice(0, 48) });
          }
        }

        if (this.jobCancelRequested) {
          await this._finalizeCancelledMacJob();
          return;
        }

        this.currentJob.status = "completed";
        this.currentJob.current_stage = "completed";
        this.currentJob.current_stage_label = "语音转写全部完成";
        this.currentJob.finished_at = new Date().toISOString();
        this._archiveBrowserJob();
        await Promise.all([this.loadBootstrap(), this.reloadData({ silent: true }), this.fetchAiStatus()]);
        if (inModal && this.activeAsset) {
          const ar = await fetch(`/api/assets/${this.activeAsset.id}`);
          if (ar.ok) {
            const ad = await ar.json();
            if (ad.item) {
              this.activeAsset = ad.item;
              this.syncAssetInList(ad.item);
            }
          }
          this.modalJobBannerType = "success";
          this.modalJobBannerMsg = "✓ 本地语音转写完成，已刷新口播场记";
        } else {
          this.showToast("Mac 本机语音转写已完成");
        }
      } catch (err) {
        if (err?.name === "AbortError" || this.jobCancelRequested) {
          await this._finalizeCancelledMacJob();
          return;
        }
        const msg = String(err?.message || err || "语音转写异常");
        this.currentJob.status = "failed";
        this.currentJob.error_message = msg;
        this.currentJob.current_stage_label = `失败: ${msg}`;
        this.currentJob.finished_at = new Date().toISOString();
        this._archiveBrowserJob();
        if (inModal) {
          this.modalJobBannerType = "error";
          this.modalJobBannerMsg = msg;
        } else {
          this.showToast(msg, "error");
        }
      } finally {
        this.modalAsrRunning = false;
        this._finishMacJobCleanup();
      }
    },

    setJobCollapsed(val) {
      this.jobCollapsed = Boolean(val);
      try {
        localStorage.setItem("qs_job_collapsed", this.jobCollapsed ? "1" : "0");
      } catch (_) {}
    },

    dismissJobDock() {
      if (this.currentJob?.job_id) {
        this.dismissedJobId = this.currentJob.job_id;
        try {
          localStorage.setItem("qs_dismissed_job_id", this.dismissedJobId);
        } catch (_) {}
      }
      this.showJobDock = false;
    },

    openJobDock() {
      this.showJobDock = true;
      this.setJobCollapsed(false);
      this.pollJobOnce();
    },

    startJobPolling() {
      if (this.jobPollTimer) clearInterval(this.jobPollTimer);
      if (!this.isAssetDialogOpen()) {
        this.showJobDock = true;
      }
      this.pollJobOnce();
      this.jobPollTimer = setInterval(() => this.pollJobOnce(), 800);
    },

    async pollJobOnce() {
      if (this.browserJobRunning) return;
      try {
        const isHelper = this.activeJobSource === "helper";
        const url = isHelper ? `${this.clientConfig.mac_helper_url}/compute/job` : "/api/jobs/current";
        const resp = await fetch(url, isHelper ? { mode: "cors" } : {});
        const data = await resp.json();
        if (Array.isArray(data.history)) {
          this.jobHistory = data.history;
        }
        const job = data.job;
        if (!job) {
          if (this.currentJob && !String(this.currentJob.job_id || "").startsWith("mac_")) {
            this.currentJob = null;
            this.showJobDock = false;
          }
          if (this.jobPollTimer) {
            clearInterval(this.jobPollTimer);
            this.jobPollTimer = null;
          }
          return;
        }

        const isRunning = job.status === "running" || job.status === "queued";
        this.currentJob = job;
        const modalOpen = this.isAssetDialogOpen();

        const isNewJob = job.job_id !== this.lastSeenJobId;
        if (isNewJob) {
          this.lastSeenJobId = job.job_id;
          this.lastSeenCompleted = 0;
          if (isRunning && !modalOpen) {
            this.showJobDock = true;
            this.setJobCollapsed(false);
          }
        }

        if (isRunning) {
          if (!modalOpen) {
            this.showJobDock = true;
          } else {
            this.modalJobBannerType = "running";
            this.modalJobBannerMsg = job.current_stage_label || job.title || "正在处理当前素材...";
          }
        } else if (this.dismissedJobId && job.job_id === this.dismissedJobId && !this.showJobDock) {
          // Stay minimized as bottom-left pill until user clicks openJobDock()
        } else if (!this.dismissedJobId && isNewJob && !modalOpen) {
          this.showJobDock = true;
        }

        const completedGrew = Number(job.completed || 0) > this.lastSeenCompleted;

        if (isRunning) {
          if (!this.jobPollTimer) {
            this.jobPollTimer = setInterval(() => this.pollJobOnce(), 800);
          }
          if (completedGrew && Date.now() - this.lastIncrementalAt >= 1300) {
            this.lastSeenCompleted = Number(job.completed || 0);
            this.lastIncrementalAt = Date.now();
            await Promise.all([
              this.loadBootstrap(),
              this.fetchAssets(),
              this.fetchTree(),
              this.fetchTags(),
              this.fetchAiStatus(),
            ]);
          }
        } else {
          if (this.jobPollTimer) {
            clearInterval(this.jobPollTimer);
            this.jobPollTimer = null;
          }
          if (isHelper) {
            this.activeJobSource = "server";
          }
          const shouldRefreshDone = this.lastRefreshedDoneJobId !== job.job_id && (isNewJob || completedGrew || this.lastSeenJobId === job.job_id);
          const hadAlreadyLoaded = this.lastSeenJobId === job.job_id && !isNewJob && this.lastRefreshedDoneJobId === job.job_id;
          if (shouldRefreshDone && !hadAlreadyLoaded) {
            const wasAi = this.modalAiRunning;
            const wasAsr = this.modalAsrRunning;
            this.modalAiRunning = false;
            this.modalAsrRunning = false;
            this.lastRefreshedDoneJobId = job.job_id;
            this.lastSeenCompleted = Number(job.completed || 0);
            await Promise.all([this.loadBootstrap(), this.reloadData({ silent: true }), this.fetchAiStatus()]);
            if (this.$refs.settingsDialog.open) await this.fetchCacheStats();
            if (this.activeAsset) {
              let refreshedItem = null;
              try {
                const ar = await fetch(`/api/assets/${this.activeAsset.id}`);
                if (ar.ok) {
                  const ad = await ar.json();
                  if (ad.item) {
                    refreshedItem = ad.item;
                    this.activeAsset = ad.item;
                    this.editForm = {
                      summary: ad.item.summary || "",
                      tagsStr: (ad.item.tags || []).join(", "),
                      user_notes: ad.item.user_notes || "",
                      is_favorite: Boolean(ad.item.is_favorite),
                    };
                    this.syncAssetInList(ad.item);
                  }
                }
              } catch (_) {}
              if (this.modalJobBannerTimer) {
                clearTimeout(this.modalJobBannerTimer);
                this.modalJobBannerTimer = null;
              }
              if (wasAi && refreshedItem && refreshedItem.ai_status === "failed") {
                this.modalJobBannerType = "error";
                this.modalJobBannerMsg = `⚠️ AI 识图失败：${refreshedItem.ai_error || "模型调用失败"}`;
              } else if (job.status === "completed") {
                this.modalJobBannerType = "success";
                this.modalJobBannerMsg = wasAi
                  ? "✓ AI 识图完成，已自动填入描述与标签"
                  : (wasAsr ? "✓ 本地语音转写完成，已刷新口播场记" : "✓ 处理完成并已刷新当前素材信息");
              } else {
                this.modalJobBannerType = "error";
                this.modalJobBannerMsg = "⚠️ 当前处理任务出现异常";
              }
            }
            if (!modalOpen) {
              this.showToast(job.status === "completed" ? "处理完成并已刷新素材库" : "处理任务出现异常", job.status === "completed" ? "info" : "error");
            }
          }
        }
      } catch (_) {}
    },

    // ==================================================================
    // Asset Inspector Modal
    // ==================================================================
    openAssetModal(asset) {
      if (!asset) return;
      const cached = this.assets.find((a) => a.id === asset.id);
      const initial = cached || asset;
      this.activeAsset = initial;
      this.playOriginal = false;
      this.longScrollZoom = false;
      this.videoError = "";
      this.modalVideoTime = 0;
      this.modalVideoDuration = Number(initial.duration || 0);
      this.modalFcpImporting = false;
      if (this.modalSkim.resumeTimer) clearTimeout(this.modalSkim.resumeTimer);
      this.modalSkim = { active: false, dragging: false, ratio: 0, time: 0, lastSeekAt: 0, resumeTimer: null };
      this.modalAiRunning = false;
      this.modalAsrRunning = false;
      this.modalJobBannerMsg = "";
      this.modalJobBannerType = "info";
      if (this.modalJobBannerTimer) {
        clearTimeout(this.modalJobBannerTimer);
        this.modalJobBannerTimer = null;
      }
      this.editForm = {
        summary: initial.summary || "",
        tagsStr: (initial.tags || []).join(", "),
        user_notes: initial.user_notes || "",
        is_favorite: Boolean(initial.is_favorite),
      };
      this.$nextTick(() => {
        const dlg = this.$refs.assetDialog;
        if (dlg && !dlg.open) dlg.showModal();
      });
      if (initial.ai_status === undefined && initial.id) {
        const targetId = initial.id;
        fetch(`/api/assets/${targetId}`)
          .then((r) => (r.ok ? r.json() : null))
          .then((d) => {
            if (d && d.item && this.activeAsset && this.activeAsset.id === targetId) {
              this.activeAsset = d.item;
              this.editForm = {
                summary: d.item.summary || "",
                tagsStr: (d.item.tags || []).join(", "),
                user_notes: d.item.user_notes || "",
                is_favorite: Boolean(d.item.is_favorite),
              };
            }
          })
          .catch(() => {});
      }
    },

    onVideoError() {
      if (!this.activeAsset) return;
      if (!this.playOriginal && this.activeAsset.proxy_path) {
        this.videoError = "720p 代理视频加载失败，可尝试切换原片。";
      } else {
        this.videoError = "未找到原片文件（当前未生成代理且原片磁盘路径未挂载）。";
      }
    },

    onAssetDialogClose() {
      const vid = this.$refs.modalVideo;
      if (vid) {
        vid.pause();
        vid.removeAttribute("src");
        vid.load();
      }
      this.activeAsset = null;
      this.longScrollZoom = false;
      this.videoError = "";
      this.modalVideoTime = 0;
      this.modalVideoDuration = 0;
      this.modalFcpImporting = false;
      if (this.modalSkim.resumeTimer) clearTimeout(this.modalSkim.resumeTimer);
      this.modalSkim = { active: false, dragging: false, ratio: 0, time: 0, lastSeekAt: 0, resumeTimer: null };
      this.modalAiRunning = false;
      this.modalAsrRunning = false;
      this.modalJobBannerMsg = "";
      this.modalJobBannerType = "info";
      if (this.currentJob && (this.currentJob.status === "running" || this.currentJob.status === "queued")) {
        this.showJobDock = true;
      }
      if (this._pendingLiveReload) {
        this._pendingLiveReload = false;
        this.reloadData({ silent: true });
      }
    },

    currentVideoSrc() {
      if (!this.activeAsset || this.activeAsset.media_type !== "video") return "";
      if (!this.playOriginal && this.activeAsset.proxy_path) {
        return `/api/media/proxy/${this.activeAsset.proxy_path}`;
      }
      return `/api/media/original/${this.activeAsset.id}`;
    },

    toggleOriginalPlayback() {
      const vid = this.$refs.modalVideo;
      const curT = vid ? vid.currentTime : 0;
      const wasPaused = vid ? vid.paused : false;
      this.playOriginal = !this.playOriginal;
      this.videoError = "";
      this.$nextTick(() => {
        const v2 = this.$refs.modalVideo;
        if (!v2) return;
        v2.load();
        v2.addEventListener(
          "loadedmetadata",
          () => {
            v2.currentTime = curT;
            if (!wasPaused) v2.play().catch(() => {});
          },
          { once: true }
        );
      });
    },

    async saveAssetEdits() {
      if (!this.activeAsset) return;
      const tags = this.editForm.tagsStr
        .split(/[,，、]+/)
        .map((s) => s.trim())
        .filter(Boolean);
      const resp = await fetch(`/api/assets/${this.activeAsset.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          summary: this.editForm.summary,
          tags,
          user_notes: this.editForm.user_notes,
          is_favorite: this.editForm.is_favorite,
        }),
      });
      if (resp.ok) {
        const data = await resp.json();
        this.activeAsset = data.item;
        this.syncAssetInList(data.item);
        await this.loadBootstrap();
        this.showToast("档案已保存");
      } else {
        this.showToast("保存失败", "error");
      }
    },

    async setAssetStatus(asset, status, inModal = false) {
      const resp = await fetch(`/api/assets/${asset.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status }),
      });
      if (!resp.ok) {
        if (inModal) {
          this.modalJobBannerType = "error";
          this.modalJobBannerMsg = "⚠️ 更新状态失败";
        } else {
          this.showToast("更新状态失败", "error");
        }
        return;
      }
      const data = await resp.json();
      if (inModal) this.activeAsset = data.item;
      await this.loadBootstrap();
      if (this.filters.status !== "all" && this.filters.status !== status) {
        this.assets = this.assets.filter((a) => a.id !== asset.id);
      } else {
        this.syncAssetInList(data.item);
      }
      let okMsg = status === "rejected" ? "已标记废弃并释放代理空间" : "已移入待确认";
      if (status === "approved") {
        okMsg = data.item?.manually_approved ? "已人工确认放行，已清除负面初筛标记" : "已放行入库";
      }
      if (inModal) {
        if (this.modalJobBannerTimer) {
          clearTimeout(this.modalJobBannerTimer);
          this.modalJobBannerTimer = null;
        }
        this.modalJobBannerType = "success";
        this.modalJobBannerMsg = "✓ " + okMsg;
      } else {
        this.showToast(okMsg);
      }
    },

    async batchUpdateVisible(status) {
      const ids = this.assets.map((a) => a.id);
      if (!ids.length) return;
      if (status === "rejected") {
        const ok = confirm(`确定将当前列表这 ${ids.length} 条素材全部标记为废弃吗？（仅标记并清理代理缓存，绝不删除原片）`);
        if (!ok) return;
      }
      const resp = await fetch("/api/assets/batch-status", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ asset_ids: ids, status }),
      });
      if (resp.ok) {
        let msg = `已批量更新 ${ids.length} 条素材状态`;
        if (status === "approved") {
          msg = this.filters.status === "rejected"
            ? `已批量还原并放行 ${ids.length} 条素材至正式库`
            : `已批量人工确认放行 ${ids.length} 条素材（已自动清除负面初筛标记）`;
        } else if (status === "rejected") {
          msg = `已批量标记废弃 ${ids.length} 条素材并释放代理缓存`;
        }
        this.showToast(msg);
        await this.loadBootstrap();
        await this.reloadData();
      }
    },

    async changeAssetCategory(asset, newCatId) {
      if (!asset || !newCatId || Number(newCatId) === Number(asset.category_id)) return;
      const resp = await fetch(`/api/assets/${asset.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ category_id: Number(newCatId) }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        this.showToast(data.detail || "移动分类失败", "error");
        return;
      }
      this.activeAsset = data.item;
      this.syncAssetInList(data.item);
      await Promise.all([this.loadBootstrap(), this.reloadData()]);
      const msg = `已移动至「${data.item?.category_name || "目标大类"}」`;
      if (this.isAssetDialogOpen()) {
        this.modalJobBannerType = "success";
        this.modalJobBannerMsg = "✓ " + msg;
      }
      this.showToast(msg);
    },

    async batchRunAction(action) {
      if (!this.selectedIds.length) {
        this.showToast("请先勾选至少一条素材", "error");
        return;
      }
      const n = this.selectedIds.length;
      if (action === "reject") {
        if (!confirm(`确定将选中的 ${n} 条素材移入「已剔除」吗？（相当于移入回收站并释放代理缓存，可在已剔除页面还原）`)) return;
      } else if (action === "purge") {
        if (!confirm(`⚠️ 确定将选中的 ${n} 条素材「直接移出素材库」吗？\n\n• 零拷贝登记的硬盘/挂载盘原片仅移除入库记录与缓存，绝不会删除原文件。`)) return;
      }

      const payload = { asset_ids: [...this.selectedIds], action };
      if (action === "move_category") {
        if (!this.batchTargetCategoryId) {
          this.showToast("请先选择目标大类", "error");
          return;
        }
        payload.category_id = Number(this.batchTargetCategoryId);
      }

      const resp = await fetch("/api/assets/batch-action", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        this.showToast(data.detail || "批量操作失败", "error");
        return;
      }

      const msgMap = {
        move_category: `已将 ${data.updated || n} 条素材移动至「${data.category_name || "目标大类"}」`,
        favorite: `已精选收藏 ${data.updated || n} 条素材`,
        unfavorite: `已取消收藏 ${data.updated || n} 条素材`,
        reject: `已将 ${data.updated || n} 条素材移入「已剔除」回收站`,
        approve: `已批量放行 ${data.updated || n} 条素材`,
        purge: `已直接移出素材库 ${data.deleted_count || n} 条记录（原片未受影响）`,
      };
      this.selectedIds = [];
      await Promise.all([this.loadBootstrap(), this.reloadData()]);
      this.showToast(msgMap[action] || "批量操作已完成");
    },

    async batchRetryAiSelected() {
      if (!this.selectedIds.length) {
        this.showToast("请先勾选至少一条素材", "error");
        return;
      }
      const ids = [...this.selectedIds];
      this.selectedIds = [];
      await this.retryAiForAssets(ids, true);
    },

    async generateProxyForAssets(assetIds, force = true) {
      const cleanIds = [...new Set((assetIds || []).map((x) => Number(x)).filter((x) => x > 0))];
      if (!cleanIds.length) {
        this.showToast("请先选择视频素材", "error");
        return;
      }
      const inModal = Boolean(this.isAssetDialogOpen() && this.activeAsset && cleanIds.includes(this.activeAsset.id));
      if (this.shouldUseMacCompute()) {
        await this.runBrowserMacProxy(cleanIds, force, inModal);
        return;
      }
      if (!this.clientConfig.has_processing_libs) {
        const msg = "生成 720p 代理需使用 Mac 本机算力，请先唤醒右上角「本机助手」";
        if (inModal) {
          this.modalJobBannerType = "error";
          this.modalJobBannerMsg = msg;
        }
        this.showToast(msg, "error");
        return;
      }
      if (inModal) {
        this.modalProxyRunning = true;
        this.modalJobBannerType = "running";
        this.modalJobBannerMsg = "正在转码 720p Rec.709 代理...";
      }
      const resp = await fetch("/api/assets/generate-proxy", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ asset_ids: cleanIds, force }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        this.modalProxyRunning = false;
        this.showToast(data.detail || "启动代理转码失败", "error");
        return;
      }
      this.dismissedJobId = "";
      this.setJobCollapsed(false);
      this.startJobPolling();
    },

    async runBrowserMacProxy(assetIds, force = true, inModal = false) {
      if (this.browserJobRunning) {
        return this._enqueueMacJob("runBrowserMacProxy", Array.from(arguments));
      }
      const abortSignal = this._initMacJobExecution();
      this.browserJobRunning = true;
      if (inModal) {
        this.modalProxyRunning = true;
        this.modalJobBannerType = "running";
        this.modalJobBannerMsg = "Mac 本机正在硬解转码 720p Rec.709 代理...";
      }
      if (this.jobPollTimer) {
        clearInterval(this.jobPollTimer);
        this.jobPollTimer = null;
      }
      this.activeJobSource = "server";
      this.dismissedJobId = "";
      this.setJobCollapsed(false);
      this.showJobDock = true;

      const helperBase = this.clientConfig.mac_helper_url;
      this.currentJob = {
        job_id: "mac_proxy_" + Date.now(),
        title: "Mac 本机转码 720p Rec.709 代理",
        status: "running",
        total: 0,
        completed: 0,
        processed: 0,
        skipped: 0,
        errors: 0,
        current_file: "",
        current_stage: "preparing",
        current_stage_label: "正在拉取待转码视频清单...",
        pending_items: [],
        created_asset_ids: [],
        can_rollback: false,
        recent_logs: [],
        started_at: new Date().toISOString(),
        finished_at: "",
        error_message: "",
      };

      try {
        const candResp = await fetch("/api/worker/proxy-candidates", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ asset_ids: assetIds, force }),
          signal: abortSignal,
        });
        const candData = await candResp.json().catch(() => ({}));
        if (!candResp.ok || !candData.ok) {
          throw new Error(candData.detail || "获取待转码视频清单失败");
        }
        const items = candData.items || [];
        this.currentJob.total = items.length;
        this.currentJob.pending_items = items.map((it, i) => ({
          key: `proxy_${it.id || i}_${i}`,
          label: it.filename || it.source_path || `第 ${i + 1} 项`,
          _item: it,
        }));
        if (!items.length) {
          this.currentJob.status = "completed";
          this.currentJob.current_stage = "completed";
          this.currentJob.current_stage_label = "所选素材中暂无需要转码的视频";
          this.currentJob.finished_at = new Date().toISOString();
          this._archiveBrowserJob();
          if (inModal) {
            this.modalJobBannerType = "error";
            this.modalJobBannerMsg = "无可转码的视频条目";
          } else {
            this.showToast("所选素材中没有需要转码的视频");
          }
          return;
        }

        let stepIdx = 0;
        while (this.currentJob.pending_items.length > 0) {
          if (this.jobCancelRequested) break;
          const entry = this.currentJob.pending_items.shift();
          const item = entry._item;
          this.currentJob.current_file = item.filename;
          this.currentJob.current_stage = "proxy";
          this.currentJob.current_stage_label = "Mac 本机正在硬解转码并修正 HDR 色彩至 Rec.709...";
          try {
            const procResp = await fetch(`${helperBase}/compute/proxy-one`, {
              method: "POST",
              mode: "cors",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ asset: item, proxy_config: candData.proxy_config }),
              signal: abortSignal,
            });
            const procData = await procResp.json().catch(() => ({}));
            if (!procResp.ok || !procData.ok || !procData.proxy?.artifact_id) {
              throw new Error(procData.error || "Mac 本机转码失败");
            }
            const artResp = await fetch(`${helperBase}/compute/artifact/${procData.proxy.artifact_id}?cleanup=1`, { mode: "cors", signal: abortSignal });
            if (!artResp.ok) throw new Error("读取代理产物失败");
            const pBlob = await artResp.blob();
            const fd = new FormData();
            fd.append("proxy", pBlob, procData.proxy.name);

            this.currentJob.current_stage_label = "正在保存 720p 代理...";
            const upResp = await fetch(`/api/worker/upload-proxy/${item.id}`, { method: "POST", body: fd });
            const upData = await upResp.json().catch(() => ({}));
            if (!upResp.ok || !upData.ok) {
              throw new Error(upData.detail || "保存代理失败");
            }
            this.syncAssetInList(upData.item);
            if (inModal && this.activeAsset && this.activeAsset.id === item.id) {
              this.activeAsset = upData.item;
              this.playOriginal = false;
              this.videoError = "";
            }
            this.currentJob.completed += 1;
            this.currentJob.processed += 1;
            this.currentJob.recent_logs.unshift({ file: item.filename, stage: "done", label: "720p 代理就绪" });
          } catch (err) {
            if (err?.name === "AbortError" || this.jobCancelRequested) {
              break;
            }
            this.currentJob.completed += 1;
            this.currentJob.errors += 1;
            const errMsg = String(err?.message || err || "转码失败").slice(0, 60);
            this.currentJob.recent_logs.unshift({ file: item.filename, stage: "error", label: errMsg });
          }
          this.currentJob.recent_logs = this.currentJob.recent_logs.slice(0, 50);
          stepIdx += 1;
          if (!this.jobCancelRequested && (stepIdx % 3 === 0 || this.currentJob.pending_items.length === 0)) {
            await this.loadBootstrap();
          }
        }

        if (this.jobCancelRequested) {
          await this._finalizeCancelledMacJob();
          return;
        }

        this.currentJob.status = "completed";
        this.currentJob.current_stage = "completed";
        this.currentJob.current_stage_label = `代理全部完成（成功 ${this.currentJob.processed}，失败 ${this.currentJob.errors}）`;
        this.currentJob.finished_at = new Date().toISOString();
        this._archiveBrowserJob();
        const doneMsg = `720p 代理生成完成：成功 ${this.currentJob.processed} 条`;
        if (inModal) {
          this.modalJobBannerType = "success";
          this.modalJobBannerMsg = "✓ " + doneMsg + "（已自动切换至 Rec.709 代理播放）";
        }
        this.showToast(doneMsg);
      } catch (err) {
        if (err?.name === "AbortError" || this.jobCancelRequested) {
          await this._finalizeCancelledMacJob();
          return;
        }
        const msg = String(err?.message || err || "代理生成异常");
        this.currentJob.status = "failed";
        this.currentJob.current_stage = "failed";
        this.currentJob.error_message = msg;
        this.currentJob.current_stage_label = `失败: ${msg}`;
        this.currentJob.finished_at = new Date().toISOString();
        this._archiveBrowserJob();
        if (inModal) {
          this.modalJobBannerType = "error";
          this.modalJobBannerMsg = msg;
        }
        this.showToast(msg, "error");
      } finally {
        this.modalProxyRunning = false;
        this._finishMacJobCleanup();
      }
    },

    async toggleFavorite(asset) {
      if (!asset || !asset.id) return;
      const prevVal = Boolean(asset.is_favorite);
      const nextVal = !prevVal;
      asset.is_favorite = nextVal;
      if (this.activeAsset && this.activeAsset.id === asset.id) {
        this.activeAsset.is_favorite = nextVal;
        this.editForm.is_favorite = nextVal;
      }
      try {
        const resp = await fetch(`/api/assets/${asset.id}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ is_favorite: nextVal }),
        });
        if (!resp.ok) throw new Error("收藏状态更新失败");
        const data = await resp.json();
        if (data.item) {
          if (this.filters.favoriteOnly && !nextVal) {
            this.assets = this.assets.filter((a) => a.id !== asset.id);
            this.totalAssets = Math.max(0, (this.totalAssets || 1) - 1);
          } else {
            this.syncAssetInList(data.item);
          }
          if (this.activeAsset && this.activeAsset.id === asset.id) {
            this.activeAsset = data.item;
            this.editForm.is_favorite = Boolean(data.item.is_favorite);
          }
        }
        await this.loadBootstrap();
        this.showToast(nextVal ? "★ 已加入精选收藏夹" : "☆ 已移出精选收藏夹");
      } catch (err) {
        asset.is_favorite = prevVal;
        if (this.activeAsset && this.activeAsset.id === asset.id) {
          this.activeAsset.is_favorite = prevVal;
          this.editForm.is_favorite = prevVal;
        }
        this.showToast("更新收藏状态失败", "error");
      }
    },

    async toggleBroll(asset) {
      const resp = await fetch(`/api/assets/${asset.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_broll: !asset.is_broll }),
      });
      if (resp.ok) {
        const data = await resp.json();
        this.activeAsset = data.item;
        this.syncAssetInList(data.item);
        await this.loadBootstrap();
      }
    },

    syncAssetInList(updated) {
      const idx = this.assets.findIndex((a) => a.id === updated.id);
      if (idx !== -1) this.assets.splice(idx, 1, updated);
    },

    // ==================================================================
    // Category Manager
    // ==================================================================
    openCategoryManager() {
      if (this.categories.length && !this.catForm.id) {
        this.editCategory(this.categories[0]);
      }
      this.$refs.categoryDialog.showModal();
    },

    resetCatForm() {
      this.catForm = {
        id: null,
        name: "",
        description: "",
        folder_match: "",
        scan_videos: true,
        scan_images: false,
        scan_mode: "deep",
        thumb_mode: "single",
        enable_proxy: true,
        enable_ai: true,
        ai_prompt_hint: "",
        enable_quality_check: false,
        sort_order: 100,
      };
    },

    editCategory(c) {
      this.catForm = {
        id: c.id,
        name: c.name,
        description: c.description || "",
        folder_match: c.folder_match || "",
        scan_videos: Boolean(c.scan_videos),
        scan_images: Boolean(c.scan_images),
        scan_mode: c.scan_mode,
        thumb_mode: c.thumb_mode,
        enable_proxy: Boolean(c.enable_proxy),
        enable_ai: Boolean(c.enable_ai),
        ai_prompt_hint: c.ai_prompt_hint || "",
        enable_quality_check: Boolean(c.enable_quality_check),
        sort_order: c.sort_order ?? 100,
      };
    },

    async saveCategory() {
      const isEdit = Boolean(this.catForm.id);
      const url = isEdit ? `/api/categories/${this.catForm.id}` : "/api/categories";
      const method = isEdit ? "PUT" : "POST";
      const resp = await fetch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(this.catForm),
      });
      if (resp.ok) {
        const data = await resp.json();
        await this.loadBootstrap();
        this.editCategory(data.item);
        this.showToast(isEdit ? "分类规则已更新" : "新分类已创建");
      } else {
        const err = await resp.json().catch(() => ({}));
        this.showToast(err.detail || "保存失败", "error");
      }
    },

    async deleteCategory(catId) {
      const resp = await fetch(`/api/categories/${catId}`, { method: "DELETE" });
      if (resp.ok) {
        this.resetCatForm();
        await this.loadBootstrap();
        this.showToast("分类已删除");
      } else {
        const err = await resp.json().catch(() => ({}));
        this.showToast(err.detail || "删除失败", "error");
      }
    },

    onCatDragStart(catId, e) {
      this.catDragId = catId;
      if (e && e.dataTransfer) {
        e.dataTransfer.effectAllowed = "move";
        try { e.dataTransfer.setData("text/plain", String(catId)); } catch (_) {}
      }
    },

    onCatDragOver(catId, e) {
      if (this.catDragId !== null && this.catDragId !== catId) {
        this.catDragOverId = catId;
      }
      if (e && e.dataTransfer) {
        e.dataTransfer.dropEffect = "move";
      }
    },

    onCatDragLeave(catId) {
      if (this.catDragOverId === catId) {
        this.catDragOverId = null;
      }
    },

    async onCatDrop(targetId, e) {
      if (e) e.preventDefault();
      const dragId = this.catDragId;
      this.catDragId = null;
      this.catDragOverId = null;
      if (dragId === null || dragId === targetId) return;

      const list = [...this.categories];
      const fromIdx = list.findIndex((c) => c.id === dragId);
      const toIdx = list.findIndex((c) => c.id === targetId);
      if (fromIdx === -1 || toIdx === -1 || fromIdx === toIdx) return;

      const [moved] = list.splice(fromIdx, 1);
      list.splice(toIdx, 0, moved);
      list.forEach((c, idx) => { c.sort_order = (idx + 1) * 10; });
      this.categories = list;
      if (this.catForm.id) {
        const cur = list.find((c) => c.id === this.catForm.id);
        if (cur) this.catForm.sort_order = cur.sort_order;
      }

      try {
        const resp = await fetch("/api/categories/reorder", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ category_ids: list.map((c) => c.id) }),
        });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok || !data.ok) {
          throw new Error(data.detail || "保存分类顺序失败");
        }
        if (Array.isArray(data.items)) {
          this.categories = data.items;
          if (this.catForm.id) {
            const cur = data.items.find((c) => c.id === this.catForm.id);
            if (cur) this.catForm.sort_order = cur.sort_order;
          }
        }
        this.showToast("已保存分类显示顺序");
      } catch (err) {
        this.showToast(err?.message || "保存分类顺序失败", "error");
        await this.loadBootstrap();
      }
    },

    onCatDragEnd() {
      this.catDragId = null;
      this.catDragOverId = null;
    },

    thumbModeLabel(mode) {
      return { triple: "3帧缩略图", single: "1帧缩略图", original_thumb: "原图缩略图" }[mode] || mode;
    },

    // ==================================================================
    // System Settings, Live Model Listing & Cache Management
    // ==================================================================
    setSettingsTab(tab) {
      const valid = ["general", "ai", "prompts", "asr", "paths", "storage", "plugins"];
      const t = valid.includes(tab) ? tab : "general";
      this.settingsTab = t;
      try {
        localStorage.setItem("qs_settings_tab", t);
      } catch (_) {}
    },

    async openSettingsModal(scrollSection = null) {
      const validTabs = ["general", "ai", "prompts", "asr", "paths", "storage", "plugins"];
      if (scrollSection === "branding") {
        this.settingsTab = "general";
      } else {
        try {
          const saved = localStorage.getItem("qs_settings_tab");
          if (saved && validTabs.includes(saved)) this.settingsTab = saved;
          else this.settingsTab = "general";
        } catch (_) {
          this.settingsTab = "general";
        }
      }
      this.aiTestMsg = "";
      this.aiTestLoading = false;
      this.modelFetchMsg = "";
      this.modelFetchLoading = false;
      this.modelProbeResults = [];
      this.modelProbeMsg = "";
      this.envCheckBanner = { type: "", message: "" };
      this.cacheActionLoading = "";
      this.cacheActionBanner = { type: "", message: "" };
      const [sResp] = await Promise.all([fetch("/api/settings"), this.fetchCacheStats(), this.checkClientEnv(false)]);
      const data = await sResp.json();
      const mounts = (data.paths && Array.isArray(data.paths.mounts)) ? data.paths.mounts : [];
      const siteCfg = data.site || {};

      const asr = data.asr || {};
      const posKws = Array.isArray(asr.positive_keywords) ? asr.positive_keywords : ["好的", "可以", "过了", "保一条", "漂亮", "行"];
      const negKws = Array.isArray(asr.negative_keywords) ? asr.negative_keywords : ["不行", "没用", "废了", "重拍", "再来一条", "重来", "算了"];
      this.asrWordsForm = {
        positiveStr: posKws.join(", "),
        negativeStr: negKws.join(", "),
      };
      const stopwords = Array.isArray(data.scanner?.path_stopwords) ? data.scanner.path_stopwords : [];
      this.scannerStopwordsStr = stopwords.join(", ");

      this.settingsForm = {
        site: {
          name: siteCfg.name || "空影",
          owner_name: siteCfg.owner_name || "虚空光影",
          slogan: siteCfg.slogan || "个人IP历史素材管理平台 · 保持好奇 披荆斩棘",
          default_theme: siteCfg.default_theme || this.theme || "light",
          show_brand_watermark: siteCfg.show_brand_watermark !== false,
        },
        ai: {
          mode: data.ai.mode || "gemini",
          auto_fallback_model: data.ai.auto_fallback_model !== undefined ? Boolean(data.ai.auto_fallback_model) : true,
          gemini: {
            api_key: "",
            model: data.ai.gemini.model || "gemini-3.5-flash-lite",
            base_url: data.ai.gemini.base_url || "https://generativelanguage.googleapis.com/v1beta",
            use_batch_api: Boolean(data.ai.gemini.use_batch_api),
          },
          openai_compat: {
            base_url: data.ai.openai_compat.base_url || "https://dashscope.aliyuncs.com/compatible-mode/v1",
            api_key: "",
            model: data.ai.openai_compat.model || "qwen-vl-plus",
          },
          prompts: {
            image_vision: data.ai.prompts?.image_vision || data.ai.default_prompts?.image_vision || "",
            video_vision: data.ai.prompts?.video_vision || data.ai.default_prompts?.video_vision || "",
            chat_assistant: data.ai.prompts?.chat_assistant || data.ai.default_prompts?.chat_assistant || "",
            include_voice_in_vision: Boolean(data.ai.prompts?.include_voice_in_vision),
          },
        },
        asr: {
          enabled: asr.enabled !== undefined ? Boolean(asr.enabled) : true,
          engine: asr.engine || "auto",
          model_size: asr.model_size || "small",
          head_seconds: Number(asr.head_seconds || 30),
          tail_seconds: Number(asr.tail_seconds || 30),
          silence_db_threshold: Number(asr.silence_db_threshold ?? -42.0),
          min_voiced_ratio: Number(asr.min_voiced_ratio ?? 0.03),
          skip_vision_when_voice_clear: Boolean(asr.skip_vision_when_voice_clear),
          positive_keywords: posKws,
          negative_keywords: negKws,
        },
        scanner: {
          path_stopwords: stopwords,
        },
        storage: {
          proxy_max_gb: Number(data.storage?.proxy_max_gb || 50),
        },
        paths: { mounts },
        audio_plugin: {
          enabled: data.audio_plugin?.enabled !== undefined ? Boolean(data.audio_plugin.enabled) : true,
          default_scope: data.audio_plugin?.default_scope || "all",
          multi_channel_enabled: Boolean(data.audio_plugin?.multi_channel_enabled),
          local_root: data.audio_plugin?.local_root || "",
          ai_mode: data.audio_plugin?.ai_mode || "global",
          custom_ai: {
            provider: data.audio_plugin?.custom_ai?.provider || "gemini",
            base_url: data.audio_plugin?.custom_ai?.base_url || "https://generativelanguage.googleapis.com/v1beta",
            api_key: "",
            model: data.audio_plugin?.custom_ai?.model || "gemini-3.5-flash-lite",
          },
          music_model_clip: data.audio_plugin?.music_model_clip || "lyria-3-clip-preview",
          music_model_full: data.audio_plugin?.music_model_full || "lyria-3.5",
          freesound_api_key: "",
          jamendo_client_id: "",
        },
        packaging_plugin: {
          enabled: data.packaging_plugin?.enabled !== undefined ? Boolean(data.packaging_plugin.enabled) : true,
          auto_cache_cleanup_hours: Number(data.packaging_plugin?.auto_cache_cleanup_hours || 12),
          max_cache_mb: Number(data.packaging_plugin?.max_cache_mb || 400),
        },
      };
      this.settingsMeta = {
        gemini_masked: data.ai.gemini.api_key_masked || "",
        gemini_from_env: Boolean(data.ai.gemini.from_env),
        openai_masked: data.ai.openai_compat.api_key_masked || "",
        audio_custom_key_masked: data.audio_plugin?.custom_ai?.api_key_masked || "",
        freesound_masked: data.audio_plugin?.freesound_api_key_masked || "",
        jamendo_masked: data.audio_plugin?.jamendo_client_id_masked || "",
        audio_vault_rel: data.audio_plugin?.vault_root?.rel_prefix || "data/audio_vault",
        audio_vault_writable: Boolean(data.audio_plugin?.vault_root?.writable),
      };
      this.defaultAiPrompts = {
        image_vision: data.ai.default_prompts?.image_vision || "",
        video_vision: data.ai.default_prompts?.video_vision || "",
        chat_assistant: data.ai.default_prompts?.chat_assistant || "",
        include_voice_in_vision: Boolean(data.ai.default_prompts?.include_voice_in_vision),
      };
      this.activePromptTab = "image_vision";
      this.$refs.settingsDialog.showModal();
      if (scrollSection === "branding") {
        this.$nextTick(() => {
          this.$refs.brandingSettingsSection?.scrollIntoView({ behavior: "smooth", block: "start" });
        });
      }
      this.fetchAvailableModels(false);
    },

    openAudioVaultTab() {
      window.open("/audio", "_blank", "noopener");
    },

    async pickAudioVaultFolder() {
      let paths = null;
      try {
        const resp = await fetch(`${this.clientConfig.mac_helper_url}/pick-folder`, { method: "POST", mode: "cors" });
        if (resp.ok) {
          const data = await resp.json();
          this.macHelper.online = true;
          if (data.cancelled) return;
          paths = data.paths || [];
        }
      } catch (_) {}
      if (paths === null && this.clientConfig.is_mac_server) {
        try {
          const resp = await fetch("/api/picker/folder", { method: "POST" });
          if (resp.ok) {
            const data = await resp.json();
            if (data.cancelled) return;
            paths = data.paths || [];
          }
        } catch (_) {}
      }
      if (paths === null) {
        this.showToast("未检测到本机助手，请先唤醒本机助手或手动填写路径", "error");
        return;
      }
      const picked = String(paths[0] || "").trim().replace(/\/+$/, "");
      if (!picked) return;
      this.settingsForm.audio_plugin.local_root = picked;
      this.showToast("已选定目录，点击保存后自动扫描建库");
    },

    async scanAudioVaultNow() {
      try {
        const resp = await fetch("/api/audio/scan-vault", { method: "POST" });
        const data = await resp.json();
        if (data.ok) {
          this.audioVaultScanStatus = { running: Boolean(data.running), message: data.message || "正在扫描建库..." };
          this.pollAudioVaultScan();
        }
      } catch (_) {
        this.showToast("启动音频母库扫描失败", "error");
      }
    },

    pollAudioVaultScan() {
      if (this._audioVaultScanTimer) clearTimeout(this._audioVaultScanTimer);
      this._audioVaultScanTimer = setTimeout(async () => {
        try {
          const resp = await fetch("/api/audio/scan-status");
          if (resp.ok) {
            const data = await resp.json();
            this.audioVaultScanStatus = { running: Boolean(data.running), message: data.message || "" };
            if (data.running) {
              this.pollAudioVaultScan();
            }
          }
        } catch (_) {}
      }, 800);
    },

    openPackagingTab() {
      window.open("/packaging", "_blank", "noopener");
    },

    globalAudioSummaryText() {
      const mode = this.settingsForm?.ai?.mode || "gemini";
      if (mode === "gemini") {
        const model = this.settingsForm?.ai?.gemini?.model || "gemini-3.5-flash-lite";
        const keyTxt = this.settingsForm?.ai?.gemini?.api_key
          ? "已填入新 Key"
          : (this.settingsMeta?.gemini_masked ? `Key 已配置 (${this.settingsMeta.gemini_masked})` : "尚未配置 Key");
        return `当前复用全局配置：模式 A（Gemini / 先进 AI） · 模型：${model} · ${keyTxt}；Lyria 配乐模型：${this.settingsForm?.audio_plugin?.music_model_clip || "lyria-3-clip-preview"} / ${this.settingsForm?.audio_plugin?.music_model_full || "lyria-3.5"}`;
      }
      const model = this.settingsForm?.ai?.openai_compat?.model || "qwen-vl-plus";
      const keyTxt = this.settingsForm?.ai?.openai_compat?.api_key
        ? "已填入新 Key"
        : (this.settingsMeta?.openai_masked ? `Key 已配置 (${this.settingsMeta.openai_masked})` : "尚未配置 Key");
      return `当前复用全局配置：模式 B（OpenAI 兼容接口） · 模型：${model} · ${keyTxt}（注：Lyria 配乐生成需使用 Gemini Key）`;
    },

    scrollSettingsToTop() {
      const formEl = this.$refs.settingsDialog?.querySelector("form");
      if (formEl) formEl.scrollTo({ top: 0, behavior: "smooth" });
    },

    addMountRow() {
      const idx = (this.settingsForm.paths.mounts?.length || 0) + 1;
      this.settingsForm.paths.mounts.push({
        id: `mount_${idx}`,
        name: `扩展盘 ${idx}`,
        mac_prefix: "/Volumes/",
        nas_prefix: "",
      });
    },

    applyAdvancedPreset(baseUrl, model) {
      this.settingsForm.ai.gemini.base_url = baseUrl;
      this.settingsForm.ai.gemini.model = model;
      this.availableModels = [];
      this.modelProbeResults = [];
      this.fetchAvailableModels(false);
    },

    openAudioVaultTab() {
      window.open("/audio", "_blank", "noopener");
    },

    openPackagingTab() {
      window.open("/packaging", "_blank", "noopener");
    },

    globalAudioSummaryText() {
      const mode = this.settingsForm?.ai?.mode || "gemini";
      if (mode === "gemini") {
        const model = this.settingsForm?.ai?.gemini?.model || "gemini-3.5-flash-lite";
        const keyTxt = this.settingsForm?.ai?.gemini?.api_key
          ? "已填入新 Key"
          : (this.settingsMeta?.gemini_masked ? `Key 已配置 (${this.settingsMeta.gemini_masked})` : "尚未配置 Key");
        return `当前复用全局配置：模式 A（Gemini / 先进 AI） · 模型：${model} · ${keyTxt}；Lyria 配乐模型：${this.settingsForm?.audio_plugin?.music_model_clip || "lyria-3-clip-preview"} / ${this.settingsForm?.audio_plugin?.music_model_full || "lyria-3.5"}`;
      }
      const model = this.settingsForm?.ai?.openai_compat?.model || "qwen-vl-plus";
      const keyTxt = this.settingsForm?.ai?.openai_compat?.api_key
        ? "已填入新 Key"
        : (this.settingsMeta?.openai_masked ? `Key 已配置 (${this.settingsMeta.openai_masked})` : "尚未配置 Key");
      return `当前复用全局配置：模式 B（OpenAI 兼容接口） · 模型：${model} · ${keyTxt}（注：Lyria 配乐生成需使用 Gemini Key）`;
    },

    scrollSettingsToTop() {
      const formEl = this.$refs.settingsDialog?.querySelector("form");
      if (formEl) formEl.scrollTo({ top: 0, behavior: "smooth" });
    },

    isAdvancedGemini() {
      const u = String(this.settingsForm.ai?.gemini?.base_url || "").trim().toLowerCase();
      const m = String(this.settingsForm.ai?.gemini?.model || "").trim().toLowerCase();
      if (u.includes("openrouter.ai") || u.includes("api.openai.com") || u.includes("api.x.ai")) return false;
      if (u.includes("anthropic.com") || (m.startsWith("claude") && !m.includes("/"))) return false;
      if (u.includes("googleapis.com") || u.includes("generativelanguage") || u.includes("/v1beta")) return true;
      if (!u) return !m || m.includes("gemini");
      return m.startsWith("gemini") && !m.includes("/") && !u.includes("openai");
    },

    applyOpenAIPreset(baseUrl, model) {
      this.settingsForm.ai.openai_compat.base_url = baseUrl;
      this.settingsForm.ai.openai_compat.model = model;
      this.fetchAvailableModels(false);
    },

    openAudioVaultTab() {
      window.open("/audio", "_blank", "noopener");
    },

    openPackagingTab() {
      window.open("/packaging", "_blank", "noopener");
    },

    globalAudioSummaryText() {
      const mode = this.settingsForm?.ai?.mode || "gemini";
      if (mode === "gemini") {
        const model = this.settingsForm?.ai?.gemini?.model || "gemini-3.5-flash-lite";
        const keyTxt = this.settingsForm?.ai?.gemini?.api_key
          ? "已填入新 Key"
          : (this.settingsMeta?.gemini_masked ? `Key 已配置 (${this.settingsMeta.gemini_masked})` : "尚未配置 Key");
        return `当前复用全局配置：模式 A（Gemini / 先进 AI） · 模型：${model} · ${keyTxt}；Lyria 配乐模型：${this.settingsForm?.audio_plugin?.music_model_clip || "lyria-3-clip-preview"} / ${this.settingsForm?.audio_plugin?.music_model_full || "lyria-3.5"}`;
      }
      const model = this.settingsForm?.ai?.openai_compat?.model || "qwen-vl-plus";
      const keyTxt = this.settingsForm?.ai?.openai_compat?.api_key
        ? "已填入新 Key"
        : (this.settingsMeta?.openai_masked ? `Key 已配置 (${this.settingsMeta.openai_masked})` : "尚未配置 Key");
      return `当前复用全局配置：模式 B（OpenAI 兼容接口） · 模型：${model} · ${keyTxt}（注：Lyria 配乐生成需使用 Gemini Key）`;
    },

    scrollSettingsToTop() {
      const formEl = this.$refs.settingsDialog?.querySelector("form");
      if (formEl) formEl.scrollTo({ top: 0, behavior: "smooth" });
    },

    async fetchAvailableModels(showNotice = true) {
      this.availableModels = [];
      this.modelFetchLoading = true;
      this.modelFetchMsg = "正在拉取最新可用模型...";
      try {
        const resp = await fetch("/api/settings/models", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ai: this.settingsForm.ai }),
        });
        const data = await resp.json();
        if (data.ok && Array.isArray(data.models) && data.models.length > 0) {
          this.availableModels = data.models;
          this.modelFetchMsg = data.message;
          const activeField = this.settingsForm.ai.mode === "gemini"
            ? this.settingsForm.ai.gemini
            : this.settingsForm.ai.openai_compat;
          if (activeField.model && !this.availableModels.some((m) => m.id === activeField.model)) {
            this.availableModels.unshift({ id: activeField.model, label: `${activeField.model} (当前设置)` });
          }
        } else {
          this.modelFetchMsg = showNotice ? (data.message || "未拉取到模型列表，可手动填写") : "";
        }
      } catch (_) {
        this.modelFetchMsg = showNotice ? "拉取模型失败，请检查网络或代理" : "";
      } finally {
        this.modelFetchLoading = false;
      }
    },

    async probeModels() {
      this.modelProbeLoading = true;
      this.modelProbeMsg = "正在实测当前可用模型与延迟...";
      this.modelProbeResults = [];
      try {
        const resp = await fetch("/api/settings/probe-models", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ai: this.settingsForm.ai }),
        });
        const data = await resp.json();
        this.modelProbeResults = data.results || [];
        this.modelProbeMsg = data.message || "";
        if (data.recommended_model && !data.current_callable) {
          this.showToast(`当前模型不可用，推荐选用性价比最高模型: ${data.recommended_model}`);
        }
      } catch (_) {
        this.modelProbeMsg = "检测失败，请检查网络或代理";
      } finally {
        this.modelProbeLoading = false;
      }
    },

    selectProbedModel(modelId) {
      if (this.settingsForm.ai.mode === "gemini") {
        this.settingsForm.ai.gemini.model = modelId;
      } else {
        this.settingsForm.ai.openai_compat.model = modelId;
      }
      this.showToast(`已选中 ${modelId}，点击「应用」生效`);
    },

    resetActivePromptToDefault() {
      const key = this.activePromptTab || "image_vision";
      const defVal = this.defaultAiPrompts?.[key] || "";
      if (!this.settingsForm.ai.prompts) {
        this.settingsForm.ai.prompts = { image_vision: "", video_vision: "", chat_assistant: "", include_voice_in_vision: false };
      }
      this.settingsForm.ai.prompts[key] = defVal;
      this.showToast("已恢复该项默认提示词，点击底部「应用」生效");
    },

    async fetchCacheStats() {
      const resp = await fetch("/api/cache/stats");
      if (!resp.ok) return;
      const stats = await resp.json();
      if (!this.clientConfig.is_mac_server && (this.macHelper.online || this.clientEnv.online)) {
        try {
          const hResp = await fetch(`${this.clientConfig.mac_helper_url}/cache/stats`, {
            mode: "cors",
            signal: AbortSignal.timeout(3000),
          });
          if (hResp.ok) {
            const h = await hResp.json();
            const hw = h.whisper || {};
            const ht = h.tmp || {};
            stats.whisper = {
              bytes: Number(stats.whisper?.bytes || 0) + Number(hw.bytes || 0),
              count: Number(stats.whisper?.count || 0) + Number(hw.count || 0),
              path: hw.path || "",
            };
            stats.tmp = {
              bytes: Number(stats.tmp?.bytes || 0) + Number(ht.bytes || 0),
              count: Number(stats.tmp?.count || 0) + Number(ht.count || 0),
              path: ht.path || "",
            };
            stats.total_cache_bytes = Number(stats.total_cache_bytes || 0) + Number(hw.bytes || 0) + Number(ht.bytes || 0);
            stats._helper_cache = true;
          }
        } catch (_) {}
      }
      this.cacheStats = stats;
    },

    async clearTmpCache() {
      this.cacheActionLoading = "tmp";
      this.cacheActionBanner = { type: "running", message: "正在清理双端临时工作区缓存..." };
      let freed = 0;
      try {
        const resp = await fetch("/api/cache/clear-tmp", { method: "POST" });
        if (resp.ok) {
          const data = await resp.json();
          freed += Number(data.freed_bytes || 0);
        }
        if (!this.clientConfig.is_mac_server && (this.macHelper.online || this.clientEnv.online)) {
          try {
            const hResp = await fetch(`${this.clientConfig.mac_helper_url}/cache/clear-tmp`, { method: "POST", mode: "cors" });
            if (hResp.ok) {
              const hData = await hResp.json();
              freed += Number(hData.freed_bytes || 0);
            }
          } catch (_) {}
        }
        await this.fetchCacheStats();
        const msg = `已清理临时缓存，释放 ${this.formatBytes(freed)}`;
        this.cacheActionBanner = { type: "success", message: msg };
        this.showToast(msg);
      } finally {
        this.cacheActionLoading = "";
      }
    },

    async clearWhisperCache() {
      this.cacheActionLoading = "whisper";
      this.cacheActionBanner = { type: "running", message: "正在清理语音模型缓存..." };
      let freed = 0;
      try {
        const resp = await fetch("/api/cache/clear-whisper", { method: "POST" });
        if (resp.ok) {
          const data = await resp.json();
          freed += Number(data.freed_bytes || 0);
        }
        if (!this.clientConfig.is_mac_server && (this.macHelper.online || this.clientEnv.online)) {
          try {
            const hResp = await fetch(`${this.clientConfig.mac_helper_url}/cache/clear-whisper`, { method: "POST", mode: "cors" });
            if (hResp.ok) {
              const hData = await hResp.json();
              freed += Number(hData.freed_bytes || 0);
            }
          } catch (_) {}
        }
        await this.fetchCacheStats();
        const msg = `已清理语音模型缓存，释放 ${this.formatBytes(freed)}`;
        this.cacheActionBanner = { type: "success", message: msg };
        this.showToast(msg);
      } finally {
        this.cacheActionLoading = "";
      }
    },

    async clearAllProxies() {
      this.cacheActionLoading = "proxies";
      this.cacheActionBanner = { type: "running", message: "正在清理 720p 预览代理..." };
      try {
        const resp = await fetch("/api/cache/clear-proxies", { method: "POST" });
        if (resp.ok) {
          const data = await resp.json();
          await this.fetchCacheStats();
          await this.loadBootstrap();
          await this.reloadData();
          const msg = `已清理 ${data.removed} 个 720p 代理，释放 ${this.formatBytes(data.freed_bytes || 0)}`;
          this.cacheActionBanner = { type: "success", message: msg };
          this.showToast(msg);
        }
      } finally {
        this.cacheActionLoading = "";
      }
    },

    async rebuildThumbs() {
      await this.rebuildThumbsForAssets(null);
    },

    async syncMissingAssets() {
      this.cacheActionLoading = "sync_missing";
      this.cacheActionBanner = { type: "running", message: "正在核对在线磁盘原片，同步清理已删除文件..." };
      try {
        const resp = await fetch("/api/maintenance/sync-missing", { method: "POST" });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          const err = data.detail || "同步校验失败";
          this.cacheActionBanner = { type: "error", message: err };
          this.showToast(err, "error");
          return;
        }
        if (data.stats) this.cacheStats = data.stats;
        else await this.fetchCacheStats();
        await Promise.all([this.loadBootstrap(), this.reloadData()]);

        const purged = Number(data.purged_count || 0);
        const aborted = Array.isArray(data.aborted_mounts) ? data.aborted_mounts : [];
        let msg = "";
        if (purged > 0) {
          msg = `已核对 ${data.checked || 0} 条原片，同步清理 ${purged} 条外部已删记录（释放缓存 ${this.formatBytes(data.freed_bytes || 0)}）`;
        } else {
          msg = `已核对 ${data.checked || 0} 条在线原片，所有文件均存在，无需清理`;
        }
        if (aborted.length > 0) {
          const detail = aborted.map((x) => `${x.mount_id}(${x.missing_count}/${x.total_count})`).join("、");
          msg += `；⚠️ 触发大比例熔断保护已跳过: ${detail}`;
        }
        this.cacheActionBanner = { type: "success", message: msg };
        this.showToast(msg);
      } finally {
        this.cacheActionLoading = "";
      }
    },

    async rebuildThumbsForAssets(assetIds = null) {
      const cleanIds = Array.isArray(assetIds)
        ? [...new Set(assetIds.map((x) => Number(x)).filter((x) => x > 0))]
        : null;
      if (cleanIds !== null && !cleanIds.length) {
        this.showToast("请先勾选至少一条素材", "error");
        return;
      }
      if (cleanIds === null) {
        if (!confirm("确定由 Mac 本机重新生成全库缩略图吗？（将自动修复 HDR 偏色并清理旧缩略图缓存）")) return;
        if (this.$refs.settingsDialog?.open) this.$refs.settingsDialog.close();
      }

      if (this.shouldUseMacCompute()) {
        await this.runBrowserMacRebuildThumbs(cleanIds);
        return;
      }
      if (!this.clientConfig.has_processing_libs) {
        this.showToast("重建缩略图需使用 Mac 本机算力，请先唤醒右上角「本机助手」", "error");
        return;
      }
      const resp = await fetch("/api/cache/rebuild-thumbs", { method: "POST" });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        this.showToast(data.detail || "启动缩略图重建失败", "error");
        return;
      }
      this.showToast("已启动缩略图重建任务");
      this.dismissedJobId = "";
      this.setJobCollapsed(false);
      this.startJobPolling();
    },

    async runBrowserMacRebuildThumbs(assetIds = null) {
      if (this.browserJobRunning) {
        return this._enqueueMacJob("runBrowserMacRebuildThumbs", Array.from(arguments));
      }
      const abortSignal = this._initMacJobExecution();
      this.browserJobRunning = true;
      if (this.jobPollTimer) {
        clearInterval(this.jobPollTimer);
        this.jobPollTimer = null;
      }
      this.activeJobSource = "server";
      this.dismissedJobId = "";
      this.setJobCollapsed(false);
      this.showJobDock = true;

      const helperBase = this.clientConfig.mac_helper_url;
      this.currentJob = {
        job_id: "mac_rethumb_" + Date.now(),
        title: assetIds ? `Mac 批量重建缩略图 (${assetIds.length} 条)` : "Mac 全库重建缩略图（HDR→709）",
        status: "running",
        total: 0,
        completed: 0,
        processed: 0,
        skipped: 0,
        errors: 0,
        current_file: "",
        current_stage: "preparing",
        current_stage_label: "正在拉取待重建缩略图清单...",
        pending_items: [],
        created_asset_ids: [],
        can_rollback: false,
        recent_logs: [],
        started_at: new Date().toISOString(),
        finished_at: "",
        error_message: "",
      };

      try {
        const candResp = await fetch("/api/worker/thumb-candidates", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ asset_ids: assetIds }),
          signal: abortSignal,
        });
        const candData = await candResp.json().catch(() => ({}));
        if (!candResp.ok || !candData.ok) {
          throw new Error(candData.detail || "获取待重建缩略图清单失败");
        }
        const items = candData.items || [];
        this.currentJob.total = items.length;
        this.currentJob.pending_items = items.map((it, i) => ({
          key: `rethumb_${it.id || i}_${i}`,
          label: it.filename || it.source_path || `第 ${i + 1} 项`,
          _item: it,
        }));
        if (!items.length) {
          this.currentJob.status = "completed";
          this.currentJob.current_stage = "completed";
          this.currentJob.current_stage_label = "暂无可重建缩略图的素材";
          this.currentJob.finished_at = new Date().toISOString();
          this._archiveBrowserJob();
          this.showToast("暂无可重建缩略图的素材");
          return;
        }

        let stepIdx = 0;
        while (this.currentJob.pending_items.length > 0) {
          if (this.jobCancelRequested) break;
          const entry = this.currentJob.pending_items.shift();
          const item = entry._item;
          this.currentJob.current_file = item.filename;
          this.currentJob.current_stage = "extracting";
          this.currentJob.current_stage_label = "Mac 本机正在按 Rec.709 重新抽帧并生成缩略图...";

          try {
            const procResp = await fetch(`${helperBase}/compute/thumbs-one`, {
              method: "POST",
              mode: "cors",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ asset: item }),
              signal: abortSignal,
            });
            const procData = await procResp.json().catch(() => ({}));
            if (!procResp.ok || !procData.ok || !(procData.thumbs || []).length) {
              throw new Error(procData.error || "Mac 本机抽帧失败");
            }

            const fd = new FormData();
            for (const t of procData.thumbs) {
              const artResp = await fetch(`${helperBase}/compute/artifact/${t.artifact_id}?cleanup=1`, { mode: "cors", signal: abortSignal });
              if (artResp.ok) {
                const blob = await artResp.blob();
                fd.append("thumbs", blob, t.name);
              }
            }

            this.currentJob.current_stage_label = "正在保存缩略图并清理旧缓存...";
            const upResp = await fetch(`/api/worker/upload-thumbs/${item.id}`, { method: "POST", body: fd });
            const upData = await upResp.json().catch(() => ({}));
            if (!upResp.ok || !upData.ok) {
              throw new Error(upData.detail || "更新缩略图失败");
            }
            this.syncAssetInList(upData.item);
            if (this.activeAsset && this.activeAsset.id === item.id) {
              this.activeAsset = upData.item;
            }
            this.currentJob.completed += 1;
            this.currentJob.processed += 1;
            this.currentJob.recent_logs.unshift({ file: item.filename, stage: "done", label: "缩略图已刷新" });
          } catch (err) {
            if (err?.name === "AbortError" || this.jobCancelRequested) {
              break;
            }
            this.currentJob.completed += 1;
            this.currentJob.errors += 1;
            const errMsg = String(err?.message || err || "重建失败").slice(0, 60);
            this.currentJob.recent_logs.unshift({ file: item.filename, stage: "error", label: errMsg });
          }
          this.currentJob.recent_logs = this.currentJob.recent_logs.slice(0, 50);
          stepIdx += 1;
          if (!this.jobCancelRequested && (stepIdx % 5 === 0 || this.currentJob.pending_items.length === 0)) {
            await Promise.all([this.loadBootstrap(), this.fetchCacheStats()]);
          }
        }

        if (this.jobCancelRequested) {
          await this._finalizeCancelledMacJob();
          return;
        }

        this.currentJob.status = "completed";
        this.currentJob.current_stage = "completed";
        this.currentJob.current_stage_label = `缩略图重建完成（成功 ${this.currentJob.processed}，失败 ${this.currentJob.errors}）`;
        this.currentJob.finished_at = new Date().toISOString();
        this._archiveBrowserJob();
        this.selectedIds = [];
        this.showToast(`缩略图重建完成：成功 ${this.currentJob.processed} 条（旧缓存已自动清理）`);
      } catch (err) {
        if (err?.name === "AbortError" || this.jobCancelRequested) {
          await this._finalizeCancelledMacJob();
          return;
        }
        const msg = String(err?.message || err || "重建缩略图异常");
        this.currentJob.status = "failed";
        this.currentJob.current_stage = "failed";
        this.currentJob.error_message = msg;
        this.currentJob.current_stage_label = `失败: ${msg}`;
        this.currentJob.finished_at = new Date().toISOString();
        this._archiveBrowserJob();
        this.showToast(msg, "error");
      } finally {
        this._finishMacJobCleanup();
      }
    },

    async saveSettings(closeAfter = true) {
      if (this.settingsSaving) return;
      this.settingsSaving = true;
      try {
        this.settingsForm.asr.positive_keywords = this.asrWordsForm.positiveStr
          .split(/[,，、]+/)
          .map((s) => s.trim())
          .filter(Boolean);
        this.settingsForm.asr.negative_keywords = this.asrWordsForm.negativeStr
          .split(/[,，、]+/)
          .map((s) => s.trim())
          .filter(Boolean);
        this.settingsForm.scanner = {
          path_stopwords: this.scannerStopwordsStr
            .split(/[,，、]+/)
            .map((s) => s.trim())
            .filter(Boolean),
        };
        const resp = await fetch("/api/settings", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(this.settingsForm),
          signal: AbortSignal.timeout(30000),
        });
        if (resp.ok) {
          let saveData = {};
          try { saveData = await resp.json(); } catch (_) {}
          this.audioPluginEnabled = Boolean(this.settingsForm.audio_plugin?.enabled);
          this.packagingPluginEnabled = Boolean(this.settingsForm.packaging_plugin?.enabled);
          if (this.activeMacWorkerConfig) {
            this.activeMacWorkerConfig.scanner = {
              ...(this.activeMacWorkerConfig.scanner || {}),
              path_stopwords: [...(this.settingsForm.scanner?.path_stopwords || [])],
            };
          }
          if (saveData.audio_vault_scan_started) {
            this.showToast("设置已保存，正在自动扫描新音频母库建库...");
            this.pollAudioVaultScan();
          } else {
            this.showToast(closeAfter ? "设置已保存" : "设置已应用");
          }
          if (closeAfter) {
            this.$refs.settingsDialog.close();
          }
          Promise.all([this.loadBootstrap(), this.reloadData({ silent: true }), this.fetchAiStatus()]).catch(() => {});
        } else {
          this.showToast("设置保存失败或超时，请重试", "error");
        }
      } catch (_) {
        this.showToast("设置保存失败或超时，请重试", "error");
      } finally {
        this.settingsSaving = false;
      }
    },

    async testAiConnection() {
      this.aiTestLoading = true;
      this.aiTestMsg = "正在测试连通性...";
      this.aiTestMsgOk = true;
      try {
        const resp = await fetch("/api/settings/test-ai", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ai: this.settingsForm.ai }),
          signal: AbortSignal.timeout(25000),
        });
        const data = await resp.json().catch(() => ({}));
        this.aiTestMsgOk = Boolean(data.ok);
        this.aiTestMsg = data.message || (resp.ok ? "" : "测试请求失败");
      } catch (err) {
        this.aiTestMsgOk = false;
        this.aiTestMsg = (err && (err.name === "TimeoutError" || err.name === "AbortError"))
          ? "连通性测试超时（25 秒），请检查网络或代理"
          : "测试请求异常，请检查网络";
      } finally {
        this.aiTestLoading = false;
      }
    },

    // ==================================================================
    // Mac Helper Local Integration & cosmosvault:// Wake
    // ==================================================================
    async checkMacHelper(notify = false) {
      const url = `${this.clientConfig.mac_helper_url}/health`;
      try {
        const resp = await fetch(url, { mode: "cors" });
        if (resp.ok) {
          const data = await resp.json();
          this.macHelper = { online: true, fcp_installed: data.fcp_installed, root_mounted: data.root_mounted };
          if (notify) this.showToast("Mac 本机联动助手连接正常");
          return true;
        }
      } catch (_) {}
      this.macHelper = { online: false, fcp_installed: false, root_mounted: false };
      if (notify) this.showToast("本机助手未在线，正在尝试通过 cosmosvault:// 唤醒...", "error");
      return false;
    },

    async handleHelperClick() {
      const ok = await this.checkMacHelper(false);
      if (ok) {
        await this.checkClientEnv(false);
        this.showToast("Mac 本机联动助手已在线");
        return;
      }
      // Attempt zero-terminal URL scheme wake via user-gesture anchor click
      const link = document.createElement("a");
      link.href = "cosmosvault://start";
      link.style.display = "none";
      document.body.appendChild(link);
      link.click();
      setTimeout(() => link.remove(), 400);
      this.showToast("正在尝试唤醒本机助手...");
      [1000, 2200].forEach((delay, idx) => {
        setTimeout(async () => {
          if (idx > 0 && this.macHelper.online) return;
          const alive = await this.checkMacHelper(false);
          if (alive) {
            await this.checkClientEnv(false);
            if (this.$refs.settingsDialog?.open) {
              await this.fetchCacheStats();
            }
            this.showToast("Mac 本机联动助手唤醒成功");
          } else if (idx === 1) {
            this.openHelperInstallModal("未检测到本机助手，可能是尚未在这台电脑上安装（只需安装一次，以后可自动唤醒）。");
          }
        }, delay);
      });
    },

    async macReveal(asset) {
      await this._callMacHelper(
        "/reveal",
        { source_path: asset.source_path, mount_id: asset.mount_id, relative_path: asset.relative_path },
        "已在访达中定位原片"
      );
    },

    openFcpDupDialog(asset, data) {
      this.fcpDupAlert = {
        filename: asset?.filename || "",
        library: String(data?.auto_library_stem || data?.auto_library || "").replace(/\.fcpbundle$/i, ""),
        event: String(data?.existing_event || ""),
        keywords: Array.isArray(data?.existing_keywords) ? data.existing_keywords.filter(Boolean) : [],
      };
      const dlg = this.$refs.fcpDupDialog;
      if (dlg && !dlg.open) dlg.showModal();
    },

    async activateFcpFromDupDialog() {
      const dlg = this.$refs.fcpDupDialog;
      if (dlg && dlg.open) dlg.close();
      try {
        await fetch(`${this.clientConfig.mac_helper_url}/activate-fcp`, { method: "POST", mode: "cors" });
        return;
      } catch (_) {}
      if (this.clientConfig.is_mac_server) {
        try {
          await fetch("/api/system/activate-fcp", { method: "POST" });
        } catch (_) {}
      }
    },

    onModalVideoTimeUpdate(vid) {
      if (!vid) return;
      this.modalVideoTime = Number(vid.currentTime || 0);
      const d = Number(vid.duration || 0);
      if (d > 0 && Number.isFinite(d)) {
        this.modalVideoDuration = d;
      }
      if (!this.modalSkim.active && !this.modalSkim.dragging && d > 0) {
        this.modalSkim.time = this.modalVideoTime;
        this.modalSkim.ratio = Math.max(0, Math.min(1, this.modalVideoTime / d));
      }
    },

    _computeModalBarTarget(e) {
      const rect = e.currentTarget?.getBoundingClientRect?.();
      const vid = this.$refs.modalVideo || document.querySelector("#assetDialog video");
      const dur = Math.max(0.1, Number(vid?.duration || this.modalVideoDuration || this.activeAsset?.duration || 0));
      if (!rect || rect.width <= 0 || !vid || dur <= 0.1) return null;
      const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
      const target = ratio * dur;
      return { vid, dur, ratio, target };
    },

    _applyModalSkimSeek(vid, target, force = false) {
      const now = performance.now();
      if (!force && (now - this.modalSkim.lastSeekAt < 40 || vid.seeking)) return;
      this.modalSkim.lastSeekAt = now;
      try {
        vid.currentTime = target;
      } catch (_) {}
    },

    onModalSkimMove(e) {
      if (!this.activeAsset || this.activeAsset.media_type !== "video" || this.videoError) return;
      const info = this._computeModalBarTarget(e);
      if (!info) return;
      const { vid, dur, ratio, target } = info;
      if (document.activeElement === vid && typeof vid.blur === "function") {
        vid.blur();
      }
      this.modalSkim.active = true;
      this.modalSkim.ratio = ratio;
      this.modalSkim.time = target;
      this.modalVideoTime = target;
      this.modalVideoDuration = dur;

      if (this.modalSkim.dragging) {
        this._applyModalSkimSeek(vid, target, true);
        return;
      }

      try {
        if (!vid.paused) vid.pause();
      } catch (_) {}
      this._applyModalSkimSeek(vid, target, false);

      if (this.modalSkim.resumeTimer) clearTimeout(this.modalSkim.resumeTimer);
      this.modalSkim.resumeTimer = setTimeout(() => {
        if (this.modalSkim.active && !this.modalSkim.dragging && this.$refs.assetDialog?.open && vid.paused) {
          vid.play().catch(() => {});
        }
      }, 260);
    },

    onModalSkimLeave() {
      if (this.modalSkim.resumeTimer) {
        clearTimeout(this.modalSkim.resumeTimer);
        this.modalSkim.resumeTimer = null;
      }
      if (!this.modalSkim.dragging) {
        this.modalSkim.active = false;
      }
    },

    startModalScrub(e) {
      if (!this.activeAsset || this.activeAsset.media_type !== "video" || this.videoError) return;
      e.preventDefault();
      const info = this._computeModalBarTarget(e);
      if (!info) return;
      const { vid, dur, ratio, target } = info;
      if (document.activeElement === vid && typeof vid.blur === "function") {
        vid.blur();
      }
      if (this.modalSkim.resumeTimer) {
        clearTimeout(this.modalSkim.resumeTimer);
        this.modalSkim.resumeTimer = null;
      }
      this.modalSkim.active = true;
      this.modalSkim.dragging = true;
      this.modalSkim.ratio = ratio;
      this.modalSkim.time = target;
      this.modalVideoTime = target;
      this.modalVideoDuration = dur;
      try { e.currentTarget.setPointerCapture(e.pointerId); } catch (_) {}
      try { vid.pause(); } catch (_) {}
      this._applyModalSkimSeek(vid, target, true);
    },

    endModalScrub(e) {
      if (!this.modalSkim.dragging) return;
      this.modalSkim.dragging = false;
      try { e.currentTarget.releasePointerCapture(e.pointerId); } catch (_) {}
      const info = this._computeModalBarTarget(e);
      if (info) {
        this.modalSkim.ratio = info.ratio;
        this.modalSkim.time = info.target;
        this.modalVideoTime = info.target;
        this._applyModalSkimSeek(info.vid, info.target, true);
      }
    },

    seekModalByBar(e) {
      const info = this._computeModalBarTarget(e);
      if (!info) return;
      this.modalSkim.ratio = info.ratio;
      this.modalSkim.time = info.target;
      this.modalVideoTime = info.target;
      this._applyModalSkimSeek(info.vid, info.target, true);
    },

    async macImportFcp(asset) {
      if (this.modalFcpImporting) return;
      this.modalFcpImporting = true;
      const inModal = Boolean(this.$refs.assetDialog?.open && this.activeAsset && this.activeAsset.id === asset?.id);
      const payload = {
        source_path: asset.source_path,
        mount_id: asset.mount_id,
        relative_path: asset.relative_path,
        filename: asset.filename,
        duration: asset.duration || 0,
        width: asset.width || 1920,
        height: asset.height || 1080,
        fps: asset.fps || 30,
        has_audio: Boolean(asset.has_audio),
        media_type: asset.media_type || "video",
        user_notes: asset.user_notes || "",
        tags: Array.isArray(asset.tags) ? asset.tags : [],
        category_name: asset.category_name || "",
        marks: Array.isArray(asset.marks) ? asset.marks : [],
        start_tc: asset.start_tc || "",
        start_tc_rate: asset.start_tc_rate || "",
      };
      const helperUrl = `${this.clientConfig.mac_helper_url}/import-fcp`;
      try {
        try {
          const resp = await fetch(helperUrl, {
            method: "POST",
            mode: "cors",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          });
          const data = await resp.json().catch(() => ({}));
          if (resp.ok && data.ok) {
            this.macHelper.online = true;
            if (data.already_in_library) {
              this.openFcpDupDialog(asset, data);
              return;
            }
            const kwPart = data.primary_keyword ? `（事件「历史资产」· 关键词 #${data.primary_keyword}）` : "";
            const libMsg = data.auto_library ? `，自动定位「${data.auto_library}」` : "，请在 FCP 确认目标资源库";
            const msg = `已通过 FCPXML 零拷贝导入${kwPart}${libMsg}`;
            if (inModal) {
              this.modalJobBannerType = "success";
              this.modalJobBannerMsg = "✓ " + msg;
            }
            this.showToast(msg);
            return;
          }
          const errMsg = data.error || "导入 Final Cut Pro 失败";
          if (inModal) {
            this.modalJobBannerType = "error";
            this.modalJobBannerMsg = errMsg;
          }
          this.showToast(errMsg, "error");
          return;
        } catch (_) {}

        if (this.clientConfig.is_mac_server) {
          const fb = await fetch("/api/system/import-fcp", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          });
          const fdata = await fb.json().catch(() => ({}));
          if (fb.ok && fdata.ok) {
            if (fdata.already_in_library) {
              this.openFcpDupDialog(asset, fdata);
              return;
            }
            const kwPart = fdata.primary_keyword ? `（事件「历史资产」· 关键词 #${fdata.primary_keyword}）` : "";
            const libMsg = fdata.auto_library ? `，自动定位「${fdata.auto_library}」` : "，请在 FCP 确认目标资源库";
            const msg = `已通过 FCPXML 导入${kwPart}${libMsg}`;
            if (inModal) {
              this.modalJobBannerType = "success";
              this.modalJobBannerMsg = "✓ " + msg;
            }
            this.showToast(msg);
            return;
          }
          const errMsg = fdata.detail || "导入 FCP 失败";
          if (inModal) {
            this.modalJobBannerType = "error";
            this.modalJobBannerMsg = errMsg;
          }
          this.showToast(errMsg, "error");
          return;
        }
        this.macHelper.online = false;
        this.handleHelperClick();
      } finally {
        this.modalFcpImporting = false;
      }
    },

    async _callMacHelper(endpoint, payload, okMsg) {
      const url = `${this.clientConfig.mac_helper_url}${endpoint}`;
      try {
        const resp = await fetch(url, {
          method: "POST",
          mode: "cors",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await resp.json().catch(() => ({}));
        if (resp.ok && data.ok) {
          this.macHelper.online = true;
          this.showToast(okMsg);
        } else {
          this.showToast(data.error || "本机联动执行失败", "error");
        }
      } catch (_) {
        this.macHelper.online = false;
        this.handleHelperClick();
      }
    },

    // Global & Player Keyboard Shortcuts
    handleGlobalKey(e) {
      const tag = ((e.target && e.target.tagName) || "").toLowerCase();
      const inInput = tag === "input" || tag === "textarea" || tag === "select" || Boolean(e.target?.isContentEditable);

      if (e.key === "/" && !inInput && !this.$refs.assetDialog.open) {
        e.preventDefault();
        this.$refs.searchInput?.focus();
        return;
      }

      if (!inInput && !e.metaKey && !e.ctrlKey && !e.altKey) {
        const codeMap = { KeyI: "i", KeyO: "o", KeyX: "x" };
        const k = codeMap[e.code] || (e.key || "").toLowerCase();
        if (k === "i" || k === "o" || k === "x") {
          if (this.handleMarkKey(k)) {
            e.preventDefault();
            e.stopPropagation();
            return;
          }
        }
      }

      if (this.$refs.assetDialog?.open && !inInput) {
        const vid = this.$refs.modalVideo || document.querySelector("#assetDialog video");
        if (!vid || this.activeAsset?.media_type !== "video") return;
        if (e.code === "Space") {
          e.preventDefault();
          e.stopPropagation();
          if (this.modalSkim.resumeTimer) {
            clearTimeout(this.modalSkim.resumeTimer);
            this.modalSkim.resumeTimer = null;
          }
          if (vid.paused) vid.play().catch(() => {});
          else vid.pause();
        } else if (e.key === "ArrowLeft") {
          e.preventDefault();
          e.stopPropagation();
          vid.currentTime = Math.max(0, vid.currentTime - (e.shiftKey ? 5 : 1));
        } else if (e.key === "ArrowRight") {
          e.preventDefault();
          e.stopPropagation();
          vid.currentTime = Math.min(vid.duration || 99999, vid.currentTime + (e.shiftKey ? 5 : 1));
        }
      }
    },

    // ---- Browser I/O range marking → FCPXML keyword ranges ----
    _markTarget() {
      if (this.$refs.assetDialog?.open) {
        const a = this.activeAsset;
        const vid = this.$refs.modalVideo || document.querySelector("#assetDialog video");
        if (a && a.media_type === "video" && vid) {
          const curTime = (this.modalSkim.active || this.modalSkim.dragging)
            ? Number(this.modalSkim.time || 0)
            : Number(vid.currentTime || this.modalVideoTime || 0);
          return { asset: a, time: curTime, dur: vid.duration || this.modalVideoDuration || a.duration || 0 };
        }
        return null;
      }
      const id = this.hoverPreview.assetId;
      if (!id) return null;
      const asset = this.assets.find((x) => x.id === id);
      const vid = document.querySelector("video.card-hover-video");
      if (!asset || !vid || asset.media_type !== "video") return null;
      return { asset, time: vid.currentTime || 0, dur: vid.duration || asset.duration || 0 };
    },

    handleMarkKey(k) {
      const t = this._markTarget();
      if (!t) return false;
      const asset = t.asset;
      const marks = Array.isArray(asset.marks) ? [...asset.marks] : [];
      if (k === "i") {
        this.markDraft = { assetId: asset.id, inTime: Math.round(t.time * 1000) / 1000 };
        this.showToast(`入点 ${this.formatTimecode(t.time)}（按 O 打出点）`);
        return true;
      }
      if (k === "o") {
        const inT = this.markDraft.assetId === asset.id && this.markDraft.inTime !== null ? this.markDraft.inTime : 0;
        const outT = Math.round(t.time * 1000) / 1000;
        if (outT - inT < 0.1) {
          this.showToast("出点需晚于入点，请先按 I 或移动播放头", "error");
          return true;
        }
        marks.push({ in: inT, out: outT });
        this.markDraft = { assetId: null, inTime: null };
        this.saveMarks(asset, marks, `已标记区间 ${this.formatTimecode(inT)} – ${this.formatTimecode(outT)}（共 ${marks.length} 段）`);
        return true;
      }
      if (k === "x") {
        if (!marks.length) return true;
        marks.pop();
        this.saveMarks(asset, marks, marks.length ? `已撤销最后一段（剩 ${marks.length} 段）` : "已清除全部入出点区间");
        return true;
      }
      return false;
    },

    async saveMarks(asset, marks, okMsg = "") {
      const prev = Array.isArray(asset.marks) ? asset.marks : [];
      asset.marks = marks.map((m) => ({ in: m.in, out: m.out })).sort((a, b) => a.in - b.in);
      if (this.activeAsset && this.activeAsset.id === asset.id) this.activeAsset.marks = asset.marks;
      try {
        const resp = await fetch(`/api/assets/${asset.id}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ marks: asset.marks }),
        });
        if (!resp.ok) throw new Error("save failed");
        const data = await resp.json();
        asset.marks = data.item.marks || [];
        if (this.activeAsset && this.activeAsset.id === asset.id) this.activeAsset.marks = asset.marks;
        if (okMsg) this.showToast(okMsg);
      } catch (_) {
        asset.marks = prev;
        if (this.activeAsset && this.activeAsset.id === asset.id) this.activeAsset.marks = prev;
        this.showToast("保存入出点失败", "error");
      }
    },

    removeMark(asset, idx) {
      const marks = [...(asset.marks || [])];
      marks.splice(idx, 1);
      this.saveMarks(asset, marks);
    },

    seekModalTo(sec) {
      const vid = this.$refs.modalVideo || document.querySelector("#assetDialog video");
      if (vid) {
        vid.currentTime = Math.max(0, sec);
        this.modalVideoTime = vid.currentTime;
      }
    },

    formatTimecode(sec) {
      const s = Math.max(0, Number(sec) || 0);
      const m = Math.floor(s / 60);
      const r = s - m * 60;
      return `${String(m).padStart(2, "0")}:${r.toFixed(1).padStart(4, "0")}`;
    },

    exportFcpxml(ids) {
      const clean = [...new Set((ids || []).map(Number).filter((x) => x > 0))];
      if (!clean.length) {
        this.showToast("请先选择素材", "error");
        return;
      }
      const a = document.createElement("a");
      a.href = `/api/export/fcpxml?ids=${clean.join(",")}`;
      a.download = "";
      document.body.appendChild(a);
      a.click();
      a.remove();
      this.showToast("已导出 FCPXML，双击或拖入 Final Cut Pro 即可（区间将作为关键词范围）");
    },

    formatDuration(sec) {
      const s = Math.max(0, Math.round(Number(sec) || 0));
      const h = Math.floor(s / 3600);
      const m = Math.floor((s % 3600) / 60);
      const r = s % 60;
      if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
      return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
    },

    formatBytes(bytes) {
      const b = Number(bytes) || 0;
      if (b < 1024) return `${b} B`;
      if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`;
      if (b < 1024 * 1024 * 1024) return `${(b / 1024 / 1024).toFixed(1)} MB`;
      return `${(b / 1024 / 1024 / 1024).toFixed(2)} GB`;
    },

    formatTokens(n) {
      const v = Number(n) || 0;
      if (v >= 1000000) return `${(v / 1000000).toFixed(2)}M`;
      if (v >= 1000) return `${(v / 1000).toFixed(1)}K`;
      return String(v);
    },

    formatCostUsd(usd) {
      const u = Number(usd) || 0;
      if (u <= 0) return "$0.00";
      if (u < 0.0001) return `$${u.toFixed(6)}`;
      if (u < 0.01) return `$${u.toFixed(4)}`;
      return `$${u.toFixed(3)}`;
    },
  };
}
