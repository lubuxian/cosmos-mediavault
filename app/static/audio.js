function audioVaultApp() {
  return {
    activeTab: "local",
    scopeMode: "all",
    siteName: "空影",
    multiChannelEnabled: false,
    macHelperOnline: false,
    helperUrl: "http://127.0.0.1:18923",

    bootStats: {},
    musicCategories: [],
    sfxCategories: [],
    audioItems: [],
    localTotal: 0,
    loadingLocal: false,
    highlightAudioId: 0,
    selectedIds: [],

    // Adaptive multi-column view scaling (1 - 4 columns per row, shared between Local & Online tabs)
    gridCols: 1,

    filters: {
      q: "",
      audioKind: "",
      category: "",
      sourceOrigin: "",
      bpmFeel: "",
      instrumentalOnly: false,
      favoriteOnly: false,
      page: 1,
      pageSize: 36,
    },

    // Single shared playback engine (strictly 1.0x normal speed, no pitch/speed distortion)
    currentTrackKey: "",
    currentTrackId: 0,
    currentTrackKind: "local",
    currentTrackObj: null,
    isPlaying: false,
    bufferingTrackKey: "",
    currentTime: 0,
    pendingMarkIn: null,
    _decodedPeaksDone: {},

    // FCP-style hover & drag waveform skimmer
    skimmer: {
      key: "",
      ratio: 0,
      timeSec: 0,
      dragging: false,
    },

    // Online search (5 results per page + waveform preview + async progress download)
    onlineQuery: "",
    onlineKind: "",
    onlineLoading: false,
    onlineExpandedQueries: [],
    onlineResults: [],
    onlinePage: 1,
    onlinePageSize: 5,
    onlineDownloadJobs: {},

    // AI Music Script Sync, 3-Container Studio & Resizable Global Audio Drawer
    scriptText: "",
    scriptFileName: "",
    scriptSyncState: { status: "idle", charCount: 0, fileName: "", message: "" },
    scriptPlanning: false,
    scriptPlan: { global_tone: "", segments: [] },
    studioSectionAnchors: [],
    studioMessages: [],
    studioInput: "",
    studioDurationMode: "clip_30s",
    studioInstrumental: true,
    studioBusy: false,
    studioTakes: [],
    committingDraftId: "",
    generatingSegmentIdx: -1,

    showChatDrawer: false,
    isMobileViewport: false,
    chatDrawerWidth: 430,
    chatDrawerResizing: false,
    chatMessages: [],
    chatInput: "",
    chatDurationMode: "clip_30s",
    chatInstrumental: true,
    chatBusy: false,

    // Modals & Mac Helper one-click installer
    importBusy: false,
    importStatusText: "",
    editForm: { id: 0, title_cn: "", audio_kind: "sfx", category: "", mood: "", scope: "common", user_notes: "" },
    helperInstallState: { open: false, downloaded: false, polling: false, connected: false, checking: false, copied: false, timer: null, reason: "" },

    toast: { message: "", timer: null },

    get visibleCategories() {
      const m = (this.musicCategories || []).map((c) => ({ kind: "music", name: c.name, count: c.count }));
      const s = (this.sfxCategories || []).map((c) => ({ kind: "sfx", name: c.name, count: c.count }));
      if (this.filters.audioKind === "music") return m;
      if (this.filters.audioKind === "sfx") return s;
      return [...m, ...s];
    },

    get pagedOnlineResults() {
      const start = (this.onlinePage - 1) * this.onlinePageSize;
      return (this.onlineResults || []).slice(start, start + this.onlinePageSize);
    },

    get onlineTotalPages() {
      return Math.max(1, Math.ceil((this.onlineResults || []).length / this.onlinePageSize));
    },

    audioGridClass() {
      const cols = Math.max(1, Math.min(4, Number(this.gridCols || 1)));
      if (cols === 2) return "grid grid-cols-1 md:grid-cols-2 gap-3";
      if (cols === 3) return "grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3";
      if (cols === 4) return "grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4 gap-3";
      return "grid grid-cols-1 gap-2.5";
    },

    setGridCols(n) {
      const clamped = Math.max(1, Math.min(4, Math.round(Number(n || 1))));
      this.gridCols = clamped;
      try {
        localStorage.setItem("qs_audio_grid_cols", String(clamped));
      } catch (_) {}
    },

    async init() {
      try {
        const savedCols = Number(localStorage.getItem("qs_audio_grid_cols") || 1);
        if (savedCols >= 1 && savedCols <= 4) this.gridCols = savedCols;
        const savedDw = Number(localStorage.getItem("qs_audio_chat_drawer_width") || 430);
        if (savedDw >= 340 && savedDw <= 900) this.chatDrawerWidth = savedDw;
      } catch (_) {}

      const syncViewport = () => {
        this.isMobileViewport = window.innerWidth < 768;
      };
      syncViewport();
      window.addEventListener("resize", syncViewport);

      await Promise.all([this.loadBootstrap(), this.loadAudioAssets(), this.checkMacHelper()]);
    },

    showToast(msg) {
      this.toast.message = String(msg || "");
      clearTimeout(this.toast.timer);
      this.$nextTick(() => {
        const el = this.$refs.audioToast;
        if (el && typeof el.showPopover === "function") {
          try {
            if (el.matches(":popover-open")) el.hidePopover();
            el.showPopover();
          } catch (_) {}
        }
      });
      this.toast.timer = setTimeout(() => {
        const el = this.$refs.audioToast;
        if (el && typeof el.hidePopover === "function") {
          try {
            if (el.matches(":popover-open")) el.hidePopover();
          } catch (_) {}
        }
      }, 3600);
    },

    async copyTextToClipboard(text) {
      if (navigator.clipboard && window.isSecureContext) {
        try {
          await navigator.clipboard.writeText(text);
          return true;
        } catch (_) {}
      }
      try {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        const ok = document.execCommand("copy");
        ta.remove();
        return ok;
      } catch (_) {
        return false;
      }
    },

    async checkMacHelper() {
      try {
        const r = await fetch(`${this.helperUrl}/health`, { mode: "cors" });
        const d = await r.json();
        this.macHelperOnline = Boolean(r.ok && d.ok);
        return this.macHelperOnline;
      } catch (_) {
        this.macHelperOnline = false;
        return false;
      }
    },

    async handleHelperWake() {
      const alive = await this.checkMacHelper();
      if (alive) {
        this.showToast("Mac 本机联动助手在线就绪");
        return;
      }
      try {
        window.location.href = "cosmosvault://wake";
      } catch (_) {}
      this.showToast("正在唤醒 Mac 本机联动助手...");
      setTimeout(async () => {
        const ok = await this.checkMacHelper();
        if (ok) {
          this.showToast("Mac 本机联动助手已上线就绪");
        } else {
          this.openHelperInstallModal("未检测到运行中的 Mac 本机联动助手。如首次在这台 Mac 使用，可点击下方一键下载安装，以后即可在音频库直接访达定位与导入 Final Cut Pro。");
        }
      }, 1600);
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
        this.showToast("已复制一键安装命令，打开「终端」粘贴回车即可安装");
      } else {
        this.showToast("请选中灰框中的命令后按 Command+C 复制");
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
      this.showToast("已开始下载一键安装包，解压后双击即可安装");
    },

    async checkHelperInsideInstallModal(notify = false) {
      this.helperInstallState.checking = true;
      try {
        const alive = await this.checkMacHelper();
        if (alive) {
          this.helperInstallState.connected = true;
          this.helperInstallState.polling = false;
          if (this.helperInstallState.timer) {
            clearInterval(this.helperInstallState.timer);
            this.helperInstallState.timer = null;
          }
          this.showToast("本机联动助手已上线就绪！");
          setTimeout(() => {
            if (this.$refs.helperInstallDialog?.open && this.helperInstallState.connected) {
              this.closeHelperInstallModal();
            }
          }, 1400);
          return true;
        }
        if (notify) {
          this.showToast("暂未检测到本机助手，请确认已完成安装包运行");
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
        reason: reason || "当前 Mac 尚未连接本机联动助手（端口 18923）。视频库与智能音频库共用同一个 Mac 本机助手，只需安装一次，即可直导 Final Cut Pro、访达定位与挑选本机音频。",
      };
      const dlg = this.$refs.helperInstallDialog;
      if (dlg && !dlg.open) dlg.showModal();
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
      if (dlg && dlg.open) dlg.close();
    },

    startResizeChatDrawer(e) {
      e.preventDefault();
      this.chatDrawerResizing = true;
      const startX = e.clientX;
      const startW = this.chatDrawerWidth;
      const maxW = Math.min(900, Math.round(window.innerWidth * 0.88));
      const onMove = (ev) => {
        this.chatDrawerWidth = Math.max(340, Math.min(maxW, startW + (startX - ev.clientX)));
      };
      const onUp = () => {
        this.chatDrawerResizing = false;
        try {
          localStorage.setItem("qs_audio_chat_drawer_width", String(this.chatDrawerWidth));
        } catch (_) {}
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onUp);
      };
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onUp);
    },

    async loadSiteInfo() {
      try {
        const r = await fetch("/api/bootstrap");
        if (r.ok) {
          const d = await r.json();
          if (d?.site?.name) {
            this.siteName = d.site.name;
            document.title = `${d.site.name} · 智能音频库`;
          }
        }
      } catch (_) {}
    },

    async loadBootstrap() {
      const resp = await fetch(`/api/audio/bootstrap?scope_mode=${encodeURIComponent(this.scopeMode)}`);
      const data = await resp.json();
      this.bootStats = data.stats || {};
      this.musicCategories = (data.taxonomy && data.taxonomy.music) || [];
      this.sfxCategories = (data.taxonomy && data.taxonomy.sfx) || [];
      this.multiChannelEnabled = Boolean(data.multi_channel_enabled);
    },

    async loadAudioAssets() {
      this.loadingLocal = true;
      try {
        const p = new URLSearchParams({
          scope_mode: this.scopeMode,
          page: String(this.filters.page),
          page_size: String(this.filters.pageSize),
          semantic: "true",
          sort: "newest",
        });
        if (this.filters.q.trim()) p.set("q", this.filters.q.trim());
        if (this.filters.audioKind) p.set("audio_kind", this.filters.audioKind);
        if (this.filters.category) p.set("category", this.filters.category);
        if (this.filters.sourceOrigin) p.set("source_origin", this.filters.sourceOrigin);
        if (this.filters.bpmFeel) p.set("bpm_feel", this.filters.bpmFeel);
        if (this.filters.instrumentalOnly) p.set("instrumental_only", "true");
        if (this.filters.favoriteOnly) p.set("favorite_only", "true");

        const resp = await fetch(`/api/audio/assets?${p.toString()}`);
        const data = await resp.json();
        this.audioItems = data.items || [];
        this.localTotal = Number(data.total || 0);
      } finally {
        this.loadingLocal = false;
      }
    },

    switchTab(tab) {
      this.activeTab = tab;
      if (tab === "local") {
        this.loadBootstrap();
        this.loadAudioAssets();
      }
    },

    toggleScopeMode() {
      this.scopeMode = "all";
      this.filters.page = 1;
      this.loadBootstrap();
      this.loadAudioAssets();
    },

    selectVirtualSource(origin) {
      this.filters.sourceOrigin = origin;
      this.filters.favoriteOnly = false;
      this.filters.page = 1;
      this.loadAudioAssets();
    },

    toggleFavoriteFilter() {
      this.filters.favoriteOnly = !this.filters.favoriteOnly;
      this.filters.sourceOrigin = "";
      this.filters.page = 1;
      this.loadAudioAssets();
    },

    selectKind(kind) {
      this.filters.audioKind = kind;
      this.filters.category = "";
      this.filters.page = 1;
      this.loadAudioAssets();
    },

    toggleCategoryFilter(kind, name) {
      if (this.filters.category === name && this.filters.audioKind === kind) {
        this.filters.category = "";
      } else {
        this.filters.audioKind = kind;
        this.filters.category = name;
      }
      this.filters.page = 1;
      this.loadAudioAssets();
    },

    originLabel(origin) {
      return { online: "在线", online_archived: "在线", ai: "AI", local: "本地" }[origin] || "本地";
    },

    scopeLabel(scopes) {
      const arr = Array.isArray(scopes) ? scopes : ["common"];
      if (arr.includes("common")) return "🌐 通用";
      return "🌐 通用";
    },

    formatDuration(sec) {
      const v = Math.max(0, Number(sec || 0));
      const mins = Math.floor(v / 60);
      const rem = (v % 60).toFixed(1).padStart(4, "0");
      return `${String(mins).padStart(2, "0")}:${rem}`;
    },

    trackKey(item, kind = "local") {
      if (!item) return "";
      if (kind === "online") return `online:${item.provider}:${item.online_id}`;
      if (kind === "draft") return `draft:${item.draft_id}`;
      return `local:${item.id}`;
    },

    waveKey(item, kind = "local", prefix = "") {
      if (!item) return "";
      if (prefix) {
        const tail = kind === "online" ? `${item.provider}:${item.online_id}` : (kind === "draft" ? item.draft_id : item.id);
        return `${prefix}:${tail}`;
      }
      return this.trackKey(item, kind);
    },

    normalizedPeaks(item, kind = "local") {
      if (Array.isArray(item.waveform_peaks) && item.waveform_peaks.length >= 16) {
        return item.waveform_peaks.slice(0, 96);
      }
      const seed = String(kind === "online" ? item.online_id || item.title_en || 1 : item.id || 1);
      let hash = 0;
      for (let i = 0; i < seed.length; i++) hash = (hash * 31 + seed.charCodeAt(i)) % 9973;
      return Array.from({ length: 96 }, (_, i) => {
        const w = 0.24 + 0.56 * Math.abs(Math.sin((i + 1) * 0.34 + hash) * Math.cos(i * 0.14 + (hash % 7)));
        return Number(Math.max(0.1, Math.min(0.96, w)).toFixed(3));
      });
    },

    markPct(sec, dur) {
      const d = Math.max(0.1, Number(dur || 1));
      return Math.max(0, Math.min(100, (Number(sec || 0) / d) * 100));
    },

    playheadPct(item, kind = "local") {
      if (this.currentTrackKey !== this.trackKey(item, kind)) return 0;
      const d = Math.max(0.1, Number(item.duration || 1));
      return Math.max(0, Math.min(100, (this.currentTime / d) * 100));
    },

    isBarPlayed(item, bIdx, kind = "local") {
      if (this.currentTrackKey !== this.trackKey(item, kind) || !item.duration) return false;
      const ratio = this.currentTime / Math.max(0.1, item.duration);
      return bIdx / 96 <= ratio;
    },

    _enforceNormalSpeed(audioEl) {
      if (!audioEl) return;
      audioEl.defaultPlaybackRate = 1.0;
      audioEl.playbackRate = 1.0;
    },

    _trackSrcUrl(item, kind = "local") {
      if (kind === "online") return item.preview_proxy_url;
      if (kind === "draft") return item.stream_url || `/api/audio/ai/draft/${item.draft_id}/stream`;
      return item.stream_url || `/api/audio/stream/${item.id}`;
    },

    _playAudioSafe(audio, fallbackMsg = "音频暂不可播放") {
      if (!audio) return;
      this._enforceNormalSpeed(audio);
      const p = audio.play();
      if (p && typeof p.catch === "function") {
        p.catch((err) => {
          const msg = String(err?.message || "");
          if (err?.name === "AbortError" || /interrupted|abort/i.test(msg)) {
            return;
          }
          this.bufferingTrackKey = "";
          this.showToast(`试听失败: ${msg || fallbackMsg}`);
        });
      }
    },

    onLoadStart() {
      if (this.currentTrackKey) {
        this.bufferingTrackKey = this.currentTrackKey;
      }
    },

    onAudioError() {
      this.bufferingTrackKey = "";
      this.isPlaying = false;
      if (this.currentTrackObj) {
        this.showToast("音频加载失败，如为海外曲库试听请检查软路由代理连通性后重试");
      }
    },

    async togglePlay(item, kind = "local") {
      if (!item) return;
      const key = this.trackKey(item, kind);
      const audio = this.$refs.player;
      this._enforceNormalSpeed(audio);

      if (this.currentTrackKey === key) {
        if (audio.paused) {
          this._playAudioSafe(audio, "格式不受支持");
        } else {
          audio.pause();
        }
        return;
      }

      this.currentTrackKey = key;
      this.currentTrackKind = kind;
      this.currentTrackId = kind === "local" ? Number(item.id || 0) : 0;
      this.currentTrackObj = item;
      this.currentTime = 0;
      this.pendingMarkIn = null;
      this.bufferingTrackKey = key;

      audio.src = this._trackSrcUrl(item, kind);
      audio.load();
      this._playAudioSafe(audio, "格式或网络源不受支持");
      if (kind === "local") {
        this.maybeRefineCompressedPeaks(item, kind);
      }
    },

    onWaveHover(evt, item, kind = "local", customWaveKey = "") {
      if (this.skimmer.dragging) return;
      const rect = evt.currentTarget.getBoundingClientRect();
      const ratio = Math.max(0, Math.min(1, (evt.clientX - rect.left) / Math.max(1, rect.width)));
      const dur = Math.max(0.1, Number(item.duration || 1));
      this.skimmer = {
        key: customWaveKey || this.trackKey(item, kind),
        ratio,
        timeSec: ratio * dur,
        dragging: false,
      };
    },

    onWaveLeave(kind, item, customWaveKey = "") {
      if (this.skimmer.dragging) return;
      const wk = customWaveKey || this.trackKey(item, kind);
      if (this.skimmer.key === wk) {
        this.skimmer.key = "";
      }
    },

    onWavePointerDown(evt, item, kind = "local", customWaveKey = "") {
      if (evt.button !== 0) return;
      evt.preventDefault();
      const trackEl = evt.currentTarget;
      const rect = trackEl.getBoundingClientRect();
      const wk = customWaveKey || this.trackKey(item, kind);
      const dur = Math.max(0.1, Number(item.duration || 1));

      const calc = (clientX) => {
        const r = Math.max(0, Math.min(1, (clientX - rect.left) / Math.max(1, rect.width)));
        return { ratio: r, timeSec: r * dur };
      };

      const initPos = calc(evt.clientX);
      this.skimmer = {
        key: wk,
        ratio: initPos.ratio,
        timeSec: initPos.timeSec,
        dragging: true,
      };

      const onMove = (ev) => {
        const pos = calc(ev.clientX);
        this.skimmer.ratio = pos.ratio;
        this.skimmer.timeSec = pos.timeSec;
      };

      const onUp = (ev) => {
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onUp);
        window.removeEventListener("pointercancel", onUp);
        const pos = calc(ev.clientX);
        this.skimmer.dragging = false;
        this.skimmer.ratio = pos.ratio;
        this.skimmer.timeSec = pos.timeSec;
        this.seekAndPlayAt(item, kind, pos.timeSec);
      };

      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onUp);
      window.addEventListener("pointercancel", onUp);
    },

    seekAndPlayAt(item, kind, targetSec) {
      const key = this.trackKey(item, kind);
      const audio = this.$refs.player;
      const safeSec = Math.max(0, Number(targetSec || 0));
      this._enforceNormalSpeed(audio);

      if (this.currentTrackKey !== key) {
        this.currentTrackKey = key;
        this.currentTrackKind = kind;
        this.currentTrackId = kind === "local" ? Number(item.id || 0) : 0;
        this.currentTrackObj = item;
        this.pendingMarkIn = null;
        this.currentTime = safeSec;
        this.bufferingTrackKey = key;
        audio.src = this._trackSrcUrl(item, kind);
        audio.load();

        const playFromSeek = () => {
          audio.removeEventListener("loadedmetadata", playFromSeek);
          if (this.currentTrackKey !== key) return;
          this._enforceNormalSpeed(audio);
          const bounded = audio.duration && isFinite(audio.duration) ? Math.min(safeSec, Math.max(0, audio.duration - 0.05)) : safeSec;
          try {
            audio.currentTime = bounded;
          } catch (_) {}
          this._playAudioSafe(audio, "音频暂不可播放");
        };
        audio.addEventListener("loadedmetadata", playFromSeek);
        if (kind === "local") {
          this.maybeRefineCompressedPeaks(item, kind);
        }
      } else {
        const bounded = audio.duration && isFinite(audio.duration) ? Math.min(safeSec, Math.max(0, audio.duration - 0.05)) : safeSec;
        audio.currentTime = bounded;
        this.currentTime = bounded;
        if (audio.paused) {
          this._playAudioSafe(audio, "音频暂不可播放");
        }
      }
    },

    onTimeUpdate() {
      const audio = this.$refs.player;
      this.currentTime = Number(audio.currentTime || 0);
    },

    onLoadedMetadata() {
      const audio = this.$refs.player;
      this._enforceNormalSpeed(audio);
      if (this.currentTrackObj && audio.duration && isFinite(audio.duration)) {
        if (!this.currentTrackObj.duration || Math.abs(audio.duration - this.currentTrackObj.duration) > 0.5) {
          this.currentTrackObj.duration = Number(audio.duration.toFixed(2));
        }
      }
    },

    onTrackEnded() {
      this.isPlaying = false;
    },

    async maybeRefineCompressedPeaks(item, kind = "local") {
      const key = this.trackKey(item, kind);
      if (!item || this._decodedPeaksDone[key]) return;
      this._decodedPeaksDone[key] = true;
      const ext = String(item.ext || "").toLowerCase();
      if (kind === "local" && ext === ".wav") return;
      try {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (!AudioCtx) return;
        const resp = await fetch(this._trackSrcUrl(item, kind));
        if (!resp.ok) return;
        const buf = await resp.arrayBuffer();
        if (buf.byteLength > 20 * 1024 * 1024) return;
        const ctx = new AudioCtx();
        const decoded = await ctx.decodeAudioData(buf);
        const ch0 = decoded.getChannelData(0);
        const bins = 96;
        const blk = Math.max(1, Math.floor(ch0.length / bins));
        const rawPeaks = [];
        for (let i = 0; i < bins; i++) {
          let mx = 0;
          const start = i * blk;
          const end = Math.min(ch0.length, start + blk);
          const step = Math.max(1, Math.floor((end - start) / 64));
          for (let j = start; j < end; j += step) {
            const av = Math.abs(ch0[j]);
            if (av > mx) mx = av;
          }
          rawPeaks.push(mx);
        }
        const globalMax = Math.max(...rawPeaks) || 1;
        const norm = rawPeaks.map((p) => Number(Math.max(0.06, Math.min(1, Math.pow(p / globalMax, 0.72))).toFixed(3)));
        item.waveform_peaks = norm;
        if (decoded.duration && isFinite(decoded.duration)) {
          item.duration = Number(decoded.duration.toFixed(2));
        }
        ctx.close().catch(() => {});
        if (kind === "local" && item.id) {
          await fetch(`/api/audio/assets/${item.id}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ waveform_peaks: norm }),
          });
        }
      } catch (_) {}
    },

    handleAudioKey(evt) {
      const tag = (evt.target && evt.target.tagName) || "";
      if (["INPUT", "TEXTAREA", "SELECT"].includes(tag)) return;
      if (!this.currentTrackObj) return;
      if (evt.code === "Space") {
        evt.preventDefault();
        this.togglePlay(this.currentTrackObj, this.currentTrackKind);
      } else if (this.currentTrackKind === "local" && (evt.key === "i" || evt.key === "I")) {
        evt.preventDefault();
        this.markInForActive();
      } else if (this.currentTrackKind === "local" && (evt.key === "o" || evt.key === "O")) {
        evt.preventDefault();
        this.markOutForActive();
      } else if (this.currentTrackKind === "local" && (evt.key === "x" || evt.key === "X")) {
        evt.preventDefault();
        this.clearMarks(this.currentTrackObj);
      }
    },

    markInForActive() {
      if (!this.currentTrackObj || this.currentTrackKind !== "local") return;
      this.pendingMarkIn = Number(this.currentTime.toFixed(2));
      this.showToast(`已设入点 I: ${this.formatDuration(this.pendingMarkIn)}`);
    },

    async markOutForActive() {
      if (!this.currentTrackObj || this.currentTrackKind !== "local") return;
      const tOut = Number(this.currentTime.toFixed(2));
      const tIn = this.pendingMarkIn !== null ? this.pendingMarkIn : 0;
      const a = Math.min(tIn, tOut);
      const b = Math.max(tIn, tOut);
      if (b - a < 0.08) {
        this.showToast("请先移动播放头拉开至少 0.1 秒区间再按 O");
        return;
      }
      const nextMarks = [...(this.currentTrackObj.marks || []), { in: a, out: b }];
      const resp = await fetch(`/api/audio/assets/${this.currentTrackObj.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ marks: nextMarks }),
      });
      if (resp.ok) {
        const d = await resp.json();
        this.currentTrackObj.marks = d.item.marks || nextMarks;
        this.pendingMarkIn = null;
        this.showToast(`已保存 FCP 选段 (${this.formatDuration(a)} - ${this.formatDuration(b)})`);
      }
    },

    async clearMarks(item) {
      const resp = await fetch(`/api/audio/assets/${item.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ marks: [] }),
      });
      if (resp.ok) {
        item.marks = [];
        this.pendingMarkIn = null;
        this.showToast("已清除波形选段");
      }
    },

    async cycleScope(item) {
      const cur = Array.isArray(item.scopes) && item.scopes[0] ? item.scopes[0] : "common";
      const order = ["common"];
      const next = order[(order.indexOf(cur) + 1) % order.length];
      const resp = await fetch(`/api/audio/assets/${item.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scopes: [next] }),
      });
      if (resp.ok) {
        const d = await resp.json();
        item.scopes = d.item.scopes;
        this.loadBootstrap();
        this.showToast(`已设为 ${this.scopeLabel(item.scopes)}`);
      }
    },

    async toggleFavorite(item) {
      const resp = await fetch(`/api/audio/assets/${item.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_favorite: !item.is_favorite }),
      });
      if (resp.ok) {
        item.is_favorite = !item.is_favorite;
        this.loadBootstrap();
      }
    },

    toggleSelect(id) {
      if (this.selectedIds.includes(id)) {
        this.selectedIds = this.selectedIds.filter((x) => x !== id);
      } else {
        this.selectedIds = [...this.selectedIds, id];
      }
    },

    _buildFcpPayload(item) {
      return {
        source_path: item.mac_path || "",
        mount_id: item.mount_id || "local",
        relative_path: item.relative_path || "",
        filename: item.filename || "",
        title_cn: item.title_cn || "",
        media_type: "audio",
        audio_kind: item.audio_kind || "sfx",
        duration: Number(item.duration || 0),
        sample_rate: Number(item.sample_rate || 44100),
        channels: Number(item.channels || 2),
        tags: [item.category, ...(item.tags || [])],
        category_name: item.category || "",
        marks: Array.isArray(item.marks) ? item.marks : [],
        user_notes: item.user_notes || item.summary || "",
        event_name: "音频资产",
      };
    },

    async revealInFinder(item) {
      try {
        const resp = await fetch(`${this.helperUrl}/reveal`, {
          method: "POST",
          mode: "cors",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(this._buildFcpPayload(item)),
        });
        const d = await resp.json();
        if (!resp.ok || !d.ok) {
          this.showToast(d.error || "访达定位失败，请确认磁盘已挂载");
          return;
        }
        this.showToast("已在访达中定位该音频");
      } catch (_) {
        this.macHelperOnline = false;
        this.openHelperInstallModal("需要连接 Mac 本机联动助手才能在访达中直接定位文件。若已安装请点「立即检测」或唤醒；首次使用可一键安装。");
      }
    },

    async importToFcp(item) {
      try {
        const resp = await fetch(`${this.helperUrl}/import-fcp`, {
          method: "POST",
          mode: "cors",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(this._buildFcpPayload(item)),
        });
        const d = await resp.json();
        if (!resp.ok || !d.ok) {
          this.showToast(d.error || "导入 Final Cut Pro 失败");
          return;
        }
        if (d.already_in_library) {
          this.showToast(`该音频已在 FCP「${d.existing_event}」中，无需重复导入`);
        } else {
          this.showToast(`已零拷贝导入 FCP「音频资产」（关键词：${d.primary_keyword}）`);
        }
      } catch (_) {
        this.macHelperOnline = false;
        this.openHelperInstallModal("需要连接 Mac 本机联动助手才能一键零拷贝导入 Final Cut Pro。");
      }
    },

    async batchImportFcp() {
      const chosen = this.audioItems.filter((a) => this.selectedIds.includes(a.id));
      if (!chosen.length) return;
      try {
        const resp = await fetch(`${this.helperUrl}/import-fcp-batch`, {
          method: "POST",
          mode: "cors",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            event_name: "音频资产",
            items: chosen.map((it) => this._buildFcpPayload(it)),
          }),
        });
        const d = await resp.json();
        if (!resp.ok || !d.ok) {
          this.showToast(d.error || "批量导入 FCP 失败");
          return;
        }
        this.selectedIds = [];
        this.showToast(`已将 ${d.count} 条音频批量导入 FCP「音频资产」事件`);
      } catch (_) {
        this.macHelperOnline = false;
        this.openHelperInstallModal("需要连接 Mac 本机联动助手才能批量导入 Final Cut Pro。");
      }
    },

    openImportAudioModal() {
      this.importStatusText = "";
      this.$refs.audioImportDialog.showModal();
    },

    async pickLocalAudioViaHelper() {
      try {
        const pr = await fetch(`${this.helperUrl}/pick-audio-files`, { method: "POST", mode: "cors" });
        const pd = await pr.json();
        if (pd.cancelled || !(pd.paths || []).length) return;
        this.importBusy = true;
        this.importStatusText = `正在用 AI 听音辨识与简体中文重命名（共 ${pd.paths.length} 条）...`;
        const resp = await fetch("/api/audio/import-paths", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ paths: pd.paths }),
        });
        const d = await resp.json();
        const okCnt = (d.imported || []).length;
        const skipCnt = (d.skipped || []).length;
        this.importStatusText = `完成：成功归档 ${okCnt} 条，跳过 ${skipCnt} 条`;
        await Promise.all([this.loadBootstrap(), this.loadAudioAssets()]);
      } catch (_) {
        this.importStatusText = "本机助手未在线，请先安装/唤醒本机助手，或使用下方网页直接上传";
      } finally {
        this.importBusy = false;
      }
    },

    async uploadAudioFiles(evt) {
      const files = Array.from(evt.target.files || []);
      if (!files.length) return;
      this.importBusy = true;
      this.importStatusText = `正在上传并交由 AI 自动识别归档 ${files.length} 条音频...`;
      try {
        const fd = new FormData();
        files.slice(0, 30).forEach((f) => fd.append("files", f));
        const resp = await fetch("/api/audio/import-upload", { method: "POST", body: fd });
        const d = await resp.json();
        if (!resp.ok) {
          this.importStatusText = d.detail || "上传失败";
          return;
        }
        this.importStatusText = `完成：成功归档 ${(d.imported || []).length} 条`;
        this.filters.sourceOrigin = "local";
        await Promise.all([this.loadBootstrap(), this.loadAudioAssets()]);
        this.$refs.audioImportDialog.close();
        this.showToast(`已成功导入 ${(d.imported || []).length} 条音频并完成中文命名`);
      } finally {
        this.importBusy = false;
        evt.target.value = "";
      }
    },

    openEditModal(item) {
      this.editForm = {
        id: item.id,
        title_cn: item.title_cn,
        audio_kind: item.audio_kind,
        category: item.category,
        mood: item.mood || "",
        scope: (Array.isArray(item.scopes) && item.scopes[0]) || "common",
        user_notes: item.user_notes || "",
      };
      this.$refs.audioEditDialog.showModal();
      this.$nextTick(() => {
        this.editForm.category = item.category;
      });
    },

    onEditKindChange() {
      const cats = this.editForm.audio_kind === "music" ? this.musicCategories : this.sfxCategories;
      if (cats.length) this.editForm.category = cats[0].name;
    },

    async saveEditAudio() {
      const resp = await fetch(`/api/audio/assets/${this.editForm.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title_cn: this.editForm.title_cn,
          audio_kind: this.editForm.audio_kind,
          category: this.editForm.category,
          mood: this.editForm.mood,
          scopes: [this.editForm.scope],
          user_notes: this.editForm.user_notes,
        }),
      });
      if (resp.ok) {
        this.$refs.audioEditDialog.close();
        await Promise.all([this.loadBootstrap(), this.loadAudioAssets()]);
        this.showToast("音频信息已更新并同步母库文件");
      } else {
        this.showToast("保存失败");
      }
    },

    async deleteEditAudio() {
      const resp = await fetch(`/api/audio/assets/${this.editForm.id}`, { method: "DELETE" });
      if (resp.ok) {
        this.$refs.audioEditDialog.close();
        await Promise.all([this.loadBootstrap(), this.loadAudioAssets()]);
        this.showToast("已从智能音频库移除该条目");
      }
    },

    // Online Search (5/page + Openverse waveform + Chinese-first title + Progress/Cancel download)
    async searchOnline() {
      if (!this.onlineQuery.trim()) return;
      this.onlineLoading = true;
      this.onlinePage = 1;
      try {
        const p = new URLSearchParams({ q: this.onlineQuery.trim() });
        if (this.onlineKind) p.set("audio_kind", this.onlineKind);
        const resp = await fetch(`/api/audio/online/search?${p.toString()}`);
        const d = await resp.json();
        this.onlineExpandedQueries = d.expanded_queries || [];
        this.onlineResults = (d.items || []).map((it) => ({ ...it, waveform_peaks: it.waveform_peaks || null }));
        this.hydrateVisibleOnlineWaveforms();
      } finally {
        this.onlineLoading = false;
      }
    },

    setOnlinePage(nextPage) {
      const p = Math.max(1, Math.min(this.onlineTotalPages, Number(nextPage || 1)));
      if (p === this.onlinePage) return;
      this.onlinePage = p;
      this.hydrateVisibleOnlineWaveforms();
    },

    async hydrateVisibleOnlineWaveforms() {
      const slice = this.pagedOnlineResults;
      await Promise.all(
        slice.map(async (it) => {
          if (Array.isArray(it.waveform_peaks) && it.waveform_peaks.length >= 16) return;
          if (!it.waveform_url) return;
          try {
            const ctrl = new AbortController();
            const tid = setTimeout(() => ctrl.abort(), 3500);
            const r = await fetch(`/api/audio/online/waveform?url=${encodeURIComponent(it.waveform_url)}`, { signal: ctrl.signal });
            clearTimeout(tid);
            if (!r.ok) return;
            const d = await r.json();
            if (d.ok && Array.isArray(d.peaks) && d.peaks.length >= 16) {
              it.waveform_peaks = d.peaks;
            }
          } catch (_) {}
        })
      );
    },

    getOnlineJob(item) {
      if (!item) return null;
      return this.onlineDownloadJobs[`${item.provider}:${item.online_id}`] || null;
    },

    async downloadOnlineItem(item) {
      const key = `${item.provider}:${item.online_id}`;
      if (this.onlineDownloadJobs[key]?.status === "running") return;

      this.onlineDownloadJobs[key] = {
        task_id: "",
        status: "running",
        percent: 2,
        stage_label: "正在创建下载任务...",
      };

      try {
        const startResp = await fetch("/api/audio/online/download/start", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            provider: item.provider,
            online_id: item.online_id,
            title: item.title_en || item.title,
            title_cn: item.title_cn || "",
            audio_url: item.audio_url,
            audio_kind: this.onlineKind,
            license: item.license,
          }),
        });
        const startData = await startResp.json();
        if (!startResp.ok || !startData.ok || !startData.task_id) {
          delete this.onlineDownloadJobs[key];
          this.showToast(startData.detail || "启动下载失败");
          return;
        }

        const taskId = startData.task_id;
        const startedAt = Date.now();
        this.onlineDownloadJobs[key] = {
          task_id: taskId,
          status: startData.status || "running",
          percent: Number(startData.percent || 4),
          stage_label: startData.stage_label || "正在连接开源曲库...",
        };

        const poll = async () => {
          const curJob = this.onlineDownloadJobs[key];
          if (!curJob || curJob.task_id !== taskId) return;

          if (Date.now() - startedAt > 115000) {
            await this.cancelOnlineDownload(item, "等待超时（超过 115 秒），已自动中断并释放缓存");
            return;
          }

          try {
            const sr = await fetch(`/api/audio/online/download/status/${encodeURIComponent(taskId)}`);
            if (!sr.ok) {
              delete this.onlineDownloadJobs[key];
              return;
            }
            const sd = await sr.json();
            this.onlineDownloadJobs[key] = {
              task_id: taskId,
              status: sd.status,
              percent: Number(sd.percent || 0),
              stage_label: sd.stage_label || "",
            };

            if (sd.status === "completed" && sd.item) {
              item.already_in_vault = true;
              item.vault_audio_id = sd.item.id;
              item.title_cn = sd.item.title_cn || item.title_cn;
              this.loadBootstrap();
              this.showToast(`已归档「${sd.item.title_cn}」（最新在线下载自动保留近 20 条）`);
              setTimeout(() => {
                if (this.onlineDownloadJobs[key]?.task_id === taskId) {
                  delete this.onlineDownloadJobs[key];
                }
              }, 800);
              return;
            }
            if (sd.status === "failed" || sd.status === "cancelled") {
              if (sd.error) this.showToast(sd.error);
              setTimeout(() => {
                if (this.onlineDownloadJobs[key]?.task_id === taskId) {
                  delete this.onlineDownloadJobs[key];
                }
              }, 1500);
              return;
            }
            setTimeout(poll, 450);
          } catch (_) {
            setTimeout(poll, 700);
          }
        };

        setTimeout(poll, 350);
      } catch (err) {
        delete this.onlineDownloadJobs[key];
        this.showToast(`下载失败: ${err?.message || "网络异常"}`);
      }
    },

    async cancelOnlineDownload(item, customMsg = "") {
      const key = `${item.provider}:${item.online_id}`;
      const job = this.onlineDownloadJobs[key];
      if (!job || !job.task_id) {
        delete this.onlineDownloadJobs[key];
        return;
      }
      try {
        await fetch(`/api/audio/online/download/cancel/${encodeURIComponent(job.task_id)}`, { method: "POST" });
      } catch (_) {}
      delete this.onlineDownloadJobs[key];
      this.showToast(customMsg || "已中断下载并释放临时缓存");
    },

    jumpToLocalOnline(vaultId) {
      this.activeTab = "local";
      this.filters.audioKind = "";
      this.filters.category = "";
      this.filters.sourceOrigin = "online";
      this.filters.favoriteOnly = false;
      this.filters.page = 1;
      this.highlightAudioId = vaultId || 0;
      this.loadBootstrap();
      this.loadAudioAssets();
    },

    jumpToLocalAi(vaultId) {
      this.activeTab = "local";
      this.filters.audioKind = "";
      this.filters.category = "";
      this.filters.sourceOrigin = "ai";
      this.filters.favoriteOnly = false;
      this.filters.page = 1;
      this.highlightAudioId = vaultId || 0;
      this.loadBootstrap();
      this.loadAudioAssets();
    },

    // AI Music Script Upload / Sync & Generation
    _stripSubtitleNoise(raw, filename) {
      const ext = String(filename || "").toLowerCase();
      if (!ext.endsWith(".srt") && !ext.endsWith(".vtt")) return raw.trim();
      return raw
        .split(/\r?\n/)
        .filter((line) => {
          const t = line.trim();
          if (!t || t === "WEBVTT") return false;
          if (/^\d+$/.test(t)) return false;
          if (/^\d{2}:\d{2}:\d{2}[.,]\d{3}\s*-->\s*\d{2}:\d{2}:\d{2}[.,]\d{3}/.test(t)) return false;
          return true;
        })
        .join("\n")
        .trim();
    },

    async onScriptFilePicked(evt) {
      const file = evt.target.files?.[0];
      if (!file) return;
      try {
        const lower = String(file.name || "").toLowerCase();
        let rawText = "";
        if (lower.endsWith(".docx") || lower.endsWith(".doc")) {
          const fd = new FormData();
          fd.append("file", file, file.name);
          const resp = await fetch("/api/audio/extract-script", { method: "POST", body: fd });
          let data = {};
          try {
            data = await resp.json();
          } catch (_) {
            data = {};
          }
          if (!resp.ok || !data.ok) {
            this.showToast(data.detail || "解析 Word 文档失败");
            return;
          }
          rawText = String(data.text || "");
        } else {
          rawText = await file.text();
        }
        const cleaned = this._stripSubtitleNoise(rawText, file.name);
        if (cleaned.length < 10) {
          this.showToast("逐字稿文件内容过短（至少需 10 字）");
          return;
        }
        this.scriptText = cleaned;
        this.scriptFileName = file.name;
        await this.syncScriptReference();
      } catch (err) {
        this.showToast(`读取文稿失败：${err?.message || err}`);
      } finally {
        evt.target.value = "";
      }
    },

    clearScriptReference() {
      this.scriptText = "";
      this.scriptFileName = "";
      this.scriptSyncState = { status: "idle", charCount: 0, fileName: "", message: "" };
      this.scriptPlan = { global_tone: "", segments: [] };
      this.studioSectionAnchors = [];
      this.showToast("已清空逐字稿参考，右侧工作台已切换为自由创作模式");
    },

    async syncScriptReference() {
      const clean = this.scriptText.trim();
      if (clean.length < 10) {
        this.showToast("请先上传逐字稿文件或粘贴至少 10 个字的文案");
        return;
      }
      const charCount = clean.length;
      const srcLabel = this.scriptFileName ? `文件「${this.scriptFileName}」` : "粘贴文本";
      this.scriptSyncState = {
        status: "syncing",
        charCount,
        fileName: this.scriptFileName || "",
        message: `正在上传并通读逐字稿（${srcLabel} · 共 ${charCount} 字），全局消化整篇文章的叙事风格...`,
      };
      this.scriptPlanning = true;
      try {
        const resp = await fetch("/api/audio/ai/digest-script", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            script_text: this.scriptText,
          }),
        });
        const d = await resp.json();
        if (!resp.ok || !d.ok) {
          this.scriptSyncState = {
            status: "error",
            charCount,
            fileName: this.scriptFileName || "",
            message: d.detail || "逐字稿消化失败，请检查 API 设置",
          };
          this.showToast(d.detail || "逐字稿同步失败");
          return;
        }
        this.scriptPlan = {
          global_tone: d.global_tone || "",
          segments: [],
        };
        this.studioSectionAnchors = Array.isArray(d.section_anchors) ? d.section_anchors : [];
        this.scriptSyncState = {
          status: "synced",
          charCount: Number(d.char_count || charCount),
          fileName: this.scriptFileName || "",
          message: `逐字稿已同步（${srcLabel} · 共 ${charCount} 字），AI 已全局消化整篇文章的风格与调性。`,
        };
        this.studioMessages.push({
          role: "assistant",
          content: d.ack_message || `逐字稿已同步并全局消化完成！全片核心风格：${d.global_tone}。你可以在此告诉我需要为哪一段文案、时间段或风格生成音乐。`,
          takeNo: 0,
          draftTitle: "",
        });
        this.$nextTick(() => {
          if (this.$refs.studioScroll) this.$refs.studioScroll.scrollTop = this.$refs.studioScroll.scrollHeight;
        });
        this.showToast("逐字稿已同步并全局消化，请在右侧对话提出生成需求");
      } catch (err) {
        this.scriptSyncState = {
          status: "error",
          charCount,
          fileName: this.scriptFileName || "",
          message: `逐字稿同步失败：${err?.message || "网络异常"}`,
        };
      } finally {
        this.scriptPlanning = false;
      }
    },

    applyStudioAnchor(anchor) {
      if (!anchor) return;
      this.studioInput = anchor.quick_prompt || `结合逐字稿「${anchor.label}」这段文案，帮我生成一段配乐`;
      this.$nextTick(() => {
        if (this.$refs.studioInputEl) this.$refs.studioInputEl.focus();
      });
    },

    clearStudioChat() {
      this.studioMessages = [];
      this.showToast("已清空当前谱曲对话记录");
    },

    async sendStudioCompose() {
      const msg = this.studioInput.trim();
      if (!msg || this.studioBusy) return;
      const history = this.studioMessages.map((m) => ({ role: m.role, content: m.content }));
      this.studioMessages.push({ role: "user", content: msg, takeNo: 0, draftTitle: "" });
      this.studioInput = "";
      this.studioBusy = true;
      this.$nextTick(() => {
        if (this.$refs.studioScroll) this.$refs.studioScroll.scrollTop = this.$refs.studioScroll.scrollHeight;
      });
      try {
        const resp = await fetch("/api/audio/ai/studio-compose", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            message: msg,
            history,
            script_text: this.scriptText || "",
            global_tone: this.scriptPlan?.global_tone || "",
            duration_mode: this.studioDurationMode,
            instrumental: this.studioInstrumental,
          }),
        });
        const d = await resp.json();
        if (!resp.ok || !d.ok) {
          this.studioMessages.push({
            role: "assistant",
            content: `生成失败：${d.detail || "请检查 API 配置"}`,
            takeNo: 0,
            draftTitle: "",
          });
          return;
        }
        let takeNo = 0;
        let draftTitle = "";
        if (d.draft) {
          const maxNo = this.studioTakes.reduce((mx, t) => Math.max(mx, Number(t.takeNo || 0)), 0);
          takeNo = maxNo + 1;
          draftTitle = d.draft.title_cn || `试听版本_${takeNo}`;
          this.studioTakes = [{ ...d.draft, takeNo }, ...this.studioTakes];
          this.showToast(`已生成 Take #${takeNo}《${draftTitle}》，请在下方波形台试听`);
        }
        this.studioMessages.push({
          role: "assistant",
          content: d.reply || "已完成编曲构思。",
          takeNo,
          draftTitle,
        });
      } finally {
        this.studioBusy = false;
        this.$nextTick(() => {
          if (this.$refs.studioScroll) this.$refs.studioScroll.scrollTop = this.$refs.studioScroll.scrollHeight;
        });
      }
    },

    async commitStudioTake(take) {
      if (!take || !take.draft_id || this.committingDraftId === take.draft_id) return;
      this.committingDraftId = take.draft_id;
      try {
        const resp = await fetch(`/api/audio/ai/draft/${encodeURIComponent(take.draft_id)}/commit`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            title_cn: take.title_cn,
            category: take.category,
            mood: take.mood,
            bpm_feel: take.bpm_feel,
          }),
        });
        const d = await resp.json();
        if (!resp.ok || !d.ok) {
          this.showToast(d.detail || "归档入库失败");
          return;
        }
        take.saved_to_vault = true;
        take.vault_audio_id = d.item.id;
        take.vault_item = d.item;
        take.title_cn = d.item.title_cn;
        take.category = d.item.category;
        this.loadBootstrap();
        if (this.activeTab === "local") this.loadAudioAssets();
        this.showToast(`已将「${d.item.title_cn}」正式存入本地音频库`);
      } finally {
        this.committingDraftId = "";
      }
    },

    async discardStudioTake(take) {
      if (!take || !take.draft_id) return;
      if (this.currentTrackKey === this.trackKey(take, "draft")) {
        const audio = this.$refs.player;
        if (audio) audio.pause();
        this.currentTrackKey = "";
      }
      try {
        await fetch(`/api/audio/ai/draft/${encodeURIComponent(take.draft_id)}`, { method: "DELETE" });
      } catch (_) {}
      this.studioTakes = this.studioTakes.filter((t) => t.draft_id !== take.draft_id);
      this.showToast("已移除该试听草稿");
    },

    async generateSegment(seg, idx) {
      this.generatingSegmentIdx = idx;
      try {
        const resp = await fetch("/api/audio/ai/generate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            prompt: seg.lyria_prompt,
            title_cn: seg.title_cn,
            category: seg.category,
            mood: seg.mood,
            bpm_feel: seg.bpm_feel,
            duration_mode: seg.duration_mode,
            instrumental: seg.instrumental,
          }),
        });
        const d = await resp.json();
        if (!resp.ok || !d.ok) {
          this.showToast(d.detail || "Lyria 音乐生成失败");
          return;
        }
        seg._generatedItem = d.item;
        this.showToast(`「${d.item.title_cn}」生成并入库完成`);
        this.loadBootstrap();
      } finally {
        this.generatingSegmentIdx = -1;
      }
    },

    locateInLocalVault(item) {
      if (!item || !item.id) return;
      this.activeTab = "local";
      this.filters.q = item.title_cn || "";
      this.filters.audioKind = "";
      this.filters.category = "";
      this.filters.sourceOrigin = "";
      this.filters.favoriteOnly = false;
      this.filters.page = 1;
      this.highlightAudioId = item.id;
      if (this.isMobileViewport) this.showChatDrawer = false;
      this.loadBootstrap();
      this.loadAudioAssets();
      this.showToast(`已在本地音频库定位「${item.title_cn}」`);
    },

    async sendChatMusic() {
      const msg = this.chatInput.trim();
      if (!msg || this.chatBusy) return;
      const history = this.chatMessages.map((m) => ({ role: m.role, content: m.content }));
      this.chatMessages.push({ role: "user", content: msg });
      this.chatInput = "";
      this.chatBusy = true;
      this.$nextTick(() => {
        if (this.$refs.chatScroll) this.$refs.chatScroll.scrollTop = this.$refs.chatScroll.scrollHeight;
      });
      try {
        const scriptContext = this.scriptPlan?.global_tone
          ? `${this.scriptPlan.global_tone}\n${this.scriptText.slice(0, 300)}`
          : this.scriptText.slice(0, 400);
        const resp = await fetch("/api/audio/ai/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            message: msg,
            history,
            duration_mode: this.chatDurationMode,
            instrumental: this.chatInstrumental,
            script_context: scriptContext,
            scope_mode: this.scopeMode,
          }),
        });
        const d = await resp.json();
        if (!resp.ok || !d.ok) {
          this.chatMessages.push({ role: "assistant", content: `处理失败：${d.detail || "请检查 API 配置"}`, items: [] });
          return;
        }
        const items = Array.isArray(d.items) ? d.items : (d.item ? [d.item] : []);
        this.chatMessages.push({ role: "assistant", content: d.reply, items });
        if (d.generated) {
          this.loadBootstrap();
          if (this.activeTab === "local") this.loadAudioAssets();
        }
      } finally {
        this.chatBusy = false;
        this.$nextTick(() => {
          if (this.$refs.chatScroll) this.$refs.chatScroll.scrollTop = this.$refs.chatScroll.scrollHeight;
        });
      }
    },
  };
}
