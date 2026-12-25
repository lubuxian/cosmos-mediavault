function packagingStudioApp() {
  return {
    site: { name: "空影", site_name: "空影", tagline: "AI 智能包装工作台" },
    multiChannelEnabled: false,
    scopeMode: "all",
    macHelperUrl: "http://127.0.0.1:18923",
    macHelperOnline: false,

    // Cache stats
    cacheStats: { total_bytes: 0, total_count: 0, ai_music_drafts: {}, online_previews: {}, packaging_cache: {} },
    cacheClearing: false,

    // Project & Reference Video
    projectId: "",
    projectName: "未命名包装工程",
    isEditingProjectName: false,
    historyDrawerOpen: false,
    switcherOpen: false,
    historyProjects: [],
    historyTotalBytes: 0,
    saveStatus: "",
    _autoSaveTimer: null,
    _hydratingProject: false,
    videoUrl: "",
    videoFilename: "",
    macVideoPath: "",
    duration: 0,
    fps: 60,
    currentTime: 0,
    isPlaying: false,
    videoMuted: false,

    // Waveform & Speech/Script
    refWaveform: [],
    waveformLoading: false,
    speechSegments: [],
    transcriptSegments: [],
    scriptText: "",
    localTranscribing: false,
    showScriptDrawer: false,
    _refPcm16k: null,
    _refPcmSampleRate: 16000,

    // Scheme A optional original FCPXML
    originalFcpxml: "",
    originalFcpxmlName: "",

    // Right Pane (Studio vs Mini Audio Library) & Splitter
    rightPanelMode: "studio", // 'studio' | 'library'
    rightPaneWidthPx: 440,
    miniLibTab: "local", // 'local' | 'online' | 'ai' | 'external'

    // Timeline tracks, snapping & tools
    toolMode: "select", // 'select' | 'range'
    skimmingEnabled: true,
    snapEnabled: true,
    snapGuideSec: null,
    zoomPxPerSec: 18,
    trackHeightScale: 1.0,
    trackBaseHeights: { subtitle: 36, voice: 84 },
    draggingClipTrack: "",
    rangeIn: null,
    rangeOut: null,
    _dragState: null,
    _justDragged: false,
    _scrubRaf: null,
    _pendingScrubSec: null,
    _waveRaf: null,
    _resizeBound: false,
    altKeyPressed: false,
    skimmerVisible: false,
    skimmerSec: 0,
    skimmerPx: 0,
    _preserveSavedZoom: false,
    _refWaveformHiRes: null,
    _clipHiResPeaks: {},
    _externalAudioFiles: {},

    // Clips: { clip_id, track: 'bgm'|'sfx', audio_id, title_cn, category, start_sec, duration_sec, trim_start_sec, asset_duration, gain_db, duck_db, duck_enabled, fade_in, fade_out, keyframes, stream_url, mac_path, relative_path, mount_id, waveform_peaks, reason, source_mode }
    clips: [],
    selectedClipId: "",
    selectedClipIds: [],
    marqueeBox: null,

    // Mixing & Web Audio Engine
    refAudioDb: 0,
    masterBgmDb: -4,
    masterSfxDb: -1,
    refAudioMuted: false,
    bgmMuted: false,
    sfxMuted: false,
    antiClipLimiter: true,
    leftVuDb: -48,
    rightVuDb: -48,
    clipWarning: false,
    globalAutoDuckEnabled: false,
    _playStartedAt: 0,
    _playOpSeq: 0,
    _lastVuTickAt: 0,
    refKeyframes: [],
    selectedKeyframe: null, // { target: 'ref' | clip_id, kfId }
    volDragHint: null, // { x, y, text }

    _initialized: false,
    _audioCtx: null,
    _videoSourceNode: null,
    _videoSourceEl: null,
    _refGainNode: null,
    _bgmGainNode: null,
    _sfxGainNode: null,
    _masterGainNode: null,
    _limiterNode: null,
    _analyserL: null,
    _analyserR: null,
    _activeSources: [],
    _decodedBuffers: {},
    _vuRaf: null,
    _lastSchedulePlayhead: -1,

    // AI Director states
    globalTone: "",
    autoScoring: false,
    allowLyriaFallback: false,
    visualSfxRunning: false,
    visualSfxProgress: "",
    visualSfxConfirmOpen: false,

    // Local Range AI Tool states
    rangeInstruction: "",
    rangeTargetTrack: "auto",
    rangeLoadingMode: "", // '' | 'vault_search' | 'lyria_generate'
    rangeStatusText: "",
    rangeAnalysis: null,
    rangeAutoPlace: false,
    rangeReply: "",
    rangeSuggestedGainDb: null,
    rangeCandidates: [],
    rangeDraft: null,
    previewAudioKey: "",
    previewCurrentTime: 0,
    previewDuration: 0,
    previewSkimKey: "",
    previewSkimRatio: 0,
    previewSkimSec: 0,
    _previewScrubbing: false,

    // Library picker (Mini Audio Library in right pane)
    librarySearch: "",
    libraryTrackTarget: "bgm",
    libraryCategoryFilter: "all",
    libraryItems: [],
    libraryLoading: false,
    miniOnlineQuery: "",
    miniOnlineKind: "",
    miniOnlineItems: [],
    miniOnlinePage: 1,
    miniOnlineLoading: false,
    miniOnlineDlKey: "",
    miniOnlineDlPercent: 0,
    miniOnlineDlStage: "",
    miniAiPrompt: "",
    miniAiDurationMode: "clip_30s",
    miniAiInstrumental: true,
    miniAiLoading: false,
    miniAiDraft: null,
    miniExtItems: [],

    // Export & Toast
    exporting: false,
    toastMsg: "",
    toastType: "info",
    _toastTimer: null,

    async init() {
      if (this._initialized) return;
      this._initialized = true;
      try {
        const savedRw = Number(localStorage.getItem("mediavault_pkg_right_w") || 0);
        if (savedRw >= 320) {
          const maxRw = Math.max(360, Math.floor((window.innerWidth || 1440) * 0.62));
          this.rightPaneWidthPx = Math.min(maxRw, savedRw);
        }
        const savedScale = Number(localStorage.getItem("mediavault_pkg_track_scale") || 0);
        if (savedScale >= 0.6 && savedScale <= 2.0) {
          this.trackHeightScale = savedScale;
        }
      } catch (_) {}

      if (!this._resizeBound) {
        this._resizeBound = true;
        window.addEventListener("resize", () => this.renderAllWaveforms());
      }
      this.$watch("zoomPxPerSec", () => {
        this.$nextTick(() => this.renderAllWaveforms());
      });
      this.$watch("trackHeightScale", () => {
        try { localStorage.setItem("mediavault_pkg_track_scale", String(this.trackHeightScale)); } catch (_) {}
        this.$nextTick(() => this.renderAllWaveforms());
      });
      this.$nextTick(() => {
        const container = this.$refs.timelineScroll;
        if (container && !container._pinchBound) {
          container._pinchBound = true;
          container.addEventListener("wheel", (evt) => {
            if (evt.ctrlKey || evt.metaKey) {
              evt.preventDefault();
              const factor = Math.exp(-evt.deltaY * 0.008);
              this.zoomTimelineBy(factor, "pinch");
            }
          }, { passive: false });
          container.addEventListener("gesturestart", (evt) => evt.preventDefault(), { passive: false });
          container.addEventListener("gesturechange", (evt) => evt.preventDefault(), { passive: false });
          if (typeof ResizeObserver !== "undefined" && !container._waveResizeObs) {
            container._waveResizeObs = new ResizeObserver(() => this.renderAllWaveforms());
            container._waveResizeObs.observe(container);
          }
        }
      });
      await Promise.all([this.loadBootstrap(), this.refreshCacheStats()]);
      await Promise.all([this.checkMacHelper(), this.loadHistoryProjects()]);
      const lastId = (() => {
        try { return localStorage.getItem("mediavault_pkg_last_project_id") || ""; } catch (_) { return ""; }
      })();
      const match = this.historyProjects.find((p) => p.project_id === lastId) || this.historyProjects[0];
      if (match?.project_id) {
        await this.openProject(match.project_id, true);
      } else {
        this.projectId = `pkg_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
      }
    },

    _genProjectId() {
      return `pkg_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`;
    },

    async loadHistoryProjects() {
      try {
        const resp = await fetch("/api/packaging/projects");
        if (!resp.ok) return;
        const data = await resp.json();
        this.historyProjects = Array.isArray(data.items) ? data.items : [];
        this.historyTotalBytes = Number(data.total_bytes || 0);
      } catch (_) {}
    },

    buildProjectSnapshot() {
      return {
        project_id: this.projectId || this._genProjectId(),
        project_name: this.projectName || "未命名包装工程",
        video_filename: this.videoFilename || "",
        mac_video_path: this.macVideoPath || "",
        duration: Number(this.duration || 0),
        fps: Number(this.fps || 30),
        ref_waveform: Array.isArray(this.refWaveform) ? this.refWaveform.map((v) => Math.round(Number(v || 0) * 100) / 100) : [],
        speech_segments: this.speechSegments || [],
        transcript_segments: this.transcriptSegments || [],
        script_text: this.scriptText || "",
        global_tone: this.globalTone || "",
        original_fcpxml: this.originalFcpxml || "",
        original_fcpxml_name: this.originalFcpxmlName || "",
        clips: (this.clips || []).map((c) => ({ ...c })),
        ref_keyframes: (this.refKeyframes || []).map((k) => ({ ...k })),
        ref_audio_db: Number(this.refAudioDb || 0),
        master_bgm_db: Number(this.masterBgmDb ?? -4),
        master_sfx_db: Number(this.masterSfxDb ?? -1),
        ref_audio_muted: Boolean(this.refAudioMuted),
        bgm_muted: Boolean(this.bgmMuted),
        sfx_muted: Boolean(this.sfxMuted),
        global_auto_duck_enabled: Boolean(this.globalAutoDuckEnabled),
        track_height_scale: Number(this.trackHeightScale || 1.0),
        track_base_heights: { ...(this.trackBaseHeights || { subtitle: 36, voice: 84 }) },
        scope_mode: this.scopeMode || "all",
        range_in: this.rangeIn,
        range_out: this.rangeOut,
        zoom_px_per_sec: Number(this.zoomPxPerSec || 12),
      };
    },

    scheduleAutoSave(immediate = false) {
      if (this._hydratingProject) return;
      if (!this.projectId) this.projectId = this._genProjectId();
      if (this._autoSaveTimer) clearTimeout(this._autoSaveTimer);
      const delay = immediate ? 0 : 650;
      this.saveStatus = "saving";
      this._autoSaveTimer = setTimeout(() => {
        this._commitAutoSave();
      }, delay);
    },

    async _commitAutoSave() {
      if (!this.projectId || this._hydratingProject) return;
      try {
        const snap = this.buildProjectSnapshot();
        try { localStorage.setItem("mediavault_pkg_last_project_id", this.projectId); } catch (_) {}
        const resp = await fetch(`/api/packaging/projects/${encodeURIComponent(this.projectId)}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(snap),
        });
        if (resp.ok) {
          this.saveStatus = "saved";
          await this.loadHistoryProjects();
        }
      } catch (_) {}
    },

    async createNewProject(customName = "") {
      this.pausePlayback();
      if (this.clips.length || this.videoFilename || this.scriptText.trim() || this.originalFcpxml) {
        await this._commitAutoSave();
      }
      this._hydratingProject = true;
      try {
        if (this.videoUrl && this.videoUrl.startsWith("blob:")) {
          try { URL.revokeObjectURL(this.videoUrl); } catch (_) {}
        }
        const now = new Date();
        const pad = (n) => String(n).padStart(2, "0");
        const stamp = `${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`;
        this.projectId = this._genProjectId();
        this.projectName = customName || `包装项目 ${stamp}`;
        this.videoUrl = "";
        this.videoFilename = "";
        this.macVideoPath = "";
        this.duration = 0;
        this.fps = 60;
        this.currentTime = 0;
        this.refWaveform = [];
        this._refWaveformHiRes = null;
        this._refPcm16k = null;
        this.speechSegments = [];
        this.transcriptSegments = [];
        this.scriptText = "";
        this.globalTone = "";
        this.originalFcpxml = "";
        this.originalFcpxmlName = "";
        this.clips = [];
        this.refKeyframes = [];
        this.selectedClipId = "";
        this.selectedClipIds = [];
        this.marqueeBox = null;
        this.selectedKeyframe = null;
        this.rangeIn = null;
        this.rangeOut = null;
        this.rangeAnalysis = null;
        this.rangeCandidates = [];
        this.rangeDraft = null;
        this.rangeReply = "";
        this.refAudioDb = 0;
        this.masterBgmDb = -4;
        this.masterSfxDb = -1;
        this.refAudioMuted = false;
        this.bgmMuted = false;
        this.sfxMuted = false;
        this.globalAutoDuckEnabled = false;
        this.clipWarning = false;
        this.historyDrawerOpen = false;
        this.switcherOpen = false;
        try { localStorage.setItem("mediavault_pkg_last_project_id", this.projectId); } catch (_) {}
      } finally {
        this._hydratingProject = false;
      }
      await this._commitAutoSave();
      this.$nextTick(() => this.renderAllWaveforms());
      this.showToast(`已新建项目：${this.projectName}`);
    },

    async openProject(pid, silent = false) {
      if (!pid) return;
      this.pausePlayback();
      this._hydratingProject = true;
      try {
        const resp = await fetch(`/api/packaging/projects/${encodeURIComponent(pid)}`);
        if (!resp.ok) return;
        const data = await resp.json();
        const p = data.project;
        if (!p) return;

        if (this.videoUrl && this.videoUrl.startsWith("blob:")) {
          try { URL.revokeObjectURL(this.videoUrl); } catch (_) {}
        }
        this.projectId = p.project_id || pid;
        this.projectName = p.project_name || "未命名包装工程";
        this.videoUrl = "";
        this.videoFilename = p.video_filename || "";
        this.macVideoPath = p.mac_video_path || "";
        this.duration = Number(p.duration || 0);
        this.fps = Number(p.fps || 60);
        this.currentTime = 0;
        this.refWaveform = Array.isArray(p.ref_waveform) ? p.ref_waveform : [];
        this._refWaveformHiRes = null;
        this._refPcm16k = null;
        this.speechSegments = Array.isArray(p.speech_segments) ? p.speech_segments : [];
        this.transcriptSegments = Array.isArray(p.transcript_segments) ? p.transcript_segments : [];
        this.scriptText = p.script_text || "";
        this.globalTone = p.global_tone || "";
        this.originalFcpxml = p.original_fcpxml || "";
        this.originalFcpxmlName = p.original_fcpxml_name || "";
        this.clips = (Array.isArray(p.clips) ? p.clips : []).map((c) => this._normalizeClip(c));
        this.refKeyframes = Array.isArray(p.ref_keyframes) ? p.ref_keyframes : [];
        this.refAudioDb = Number(p.ref_audio_db ?? 0);
        this.masterBgmDb = Number(p.master_bgm_db ?? -4);
        this.masterSfxDb = Number(p.master_sfx_db ?? -1);
        this.refAudioMuted = Boolean(p.ref_audio_muted);
        this.bgmMuted = Boolean(p.bgm_muted);
        this.sfxMuted = Boolean(p.sfx_muted);
        this.globalAutoDuckEnabled = Boolean(p.global_auto_duck_enabled);
        if (p.track_height_scale) {
          this.trackHeightScale = Math.max(0.6, Math.min(2.0, Number(p.track_height_scale)));
        }
        if (p.track_base_heights && typeof p.track_base_heights === "object") {
          this.trackBaseHeights = { subtitle: 36, voice: 84, ...p.track_base_heights };
        }
        if (p.scope_mode) this.scopeMode = p.scope_mode;
        this.rangeIn = p.range_in !== undefined ? p.range_in : null;
        this.rangeOut = p.range_out !== undefined ? p.range_out : null;
        if (p.zoom_px_per_sec) {
          this.zoomPxPerSec = Number(p.zoom_px_per_sec);
          this._preserveSavedZoom = true;
        } else {
          this._preserveSavedZoom = false;
        }
        this.selectedClipId = "";
        this.selectedClipIds = [];
        this.marqueeBox = null;
        this.selectedKeyframe = null;
        this.historyDrawerOpen = false;
        this.switcherOpen = false;
        this.saveStatus = "saved";
        try { localStorage.setItem("mediavault_pkg_last_project_id", this.projectId); } catch (_) {}

        this.clips.forEach((c) => this._ensureClipWaveformPeaks(c));
        this.$nextTick(() => {
          if (this.duration > 0 && !p.zoom_px_per_sec) {
            this.fitTimelineToWindow();
          } else {
            this.renderAllWaveforms();
          }
        });
        if (!silent) {
          this.showToast(`已切换项目：${this.projectName}（${this.clips.length} 段音频）`);
        }
        // Auto-restore zero-copy symlinked reference video via Mac Helper
        if (this.macHelperOnline && (this.macVideoPath || this.videoFilename)) {
          this._autoRestoreRefVideo();
        }
      } catch (_) {
      } finally {
        this._hydratingProject = false;
      }
    },

    async _autoRestoreRefVideo() {
      if (!this.macHelperOnline || !this.projectId) return;
      try {
        const resp = await fetch(`${this.macHelperUrl}/packaging/register-ref-video`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            project_id: this.projectId,
            path: this.macVideoPath || "",
          }),
        });
        if (!resp.ok) return;
        const data = await resp.json();
        if (data.ok && data.exists && data.stream_url) {
          this.macVideoPath = data.path || this.macVideoPath;
          this.videoFilename = data.filename || this.videoFilename;
          this.videoUrl = data.stream_url;
          if (!this._refWaveformHiRes || !this.refWaveform.length) {
            this.extractRefPeaksViaHelper();
          }
        }
      } catch (_) {}
    },

    async deleteProject(pid) {
      if (!pid) return;
      try {
        const resp = await fetch(`/api/packaging/projects/${encodeURIComponent(pid)}`, { method: "DELETE" });
        if (!resp.ok) return;
        await Promise.all([this.loadHistoryProjects(), this.refreshCacheStats()]);
        if (this.projectId === pid) {
          const next = this.historyProjects[0];
          if (next?.project_id) {
            await this.openProject(next.project_id, true);
          } else {
            await this.createNewProject();
          }
        }
        this.showToast("已删除历史项目存档");
      } catch (_) {}
    },

    async clearAllHistoryProjects() {
      try {
        const resp = await fetch("/api/packaging/projects/clear", { method: "POST" });
        if (resp.ok) {
          const data = await resp.json();
          await Promise.all([this.loadHistoryProjects(), this.refreshCacheStats()]);
          await this.createNewProject();
          this.showToast(`已清空历史项目缓存（释放 ${this.formatBytes(data.freed_bytes || 0)}）`);
        }
      } catch (_) {}
    },

    startRenameProject() {
      this.isEditingProjectName = true;
      this.$nextTick(() => {
        const inp = this.$refs.projectNameInput;
        if (inp) {
          inp.focus();
          inp.select();
        }
      });
    },

    commitRenameProject() {
      this.isEditingProjectName = false;
      this.projectName = (this.projectName || "").trim() || "未命名包装工程";
      this.scheduleAutoSave(true);
    },

    showToast(msg, type = "info") {
      this.toastMsg = msg;
      this.toastType = type;
      if (this._toastTimer) clearTimeout(this._toastTimer);
      this._toastTimer = setTimeout(() => {
        this.toastMsg = "";
      }, 4200);
    },

    async loadBootstrap() {
      try {
        const resp = await fetch("/api/bootstrap");
        if (!resp.ok) return;
        const data = await resp.json();
        if (data.site) this.site = data.site;
        if (data.client?.mac_helper_url) this.macHelperUrl = data.client.mac_helper_url;
        if (data.audio_plugin?.default_scope) this.scopeMode = data.audio_plugin.default_scope;
      } catch (_) {}
    },

    async checkMacHelper() {
      try {
        const resp = await fetch(`${this.macHelperUrl}/health`, { mode: "cors" });
        this.macHelperOnline = resp.ok;
      } catch (_) {
        this.macHelperOnline = false;
      }
    },

    async refreshCacheStats() {
      try {
        const resp = await fetch("/api/audio/cache/stats");
        if (resp.ok) {
          this.cacheStats = await resp.json();
        }
      } catch (_) {}
    },

    async clearAiCaches() {
      this.cacheClearing = true;
      try {
        const resp = await fetch("/api/audio/cache/clear", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ force_all: true }),
        });
        const data = await resp.json();
        if (resp.ok) {
          this.cacheStats = data.stats || this.cacheStats;
          this.showToast(`已清理 AI 临时缓存：释放 ${this.formatBytes(data.freed_bytes || 0)}（保留母库已入库音频）`);
        } else {
          this.showToast(data.detail || "清理缓存失败", "error");
        }
      } catch (err) {
        this.showToast("清理缓存请求异常", "error");
      } finally {
        this.cacheClearing = false;
      }
    },

    // ------------------------------------------------------------------
    // Formatting Helpers
    // ------------------------------------------------------------------
    formatTime(sec, showTenths = true) {
      const s = Math.max(0, Number(sec || 0));
      const m = Math.floor(s / 60);
      const rem = s - m * 60;
      const whole = Math.floor(rem);
      const tenths = Math.floor((rem - whole) * 10);
      const mm = String(m).padStart(2, "0");
      const ss = String(whole).padStart(2, "0");
      return showTenths ? `${mm}:${ss}.${tenths}` : `${mm}:${ss}`;
    },

    formatBytes(bytes) {
      const b = Number(bytes || 0);
      if (b < 1024) return `${b} B`;
      if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`;
      if (b < 1024 * 1024 * 1024) return `${(b / (1024 * 1024)).toFixed(1)} MB`;
      return `${(b / (1024 * 1024 * 1024)).toFixed(2)} GB`;
    },

    dbToGain(db) {
      if (Number(db) <= -48) return 0;
      return Math.pow(10, Number(db || 0) / 20);
    },

    gainToDb(gain) {
      const g = Math.max(0.0001, Number(gain || 0));
      return Math.max(-48, Math.min(12, 20 * Math.log10(g)));
    },

    secToPx(sec) {
      return Number(sec || 0) * this.zoomPxPerSec;
    },

    pxToSec(px) {
      return Math.max(0, Math.min(this.effectiveDuration(), Number(px || 0) / this.zoomPxPerSec));
    },

    effectiveDuration() {
      let maxEnd = Number(this.duration || 0);
      for (const c of this.clips) {
        maxEnd = Math.max(maxEnd, Number(c.start_sec || 0) + Number(c.duration_sec || 0));
      }
      return Math.max(10, maxEnd);
    },

    timelineWidthPx() {
      return Math.max(400, Math.ceil(this.effectiveDuration() * this.zoomPxPerSec) + 24);
    },

    getTrackHeight(trackKey) {
      const defaults = { subtitle: 36, voice: 84 };
      let defH = defaults[trackKey];
      if (!defH) defH = String(trackKey).startsWith("sfx") ? 64 : 78;
      const base = Number((this.trackBaseHeights && this.trackBaseHeights[trackKey]) || defH);
      return Math.round(Math.max(30, Math.min(260, base * Number(this.trackHeightScale || 1.0))));
    },

    trackLaneIndices(track) {
      let maxLane = 0;
      for (const c of this.clips || []) {
        if (c.track === track) {
          maxLane = Math.max(maxLane, Math.max(0, Number(c.lane || 0)));
        }
      }
      if (this._dragState?.type === "clip-move" && this.draggingClipTrack === track) {
        maxLane = maxLane + 1;
      }
      const list = [];
      for (let i = 0; i <= maxLane; i++) list.push(i);
      return list;
    },

    _findNonOverlappingLane(track, startSec, endSec, excludeClipId = "", preferredLane = 0) {
      const isFree = (laneIdx) => {
        for (const c of this.clips || []) {
          if (c.track !== track || c.clip_id === excludeClipId) continue;
          if (Math.max(0, Number(c.lane || 0)) !== laneIdx) continue;
          const cs = Number(c.start_sec || 0);
          const ce = cs + Number(c.duration_sec || 0);
          if (ce > startSec + 0.02 && cs < endSec - 0.02) return false;
        }
        return true;
      };
      const pref = Math.max(0, Number(preferredLane || 0));
      if (isFree(pref)) return pref;
      let lane = 0;
      while (!isFree(lane)) lane++;
      return lane;
    },

    subtitleClipStyle(tseg) {
      const maxDur = this.duration > 0 ? Number(this.duration) : this.effectiveDuration();
      const s = Math.max(0, Number(tseg?.start || 0));
      if (s >= maxDur) return { display: "none" };
      const e = Math.max(s, Math.min(maxDur, Number(tseg?.end || s)));
      const leftPx = this.secToPx(s);
      const maxEndPx = this.secToPx(maxDur);
      const availPx = Math.max(0, maxEndPx - leftPx);
      if (availPx <= 0.2) return { display: "none" };
      const rawW = Math.min(this.secToPx(e - s), availPx);
      const wPx = Math.min(availPx, Math.max(1, rawW));
      if (wPx < 12) {
        return {
          left: `${leftPx}px`,
          width: `${wPx}px`,
          padding: "0px",
          borderWidth: "0px",
          color: "transparent",
        };
      }
      if (wPx < 24) {
        return {
          left: `${leftPx}px`,
          width: `${wPx}px`,
          padding: "0px 2px",
          border: "1px solid rgba(255,255,255,0.14)",
        };
      }
      return {
        left: `${leftPx}px`,
        width: `${wPx}px`,
        padding: "0px 6px",
        border: "1px solid rgba(255,255,255,0.16)",
      };
    },

    minZoomPxPerSec() {
      const container = this.$refs.timelineScroll;
      const viewW = Math.max(400, (container?.clientWidth || 980) - 140 - 24);
      const dur = this.effectiveDuration();
      return Math.max(0.4, Math.min(4, Math.floor((viewW / dur) * 10) / 10));
    },

    fitTimelineToWindow() {
      const container = this.$refs.timelineScroll;
      const viewW = Math.max(400, (container?.clientWidth || 980) - 140 - 24);
      const dur = this.effectiveDuration();
      this.zoomPxPerSec = Number(Math.max(0.4, Math.min(120, viewW / dur)).toFixed(2));
      if (container) container.scrollLeft = 0;
      this.$nextTick(() => this.renderAllWaveforms());
      this.showToast("已自适应全片时间线");
    },

    _applyZoomPivot(nextZoom, pivotMode = "auto") {
      const container = this.$refs.timelineScroll;
      const prevZoom = Number(this.zoomPxPerSec || 10);
      const minZ = this.minZoomPxPerSec();
      const clampedZoom = Number(Math.max(minZ, Math.min(120, Number(nextZoom || prevZoom))).toFixed(2));
      if (Math.abs(clampedZoom - prevZoom) < 0.01) return;

      const useSkimmer = (pivotMode === "pinch" || pivotMode === "shortcut" || pivotMode === "auto") && this.skimmerVisible;
      const anchorSec = useSkimmer ? Number(this.skimmerSec || 0) : Number(this.currentTime || 0);

      let screenRelX = null;
      if (container) {
        const viewW = Math.max(300, container.clientWidth - 140);
        const anchorOldPx = anchorSec * prevZoom;
        const curRelX = anchorOldPx - (container.scrollLeft || 0);
        if (curRelX >= 0 && curRelX <= viewW) {
          screenRelX = curRelX;
        } else {
          screenRelX = viewW * 0.5;
        }
      }

      this.zoomPxPerSec = clampedZoom;
      if (useSkimmer) {
        this.skimmerPx = this.secToPx(anchorSec);
      }
      this.$nextTick(() => {
        if (container && screenRelX !== null) {
          container.scrollLeft = Math.max(0, anchorSec * clampedZoom - screenRelX);
        }
        this.renderAllWaveforms();
      });
    },

    zoomTimelineBy(factor, triggerSource = "shortcut") {
      const prevZoom = Number(this.zoomPxPerSec || 10);
      this._applyZoomPivot(prevZoom * factor, triggerSource);
    },

    onZoomSliderInput(nextVal) {
      this._applyZoomPivot(Number(nextVal || this.zoomPxPerSec), "toolbar");
    },

    startPaneSplitterDrag(evt) {
      evt.stopPropagation();
      this._dragState = {
        type: "pane-split",
        startClientX: evt.clientX,
        origRightW: Number(this.rightPaneWidthPx || 440),
      };
    },

    startTrackHeightDrag(evt, trackKey) {
      evt.stopPropagation();
      const defaults = { subtitle: 36, voice: 84 };
      const defH = defaults[trackKey] || (String(trackKey).startsWith("sfx") ? 64 : 78);
      const origBaseH = Number((this.trackBaseHeights && this.trackBaseHeights[trackKey]) || defH);
      this._dragState = {
        type: "track-height",
        trackKey,
        startClientY: evt.clientY,
        origBaseH,
      };
    },

    rulerTicks() {
      const dur = this.effectiveDuration();
      const z = Number(this.zoomPxPerSec || 10);
      let step = 10;
      if (z < 1.2) step = 120;
      else if (z < 2.8) step = 60;
      else if (z < 6) step = 30;
      else if (z < 10) step = 20;
      else if (z < 25) step = 10;
      else if (z < 45) step = 5;
      else step = 2;
      const ticks = [];
      for (let t = 0; t <= dur; t += step) {
        ticks.push({ sec: t, px: this.secToPx(t), label: this.formatTime(t, false) });
      }
      return ticks;
    },

    // ------------------------------------------------------------------
    // Local 720p Reference Video & Optional Scheme A FCPXML / Script
    // ------------------------------------------------------------------
    onVideoFileSelected(evt) {
      const file = evt?.target?.files?.[0];
      if (!file) return;
      this.loadVideoFile(file);
      evt.target.value = "";
    },

    async onDropMainArea(evt) {
      const dt = evt?.dataTransfer;
      const files = Array.from(dt?.files || []);
      if (!files.length) return;
      for (const f of files) {
        const lower = (f.name || "").toLowerCase();
        if (lower.endsWith(".srt") || lower.endsWith(".vtt") || lower.endsWith(".txt") || lower.endsWith(".md") || lower.endsWith(".docx") || lower.endsWith(".doc")) {
          this.loadScriptFile(f);
        } else if (f.type.startsWith("video/") || /\.(mp4|mov|m4v|webm|mkv)$/i.test(lower)) {
          this.loadVideoFile(f);
        }
      }
    },

    async pickRefVideo() {
      if (this.macHelperOnline) {
        try {
          if (!this.projectId) this.projectId = this._genProjectId();
          const resp = await fetch(`${this.macHelperUrl}/packaging/pick-video`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ project_id: this.projectId }),
          });
          const data = await resp.json();
          if (data.cancelled) return;
          if (resp.ok && data.ok && data.stream_url) {
            this.pausePlayback();
            if (this.videoUrl && this.videoUrl.startsWith("blob:")) {
              try { URL.revokeObjectURL(this.videoUrl); } catch (_) {}
            }
            this.macVideoPath = data.path || "";
            this.videoFilename = data.filename || "参考片.mp4";
            this.videoUrl = data.stream_url;
            if (this.projectName.startsWith("未命名") || this.projectName.startsWith("包装项目")) {
              this.projectName = this.videoFilename.replace(/\.[^.]+$/, "") || this.projectName;
            }
            this.currentTime = 0;
            this.refWaveform = [];
            this._refWaveformHiRes = null;
            this.speechSegments = [];
            this._refPcm16k = null;
            this.rangeAnalysis = null;
            this.rangeStatusText = "";
            this.showToast(`已零拷贝挂载参考片：${this.videoFilename}（正在本地提取高精度波形）`);
            this.extractRefPeaksViaHelper();
            this.scheduleAutoSave(true);
            return;
          }
        } catch (_) {}
      }
      this.$refs.videoFileInput?.click();
    },

    async loadVideoFile(file) {
      this.pausePlayback();
      if (this.videoUrl && this.videoUrl.startsWith("blob:")) {
        try { URL.revokeObjectURL(this.videoUrl); } catch (_) {}
      }
      this.videoUrl = URL.createObjectURL(file);
      this.videoFilename = file.name;
      this.macVideoPath = "";
      if (this.projectName.startsWith("未命名") || this.projectName.startsWith("包装项目")) {
        this.projectName = file.name.replace(/\.[^.]+$/, "") || "未命名包装工程";
      }
      this.currentTime = 0;
      this.refWaveform = [];
      this._refWaveformHiRes = null;
      this.speechSegments = [];
      this._refPcm16k = null;
      this.rangeAnalysis = null;
      this.rangeStatusText = "";
      this.showToast(`已挂载参考片：${file.name}`);
      this._detectVideoFpsFromFile(file);
      this.decodeReferenceAudioWaveform(file);
    },

    async _detectVideoFpsFromFile(file) {
      // Binary ISO-BMFF (MP4/MOV) moov atom FPS reader (avoids shifting manual selectors)
      try {
        const scanTopBoxes = async (startOffset, maxBytes) => {
          let offset = startOffset;
          const limit = Math.min(file.size, startOffset + maxBytes);
          while (offset + 8 <= limit) {
            const hdr = new DataView(await file.slice(offset, offset + 16).arrayBuffer());
            let boxSize = hdr.getUint32(0, false);
            const type = String.fromCharCode(hdr.getUint8(4), hdr.getUint8(5), hdr.getUint8(6), hdr.getUint8(7));
            let hdrLen = 8;
            if (boxSize === 1 && offset + 16 <= file.size) {
              const hi = hdr.getUint32(8, false);
              const lo = hdr.getUint32(12, false);
              boxSize = hi * 4294967296 + lo;
              hdrLen = 16;
            } else if (boxSize === 0) {
              boxSize = file.size - offset;
            }
            if (boxSize < 8) break;
            if (type === "moov" && boxSize <= 12 * 1024 * 1024) {
              return await file.slice(offset + hdrLen, offset + boxSize).arrayBuffer();
            }
            offset += boxSize;
          }
          return null;
        };

        let moovBuf = await scanTopBoxes(0, 8 * 1024 * 1024);
        if (!moovBuf && file.size > 16) {
          // Tail scan fallback for non-faststart MP4/MOV
          const tailStart = Math.max(0, file.size - 10 * 1024 * 1024);
          const tailView = new Uint8Array(await file.slice(tailStart, file.size).arrayBuffer());
          for (let i = 4; i < tailView.length - 8; i++) {
            if (tailView[i] === 0x6d && tailView[i + 1] === 0x6f && tailView[i + 2] === 0x6f && tailView[i + 3] === 0x76) {
              const dv = new DataView(tailView.buffer, i - 4, 8);
              const sz = dv.getUint32(0, false);
              if (sz >= 64 && sz <= 12 * 1024 * 1024 && (i - 4 + sz) <= tailView.length) {
                moovBuf = tailView.slice(i + 4, i - 4 + sz).buffer;
                break;
              }
            }
          }
        }
        if (!moovBuf) return;

        const dv = new DataView(moovBuf);
        const readStr = (pos) => String.fromCharCode(dv.getUint8(pos), dv.getUint8(pos + 1), dv.getUint8(pos + 2), dv.getUint8(pos + 3));
        const walkBoxes = (start, end, cb) => {
          let p = start;
          while (p + 8 <= end) {
            const sz = dv.getUint32(p, false);
            if (sz < 8 || p + sz > end) break;
            cb(readStr(p + 4), p + 8, p + sz);
            p += sz;
          }
        };

        let detectedFps = null;
        walkBoxes(0, moovBuf.byteLength, (t1, s1, e1) => {
          if (t1 !== "trak" || detectedFps) return;
          let timescale = 0;
          let isVideo = false;
          let sampleDelta = 0;
          const inspectMdia = (s2, e2) => {
            walkBoxes(s2, e2, (t, a, b) => {
              if (t === "mdhd" && a + 20 <= b) {
                const ver = dv.getUint8(a);
                timescale = ver === 1 ? dv.getUint32(a + 20, false) : dv.getUint32(a + 12, false);
              } else if (t === "hdlr" && a + 12 <= b) {
                if (readStr(a + 8) === "vide") isVideo = true;
              } else if (t === "minf" || t === "stbl") {
                inspectMdia(a, b);
              } else if (t === "stts" && a + 16 <= b) {
                const count = dv.getUint32(a + 4, false);
                if (count > 0) sampleDelta = dv.getUint32(a + 12, false);
              }
            });
          };
          walkBoxes(s1, e1, (t2, a2, b2) => {
            if (t2 === "mdia") inspectMdia(a2, b2);
          });
          if (isVideo && timescale > 0 && sampleDelta > 0) {
            const raw = timescale / sampleDelta;
            const stds = [23.976, 24, 25, 29.97, 30, 50, 59.94, 60];
            detectedFps = stds.reduce((prev, cur) => (Math.abs(cur - raw) < Math.abs(prev - raw) ? cur : prev));
          }
        });
        if (detectedFps && !this.originalFcpxml) {
          this.fps = detectedFps;
        }
      } catch (_) {}
    },

    onVideoLoadedMetadata() {
      const v = this.$refs.refVideo;
      if (!v) return;
      const vidDur = Number(v.duration || 0);
      if (vidDur > 0) this.duration = vidDur;
      if (this.duration > 0 && !this._preserveSavedZoom) {
        const container = this.$refs.timelineScroll;
        const viewW = Math.max(400, (container?.clientWidth || 980) - 140 - 24);
        this.zoomPxPerSec = Number(Math.max(0.4, Math.min(48, viewW / this.duration)).toFixed(2));
      }
      this._preserveSavedZoom = false;
      this.$nextTick(() => this.renderAllWaveforms());
    },

    async extractRefPeaksViaHelper() {
      if (!this.macHelperOnline || (!this.projectId && !this.macVideoPath)) return;
      this.waveformLoading = true;
      try {
        const resp = await fetch(`${this.macHelperUrl}/packaging/extract-ref-peaks`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            project_id: this.projectId,
            path: this.macVideoPath || "",
          }),
        });
        if (!resp.ok) return;
        const data = await resp.json();
        if (!data.ok) return;
        if (data.duration > 0) this.duration = Number(data.duration);
        if (data.fps > 0) this.fps = Number(data.fps);
        if (Array.isArray(data.compact_peaks) && data.compact_peaks.length) {
          this.refWaveform = data.compact_peaks;
        }
        if (data.hi_res_peaks_b64) {
          const binStr = atob(data.hi_res_peaks_b64);
          const arr = new Float32Array(binStr.length);
          for (let i = 0; i < binStr.length; i++) {
            arr[i] = Math.max(0.04, binStr.charCodeAt(i) / 255);
          }
          this._refWaveformHiRes = arr;
        }
        if (!this.transcriptSegments.length && !this.speechSegments.length && Array.isArray(data.speech_segments)) {
          this.speechSegments = data.speech_segments;
        }
      } catch (_) {
      } finally {
        this.waveformLoading = false;
        this.$nextTick(() => this.renderAllWaveforms());
        this.scheduleAutoSave();
      }
    },

    async decodeReferenceAudioWaveform(file) {
      if (file && file.size > 350 * 1024 * 1024) {
        this.refWaveform = Array.from({ length: 400 }, () => 0.16);
        this.$nextTick(() => this.renderAllWaveforms());
        this.showToast("视频体积超过 350MB，已跳过浏览器全量内存解码（连接 Mac 助手可本机极速提波形）");
        return;
      }
      this.waveformLoading = true;
      try {
        const arrBuf = await file.arrayBuffer();
        await this._decodeAudioBufferToRefState(arrBuf);
      } catch (_) {
        this.refWaveform = Array.from({ length: 400 }, () => 0.14);
      } finally {
        this.waveformLoading = false;
        this.$nextTick(() => this.renderAllWaveforms());
        this.scheduleAutoSave();
      }
    },

    async _decodeAudioBufferToRefState(arrBuf) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      const tempCtx = new Ctx();
      try {
        const audioBuf = await tempCtx.decodeAudioData(arrBuf);
        const chan = audioBuf.getChannelData(0);
        const dur = audioBuf.duration || this.duration || 1;
        if (!this.duration) this.duration = dur;

        // 1) Compact peaks for lightweight JSON persistence
        const compactBins = 2000;
        const compactStep = Math.max(1, Math.floor(chan.length / compactBins));
        const compactPeaks = [];
        let maxCompact = 0.001;
        for (let i = 0; i < compactBins; i++) {
          const s = i * compactStep;
          const e = Math.min(chan.length, s + compactStep);
          let pk = 0;
          const stride = Math.max(1, Math.floor((e - s) / 16));
          for (let j = s; j < e; j += stride) {
            const av = Math.abs(chan[j]);
            if (av > pk) pk = av;
          }
          if (pk > maxCompact) maxCompact = pk;
          compactPeaks.push(pk);
        }
        this.refWaveform = compactPeaks.map((p) => Number(Math.max(0.04, Math.min(1, Math.pow(p / maxCompact, 1.2))).toFixed(3)));

        // 2) High-resolution true-peak array in memory (~30 bins/sec up to 48k) for NLE zoom fidelity
        const hiBins = Math.min(48000, Math.max(4000, Math.ceil(dur * 30)));
        const hiStep = Math.max(1, Math.floor(chan.length / hiBins));
        const hiRaw = new Float32Array(hiBins);
        let maxHi = 0.001;
        for (let i = 0; i < hiBins; i++) {
          const s = i * hiStep;
          const e = Math.min(chan.length, s + hiStep);
          let pk = 0;
          const stride = Math.max(1, Math.floor((e - s) / 12));
          for (let j = s; j < e; j += stride) {
            const av = Math.abs(chan[j]);
            if (av > pk) pk = av;
          }
          if (pk > maxHi) maxHi = pk;
          hiRaw[i] = pk;
        }
        for (let i = 0; i < hiBins; i++) {
          hiRaw[i] = Math.max(0.04, Math.min(1, Math.pow(hiRaw[i] / maxHi, 1.25)));
        }
        this._refWaveformHiRes = hiRaw;

        if (!this.transcriptSegments.length && !this.speechSegments.length) {
          this.speechSegments = this._detectSpeechSegments(chan, audioBuf.sampleRate, dur);
        }

        // 3) Downsample channel 0 cleanly to 16kHz mono Int16 PCM for instant range slicing
        const srcRate = audioBuf.sampleRate || 44100;
        const dstRate = 16000;
        const dstLen = Math.max(1, Math.floor((chan.length * dstRate) / srcRate));
        const pcm16 = new Int16Array(dstLen);
        const ratio = srcRate / dstRate;
        for (let i = 0; i < dstLen; i++) {
          const s0 = Math.floor(i * ratio);
          const s1 = Math.min(chan.length, Math.max(s0 + 1, Math.floor((i + 1) * ratio)));
          let acc = 0;
          for (let k = s0; k < s1; k++) acc += chan[k];
          const sample = Math.max(-1, Math.min(1, acc / (s1 - s0)));
          pcm16[i] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
        }
        this._refPcmSampleRate = dstRate;
        this._refPcm16k = pcm16;
      } finally {
        try { await tempCtx.close(); } catch (_) {}
      }
    },

    renderAllWaveforms() {
      if (this._waveRaf) return;
      this._waveRaf = requestAnimationFrame(() => {
        this._waveRaf = null;
        this.renderRefWaveformCanvas();
        this.renderAllClipWaveforms();
      });
    },

    renderRefWaveformCanvas() {
      const canvas = this.$refs.refWaveCanvas;
      const container = this.$refs.timelineScroll;
      const peaks = (this._refWaveformHiRes && this._refWaveformHiRes.length) ? this._refWaveformHiRes : this.refWaveform;
      if (!canvas || !container || !peaks || !peaks.length) return;
      const dur = this.duration > 0 ? Number(this.duration) : this.effectiveDuration();
      if (dur <= 0) return;

      const refEndPx = this.secToPx(dur);
      const scrollLeft = Math.max(0, Math.floor(container.scrollLeft || 0));
      const viewW = Math.max(320, Math.ceil(container.clientWidth - 140));
      const visL = scrollLeft;
      const visR = Math.min(refEndPx, scrollLeft + viewW + 4);
      if (visR <= visL) {
        canvas.style.display = "none";
        return;
      }
      canvas.style.display = "block";
      const visW = Math.max(2, Math.ceil(visR - visL));
      const viewH = Math.max(32, canvas.parentElement?.clientHeight || this.getTrackHeight("voice"));
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      const targetW = Math.round(visW * dpr);
      const targetH = Math.round(viewH * dpr);
      if (canvas.width !== targetW || canvas.height !== targetH) {
        canvas.width = targetW;
        canvas.height = targetH;
      }
      canvas.style.left = `${visL}px`;
      canvas.style.width = `${visW}px`;
      canvas.style.height = `${viewH}px`;

      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, visW, viewH);

      const barPitch = 2;
      const barW = 1.5;
      const midY = viewH / 2;
      const maxBarH = Math.max(8, viewH - 10);
      ctx.fillStyle = "#37534a";

      for (let x = 0; x < visW; x += barPitch) {
        const t0 = (visL + x) / this.zoomPxPerSec;
        const t1 = (visL + x + barPitch) / this.zoomPxPerSec;
        if (t0 >= dur) break;
        if (t1 < 0) continue;
        const i0 = Math.max(0, Math.min(peaks.length - 1, Math.floor((t0 / dur) * peaks.length)));
        const i1 = Math.max(i0, Math.min(peaks.length - 1, Math.ceil((t1 / dur) * peaks.length)));
        let pk = 0;
        for (let k = i0; k <= i1; k++) {
          if (peaks[k] > pk) pk = peaks[k];
        }
        const h = Math.max(2, pk * maxBarH);
        ctx.fillRect(x, midY - h / 2, barW, h);
      }
    },

    renderAllClipWaveforms() {
      const container = this.$refs.timelineScroll;
      if (!container) return;
      const scrollLeft = container.scrollLeft || 0;
      const viewW = Math.max(240, container.clientWidth - 140);
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      const canvases = container.querySelectorAll("canvas.pkg-clip-wave-canvas");

      for (const canvas of canvases) {
        const clipId = canvas.dataset.clipId;
        const clip = this.clips.find((c) => c.clip_id === clipId);
        if (!clip) continue;
        const cLeft = Number(clip.start_sec || 0) * this.zoomPxPerSec;
        const cDur = Math.max(0.2, Number(clip.duration_sec || 1));
        const cWidth = Math.max(28, cDur * this.zoomPxPerSec);
        const cRight = cLeft + cWidth;
        const visL = Math.max(cLeft, scrollLeft);
        const visR = Math.min(cRight, scrollLeft + viewW);
        if (visR <= visL) {
          canvas.style.display = "none";
          continue;
        }
        canvas.style.display = "block";
        const relX = visL - cLeft;
        const visW = Math.max(2, Math.ceil(visR - visL));
        const viewH = Math.max(24, canvas.parentElement?.clientHeight || 56);
        canvas.style.left = `${relX}px`;
        canvas.style.width = `${visW}px`;
        canvas.style.height = `${viewH}px`;

        const targetW = Math.round(visW * dpr);
        const targetH = Math.round(viewH * dpr);
        if (canvas.width !== targetW || canvas.height !== targetH) {
          canvas.width = targetW;
          canvas.height = targetH;
        }
        const ctx = canvas.getContext("2d");
        if (!ctx) continue;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, visW, viewH);

        const peaks = this._clipHiResPeaks[clip.stream_url]
          || (Array.isArray(clip.waveform_peaks) && clip.waveform_peaks.length ? clip.waveform_peaks : null);
        const assetDur = Math.max(0.2, Number(clip.asset_duration || cDur));
        const trimStart = Math.max(0, Number(clip.trim_start_sec || 0));
        const barPitch = 2;
        const barW = 1.5;
        const midY = viewH * 0.54;
        const maxBarH = Math.max(8, viewH - 14);
        ctx.fillStyle = clip.track === "sfx" ? "rgba(200, 70, 28, 0.56)" : "rgba(31, 92, 77, 0.55)";

        for (let x = 0; x < visW; x += barPitch) {
          let pk = 0.12;
          if (peaks && peaks.length) {
            const t0 = trimStart + (relX + x) / this.zoomPxPerSec;
            const t1 = trimStart + (relX + x + barPitch) / this.zoomPxPerSec;
            const w0 = assetDur > 0 ? ((t0 % assetDur) / assetDur) : 0;
            const w1 = assetDur > 0 ? ((t1 % assetDur) / assetDur) : 0;
            const i0 = Math.max(0, Math.min(peaks.length - 1, Math.floor(w0 * peaks.length)));
            const i1 = w1 >= w0
              ? Math.max(i0, Math.min(peaks.length - 1, Math.ceil(w1 * peaks.length)))
              : i0;
            let m = 0;
            for (let k = i0; k <= i1; k++) {
              if (peaks[k] > m) m = peaks[k];
            }
            pk = Math.max(0.06, Math.min(1, m));
          }
          const h = Math.max(2, pk * maxBarH);
          ctx.fillRect(x, midY - h / 2, barW, h);
        }
      }
    },

    _detectSpeechSegments(chan, sampleRate, dur) {
      const winSec = 0.08;
      const winSamples = Math.max(1, Math.floor(sampleRate * winSec));
      const numWins = Math.floor(chan.length / winSamples);
      const winRms = [];
      let peakRms = 0;
      for (let i = 0; i < numWins; i++) {
        let sumSq = 0;
        const offset = i * winSamples;
        const stride = Math.max(1, Math.floor(winSamples / 20));
        let cnt = 0;
        for (let j = 0; j < winSamples; j += stride) {
          const v = chan[offset + j];
          sumSq += v * v;
          cnt++;
        }
        const rms = Math.sqrt(sumSq / Math.max(1, cnt));
        if (rms > peakRms) peakRms = rms;
        winRms.push(rms);
      }
      const thresh = Math.max(0.01, peakRms * 0.08);
      const raw = [];
      let activeStart = null;
      for (let i = 0; i < winRms.length; i++) {
        const t = i * winSec;
        if (winRms[i] >= thresh) {
          if (activeStart === null) activeStart = t;
        } else if (activeStart !== null) {
          if (t - activeStart >= 0.24) raw.push({ start: activeStart, end: t });
          activeStart = null;
        }
      }
      if (activeStart !== null) {
        raw.push({ start: activeStart, end: dur });
      }
      // Merge small pauses (< 0.55s)
      const merged = [];
      for (const seg of raw) {
        if (!merged.length || seg.start - merged[merged.length - 1].end > 0.55) {
          merged.push({ start: Number(seg.start.toFixed(2)), end: Number(seg.end.toFixed(2)) });
        } else {
          merged[merged.length - 1].end = Number(seg.end.toFixed(2));
        }
      }
      return merged;
    },

    async pickFcpxmlFile() {
      if (this.macHelperOnline) {
        try {
          const resp = await fetch(`${this.macHelperUrl}/packaging/pick-fcpxml`, { method: "POST" });
          const data = await resp.json();
          if (data.cancelled) return;
          if (resp.ok && data.ok && data.fcpxml) {
            this._applyLoadedFcpxml(data.fcpxml, data.filename || "FinalCut.fcpxml");
            return;
          }
          if (data.error) {
            this.showToast(data.error, "error");
            return;
          }
        } catch (_) {}
      }
      this.$refs.fcpxmlFileInput?.click();
    },

    onFcpxmlFileSelected(evt) {
      const f = evt?.target?.files?.[0];
      if (f) this.loadFcpxmlFile(f);
      evt.target.value = "";
    },

    async loadFcpxmlFile(file) {
      try {
        const txt = await file.text();
        this._applyLoadedFcpxml(txt, file.name);
      } catch (_) {
        this.showToast("读取 Final Cut XML 失败", "error");
      }
    },

    _applyLoadedFcpxml(txt, filename) {
      if (!txt || !txt.includes("<fcpxml")) {
        this.showToast("所选文件不是有效的 Final Cut XML", "error");
        return;
      }
      this.originalFcpxml = txt;
      this.originalFcpxmlName = filename;
      const mProj = txt.match(/<project[^>]*\bname="([^"]+)"/);
      if (mProj && mProj[1]) this.projectName = mProj[1];
      const mFmt = txt.match(/<format[^>]*\bframeDuration="(\d+)\/(\d+)s"/);
      if (mFmt) {
        const num = Number(mFmt[1] || 0);
        const den = Number(mFmt[2] || 0);
        if (num > 0 && den > 0) {
          const rawFps = den / num;
          const stds = [23.976, 24, 25, 29.97, 30, 50, 59.94, 60];
          this.fps = stds.reduce((prev, cur) => (Math.abs(cur - rawFps) < Math.abs(prev - rawFps) ? cur : prev));
        }
      }
      this.showToast(`已导入 Final Cut XML：${filename}`);
      this.scheduleAutoSave(true);
    },

    clearOriginalFcpxml() {
      this.originalFcpxml = "";
      this.originalFcpxmlName = "";
      this.scheduleAutoSave(true);
      this.showToast("已取消关联原工程 XML（将导出纯音频时间线）");
    },

    onScriptFileSelected(evt) {
      const f = evt?.target?.files?.[0];
      if (f) this.loadScriptFile(f);
      evt.target.value = "";
    },

    async loadScriptFile(file) {
      try {
        const lower = String(file.name || "").toLowerCase();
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
            this.showToast(data.detail || "解析 Word 文档失败", "error");
            return;
          }
          this.parseScriptInput(String(data.text || ""), file.name);
          return;
        }
        const txt = await file.text();
        this.parseScriptInput(txt, file.name);
      } catch (_) {
        this.showToast("读取文稿/字幕失败", "error");
      }
    },

    parseScriptInput(rawText, label = "文稿") {
      const txt = String(rawText || "").trim();
      if (!txt) return;
      const segs = [];
      // Detect SRT or VTT timestamp lines
      const srtPattern = /(?:^|\n)(?:\d+\s*\n)?(\d{1,2}:\d{2}:\d{2}[,.]\d{1,3}|\d{1,2}:\d{2}[,.]\d{1,3})\s*-->\s*(\d{1,2}:\d{2}:\d{2}[,.]\d{1,3}|\d{1,2}:\d{2}[,.]\d{1,3})[^\n]*\n([\s\S]*?)(?=\n\s*\n|\n\d+\s*\n\d{1,2}:|$)/g;
      let m;
      while ((m = srtPattern.exec(txt)) !== null) {
        const start = this._parseSrtTimestamp(m[1]);
        const end = this._parseSrtTimestamp(m[2]);
        const body = m[3].replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim();
        if (body && end > start) {
          segs.push({ start, end, text: body });
        }
      }
      if (segs.length) {
        this.transcriptSegments = segs;
        this.speechSegments = segs.map((s) => ({ start: s.start, end: s.end }));
        this.scriptText = segs.map((s) => s.text).join("\n");
        this.showToast(`已导入带时间码字幕：${segs.length} 句（自动启用精准人声闪避）`);
      } else {
        this.scriptText = txt;
        this.showToast(`已载入口播文稿：${label}（${txt.length} 字）`);
      }
      this.scheduleAutoSave();
    },

    _parseSrtTimestamp(ts) {
      const clean = String(ts || "").trim().replace(",", ".");
      const parts = clean.split(":").map((x) => parseFloat(x));
      if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
      if (parts.length === 2) return parts[0] * 60 + parts[1];
      return Number(parts[0] || 0);
    },

    // ------------------------------------------------------------------
    // Web Audio Real-Time Multi-Track Mixing Engine & VU Meter
    // ------------------------------------------------------------------
    _ensureAudioGraph() {
      const v = this.$refs.refVideo;
      if (!this._audioCtx) {
        const Ctx = window.AudioContext || window.webkitAudioContext;
        this._audioCtx = new Ctx();
      }
      if (
        !this._masterGainNode ||
        !this._refGainNode ||
        !this._bgmGainNode ||
        !this._sfxGainNode ||
        !this._limiterNode ||
        !this._analyserL ||
        !this._analyserR
      ) {
        this._refGainNode = this._audioCtx.createGain();
        this._bgmGainNode = this._audioCtx.createGain();
        this._sfxGainNode = this._audioCtx.createGain();
        this._masterGainNode = this._audioCtx.createGain();
        this._limiterNode = this._audioCtx.createDynamicsCompressor();
        this._limiterNode.threshold.value = -1.2;
        this._limiterNode.knee.value = 2;
        this._limiterNode.ratio.value = 16;
        this._limiterNode.attack.value = 0.002;
        this._limiterNode.release.value = 0.08;

        const splitter = this._audioCtx.createChannelSplitter(2);
        this._analyserL = this._audioCtx.createAnalyser();
        this._analyserR = this._audioCtx.createAnalyser();
        this._analyserL.fftSize = 512;
        this._analyserR.fftSize = 512;

        this._refGainNode.connect(this._masterGainNode);
        this._bgmGainNode.connect(this._masterGainNode);
        this._sfxGainNode.connect(this._masterGainNode);
        // Tap pre-limiter analyser so genuine digital clipping (> -0.1dB) is detected without blasting speakers
        this._masterGainNode.connect(splitter);
        splitter.connect(this._analyserL, 0);
        splitter.connect(this._analyserR, 1);
        this._masterGainNode.connect(this._limiterNode);
        this._limiterNode.connect(this._audioCtx.destination);
      }
      if (v && this._refGainNode) {
        if (this._videoSourceEl !== v) {
          try {
            if (this._videoSourceNode) {
              try { this._videoSourceNode.disconnect(); } catch (_) {}
            }
            this._videoSourceNode = this._audioCtx.createMediaElementSource(v);
            this._videoSourceEl = v;
          } catch (_) {}
        }
        if (this._videoSourceNode) {
          try { this._videoSourceNode.disconnect(); } catch (_) {}
          try { this._videoSourceNode.connect(this._refGainNode); } catch (_) {}
        }
      }
      this.syncMixerGains();
      return this._audioCtx.state === "suspended" ? this._audioCtx.resume().catch(() => {}) : Promise.resolve();
    },

    syncMixerGains() {
      if (!this._audioCtx) return;
      const now = this._audioCtx.currentTime;
      if (this._refGainNode) {
        if (this.isPlaying && this.refKeyframes.length >= 2) {
          this._scheduleRefAudioEnvelope(this.currentTime);
        } else {
          this._refGainNode.gain.cancelScheduledValues(now);
          this._refGainNode.gain.setTargetAtTime(this.refAudioMuted ? 0 : this.dbToGain(this.refAudioDb), now, 0.02);
        }
      }
      if (this._bgmGainNode) {
        this._bgmGainNode.gain.setTargetAtTime(this.bgmMuted ? 0 : this.dbToGain(this.masterBgmDb), now, 0.02);
      }
      if (this._sfxGainNode) {
        this._sfxGainNode.gain.setTargetAtTime(this.sfxMuted ? 0 : this.dbToGain(this.masterSfxDb), now, 0.02);
      }
      if (this._limiterNode) {
        this._limiterNode.ratio.setTargetAtTime(this.antiClipLimiter ? 16 : 1, now, 0.02);
      }
    },

    _scheduleRefAudioEnvelope(playheadSec) {
      if (!this._audioCtx || !this._refGainNode) return;
      const now = this._audioCtx.currentTime;
      const gainParam = this._refGainNode.gain;
      gainParam.cancelScheduledValues(now);
      if (this.refAudioMuted) {
        gainParam.setValueAtTime(0, now);
        return;
      }
      const kfs = [...(this.refKeyframes || [])].sort((a, b) => a.time_sec - b.time_sec);
      if (kfs.length < 2) {
        gainParam.setValueAtTime(this.dbToGain(this.refAudioDb), now);
        return;
      }
      const startDb = this._evalKeyframesDbAt(kfs, playheadSec, this.refAudioDb);
      gainParam.setValueAtTime(this.dbToGain(startDb), now);
      for (const kf of kfs) {
        const dt = Number(kf.time_sec || 0) - playheadSec;
        if (dt > 0.01) {
          gainParam.linearRampToValueAtTime(this.dbToGain(kf.db), now + dt);
        }
      }
    },

    _evalKeyframesDbAt(kfs, tSec, fallbackDb = 0) {
      if (!kfs || !kfs.length) return Number(fallbackDb || 0);
      const sorted = [...kfs].sort((a, b) => a.time_sec - b.time_sec);
      if (tSec <= sorted[0].time_sec) return Number(sorted[0].db);
      for (let i = 0; i < sorted.length - 1; i++) {
        const a = sorted[i];
        const b = sorted[i + 1];
        if (tSec >= a.time_sec && tSec <= b.time_sec) {
          const span = Math.max(0.001, b.time_sec - a.time_sec);
          const ratio = (tSec - a.time_sec) / span;
          return Number((a.db + (b.db - a.db) * ratio).toFixed(1));
        }
      }
      return Number(sorted[sorted.length - 1].db);
    },

    async _getClipBuffer(streamUrl) {
      if (!streamUrl) return null;
      if (this._decodedBuffers[streamUrl]) return this._decodedBuffers[streamUrl];
      try {
        const resp = await fetch(streamUrl);
        if (!resp.ok) return null;
        const arr = await resp.arrayBuffer();
        const buf = await this._audioCtx.decodeAudioData(arr);
        const keys = Object.keys(this._decodedBuffers);
        if (keys.length >= 16) {
          delete this._decodedBuffers[keys[0]];
        }
        this._decodedBuffers[streamUrl] = buf;
        return buf;
      } catch (_) {
        return null;
      }
    },

    _stopAllClipSources() {
      for (const s of this._activeSources) {
        try { s.stop(); } catch (_) {}
        try { s.disconnect(); } catch (_) {}
      }
      this._activeSources = [];
    },

    async _scheduleClipsFrom(playheadSec) {
      this._stopAllClipSources();
      if (!this.isPlaying || !this._audioCtx) return;
      const ctxNow = this._audioCtx.currentTime;
      const scheduleToken = ++this._lastSchedulePlayhead;

      const targets = this.clips.filter((c) => {
        const end = Number(c.start_sec || 0) + Number(c.duration_sec || 0);
        return end > playheadSec + 0.02 && c.stream_url;
      });

      const buffers = await Promise.all(targets.map((c) => this._getClipBuffer(c.stream_url)));
      if (!this.isPlaying || this._lastSchedulePlayhead !== scheduleToken) return;

      const curNow = this._audioCtx.currentTime;
      const elapsedSinceCall = Math.max(0, curNow - ctxNow);
      const effectivePlayhead = playheadSec + elapsedSinceCall;

      for (let i = 0; i < targets.length; i++) {
        const clip = targets[i];
        const buf = buffers[i];
        if (!buf) continue;

        const cStart = Number(clip.start_sec || 0);
        const cDur = Number(clip.duration_sec || 0);
        const cEnd = cStart + cDur;
        if (cEnd <= effectivePlayhead) continue;

        const src = this._audioCtx.createBufferSource();
        src.buffer = buf;
        // Loop BGM gently if clip duration exceeds asset duration
        if (clip.track === "bgm" && cDur > buf.duration + 0.2) {
          src.loop = true;
        }

        const clipGain = this._audioCtx.createGain();
        const dest = clip.track === "sfx" ? this._sfxGainNode : this._bgmGainNode;
        if (!dest) continue;
        src.connect(clipGain);
        clipGain.connect(dest);

        let startDelay = 0;
        let offset = Number(clip.trim_start_sec || 0);
        let playDur = cDur;

        if (effectivePlayhead > cStart) {
          const skip = effectivePlayhead - cStart;
          offset += skip;
          playDur = Math.max(0.05, cDur - skip);
        } else {
          startDelay = cStart - effectivePlayhead;
        }
        if (src.loop && buf.duration > 0) {
          offset = offset % buf.duration;
        } else if (offset >= buf.duration) {
          continue;
        }

        const absStart = curNow + startDelay;
        const absClipZero = curNow + (cStart - effectivePlayhead);
        const baseGain = this.dbToGain(clip.gain_db || 0);

        // Apply keyframes & fades cleanly
        const kfs = Array.isArray(clip.keyframes) ? [...clip.keyframes].sort((a, b) => a.time_sec - b.time_sec) : [];
        if (kfs.length >= 2) {
          clipGain.gain.setValueAtTime(this.dbToGain(kfs[0].db), absStart);
          for (const kf of kfs) {
            const kfAbs = absClipZero + Number(kf.time_sec || 0);
            if (kfAbs >= absStart && kfAbs <= absStart + playDur + 0.1) {
              clipGain.gain.linearRampToValueAtTime(this.dbToGain(kf.db), kfAbs);
            }
          }
        } else {
          clipGain.gain.setValueAtTime(baseGain, absStart);
        }

        // Fade in / Fade out overlay
        const fi = Math.max(0, Number(clip.fade_in || 0));
        const fo = Math.max(0, Number(clip.fade_out || 0));
        if (fi > 0.05 && absClipZero + fi > absStart) {
          const fadeEnd = absClipZero + fi;
          clipGain.gain.setValueAtTime(0.0001, absStart);
          clipGain.gain.linearRampToValueAtTime(baseGain, fadeEnd);
        }
        if (fo > 0.05) {
          const foStart = Math.max(absStart, absStart + playDur - fo);
          clipGain.gain.setValueAtTime(baseGain, foStart);
          clipGain.gain.linearRampToValueAtTime(0.0001, absStart + playDur);
        }

        try {
          src.start(absStart, Math.max(0, offset), playDur);
          this._activeSources.push(src);
        } catch (_) {}
      }
    },

    _startVuLoop() {
      if (this._vuRaf) cancelAnimationFrame(this._vuRaf);
      this._lastVuTickAt = performance.now();
      const len = this._analyserL ? this._analyserL.fftSize : 512;
      const bufL = new Float32Array(len);
      const bufR = new Float32Array(len);

      const tick = () => {
        const nowPerf = performance.now();
        const dtSec = Math.max(0, (nowPerf - (this._lastVuTickAt || nowPerf)) / 1000);
        this._lastVuTickAt = nowPerf;
        if (this.isPlaying) {
          if (this.videoUrl && this.$refs.refVideo) {
            if (!this.$refs.refVideo.paused) {
              this.currentTime = Number(this.$refs.refVideo.currentTime || 0);
            }
          } else {
            this.currentTime = Math.min(this.effectiveDuration(), Number(this.currentTime || 0) + dtSec);
            if (this.currentTime >= this.effectiveDuration()) {
              this.pausePlayback();
            }
          }
        }
        if (this.isPlaying && this._analyserL && this._analyserR) {
          this._analyserL.getFloatTimeDomainData(bufL);
          this._analyserR.getFloatTimeDomainData(bufR);
          let pkL = 0.0001;
          let pkR = 0.0001;
          for (let i = 0; i < bufL.length; i++) {
            const al = Math.abs(bufL[i]);
            const ar = Math.abs(bufR[i]);
            if (al > pkL) pkL = al;
            if (ar > pkR) pkR = ar;
          }
          const dbL = this.gainToDb(pkL);
          const dbR = this.gainToDb(pkR);
          this.leftVuDb = Math.max(-48, dbL * 0.7 + this.leftVuDb * 0.3);
          this.rightVuDb = Math.max(-48, dbR * 0.7 + this.rightVuDb * 0.3);
          const armed = (performance.now() - (this._playStartedAt || 0)) > 250;
          if (armed && (dbL >= -0.1 || dbR >= -0.1)) {
            this.clipWarning = true;
            this.pausePlayback();
            this.showToast("检测到爆音（超出 0 dB），已自动暂停预览，请调低对应轨道或片段音量", "error");
          }
        } else {
          this.leftVuDb = Math.max(-48, this.leftVuDb - 1.8);
          this.rightVuDb = Math.max(-48, this.rightVuDb - 1.8);
        }
        if (this.isPlaying || this.leftVuDb > -47) {
          this._vuRaf = requestAnimationFrame(tick);
        } else {
          this._vuRaf = null;
        }
      };
      this._vuRaf = requestAnimationFrame(tick);
    },

    togglePlay() {
      if (!this.videoUrl && !this.clips.length) {
        this.showToast("请先挂载 720p 参考片，或先添加音频素材", "error");
        return;
      }
      if (this.isPlaying) {
        this.pausePlayback();
      } else {
        this.startPlayback();
      }
    },

    async startPlayback() {
      this._playOpSeq = (this._playOpSeq || 0) + 1;
      const opSeq = this._playOpSeq;
      const resumePromise = this._ensureAudioGraph();
      const v = this.$refs.refVideo;
      if (this._scrubRaf) {
        cancelAnimationFrame(this._scrubRaf);
        this._scrubRaf = null;
      }
      this._pendingScrubSec = null;
      this.clipWarning = false;
      this._playStartedAt = performance.now();

      let playPromise = null;
      if (v && this.videoUrl) {
        if (Math.abs((v.currentTime || 0) - this.currentTime) > 0.15) {
          try { v.currentTime = this.currentTime; } catch (_) {}
        }
        v.playbackRate = 1.0;
        v.muted = false;
        playPromise = v.play();
      }

      await resumePromise;
      if (playPromise) {
        try {
          await playPromise;
        } catch (err) {
          if (this._playOpSeq === opSeq) {
            this.isPlaying = false;
            this._stopAllClipSources();
            this.showToast("参考画面播放启动失败：" + (err?.message || "请重试"), "error");
          }
          return;
        }
      }
      if (this._playOpSeq !== opSeq) {
        if (v && !v.paused) {
          try { v.pause(); } catch (_) {}
        }
        return;
      }

      this.isPlaying = true;
      this._scheduleRefAudioEnvelope(this.currentTime);
      this._startVuLoop();
      this._scheduleClipsFrom(this.currentTime).catch((err) => {
        console.warn("scheduleClipsFrom error:", err);
      });
    },

    pausePlayback() {
      this._playOpSeq = (this._playOpSeq || 0) + 1;
      this.isPlaying = false;
      const v = this.$refs.refVideo;
      if (v && !v.paused) {
        try { v.pause(); } catch (_) {}
      }
      if (this._audioCtx && this._refGainNode) {
        try { this._refGainNode.gain.cancelScheduledValues(this._audioCtx.currentTime); } catch (_) {}
      }
      this._stopAllClipSources();
    },

    onVideoEnded() {
      this.pausePlayback();
    },

    seekTo(sec) {
      const clamped = Math.max(0, Math.min(this.effectiveDuration(), Number(sec || 0)));
      this.currentTime = clamped;
      const v = this.$refs.refVideo;
      if (v && this.videoUrl) {
        try { v.currentTime = clamped; } catch (_) {}
      }
      if (this.isPlaying) {
        this._playStartedAt = performance.now();
        this._scheduleRefAudioEnvelope(clamped);
        this._scheduleClipsFrom(clamped);
      }
    },

    // ------------------------------------------------------------------
    // Timeline Interactions (Authentic FCP Playhead + Skimmer + Range)
    // ------------------------------------------------------------------
    _relXFromEvent(evt) {
      const container = this.$refs.timelineScroll;
      if (!container) return -1;
      const rect = container.getBoundingClientRect();
      return evt.clientX - rect.left + container.scrollLeft - 140;
    },

    _scheduleVideoScrub(sec) {
      this._pendingScrubSec = sec;
      if (this._scrubRaf) return;
      this._scrubRaf = requestAnimationFrame(() => {
        this._scrubRaf = null;
        if (!this.isPlaying && this.videoUrl && this.$refs.refVideo && this._pendingScrubSec !== null) {
          try {
            this.$refs.refVideo.currentTime = Math.max(0, Math.min(this.effectiveDuration(), this._pendingScrubSec));
          } catch (_) {}
        }
      });
    },

    _snapTime(rawSec, excludeClipId = "", includePlayhead = true) {
      const s = Math.max(0, Math.min(this.effectiveDuration(), Number(rawSec || 0)));
      const zeroTol = 14 / Math.max(0.5, Number(this.zoomPxPerSec || 10));
      if (!this.snapEnabled) {
        return s <= zeroTol ? { sec: 0, snapped: true } : { sec: s, snapped: false };
      }
      if (s <= zeroTol) {
        return { sec: 0, snapped: true };
      }
      const tolSec = 9 / Math.max(0.5, Number(this.zoomPxPerSec || 10));
      const targets = [0];
      if (this.duration > 0) targets.push(Number(this.duration));
      if (this.rangeIn !== null) targets.push(Number(this.rangeIn));
      if (this.rangeOut !== null) targets.push(Number(this.rangeOut));
      if (includePlayhead) targets.push(Number(this.currentTime || 0));
      for (const c of this.clips || []) {
        if (c.clip_id === excludeClipId) continue;
        const cs = Number(c.start_sec || 0);
        const ce = cs + Number(c.duration_sec || 0);
        targets.push(cs, ce);
      }
      let best = s;
      let bestDist = tolSec;
      let snapped = false;
      for (const t of targets) {
        const d = Math.abs(s - t);
        if (d <= bestDist) {
          bestDist = d;
          best = t;
          snapped = true;
        }
      }
      return { sec: Number(best.toFixed(3)), snapped };
    },

    onTimelineMouseMove(evt) {
      const relX = this._relXFromEvent(evt);
      if (relX >= 0) {
        this.skimmerVisible = true;
        let skimT = this.pxToSec(relX);
        if (!this._dragState) {
          const snapRes = this._snapTime(skimT, "", true);
          skimT = snapRes.sec;
          this.snapGuideSec = snapRes.snapped ? snapRes.sec : null;
        }
        this.skimmerSec = skimT;
        this.skimmerPx = this.secToPx(skimT);
        if (this.skimmingEnabled && !this.isPlaying && !this._dragState && this.videoUrl) {
          this._scheduleVideoScrub(this.skimmerSec);
        }
      } else {
        this.skimmerVisible = false;
        if (!this._dragState) this.snapGuideSec = null;
      }
    },

    onWindowMouseMove(evt) {
      if (!this._dragState) return;
      const st = this._dragState;

      if (st.type === "pane-split") {
        const deltaX = st.startClientX - evt.clientX;
        const maxRw = Math.max(360, Math.floor((window.innerWidth || 1440) * 0.62));
        this.rightPaneWidthPx = Math.round(Math.max(320, Math.min(maxRw, st.origRightW + deltaX)));
        this.renderAllWaveforms();
        return;
      }

      if (st.type === "track-height") {
        const scale = Math.max(0.6, Number(this.trackHeightScale || 1.0));
        const dy = evt.clientY - st.startClientY;
        const nextBase = Math.round(Math.max(30, Math.min(260, st.origBaseH + dy / scale)));
        this.trackBaseHeights = { ...(this.trackBaseHeights || {}), [st.trackKey]: nextBase };
        this.renderAllWaveforms();
        return;
      }

      const relX = this._relXFromEvent(evt);
      const dx = evt.clientX - st.startClientX;
      if (Math.abs(dx) > 4) this._justDragged = true;

      if (st.type === "playhead") {
        const clampedRelX = relX <= 6 ? 0 : relX;
        if (clampedRelX === 0) {
          this.snapGuideSec = 0;
          this.seekTo(0);
        } else {
          const sRes = this._snapTime(this.pxToSec(clampedRelX), "", false);
          this.snapGuideSec = sRes.snapped ? sRes.sec : null;
          this.seekTo(sRes.sec);
        }
      } else if (st.type === "marquee-pending") {
        const dist = Math.hypot(dx, evt.clientY - st.startClientY);
        if (dist > 5) {
          st.type = "marquee";
        }
      } else if (st.type === "marquee") {
        const container = this.$refs.timelineScroll;
        if (container) {
          const rect = container.getBoundingClientRect();
          const curX = evt.clientX - rect.left + container.scrollLeft;
          const curY = evt.clientY - rect.top + container.scrollTop;
          const left = Math.min(st.startX, curX);
          const top = Math.min(st.startY, curY);
          const width = Math.abs(curX - st.startX);
          const height = Math.abs(curY - st.startY);
          this.marqueeBox = { left, top, width, height };

          const cMinX = Math.min(st.startClientX, evt.clientX);
          const cMaxX = Math.max(st.startClientX, evt.clientX);
          const cMinY = Math.min(st.startClientY, evt.clientY);
          const cMaxY = Math.max(st.startClientY, evt.clientY);
          const hitIds = [];
          for (const box of container.querySelectorAll("[data-clip-box-id]")) {
            const br = box.getBoundingClientRect();
            if (br.right >= cMinX && br.left <= cMaxX && br.bottom >= cMinY && br.top <= cMaxY) {
              const cid = box.dataset.clipBoxId;
              if (cid) hitIds.push(cid);
            }
          }
          if (st.additive) {
            const merged = new Set([...(st.prevSelected || []), ...hitIds]);
            this.selectedClipIds = Array.from(merged);
          } else {
            this.selectedClipIds = hitIds;
          }
          this.selectedClipId = this.selectedClipIds.length === 1 ? this.selectedClipIds[0] : "";
        }
      } else if (st.type === "range-pending") {
        if (Math.abs(dx) > 4 && relX >= 0) {
          st.type = "range";
          const curRes = this._snapTime(this.pxToSec(relX), "", true);
          this.snapGuideSec = curRes.snapped ? curRes.sec : null;
          this.rangeIn = Number(Math.min(st.anchorSec, curRes.sec).toFixed(2));
          this.rangeOut = Number(Math.max(st.anchorSec, curRes.sec).toFixed(2));
        }
      } else if (st.type === "range") {
        const curRes = this._snapTime(this.pxToSec(Math.max(0, relX)), "", true);
        this.snapGuideSec = curRes.snapped ? curRes.sec : null;
        this.rangeIn = Number(Math.min(st.anchorSec, curRes.sec).toFixed(2));
        this.rangeOut = Number(Math.max(st.anchorSec, curRes.sec).toFixed(2));
      } else if (st.type === "range-left") {
        const curRes = this._snapTime(this.pxToSec(Math.max(0, relX)), "", true);
        this.snapGuideSec = curRes.snapped ? curRes.sec : null;
        const limitOut = this.rangeOut !== null ? this.rangeOut : this.effectiveDuration();
        this.rangeIn = Number(Math.min(curRes.sec, Math.max(0, limitOut - 0.2)).toFixed(2));
      } else if (st.type === "range-right") {
        const curRes = this._snapTime(this.pxToSec(Math.max(0, relX)), "", true);
        this.snapGuideSec = curRes.snapped ? curRes.sec : null;
        const limitIn = this.rangeIn !== null ? this.rangeIn : 0;
        this.rangeOut = Number(Math.max(curRes.sec, limitIn + 0.2).toFixed(2));
      } else if (st.type === "clip-move") {
        const clip = this.clips.find((c) => c.clip_id === st.clipId);
        if (clip) {
          const deltaSec = dx / this.zoomPxPerSec;
          const batch = Array.isArray(st.batchClips) && st.batchClips.length
            ? st.batchClips
            : [{ clipId: clip.clip_id, origStart: st.origStart }];
          if (batch.length > 1) {
            const minOrig = Math.min(...batch.map((b) => b.origStart));
            const appliedDelta = Math.max(-minOrig, deltaSec);
            for (const item of batch) {
              const mc = this.clips.find((x) => x.clip_id === item.clipId);
              if (mc) {
                mc.start_sec = Number(Math.max(0, item.origStart + appliedDelta).toFixed(2));
                this._recomputeClipKeyframes(mc);
              }
            }
          } else {
            const rawStart = Math.max(0, st.origStart + deltaSec);
            const dur = Number(clip.duration_sec || 1);
            const sStart = this._snapTime(rawStart, clip.clip_id, true);
            const sEnd = this._snapTime(rawStart + dur, clip.clip_id, true);
            const dStart = Math.abs(sStart.sec - rawStart);
            const dEnd = Math.abs(sEnd.sec - (rawStart + dur));
            let chosenStart = rawStart;
            this.snapGuideSec = null;
            if (sStart.snapped && (!sEnd.snapped || dStart <= dEnd)) {
              chosenStart = sStart.sec;
              this.snapGuideSec = sStart.sec;
            } else if (sEnd.snapped) {
              chosenStart = Math.max(0, sEnd.sec - dur);
              this.snapGuideSec = sEnd.sec;
            }
            clip.start_sec = Number(Math.max(0, chosenStart).toFixed(2));

            const container = this.$refs.timelineScroll;
            if (container) {
              const laneEls = container.querySelectorAll("[data-lane-track]");
              for (const el of laneEls) {
                const rect = el.getBoundingClientRect();
                if (evt.clientY >= rect.top && evt.clientY <= rect.bottom) {
                  const tr = el.dataset.laneTrack;
                  const li = Math.max(0, Number(el.dataset.laneIndex || 0));
                  if (tr === "bgm" || tr === "sfx") {
                    clip.track = tr;
                    clip.lane = li;
                    this.draggingClipTrack = tr;
                  }
                  break;
                }
              }
            }
            this._recomputeClipKeyframes(clip);
          }
          this.renderAllWaveforms();
        }
      } else if (st.type === "clip-trim-left") {
        const clip = this.clips.find((c) => c.clip_id === st.clipId);
        if (clip) {
          const origTrim = Number(st.origTrimStart || 0);
          const origStart = Number(st.origStart || 0);
          const origDur = Number(st.origDur || 1);
          const rawStart = origStart + dx / this.zoomPxPerSec;
          const sRes = this._snapTime(rawStart, clip.clip_id, true);
          this.snapGuideSec = sRes.snapped ? sRes.sec : null;
          const minDelta = Math.max(-origTrim, -origStart);
          const maxDelta = origDur - 0.4;
          const deltaSec = Math.max(minDelta, Math.min(maxDelta, sRes.sec - origStart));
          const appliedDelta = Number(deltaSec.toFixed(2));
          clip.start_sec = Number((origStart + appliedDelta).toFixed(2));
          clip.trim_start_sec = Number((origTrim + appliedDelta).toFixed(2));
          clip.duration_sec = Number((origDur - appliedDelta).toFixed(2));
          if (Array.isArray(st.origKfs) && st.origKfs.length) {
            clip.keyframes = st.origKfs
              .map((kf) => ({ ...kf, time_sec: Number(Math.max(0, Math.min(clip.duration_sec, kf.time_sec - appliedDelta)).toFixed(3)) }))
              .sort((a, b) => a.time_sec - b.time_sec);
          } else {
            this._recomputeClipKeyframes(clip);
          }
          this.renderAllWaveforms();
        }
      } else if (st.type === "clip-trim-right" || st.type === "clip-resize") {
        const clip = this.clips.find((c) => c.clip_id === st.clipId);
        if (clip) {
          const rawEnd = Number(clip.start_sec || 0) + st.origDur + dx / this.zoomPxPerSec;
          const sRes = this._snapTime(rawEnd, clip.clip_id, true);
          this.snapGuideSec = sRes.snapped ? sRes.sec : null;
          const deltaSec = sRes.sec - (Number(clip.start_sec || 0) + st.origDur);
          const maxAssetAvail = clip.track === "sfx" ? Math.max(0.4, Number(clip.asset_duration || 60) - Number(clip.trim_start_sec || 0)) : 3600;
          clip.duration_sec = Number(Math.max(0.4, Math.min(maxAssetAvail, st.origDur + deltaSec)).toFixed(2));
          if (!clip.manual_keyframes) {
            this._recomputeClipKeyframes(clip);
          } else if (Array.isArray(clip.keyframes) && clip.keyframes.length) {
            clip.keyframes = clip.keyframes.map((kf) => ({ ...kf, time_sec: Number(Math.min(clip.duration_sec, kf.time_sec).toFixed(3)) }));
          }
          this.renderAllWaveforms();
        }
      } else if (st.type === "clip-fade-in") {
        const clip = this.clips.find((c) => c.clip_id === st.clipId);
        if (clip) {
          const deltaSec = dx / this.zoomPxPerSec;
          const nextFi = Number(Math.max(0, Math.min(clip.duration_sec * 0.45, st.origFade + deltaSec)).toFixed(2));
          clip.fade_in = nextFi;
          this.volDragHint = { x: evt.clientX + 12, y: evt.clientY - 26, text: `${clip.title_cn} · 淡入 ${nextFi.toFixed(1)}s` };
        }
      } else if (st.type === "clip-fade-out") {
        const clip = this.clips.find((c) => c.clip_id === st.clipId);
        if (clip) {
          const deltaSec = -dx / this.zoomPxPerSec;
          const nextFo = Number(Math.max(0, Math.min(clip.duration_sec * 0.45, st.origFade + deltaSec)).toFixed(2));
          clip.fade_out = nextFo;
          this.volDragHint = { x: evt.clientX + 12, y: evt.clientY - 26, text: `${clip.title_cn} · 淡出 ${nextFo.toFixed(1)}s` };
        }
      } else if (st.type === "clip-vol") {
        const clip = this.clips.find((c) => c.clip_id === st.clipId);
        if (clip) {
          const dy = evt.clientY - st.startClientY;
          const deltaDb = Math.round((-(dy / Math.max(40, st.rectHeight)) * 34) * 2) / 2;
          const nextGain = Number(Math.max(-36, Math.min(6, st.origGain + deltaDb)).toFixed(1));
          const shift = nextGain - st.origGain;
          clip.gain_db = nextGain;
          if (Array.isArray(st.origKfs) && st.origKfs.length) {
            clip.keyframes = st.origKfs.map((kf) => ({
              ...kf,
              db: Number(Math.max(-36, Math.min(6, kf.db + shift)).toFixed(1)),
            }));
          }
          this.volDragHint = { x: evt.clientX + 12, y: evt.clientY - 26, text: `${clip.title_cn} · ${nextGain > 0 ? "+" : ""}${nextGain.toFixed(1)}dB` };
        }
      } else if (st.type === "ref-vol") {
        const dy = evt.clientY - st.startClientY;
        const deltaDb = Math.round((-(dy / Math.max(40, st.rectHeight)) * 34) * 2) / 2;
        const nextGain = Number(Math.max(-36, Math.min(6, st.origGain + deltaDb)).toFixed(1));
        const shift = nextGain - st.origGain;
        this.refAudioDb = nextGain;
        if (Array.isArray(st.origKfs) && st.origKfs.length) {
          this.refKeyframes = st.origKfs.map((kf) => ({
            ...kf,
            db: Number(Math.max(-36, Math.min(6, kf.db + shift)).toFixed(1)),
          }));
        }
        this.syncMixerGains();
        this.volDragHint = { x: evt.clientX + 12, y: evt.clientY - 26, text: `原片人声 · ${nextGain > 0 ? "+" : ""}${nextGain.toFixed(1)}dB` };
      } else if (st.type === "kf-drag") {
        const dy = evt.clientY - st.rectTop;
        const pct = Math.max(8, Math.min(92, (dy / Math.max(30, st.rectHeight)) * 100));
        const nextDb = this.percentYToDb(pct);
        if (st.target === "ref") {
          const kf = this.refKeyframes.find((k) => k.id === st.kfId);
          if (kf) {
            const nextT = Number(Math.max(0, Math.min(this.effectiveDuration(), this.pxToSec(Math.max(0, relX)))).toFixed(2));
            kf.time_sec = nextT;
            kf.db = nextDb;
            this.refKeyframes.sort((a, b) => a.time_sec - b.time_sec);
            this.syncMixerGains();
            this.volDragHint = { x: evt.clientX + 12, y: evt.clientY - 26, text: `${this.formatTime(nextT, true)} · ${nextDb > 0 ? "+" : ""}${nextDb.toFixed(1)}dB` };
          }
        } else {
          const clip = this.clips.find((c) => c.clip_id === st.target);
          const kf = clip?.keyframes?.find((k) => k.id === st.kfId);
          if (clip && kf) {
            const relT = Math.max(0, Math.min(clip.duration_sec, this.pxToSec(Math.max(0, relX)) - clip.start_sec));
            kf.time_sec = Number(relT.toFixed(2));
            kf.db = nextDb;
            clip.keyframes.sort((a, b) => a.time_sec - b.time_sec);
            this.volDragHint = { x: evt.clientX + 12, y: evt.clientY - 26, text: `${this.formatTime(clip.start_sec + kf.time_sec, true)} · ${nextDb > 0 ? "+" : ""}${nextDb.toFixed(1)}dB` };
          }
        }
      }
    },

    onTimelineMouseLeave() {
      this.skimmerVisible = false;
      this.snapGuideSec = null;
      if (!this.isPlaying && this.videoUrl && this.$refs.refVideo) {
        try { this.$refs.refVideo.currentTime = this.currentTime; } catch (_) {}
      }
    },

    onRulerMouseDown(evt) {
      const relX = this._relXFromEvent(evt);
      if (relX < 0) return;
      this._dragState = { type: "playhead", startClientX: evt.clientX };
      if (relX <= 6) {
        this.seekTo(0);
      } else {
        const sRes = this._snapTime(this.pxToSec(relX), "", false);
        this.seekTo(sRes.sec);
      }
    },

    startPlayheadDrag(evt) {
      evt.stopPropagation();
      this._dragState = { type: "playhead", startClientX: evt.clientX };
    },

    startRangeEdgeDrag(evt, edge) {
      evt.stopPropagation();
      this._dragState = {
        type: edge === "left" ? "range-left" : "range-right",
        startClientX: evt.clientX,
      };
    },

    onTimelineMouseDown(evt) {
      const relX = this._relXFromEvent(evt);
      if (relX < 0) return;

      if (this.toolMode === "range" || (evt.shiftKey && !evt.metaKey && !evt.ctrlKey && this.toolMode === "range")) {
        const sRes = this._snapTime(this.pxToSec(relX), "", true);
        this._dragState = { type: "range-pending", anchorSec: sRes.sec, startClientX: evt.clientX };
      } else {
        const container = this.$refs.timelineScroll;
        const rect = container ? container.getBoundingClientRect() : { left: 0, top: 0 };
        const sRes = this._snapTime(this.pxToSec(relX <= 6 ? 0 : relX), "", false);
        this._dragState = {
          type: "marquee-pending",
          startClientX: evt.clientX,
          startClientY: evt.clientY,
          startX: evt.clientX - rect.left + (container?.scrollLeft || 0),
          startY: evt.clientY - rect.top + (container?.scrollTop || 0),
          anchorSec: sRes.sec,
          additive: evt.metaKey || evt.ctrlKey || evt.shiftKey,
          prevSelected: [...(this.selectedClipIds || [])],
        };
      }
    },

    isClipSelected(clipId) {
      return (Array.isArray(this.selectedClipIds) && this.selectedClipIds.includes(clipId)) || this.selectedClipId === clipId;
    },

    selectedClips() {
      const ids = new Set(Array.isArray(this.selectedClipIds) ? this.selectedClipIds : []);
      if (this.selectedClipId) ids.add(this.selectedClipId);
      return (this.clips || []).filter((c) => ids.has(c.clip_id));
    },

    startClipDrag(evt, clip, mode = "clip-move") {
      evt.stopPropagation();
      if (mode === "clip-move" && (evt.metaKey || evt.ctrlKey || evt.shiftKey)) {
        const cur = new Set(Array.isArray(this.selectedClipIds) ? this.selectedClipIds : []);
        if (this.selectedClipId) cur.add(this.selectedClipId);
        if (cur.has(clip.clip_id)) {
          cur.delete(clip.clip_id);
        } else {
          cur.add(clip.clip_id);
        }
        this.selectedClipIds = Array.from(cur);
        this.selectedClipId = this.selectedClipIds.length === 1 ? this.selectedClipIds[0] : "";
        return;
      }

      if (!this.isClipSelected(clip.clip_id) || mode !== "clip-move") {
        this.selectedClipIds = [clip.clip_id];
        this.selectedClipId = clip.clip_id;
      }
      const selectedList = this.selectedClips();
      this.draggingClipTrack = mode === "clip-move" && selectedList.length <= 1 ? clip.track : "";
      this._dragState = {
        type: mode,
        clipId: clip.clip_id,
        startClientX: evt.clientX,
        origStart: Number(clip.start_sec || 0),
        origTrimStart: Number(clip.trim_start_sec || 0),
        origDur: Number(clip.duration_sec || 1),
        origKfs: Array.isArray(clip.keyframes) ? clip.keyframes.map((k) => ({ ...k })) : [],
        batchClips: selectedList.map((sc) => ({ clipId: sc.clip_id, origStart: Number(sc.start_sec || 0) })),
      };
    },

    startFadeDrag(evt, clip, side) {
      evt.stopPropagation();
      this.selectedClipIds = [clip.clip_id];
      this.selectedClipId = clip.clip_id;
      this._dragState = {
        type: side === "in" ? "clip-fade-in" : "clip-fade-out",
        clipId: clip.clip_id,
        startClientX: evt.clientX,
        origFade: Number((side === "in" ? clip.fade_in : clip.fade_out) || 0),
      };
    },

    onWindowMouseUp() {
      this.volDragHint = null;
      this._previewScrubbing = false;
      this.snapGuideSec = null;
      this.draggingClipTrack = "";
      this.marqueeBox = null;
      if (this._dragState) {
        const t = this._dragState.type;
        if (t === "pane-split") {
          try { localStorage.setItem("mediavault_pkg_right_w", String(this.rightPaneWidthPx)); } catch (_) {}
          this.$nextTick(() => this.renderAllWaveforms());
        } else if (t === "track-height") {
          this.scheduleAutoSave();
          this.$nextTick(() => this.renderAllWaveforms());
        } else if (t === "marquee-pending") {
          this.selectedClipIds = [];
          this.selectedClipId = "";
          this.seekTo(this._dragState.anchorSec);
        } else if (t === "marquee") {
          if (this.selectedClipIds.length === 1) {
            this.selectedClipId = this.selectedClipIds[0];
          } else {
            this.selectedClipId = "";
          }
          if (this.selectedClipIds.length > 0) {
            this.showToast(`已框选 ${this.selectedClipIds.length} 段音频片段`);
          }
        } else if (t === "range-pending") {
          this.seekTo(this._dragState.anchorSec);
        } else if (t === "range" && this.rangeIn !== null && this.rangeOut !== null) {
          if (Math.abs(this.rangeOut - this.rangeIn) < 0.2) {
            this.rangeOut = Number(Math.min(this.effectiveDuration(), this.rangeIn + 4.0).toFixed(2));
          }
          this.scheduleAutoSave();
          this.showToast(`已选中局部区间：${this.formatTime(this.rangeIn)} 至 ${this.formatTime(this.rangeOut)}`);
        } else if (["clip-move", "clip-resize", "clip-trim-left", "clip-trim-right", "clip-fade-in", "clip-fade-out", "clip-vol", "ref-vol", "kf-drag"].includes(t)) {
          if (t === "clip-move") {
            const movedIds = Array.isArray(this._dragState.batchClips) && this._dragState.batchClips.length
              ? this._dragState.batchClips.map((b) => b.clipId)
              : [this._dragState.clipId];
            for (const cid of movedIds) {
              const clip = this.clips.find((c) => c.clip_id === cid);
              if (clip) {
                clip.lane = this._findNonOverlappingLane(
                  clip.track,
                  Number(clip.start_sec || 0),
                  Number(clip.start_sec || 0) + Number(clip.duration_sec || 0),
                  clip.clip_id,
                  Math.max(0, Number(clip.lane || 0)),
                );
              }
            }
          } else if (t === "clip-trim-left" || t === "clip-trim-right") {
            const clip = this.clips.find((c) => c.clip_id === this._dragState.clipId);
            if (clip) {
              clip.lane = this._findNonOverlappingLane(
                clip.track,
                Number(clip.start_sec || 0),
                Number(clip.start_sec || 0) + Number(clip.duration_sec || 0),
                clip.clip_id,
                Math.max(0, Number(clip.lane || 0)),
              );
            }
          }
          if (this.isPlaying) {
            this._scheduleRefAudioEnvelope(this.currentTime);
            this._scheduleClipsFrom(this.currentTime);
          }
          this.$nextTick(() => this.renderAllWaveforms());
          this.scheduleAutoSave();
        }
        this._dragState = null;
        setTimeout(() => { this._justDragged = false; }, 60);
      }
    },

    _markTargetSec() {
      if (this.skimmerVisible && !this.isPlaying) {
        return Number(this.skimmerSec || 0);
      }
      return Number(this.currentTime || 0);
    },

    setRangeInAtPlayhead() {
      const t = Number(this._markTargetSec().toFixed(2));
      this.rangeIn = t;
      if (this.rangeOut !== null && this.rangeOut <= t) {
        this.rangeOut = null;
      }
      this.showToast(`已设入点 I：${this.formatTime(t, true)}`);
    },

    setRangeOutAtPlayhead() {
      const t = Number(this._markTargetSec().toFixed(2));
      if (this.rangeIn === null) {
        this.rangeIn = 0;
        this.rangeOut = Math.max(0.2, t);
      } else if (t > this.rangeIn) {
        this.rangeOut = t;
      } else {
        const prevIn = this.rangeIn;
        this.rangeIn = t;
        this.rangeOut = prevIn;
      }
      this.showToast(`已设出点 O：${this.formatTime(this.rangeIn, true)} 至 ${this.formatTime(this.rangeOut, true)}`);
    },

    clearRange() {
      this.rangeIn = null;
      this.rangeOut = null;
      this.rangeCandidates = [];
      this.rangeDraft = null;
      this.rangeReply = "";
      this.rangeAnalysis = null;
      this.rangeStatusText = "";
    },

    handleKeydown(evt) {
      if (evt.key === "Alt") {
        this.altKeyPressed = true;
      }
      const tag = (evt.target?.tagName || "").toLowerCase();
      if (tag === "input" || tag === "textarea" || tag === "select") return;
      const key = (evt.key || "").toLowerCase();
      if (evt.code === "Space") {
        evt.preventDefault();
        if (!evt.repeat) this.togglePlay();
      } else if (evt.shiftKey && key === "z") {
        evt.preventDefault();
        this.fitTimelineToWindow();
      } else if (evt.key === "=" || evt.key === "+") {
        evt.preventDefault();
        this.zoomTimelineBy(1.25, "shortcut");
      } else if (evt.key === "-" || evt.key === "_") {
        evt.preventDefault();
        this.zoomTimelineBy(0.8, "shortcut");
      } else if (key === "n") {
        evt.preventDefault();
        this.snapEnabled = !this.snapEnabled;
        if (!this.snapEnabled) this.snapGuideSec = null;
        this.showToast(this.snapEnabled ? "已开启时间轴自动吸附 [N]" : "已关闭时间轴自动吸附 [N]");
      } else if (key === "r") {
        evt.preventDefault();
        this.toolMode = this.toolMode === "range" ? "select" : "range";
        this.showToast(this.toolMode === "range" ? "区间选择工具 [R]：拖拽时间轴圈选片段，单击仍可定位播放头" : "指针选择工具 [A]");
      } else if (key === "a" || key === "v" || evt.key === "Escape") {
        this.toolMode = "select";
      } else if (key === "s") {
        evt.preventDefault();
        this.skimmingEnabled = !this.skimmingEnabled;
        this.showToast(this.skimmingEnabled ? "已开启鼠标浏览擦写画面 [S]" : "已关闭鼠标浏览擦写画面 [S]");
      } else if (key === "i") {
        evt.preventDefault();
        this.setRangeInAtPlayhead();
      } else if (key === "o") {
        evt.preventDefault();
        this.setRangeOutAtPlayhead();
      } else if (key === "x") {
        evt.preventDefault();
        this.clearRange();
        this.showToast("已清除选区 [X]");
      } else if (evt.key === "ArrowLeft") {
        evt.preventDefault();
        const step = evt.shiftKey ? 1.0 : (1 / Math.max(24, this.fps || 30));
        this.seekTo(this.currentTime - step);
      } else if (evt.key === "ArrowRight") {
        evt.preventDefault();
        const step = evt.shiftKey ? 1.0 : (1 / Math.max(24, this.fps || 30));
        this.seekTo(this.currentTime + step);
      } else if (evt.key === "Backspace" || evt.key === "Delete") {
        if (this.selectedKeyframe) {
          evt.preventDefault();
          this.removeKeyframe(this.selectedKeyframe.target, this.selectedKeyframe.kfId);
        } else if (this.selectedClipIds.length > 0 || this.selectedClipId) {
          evt.preventDefault();
          this.removeSelectedClips();
        }
      }
    },

    handleKeyup(evt) {
      if (evt.key === "Alt") {
        this.altKeyPressed = false;
      }
    },

    onWindowBlur() {
      this.altKeyPressed = false;
    },

    selectedClip() {
      const list = this.selectedClips();
      return list.length === 1 ? list[0] : null;
    },

    removeClip(clipId) {
      this.clips = this.clips.filter((c) => c.clip_id !== clipId);
      this.selectedClipIds = (this.selectedClipIds || []).filter((id) => id !== clipId);
      if (this.selectedClipId === clipId) this.selectedClipId = "";
      if (this.isPlaying) this._scheduleClipsFrom(this.currentTime);
      this.$nextTick(() => this.renderAllWaveforms());
      this.scheduleAutoSave();
    },

    removeSelectedClips() {
      const ids = new Set(Array.isArray(this.selectedClipIds) ? this.selectedClipIds : []);
      if (this.selectedClipId) ids.add(this.selectedClipId);
      if (!ids.size) return;
      const cnt = ids.size;
      this.clips = this.clips.filter((c) => !ids.has(c.clip_id));
      this.selectedClipIds = [];
      this.selectedClipId = "";
      if (this.isPlaying) this._scheduleClipsFrom(this.currentTime);
      this.$nextTick(() => this.renderAllWaveforms());
      this.scheduleAutoSave();
      this.showToast(`已移除 ${cnt} 段选中音频`);
    },

    nudgeSelectedClipsGain(deltaDb) {
      const list = this.selectedClips();
      if (!list.length) return;
      for (const clip of list) {
        clip.gain_db = Number(Math.max(-36, Math.min(6, Number(clip.gain_db ?? 0) + Number(deltaDb))).toFixed(1));
        if (Array.isArray(clip.keyframes) && clip.keyframes.length) {
          clip.keyframes = clip.keyframes.map((k) => ({
            ...k,
            db: Number(Math.max(-36, Math.min(6, Number(k.db ?? clip.gain_db) + Number(deltaDb))).toFixed(1)),
          }));
        }
      }
      if (this.isPlaying) this._scheduleClipsFrom(this.currentTime);
      this.scheduleAutoSave();
      this.showToast(`已将 ${list.length} 段音频音量${deltaDb > 0 ? "提高" : "降低"} ${Math.abs(deltaDb)}dB`);
    },

    _normalizeClip(c) {
      const clip = { ...c };
      clip.lane = Math.max(0, Number(clip.lane || 0));
      if (Array.isArray(clip.keyframes)) {
        clip.keyframes = clip.keyframes.map((kf, idx) => ({
          id: kf.id || `kf_${clip.clip_id || "c"}_${idx}`,
          time_sec: Number(kf.time_sec || 0),
          db: Number(kf.db ?? clip.gain_db ?? 0),
        }));
      }
      return clip;
    },

    _recomputeClipKeyframes(clip) {
      if (!clip || clip.manual_keyframes) return;
      if (clip.track !== "bgm" || !clip.duck_enabled || !this.speechSegments.length) {
        clip.keyframes = [
          { id: "kf0", time_sec: 0, db: Number(clip.gain_db || 0) },
          { id: "kf1", time_sec: Number(clip.duration_sec || 1), db: Number(clip.gain_db || 0) },
        ];
        return;
      }
      const mergedSpeech = [];
      const sortedSpeech = [...this.speechSegments]
        .map((s) => ({ start: Number(s.start || 0), end: Number(s.end || 0) }))
        .filter((s) => s.end - s.start >= 0.15)
        .sort((a, b) => a.start - b.start);
      for (const seg of sortedSpeech) {
        if (!mergedSpeech.length || (seg.start - mergedSpeech[mergedSpeech.length - 1].end) > 2.0) {
          mergedSpeech.push({ ...seg });
        } else {
          mergedSpeech[mergedSpeech.length - 1].end = Math.max(mergedSpeech[mergedSpeech.length - 1].end, seg.end);
        }
      }
      const cStart = Number(clip.start_sec || 0);
      const cDur = Number(clip.duration_sec || 1);
      const cEnd = cStart + cDur;
      const baseDb = Number(clip.gain_db ?? -7);
      const duckDb = Number(clip.duck_db ?? -14);
      const atk = 0.4;
      const rel = 0.55;
      const kfs = [{ time_sec: 0, db: baseDb }];
      for (const seg of mergedSpeech) {
        if (seg.end <= cStart || seg.start >= cEnd) continue;
        const s0 = Math.max(0, seg.start - cStart);
        const s1 = Math.min(cDur, seg.end - cStart);
        kfs.push({ time_sec: Number(Math.max(0, s0 - atk).toFixed(3)), db: baseDb });
        kfs.push({ time_sec: Number(s0.toFixed(3)), db: duckDb });
        kfs.push({ time_sec: Number(s1.toFixed(3)), db: duckDb });
        kfs.push({ time_sec: Number(Math.min(cDur, s1 + rel).toFixed(3)), db: baseDb });
      }
      kfs.push({ time_sec: Number(cDur.toFixed(3)), db: baseDb });
      kfs.sort((a, b) => a.time_sec - b.time_sec);
      const dedup = [];
      for (const k of kfs) {
        const t_clean = Number(Math.max(0, Math.min(cDur, k.time_sec)).toFixed(3));
        if (dedup.length && Math.abs(dedup[dedup.length - 1].time_sec - t_clean) < 0.04) {
          dedup[dedup.length - 1].db = k.db;
        } else {
          dedup.push({ id: `kf_${dedup.length}`, time_sec: t_clean, db: k.db });
        }
      }
      clip.keyframes = dedup;
    },

    dbToPercentY(db) {
      const val = Math.max(-36, Math.min(6, Number(db ?? 0)));
      return Math.max(8, Math.min(92, 12 + ((6 - val) / 34) * 78));
    },

    percentYToDb(pct) {
      const p = Math.max(8, Math.min(92, Number(pct ?? 50)));
      const raw = 6 - ((p - 12) / 78) * 34;
      return Math.max(-36, Math.min(6, Math.round(raw * 2) / 2));
    },

    clipDuckSvgPoints(clip) {
      return this.clipVolumePoints(clip);
    },

    clipVolumePoints(clip) {
      const kfs = Array.isArray(clip.keyframes) && clip.keyframes.length ? clip.keyframes : [
        { time_sec: 0, db: clip.gain_db ?? 0 },
        { time_sec: clip.duration_sec || 1, db: clip.gain_db ?? 0 },
      ];
      const dur = Math.max(0.1, Number(clip.duration_sec || 1));
      return [...kfs]
        .sort((a, b) => a.time_sec - b.time_sec)
        .map((kf) => {
          const x = Math.max(0, Math.min(100, (Number(kf.time_sec || 0) / dur) * 100));
          const y = this.dbToPercentY(kf.db ?? clip.gain_db ?? 0);
          return `${x.toFixed(1)},${y.toFixed(1)}`;
        })
        .join(" ");
    },

    refVolumePoints() {
      const dur = this.effectiveDuration();
      const kfs = Array.isArray(this.refKeyframes) && this.refKeyframes.length >= 2
        ? [...this.refKeyframes].sort((a, b) => a.time_sec - b.time_sec)
        : [{ time_sec: 0, db: this.refAudioDb }, { time_sec: dur, db: this.refAudioDb }];
      return kfs.map((kf) => {
        const x = Math.max(0, Math.min(100, (Number(kf.time_sec || 0) / dur) * 100));
        const y = this.dbToPercentY(kf.db ?? this.refAudioDb);
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      }).join(" ");
    },

    clipWaveformPath(clip) {
      const peaks = Array.isArray(clip.waveform_peaks) && clip.waveform_peaks.length ? clip.waveform_peaks : [];
      const clipDur = Math.max(0.2, Number(clip.duration_sec || 1));
      const barCount = Math.max(14, Math.min(72, Math.round((clipDur * this.zoomPxPerSec) / 4.5)));
      if (!peaks.length) {
        let dFallback = "";
        const wPct = (100 / barCount) * 0.6;
        for (let i = 0; i < barCount; i++) {
          const x = ((i / barCount) * 100).toFixed(2);
          dFallback += `M ${x} 46 h ${wPct.toFixed(2)} v 8 h -${wPct.toFixed(2)} Z `;
        }
        return dFallback;
      }
      const assetDur = Math.max(0.4, Number(clip.asset_duration || clipDur));
      const trimStart = Math.max(0, Number(clip.trim_start_sec || 0));
      const wPct = (100 / barCount) * 0.68;
      let d = "";
      for (let i = 0; i < barCount; i++) {
        const localT = trimStart + ((i + 0.5) / barCount) * clipDur;
        const wrappedT = assetDur > 0 ? (localT % assetDur) : localT;
        const idx = Math.max(0, Math.min(peaks.length - 1, Math.floor((wrappedT / assetDur) * peaks.length)));
        const pk = Math.max(0.1, Math.min(1, Number(peaks[idx] || 0.25)));
        const hPct = Math.max(10, pk * 80);
        const x = ((i / barCount) * 100).toFixed(2);
        const y = (52 - hPct / 2).toFixed(2);
        d += `M ${x} ${y} h ${wPct.toFixed(2)} v ${hPct.toFixed(2)} h -${wPct.toFixed(2)} Z `;
      }
      return d;
    },

    clipFadeInPx(clip) {
      const w = Math.max(28, this.secToPx(clip.duration_sec));
      return Math.min(w * 0.45, Math.max(0, Number(clip.fade_in || 0)) * this.zoomPxPerSec);
    },

    clipFadeOutPx(clip) {
      const w = Math.max(28, this.secToPx(clip.duration_sec));
      return Math.min(w * 0.45, Math.max(0, Number(clip.fade_out || 0)) * this.zoomPxPerSec);
    },

    clipFadeShadePath(clip) {
      const dur = Math.max(0.2, Number(clip.duration_sec || 1));
      const fi = Math.max(0, Number(clip.fade_in || 0));
      const fo = Math.max(0, Number(clip.fade_out || 0));
      let d = "";
      if (fi >= 0.05) {
        const fiPct = Math.min(45, (fi / dur) * 100).toFixed(2);
        d += `M 0 0 L ${fiPct} 0 Q ${(fiPct * 0.45).toFixed(2)} 35 0 100 Z `;
      }
      if (fo >= 0.05) {
        const foPct = Math.min(45, (fo / dur) * 100);
        const x0 = (100 - foPct).toFixed(2);
        const ctrl = (100 - foPct * 0.45).toFixed(2);
        d += `M ${x0} 0 L 100 0 L 100 100 Q ${ctrl} 35 ${x0} 0 Z `;
      }
      return d;
    },

    async _ensureClipWaveformPeaks(clip) {
      if (!clip || !clip.stream_url) return;
      if (this._clipHiResPeaks[clip.stream_url]) {
        this.$nextTick(() => this.renderAllWaveforms());
        return;
      }
      try {
        if (!this._audioCtx) {
          const Ctx = window.AudioContext || window.webkitAudioContext;
          this._audioCtx = new Ctx();
        }
        const buf = await this._getClipBuffer(clip.stream_url);
        if (!buf) return;
        const chan = buf.getChannelData(0);
        const dur = buf.duration || Number(clip.asset_duration || clip.duration_sec || 10);
        const hiBins = Math.min(4000, Math.max(400, Math.ceil(dur * 40)));
        const step = Math.max(1, Math.floor(chan.length / hiBins));
        const raw = new Float32Array(hiBins);
        let maxPk = 0.001;
        for (let i = 0; i < hiBins; i++) {
          const s = i * step;
          const e = Math.min(chan.length, s + step);
          let pk = 0;
          const stride = Math.max(1, Math.floor((e - s) / 16));
          for (let j = s; j < e; j += stride) {
            const av = Math.abs(chan[j]);
            if (av > pk) pk = av;
          }
          if (pk > maxPk) maxPk = pk;
          raw[i] = pk;
        }
        for (let i = 0; i < hiBins; i++) {
          raw[i] = Math.max(0.05, Math.min(1, Math.pow(raw[i] / maxPk, 1.2)));
        }
        this._clipHiResPeaks[clip.stream_url] = raw;

        if (!Array.isArray(clip.waveform_peaks) || clip.waveform_peaks.length < 16) {
          const compactBins = 96;
          const cPeaks = [];
          for (let i = 0; i < compactBins; i++) {
            const idx = Math.min(hiBins - 1, Math.floor((i / compactBins) * hiBins));
            cPeaks.push(Number(raw[idx].toFixed(3)));
          }
          clip.waveform_peaks = cPeaks;
        }
        if (!clip.asset_duration && buf.duration) clip.asset_duration = Number(buf.duration.toFixed(2));
        this.$nextTick(() => this.renderAllWaveforms());
      } catch (_) {}
    },

    onClipVolumeMouseDown(evt, clip) {
      evt.stopPropagation();
      this.selectedClipId = clip.clip_id;
      const svgEl = evt.currentTarget;
      const rect = svgEl.getBoundingClientRect();
      const relX = Math.max(0, Math.min(rect.width, evt.clientX - rect.left));
      const tSec = Number(((relX / Math.max(1, rect.width)) * clip.duration_sec).toFixed(2));

      if (evt.altKey) {
        if (!Array.isArray(clip.keyframes) || clip.keyframes.length < 2) {
          clip.keyframes = [
            { id: `kf_${Date.now().toString(36)}_a`, time_sec: 0, db: Number(clip.gain_db ?? 0) },
            { id: `kf_${Date.now().toString(36)}_b`, time_sec: Number(clip.duration_sec || 1), db: Number(clip.gain_db ?? 0) },
          ];
        }
        const curDb = this._evalKeyframesDbAt(clip.keyframes, tSec, clip.gain_db);
        const newKf = { id: `kf_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`, time_sec: tSec, db: curDb };
        clip.keyframes.push(newKf);
        clip.keyframes.sort((a, b) => a.time_sec - b.time_sec);
        clip.manual_keyframes = true;
        this.selectedKeyframe = { target: clip.clip_id, kfId: newKf.id };
        this._dragState = {
          type: "kf-drag",
          target: clip.clip_id,
          kfId: newKf.id,
          startClientX: evt.clientX,
          rectTop: rect.top,
          rectHeight: rect.height,
        };
        this.showToast(`已打音量关键帧：${this.formatTime(clip.start_sec + tSec, true)} (${curDb}dB)`);
        return;
      }

      if (!Array.isArray(clip.keyframes) || !clip.keyframes.length) {
        clip.keyframes = [
          { id: "kf0", time_sec: 0, db: Number(clip.gain_db ?? 0) },
          { id: "kf1", time_sec: Number(clip.duration_sec || 1), db: Number(clip.gain_db ?? 0) },
        ];
      }
      this._dragState = {
        type: "clip-vol",
        clipId: clip.clip_id,
        startClientX: evt.clientX,
        startClientY: evt.clientY,
        origGain: Number(clip.gain_db ?? 0),
        origKfs: clip.keyframes.map((k) => ({ ...k })),
        rectHeight: rect.height,
      };
    },

    onRefVolumeMouseDown(evt) {
      evt.stopPropagation();
      const svgEl = evt.currentTarget;
      const rect = svgEl.getBoundingClientRect();
      const relX = this._relXFromEvent(evt);
      const tSec = Number(this.pxToSec(Math.max(0, relX)).toFixed(2));
      const dur = this.effectiveDuration();

      if (evt.altKey) {
        if (this.refKeyframes.length < 2) {
          this.refKeyframes = [
            { id: `rkf_${Date.now().toString(36)}_a`, time_sec: 0, db: Number(this.refAudioDb || 0) },
            { id: `rkf_${Date.now().toString(36)}_b`, time_sec: dur, db: Number(this.refAudioDb || 0) },
          ];
        }
        const curDb = this._evalKeyframesDbAt(this.refKeyframes, tSec, this.refAudioDb);
        const newKf = { id: `rkf_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`, time_sec: tSec, db: curDb };
        this.refKeyframes.push(newKf);
        this.refKeyframes.sort((a, b) => a.time_sec - b.time_sec);
        this.selectedKeyframe = { target: "ref", kfId: newKf.id };
        this._dragState = {
          type: "kf-drag",
          target: "ref",
          kfId: newKf.id,
          startClientX: evt.clientX,
          rectTop: rect.top,
          rectHeight: rect.height,
        };
        this.syncMixerGains();
        this.showToast(`原片人声已打关键帧：${this.formatTime(tSec, true)} (${curDb}dB)`);
        return;
      }

      this._dragState = {
        type: "ref-vol",
        startClientX: evt.clientX,
        startClientY: evt.clientY,
        origGain: Number(this.refAudioDb || 0),
        origKfs: this.refKeyframes.map((k) => ({ ...k })),
        rectHeight: rect.height,
      };
    },

    startKeyframeDrag(evt, target, kf, rectEl = null) {
      evt.stopPropagation();
      if (evt.altKey) {
        this.removeKeyframe(target, kf.id);
        return;
      }
      const box = rectEl || evt.currentTarget.closest("div.timeline-clip, div.pkg-ref-lane");
      const rect = box ? box.getBoundingClientRect() : { top: evt.clientY - 30, height: 64 };
      this.selectedKeyframe = { target, kfId: kf.id };
      this._dragState = {
        type: "kf-drag",
        target,
        kfId: kf.id,
        startClientX: evt.clientX,
        rectTop: rect.top,
        rectHeight: rect.height,
      };
    },

    removeKeyframe(target, kfId) {
      if (target === "ref") {
        this.refKeyframes = this.refKeyframes.filter((k) => k.id !== kfId);
        if (this.refKeyframes.length < 2) this.refKeyframes = [];
        this.syncMixerGains();
      } else {
        const clip = this.clips.find((c) => c.clip_id === target);
        if (clip && Array.isArray(clip.keyframes)) {
          clip.keyframes = clip.keyframes.filter((k) => k.id !== kfId);
          if (clip.keyframes.length < 2) {
            clip.manual_keyframes = false;
            this._recomputeClipKeyframes(clip);
          }
        }
      }
      this.selectedKeyframe = null;
      if (this.isPlaying) {
        this._scheduleRefAudioEnvelope(this.currentTime);
        this._scheduleClipsFrom(this.currentTime);
      }
      this.scheduleAutoSave();
    },

    clearClipKeyframes(clip) {
      if (!clip) return;
      clip.manual_keyframes = false;
      this._recomputeClipKeyframes(clip);
      this.selectedKeyframe = null;
      if (this.isPlaying) this._scheduleClipsFrom(this.currentTime);
      this.scheduleAutoSave();
      this.showToast(`已重置 ${clip.title_cn} 音量关键帧`);
    },

    clearRefKeyframes() {
      this.refKeyframes = [];
      this.selectedKeyframe = null;
      this.syncMixerGains();
      this.scheduleAutoSave();
      this.showToast("已清除原片人声轨道关键帧");
    },

    toggleGlobalAutoDuck() {
      this.globalAutoDuckEnabled = !this.globalAutoDuckEnabled;
      const on = this.globalAutoDuckEnabled;
      let bgmCount = 0;
      let sfxCount = 0;
      for (const clip of this.clips) {
        if (clip.manual_keyframes) continue;
        if (clip.track === "bgm") {
          if (on) {
            clip.gain_db = Math.min(-7.0, Number(clip.gain_db ?? -7));
            clip.duck_enabled = true;
            clip.duck_db = Math.min(-13.0, Number(clip.duck_db ?? -14));
            clip.fade_in = Math.max(0.6, Number(clip.fade_in || 0));
            clip.fade_out = Math.max(1.0, Number(clip.fade_out || 0));
          } else {
            clip.duck_enabled = false;
          }
          this._recomputeClipKeyframes(clip);
          bgmCount++;
        } else {
          if (on) clip.gain_db = Math.min(-2.5, Number(clip.gain_db ?? -3));
          sfxCount++;
        }
      }
      if (on) {
        this.masterBgmDb = Math.min(-3.0, this.masterBgmDb);
        this.masterSfxDb = Math.min(-1.0, this.masterSfxDb);
        this.antiClipLimiter = true;
        this.clipWarning = false;
      }
      this.syncMixerGains();
      if (this.isPlaying) this._scheduleClipsFrom(this.currentTime);
      this.scheduleAutoSave();
      this.showToast(on ? `全局防爆音与人声闪避已开启（已适配 ${bgmCount} 段配乐 / ${sfxCount} 段音效）` : "全局防爆音与人声闪避已关闭（保留手动关键帧）");
    },

    applySelectedClipAntiClipDuck() {
      const clip = this.selectedClip();
      if (!clip) return;
      if (clip.track === "bgm") {
        clip.manual_keyframes = false;
        clip.gain_db = Math.min(-7.0, Number(clip.gain_db ?? -7));
        clip.duck_enabled = true;
        clip.duck_db = Math.min(-13.0, Number(clip.duck_db ?? -14));
        clip.fade_in = Math.max(0.6, Number(clip.fade_in || 0));
        clip.fade_out = Math.max(1.0, Number(clip.fade_out || 0));
        this._recomputeClipKeyframes(clip);
        this.showToast(`已对「${clip.title_cn}」应用防爆音与人声闪避（压低至 ${clip.duck_db}dB）`);
      } else {
        clip.manual_keyframes = false;
        clip.gain_db = Math.min(-2.5, Number(clip.gain_db ?? -3));
        this._recomputeClipKeyframes(clip);
        this.showToast(`已对「${clip.title_cn}」应用防爆音限幅（${clip.gain_db}dB）`);
      }
      this.clipWarning = false;
      if (this.isPlaying) this._scheduleClipsFrom(this.currentTime);
      this.scheduleAutoSave();
    },

    // ------------------------------------------------------------------
    // Global AI Director 1: One-Click Auto Score (Recommended)
    // ------------------------------------------------------------------
    async runGlobalAutoScore() {
      if (!this.duration && !this.scriptText.trim()) {
        this.showToast("请先挂载 720p 参考片或粘贴口播逐字稿", "error");
        return;
      }
      this.autoScoring = true;
      try {
        const dur = this.duration > 1 ? this.duration : 45;
        if (!this.duration) this.duration = dur;
        const resp = await fetch("/api/packaging/ai/auto-score", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            duration: dur,
            fps: this.fps,
            script_text: this.scriptText,
            transcript_segments: this.transcriptSegments,
            speech_segments: this.speechSegments,
            scope_mode: this.scopeMode,
            allow_lyria_fallback: this.allowLyriaFallback,
          }),
        });
        const data = await resp.json();
        if (!resp.ok || !data.ok) {
          throw new Error(data.detail || "AI 全局配乐失败");
        }
        this.globalTone = data.global_tone || "";
        // Replace existing AI-scored BGMs while keeping user manually-added SFXs intact
        const preserved = this.clips.filter((c) => c.track === "sfx" || c.source_mode === "manual");
        const newClips = (data.clips || []).map((c) => this._normalizeClip(c));
        this.clips = [...preserved, ...newClips];
        newClips.forEach((c) => this._ensureClipWaveformPeaks(c));
        if (newClips.length) this.selectedClipId = newClips[0].clip_id;
        this.$nextTick(() => this.renderAllWaveforms());
        await this.refreshCacheStats();
        this.scheduleAutoSave(true);
        this.showToast(`全局 AI 配乐完成：已铺设 ${newClips.length} 段背景音乐（含人声自动闪避）`);
      } catch (err) {
        this.showToast(err?.message || "全局 AI 配乐失败", "error");
      } finally {
        this.autoScoring = false;
      }
    },

    // ------------------------------------------------------------------
    // Global AI Director 2: Visual Beat SFX Spotter (Manual Opt-in)
    // ------------------------------------------------------------------
    async runVisualSfxAnalysis() {
      if (!this.videoUrl || !this.$refs.refVideo || !this.duration) {
        this.showToast("视觉分析需要挂载本地 720p 参考片以提取关键帧", "error");
        return;
      }
      this.visualSfxConfirmOpen = false;
      this.visualSfxRunning = true;
      this.visualSfxProgress = "正在浏览器端抽帧拼图（无需上传整条视频）...";
      const wasPlaying = this.isPlaying;
      if (wasPlaying) this.pausePlayback();
      const v = this.$refs.refVideo;
      const savedTime = v.currentTime || 0;

      try {
        const sheets = await this._captureTimecodedContactSheets(v, this.duration);
        this.visualSfxProgress = `已提取 ${sheets.length} 张带时间码画面接触表，正在由 Gemini Vision 识别动势点...`;
        const resp = await fetch("/api/packaging/ai/visual-sfx", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            duration: this.duration,
            contact_sheets: sheets,
            scope_mode: this.scopeMode,
          }),
        });
        const data = await resp.json();
        if (!resp.ok || !data.ok) {
          throw new Error(data.detail || "视觉音效识别失败");
        }
        const sfxClips = (Array.isArray(data.clips) ? data.clips : []).map((c) => this._normalizeClip(c));
        if (sfxClips.length) {
          this.clips = [...this.clips, ...sfxClips];
          sfxClips.forEach((c) => this._ensureClipWaveformPeaks(c));
          this.selectedClipId = sfxClips[0].clip_id;
          this.$nextTick(() => this.renderAllWaveforms());
          this.scheduleAutoSave(true);
          this.showToast(`视觉动效音效完成：已识别 ${data.events_detected || sfxClips.length} 处动效并贴入 ${sfxClips.length} 条音效`);
        } else {
          this.showToast("画面动势较为平稳，未自动插入额外转场音效");
        }
      } catch (err) {
        this.showToast(err?.message || "视觉音效识别失败", "error");
      } finally {
        try { v.currentTime = savedTime; } catch (_) {}
        this.currentTime = savedTime;
        this.visualSfxRunning = false;
        this.visualSfxProgress = "";
      }
    },

    async _captureTimecodedContactSheets(videoEl, dur) {
      const totalFrames = Math.min(18, Math.max(6, Math.ceil(dur / 3.5)));
      const cols = 3;
      const rows = 2;
      const perSheet = cols * rows;
      const tileW = 480;
      const tileH = 270;
      const sheets = [];

      let canvas = document.createElement("canvas");
      canvas.width = cols * tileW;
      canvas.height = rows * tileH;
      let ctx = canvas.getContext("2d");
      ctx.fillStyle = "#0e1210";
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      for (let i = 0; i < totalFrames; i++) {
        const t = Math.min(Math.max(0.1, (i + 0.5) * (dur / totalFrames)), Math.max(0.1, dur - 0.1));
        await new Promise((resolve) => {
          const onSeeked = () => {
            videoEl.removeEventListener("seeked", onSeeked);
            resolve();
          };
          videoEl.addEventListener("seeked", onSeeked, { once: true });
          videoEl.currentTime = t;
          setTimeout(resolve, 650);
        });
        const idxInSheet = i % perSheet;
        const c = idxInSheet % cols;
        const r = Math.floor(idxInSheet / cols);
        const x = c * tileW;
        const y = r * tileH;
        ctx.drawImage(videoEl, x, y, tileW, tileH);
        // Burn crisp timecode pill
        ctx.fillStyle = "rgba(18, 22, 20, 0.84)";
        ctx.fillRect(x + 10, y + 10, 96, 26);
        ctx.fillStyle = "#ffffff";
        ctx.font = "bold 15px monospace";
        ctx.fillText(this.formatTime(t, true), x + 18, y + 28);

        if (idxInSheet === perSheet - 1 || i === totalFrames - 1) {
          sheets.push(canvas.toDataURL("image/jpeg", 0.78));
          if (i < totalFrames - 1) {
            canvas = document.createElement("canvas");
            canvas.width = cols * tileW;
            canvas.height = rows * tileH;
            ctx = canvas.getContext("2d");
            ctx.fillStyle = "#0e1210";
            ctx.fillRect(0, 0, canvas.width, canvas.height);
          }
        }
      }
      return sheets;
    },

    // ------------------------------------------------------------------
    // Local R Range AI Search & Lyria Range Generation (4-Stage Multimodal)
    // ------------------------------------------------------------------
    _sliceRangeWavBase64(rangeIn, rangeOut, maxSec = 45) {
      if (!this._refPcm16k || !this._refPcm16k.length) return "";
      const sr = this._refPcmSampleRate || 16000;
      const startSec = Math.max(0, Number(rangeIn || 0));
      const endSec = Math.min(startSec + maxSec, Math.max(startSec + 0.2, Number(rangeOut || 0)));
      const s0 = Math.max(0, Math.min(this._refPcm16k.length - 1, Math.floor(startSec * sr)));
      const s1 = Math.max(s0 + 1, Math.min(this._refPcm16k.length, Math.ceil(endSec * sr)));
      const numSamples = s1 - s0;
      const dataSize = numSamples * 2;
      const buf = new ArrayBuffer(44 + dataSize);
      const view = new DataView(buf);
      const writeStr = (off, str) => {
        for (let i = 0; i < str.length; i++) view.setUint8(off + i, str.charCodeAt(i));
      };
      writeStr(0, "RIFF");
      view.setUint32(4, 36 + dataSize, true);
      writeStr(8, "WAVE");
      writeStr(12, "fmt ");
      view.setUint32(16, 16, true);
      view.setUint16(20, 1, true);
      view.setUint16(22, 1, true);
      view.setUint32(24, sr, true);
      view.setUint32(28, sr * 2, true);
      view.setUint16(32, 2, true);
      view.setUint16(34, 16, true);
      writeStr(36, "data");
      view.setUint32(40, dataSize, true);
      let offset = 44;
      for (let i = s0; i < s1; i++) {
        view.setInt16(offset, this._refPcm16k[i], true);
        offset += 2;
      }
      const bytes = new Uint8Array(buf);
      let bin = "";
      const chunk = 8192;
      for (let i = 0; i < bytes.length; i += chunk) {
        bin += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
      }
      return `data:audio/wav;base64,${btoa(bin)}`;
    },

    async _captureRangeContactSheet(videoEl, rangeIn, rangeOut) {
      if (!videoEl || !this.videoUrl) return "";
      const dur = Math.max(0.2, rangeOut - rangeIn);
      const cols = 2;
      const rows = 2;
      const tileW = 480;
      const tileH = 270;
      const canvas = document.createElement("canvas");
      canvas.width = cols * tileW;
      canvas.height = rows * tileH;
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#0e1210";
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      const savedTime = videoEl.currentTime || 0;
      const maxDur = Number(this.duration || videoEl.duration || rangeOut);
      try {
        for (let i = 0; i < 4; i++) {
          const t = Math.min(Math.max(0.05, rangeIn + ((i + 0.5) / 4) * dur), Math.max(0.1, maxDur - 0.05));
          await new Promise((resolve) => {
            const onSeeked = () => {
              videoEl.removeEventListener("seeked", onSeeked);
              resolve();
            };
            videoEl.addEventListener("seeked", onSeeked, { once: true });
            videoEl.currentTime = t;
            setTimeout(resolve, 600);
          });
          const c = i % cols;
          const r = Math.floor(i / cols);
          const x = c * tileW;
          const y = r * tileH;
          ctx.drawImage(videoEl, x, y, tileW, tileH);
          ctx.fillStyle = "rgba(18, 22, 20, 0.84)";
          ctx.fillRect(x + 10, y + 10, 96, 26);
          ctx.fillStyle = "#ffffff";
          ctx.font = "bold 15px monospace";
          ctx.fillText(this.formatTime(t, true), x + 18, y + 28);
        }
      } finally {
        try { videoEl.currentTime = savedTime; } catch (_) {}
        this.currentTime = savedTime;
      }
      return canvas.toDataURL("image/jpeg", 0.78);
    },

    _mergeTranscriptSegments(newSegs) {
      if (!Array.isArray(newSegs) || !newSegs.length) return;
      const existing = [...this.transcriptSegments];
      for (const ns of newSegs) {
        const st = Number(ns.start || 0);
        const en = Number(ns.end || st + 0.5);
        const txt = String(ns.text || "").trim();
        if (!txt) continue;
        const dupIdx = existing.findIndex((e) => Math.max(e.start, st) < Math.min(e.end, en) - 0.1);
        if (dupIdx >= 0) {
          existing[dupIdx] = { start: Math.min(existing[dupIdx].start, st), end: Math.max(existing[dupIdx].end, en), text: txt };
        } else {
          existing.push({ start: Number(st.toFixed(2)), end: Number(en.toFixed(2)), text: txt });
        }
      }
      existing.sort((a, b) => a.start - b.start);
      this.transcriptSegments = existing;
      if (!this.speechSegments.length) {
        this.speechSegments = existing.map((s) => ({ start: s.start, end: s.end }));
      }
    },

    async runRangeAiSuggest(mode) {
      if (this.rangeIn === null || this.rangeOut === null || this.rangeOut <= this.rangeIn) {
        this.showToast("请先开启 [R] 区间工具在时间轴拖选区间，或按 I / O 打点", "error");
        return;
      }
      const rIn = Number(this.rangeIn);
      const rOut = Number(this.rangeOut);
      let rangeTranscript = this.transcriptSegments
        .filter((s) => s.end >= rIn && s.start <= rOut)
        .map((s) => s.text)
        .join(" ");
      const surroundingTranscript = this.transcriptSegments
        .filter((s) => s.end >= Math.max(0, rIn - 12) && s.start <= rOut + 12)
        .map((s) => `[${this.formatTime(s.start, true)}] ${s.text}`)
        .join("\n");

      this.rangeLoadingMode = mode;
      this.rangeReply = "";
      this.rangeAnalysis = null;
      this.rangeCandidates = [];
      this.rangeDraft = null;
      this.rangeStatusText = "① 自动转录区间口播语音并匹配逐字稿...";

      try {
        let rangeAudioWav = "";
        if (!rangeTranscript && this.macHelperOnline && (this.macVideoPath || this.projectId)) {
          try {
            const trRefResp = await fetch(`${this.macHelperUrl}/packaging/transcribe-ref-range`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ project_id: this.projectId, range_in: rIn, range_out: rOut }),
            });
            if (trRefResp.ok) {
              const trRefData = await trRefResp.json();
              if (trRefData.ok && trRefData.text) {
                rangeTranscript = String(trRefData.text).trim();
                this._mergeTranscriptSegments(trRefData.segments || [{ start: rIn, end: rOut, text: rangeTranscript }]);
              }
            }
          } catch (_) {}
        }
        if (!rangeTranscript && this._refPcm16k && this._refPcm16k.length) {
          const wavDataUrl = this._sliceRangeWavBase64(rIn, rOut, 45);
          if (this.macHelperOnline && wavDataUrl) {
            try {
              const trResp = await fetch(`${this.macHelperUrl}/packaging/transcribe-audio-blob`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ audio_wav_b64: wavDataUrl, offset_sec: rIn }),
              });
              if (trResp.ok) {
                const trData = await trResp.json();
                if (trData.ok && trData.text) {
                  rangeTranscript = String(trData.text).trim();
                  this._mergeTranscriptSegments(trData.segments || [{ start: rIn, end: rOut, text: rangeTranscript }]);
                }
              }
            } catch (_) {}
          }
          if ((!rangeTranscript || (rOut - rIn) <= 30.0) && wavDataUrl) {
            rangeAudioWav = wavDataUrl;
          }
        }

        let rangeContactSheet = "";
        if (this.videoUrl && this.$refs.refVideo) {
          this.rangeStatusText = "② 抽取区间画面关键帧，分析视觉风格基调...";
          if (this.isPlaying) this.pausePlayback();
          try {
            rangeContactSheet = await this._captureRangeContactSheet(this.$refs.refVideo, rIn, rOut);
          } catch (_) {}
        }

        this.rangeStatusText = mode === "lyria_generate"
          ? "③ 结合全局逐字稿与画面基调调用 Lyria 定制配乐..."
          : "③ 结合全局逐字稿与画面基调匹配音库风格...";

        const resp = await fetch("/api/packaging/ai/range-suggest", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            range_in: rIn,
            range_out: rOut,
            instruction: this.rangeInstruction,
            mode,
            target_track: this.rangeTargetTrack,
            range_transcript: rangeTranscript,
            surrounding_transcript: surroundingTranscript,
            global_script: this.scriptText,
            global_tone: this.globalTone,
            range_audio_wav: rangeAudioWav,
            range_contact_sheet: rangeContactSheet,
            scope_mode: this.scopeMode,
          }),
        });
        const data = await resp.json();
        if (!resp.ok || !data.ok) {
          throw new Error(data.detail || "区间 AI 处理失败");
        }
        this.rangeAnalysis = data.analysis || null;
        if (data.analysis?.transcribed_speech && !rangeTranscript) {
          this._mergeTranscriptSegments([{ start: rIn, end: rOut, text: data.analysis.transcribed_speech }]);
        }
        this.rangeReply = data.reply || "";
        this.rangeSuggestedGainDb = data.suggested_gain_db ?? null;
        this.rangeCandidates = Array.isArray(data.candidates) ? data.candidates : [];
        this.rangeDraft = data.draft || null;

        if (this.rangeAutoPlace && mode === "vault_search" && this.rangeCandidates.length > 0) {
          const recTrack = data.recommended_track === "sfx" ? "sfx" : (data.recommended_track === "bgm" ? "bgm" : null);
          this.insertVaultAudioIntoRange(this.rangeCandidates[0], recTrack);
          this.showToast(`已完成声画分析并自动铺入首条推荐：${this.rangeCandidates[0].title_cn}`);
        }
        await this.refreshCacheStats();
      } catch (err) {
        this.showToast(err?.message || "区间 AI 处理失败", "error");
      } finally {
        this.rangeLoadingMode = "";
        this.rangeStatusText = "";
      }
    },

    toggleCandidatePreview(key, streamUrl) {
      const p = this.$refs.rangePreviewPlayer;
      if (!p || !streamUrl) return;
      if (this.previewAudioKey === key && !p.paused) {
        p.pause();
        return;
      }
      if (this.previewAudioKey !== key) {
        this.previewAudioKey = key;
        this.previewCurrentTime = 0;
        p.src = streamUrl;
      }
      p.playbackRate = 1.0;
      p.play().catch(() => {});
    },

    onPreviewLoadedMetadata() {
      const p = this.$refs.rangePreviewPlayer;
      if (p && p.duration && isFinite(p.duration)) {
        this.previewDuration = Number(p.duration || 0);
      }
    },

    onPreviewTimeUpdate() {
      const p = this.$refs.rangePreviewPlayer;
      if (!p) return;
      this.previewCurrentTime = Number(p.currentTime || 0);
      if (p.duration && isFinite(p.duration)) {
        this.previewDuration = Number(p.duration || 0);
      }
    },

    onPreviewEnded() {
      this.previewCurrentTime = 0;
      this.previewAudioKey = "";
    },

    previewProgressPct(key, durHint = 0) {
      if (this.previewAudioKey !== key) return 0;
      const d = this.previewDuration > 0 ? this.previewDuration : Number(durHint || 0);
      if (d <= 0) return 0;
      return Math.max(0, Math.min(100, (this.previewCurrentTime / d) * 100));
    },

    previewWaveformPath(peaks, barCount = 56) {
      const arr = Array.isArray(peaks) && peaks.length ? peaks : [];
      const wPct = (100 / barCount) * 0.64;
      let d = "";
      for (let i = 0; i < barCount; i++) {
        let pk = 0.25;
        if (arr.length) {
          const idx = Math.max(0, Math.min(arr.length - 1, Math.floor((i / barCount) * arr.length)));
          pk = Math.max(0.1, Math.min(1, Number(arr[idx] || 0.25)));
        } else {
          pk = 0.25 + 0.35 * Math.abs(Math.sin(i * 0.55 + 0.4));
        }
        const h = Math.max(12, pk * 84);
        const x = ((i / barCount) * 100).toFixed(2);
        const y = (50 - h / 2).toFixed(2);
        d += `M ${x} ${y} h ${wPct.toFixed(2)} v ${h.toFixed(2)} h -${wPct.toFixed(2)} Z `;
      }
      return d;
    },

    onPreviewWaveMove(evt, key, durHint = 30) {
      const rect = evt.currentTarget.getBoundingClientRect();
      if (!rect.width) return;
      const ratio = Math.max(0, Math.min(1, (evt.clientX - rect.left) / rect.width));
      const d = (this.previewAudioKey === key && this.previewDuration > 0) ? this.previewDuration : Math.max(1, Number(durHint || 30));
      this.previewSkimKey = key;
      this.previewSkimRatio = ratio;
      this.previewSkimSec = ratio * d;
      if (this._previewScrubbing && this.previewAudioKey === key) {
        const p = this.$refs.rangePreviewPlayer;
        if (p) {
          try { p.currentTime = ratio * (p.duration || d); } catch (_) {}
          this.previewCurrentTime = ratio * (p.duration || d);
        }
      }
    },

    onPreviewWaveLeave(key) {
      if (this.previewSkimKey === key) {
        this.previewSkimKey = "";
      }
    },

    onPreviewWaveDown(evt, key, streamUrl, durHint = 30) {
      evt.stopPropagation();
      const p = this.$refs.rangePreviewPlayer;
      if (!p || !streamUrl) return;
      const rect = evt.currentTarget.getBoundingClientRect();
      const ratio = Math.max(0, Math.min(1, (evt.clientX - rect.left) / Math.max(1, rect.width)));
      this._previewScrubbing = true;
      const dHint = Math.max(1, Number(durHint || 30));

      const applySeek = () => {
        const dur = (p.duration && isFinite(p.duration)) ? p.duration : dHint;
        this.previewDuration = dur;
        const t = ratio * dur;
        try { p.currentTime = t; } catch (_) {}
        this.previewCurrentTime = t;
      };

      if (this.previewAudioKey !== key || !p.src) {
        this.previewAudioKey = key;
        this.previewDuration = dHint;
        p.src = streamUrl;
        p.playbackRate = 1.0;
        const onCanPlay = () => {
          p.removeEventListener("loadedmetadata", onCanPlay);
          applySeek();
          p.play().catch(() => {});
        };
        p.addEventListener("loadedmetadata", onCanPlay, { once: true });
        p.load();
      } else {
        applySeek();
        if (p.paused) {
          p.playbackRate = 1.0;
          p.play().catch(() => {});
        }
      }
    },

    insertVaultAudioAtPlayhead(item, forcedTrack = null) {
      const startAt = Number((this.currentTime || 0).toFixed(2));
      const kindRaw = item.audio_kind || item.major_type || "";
      const track = forcedTrack || (kindRaw === "sfx" ? "sfx" : "bgm");
      const assetDur = Math.max(0.5, Number(item.duration || (track === "sfx" ? 3 : 20)));
      const clipDur = track === "sfx"
        ? assetDur
        : Math.min(assetDur, Math.max(8.0, this.effectiveDuration() - startAt));
      const durClean = Number(Math.max(0.5, clipDur).toFixed(2));
      const laneIdx = this._findNonOverlappingLane(track, startAt, startAt + durClean);

      const clip = {
        clip_id: `clip_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
        track,
        lane: laneIdx,
        audio_id: Number(item.id || 0),
        title_cn: item.title_cn || item.filename || "音频",
        category: item.category || "",
        start_sec: startAt,
        duration_sec: durClean,
        trim_start_sec: 0,
        asset_duration: assetDur,
        channels: Number(item.channels || 2),
        gain_db: track === "bgm" ? -7.0 : -2.5,
        duck_db: -14.0,
        duck_enabled: track === "bgm" && this.globalAutoDuckEnabled,
        fade_in: track === "bgm" ? 0.6 : 0.05,
        fade_out: track === "bgm" ? 1.0 : 0.1,
        keyframes: [],
        manual_keyframes: false,
        stream_url: item.stream_url || `/api/audio/stream/${item.id}`,
        mac_path: item.mac_path || "",
        relative_path: item.relative_path || "",
        mount_id: item.mount_id || "",
        waveform_peaks: Array.isArray(item.waveform_peaks) ? item.waveform_peaks : [],
        reason: "播放头插入",
        source_mode: item.source_mode || "manual",
      };
      this._recomputeClipKeyframes(clip);
      this.clips.push(clip);
      this.selectedClipIds = [clip.clip_id];
      this.selectedClipId = clip.clip_id;
      this._ensureClipWaveformPeaks(clip);
      this.$nextTick(() => this.renderAllWaveforms());
      this.scheduleAutoSave();
      this.showToast(`已贴入 [${track.toUpperCase()} 轨${laneIdx + 1}]：${clip.title_cn}（${this.formatTime(clip.start_sec)}）`);
      if (this.isPlaying) this._scheduleClipsFrom(this.currentTime);
    },

    insertVaultAudioIntoRange(item, forcedTrack = null) {
      const rIn = this.rangeIn !== null ? Number(this.rangeIn) : Number(this.currentTime || 0);
      const rOut = this.rangeOut !== null && this.rangeOut > rIn ? Number(this.rangeOut) : rIn + Math.min(Number(item.duration || 8), 15);
      const kindRaw = item.audio_kind || item.major_type || "";
      const track = forcedTrack || (this.rangeTargetTrack !== "auto" ? this.rangeTargetTrack : (kindRaw === "sfx" ? "sfx" : "bgm"));
      const clipDur = track === "sfx"
        ? Math.min(Math.max(0.5, Number(item.duration || 3)), Math.max(1.5, rOut - rIn))
        : Math.max(1.0, rOut - rIn);
      const durClean = Number(clipDur.toFixed(2));
      const startClean = Number(rIn.toFixed(2));
      const laneIdx = this._findNonOverlappingLane(track, startClean, startClean + durClean);

      const defaultGain = track === "bgm"
        ? (this.rangeSuggestedGainDb !== null ? Number(this.rangeSuggestedGainDb) : -7.0)
        : (this.rangeSuggestedGainDb !== null ? Number(this.rangeSuggestedGainDb) : -2.5);

      const clip = {
        clip_id: `clip_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
        track,
        lane: laneIdx,
        audio_id: Number(item.id || 0),
        title_cn: item.title_cn || item.filename || "音频",
        category: item.category || "",
        start_sec: startClean,
        duration_sec: durClean,
        trim_start_sec: 0,
        asset_duration: Number(item.duration || durClean),
        channels: Number(item.channels || 2),
        gain_db: defaultGain,
        duck_db: -14.0,
        duck_enabled: track === "bgm" && this.globalAutoDuckEnabled,
        fade_in: track === "bgm" ? 0.6 : 0.05,
        fade_out: track === "bgm" ? 1.0 : 0.1,
        keyframes: [],
        manual_keyframes: false,
        stream_url: item.stream_url || `/api/audio/stream/${item.id}`,
        mac_path: item.mac_path || "",
        relative_path: item.relative_path || "",
        mount_id: item.mount_id || "",
        waveform_peaks: Array.isArray(item.waveform_peaks) ? item.waveform_peaks : [],
        reason: "区间 AI 匹配",
        source_mode: item.source_mode || "range_vault",
      };
      this._recomputeClipKeyframes(clip);
      this.clips.push(clip);
      this.selectedClipIds = [clip.clip_id];
      this.selectedClipId = clip.clip_id;
      this._ensureClipWaveformPeaks(clip);
      this.$nextTick(() => this.renderAllWaveforms());
      this.scheduleAutoSave();
      this.showToast(`已贴入 [${track.toUpperCase()} 轨${laneIdx + 1}]：${clip.title_cn}（${this.formatTime(clip.start_sec)}）`);
      if (this.isPlaying) this._scheduleClipsFrom(this.currentTime);
    },

    async commitDraftAndInsertIntoRange() {
      if (!this.rangeDraft?.draft_id) return;
      try {
        const resp = await fetch(`/api/packaging/ai/draft/${this.rangeDraft.draft_id}/stage-cache`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
        });
        const data = await resp.json();
        if (!resp.ok || !data.item) {
          throw new Error(data.detail || "缓存暂存失败");
        }
        this.rangeDraft = null;
        this.insertVaultAudioIntoRange(data.item, "bgm");
        await this.refreshCacheStats();
      } catch (err) {
        this.showToast(err?.message || "贴入区间失败", "error");
      }
    },

    // ------------------------------------------------------------------
    // Right Pane Mini Audio Library (4 Tabs: Local / Online / AI / External)
    // ------------------------------------------------------------------
    async toggleMiniLibrary(forceOpen = null) {
      const nextOpen = forceOpen !== null ? Boolean(forceOpen) : (this.rightPanelMode !== "library");
      this.rightPanelMode = nextOpen ? "library" : "studio";
      if (nextOpen) {
        if (this.rightPaneWidthPx < 420) {
          this.rightPaneWidthPx = Math.min(540, Math.floor((window.innerWidth || 1440) * 0.42));
        }
        if (this.miniLibTab === "local" && !this.libraryItems.length) {
          await this.fetchLibraryItems();
        }
      }
      this.$nextTick(() => this.renderAllWaveforms());
    },

    async switchMiniLibTab(tab) {
      this.miniLibTab = tab;
      if (tab === "local" && !this.libraryItems.length) {
        await this.fetchLibraryItems();
      }
    },

    async fetchLibraryItems() {
      this.libraryLoading = true;
      try {
        const q = encodeURIComponent((this.librarySearch || "").trim());
        const f = this.libraryCategoryFilter || "all";
        const kindParam = (f === "music" || f === "sfx") ? `&audio_kind=${f}` : "";
        const srcParam = f === "recent" ? "&source_origin=online&sort=newest" : "&sort=newest";
        const resp = await fetch(`/api/audio/assets?page_size=40&scope_mode=${encodeURIComponent(this.scopeMode)}&q=${q}${kindParam}${srcParam}`);
        const data = await resp.json();
        this.libraryItems = Array.isArray(data.items) ? data.items : [];
      } catch (_) {
        this.libraryItems = [];
      } finally {
        this.libraryLoading = false;
      }
    },

    async searchMiniOnline(resetPage = true) {
      const q = (this.miniOnlineQuery || "").trim();
      if (!q) {
        this.showToast("请输入中文或英文在线搜音关键词", "error");
        return;
      }
      this.miniOnlineLoading = true;
      if (resetPage) this.miniOnlinePage = 1;
      try {
        const resp = await fetch(`/api/audio/online/search?q=${encodeURIComponent(q)}&audio_kind=${encodeURIComponent(this.miniOnlineKind || "")}`);
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.detail || "在线检索失败");
        this.miniOnlineItems = Array.isArray(data.items) ? data.items : [];
      } catch (err) {
        this.showToast(err?.message || "在线开源曲库检索失败", "error");
        this.miniOnlineItems = [];
      } finally {
        this.miniOnlineLoading = false;
      }
    },

    miniOnlinePageItems() {
      const perPage = 5;
      const p = Math.max(1, Number(this.miniOnlinePage || 1));
      return (this.miniOnlineItems || []).slice((p - 1) * perPage, p * perPage);
    },

    miniOnlineTotalPages() {
      return Math.max(1, Math.ceil((this.miniOnlineItems || []).length / 5));
    },

    async downloadOnlineAndInsert(item) {
      if (!item) return;
      if (item.already_in_vault && item.vault_audio_id) {
        try {
          const resp = await fetch(`/api/audio/assets/${item.vault_audio_id}`);
          const data = await resp.json();
          if (resp.ok && data.item) {
            this.insertVaultAudioAtPlayhead(data.item);
            return;
          }
        } catch (_) {}
      }
      const key = `${item.provider || "on"}:${item.online_id || item.audio_url}`;
      this.miniOnlineDlKey = key;
      this.miniOnlineDlPercent = 5;
      this.miniOnlineDlStage = "正在启动下载...";
      try {
        const startResp = await fetch("/api/audio/online/download/start", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            ...item,
            audio_kind: this.miniOnlineKind || "",
          }),
        });
        const startData = await startResp.json();
        if (!startResp.ok || !startData.task_id) {
          throw new Error(startData.detail || "启动下载失败");
        }
        const taskId = startData.task_id;
        for (let i = 0; i < 90; i++) {
          await new Promise((r) => setTimeout(r, 550));
          const stResp = await fetch(`/api/audio/online/download/status/${taskId}`);
          const stData = await stResp.json();
          if (!stResp.ok) throw new Error(stData.detail || "读取下载状态失败");
          this.miniOnlineDlPercent = Number(stData.percent || 10);
          this.miniOnlineDlStage = stData.stage_label || "下载归档中...";
          if (stData.status === "completed" && stData.item) {
            item.already_in_vault = true;
            item.vault_audio_id = stData.item.id;
            this.insertVaultAudioAtPlayhead(stData.item);
            if (this.miniLibTab === "local") await this.fetchLibraryItems();
            return;
          }
          if (stData.status === "failed" || stData.status === "cancelled") {
            throw new Error(stData.error || "下载归档中断");
          }
        }
        throw new Error("下载超时，请重试");
      } catch (err) {
        this.showToast(err?.message || "下载并贴入失败", "error");
      } finally {
        this.miniOnlineDlKey = "";
        this.miniOnlineDlPercent = 0;
        this.miniOnlineDlStage = "";
      }
    },

    async runMiniAiGenerate() {
      const prompt = (this.miniAiPrompt || "").trim();
      if (!prompt) {
        this.showToast("请描述想临时生成的音乐情绪或乐器", "error");
        return;
      }
      this.miniAiLoading = true;
      this.miniAiDraft = null;
      try {
        const resp = await fetch("/api/packaging/ai/quick-generate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            prompt,
            script_text: this.scriptText,
            global_tone: this.globalTone,
            duration_mode: this.miniAiDurationMode,
            instrumental: this.miniAiInstrumental,
          }),
        });
        const data = await resp.json();
        if (!resp.ok || !data.draft) {
          throw new Error(data.detail || "AI 临时音乐生成失败");
        }
        this.miniAiDraft = data.draft;
        await this.refreshCacheStats();
        this.showToast(`已生成试听草稿：${data.draft.title_cn}（仅存 30 天包装缓存，不占母库）`);
      } catch (err) {
        this.showToast(err?.message || "AI 音乐生成失败", "error");
      } finally {
        this.miniAiLoading = false;
      }
    },

    async insertMiniAiDraftToCache() {
      if (!this.miniAiDraft?.draft_id) return;
      try {
        const resp = await fetch(`/api/packaging/ai/draft/${this.miniAiDraft.draft_id}/stage-cache`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
        });
        const data = await resp.json();
        if (!resp.ok || !data.item) {
          throw new Error(data.detail || "暂存 30 天缓存失败");
        }
        this.miniAiDraft = null;
        this.insertVaultAudioAtPlayhead(data.item, "bgm");
        await this.refreshCacheStats();
      } catch (err) {
        this.showToast(err?.message || "贴入失败", "error");
      }
    },

    async pickExternalAudioFiles() {
      if (this.macHelperOnline) {
        try {
          const resp = await fetch(`${this.macHelperUrl}/packaging/pick-audio`, { method: "POST" });
          const data = await resp.json();
          if (data.cancelled) return;
          if (resp.ok && data.ok && Array.isArray(data.items) && data.items.length) {
            const added = data.items.map((it) => ({
              ext_id: it.ext_id,
              title_cn: it.title_cn || it.filename,
              filename: it.filename,
              mac_path: it.mac_path || "",
              duration: Number(it.duration || 10),
              stream_url: it.stream_url,
              audio_kind: Number(it.duration || 10) <= 6 ? "sfx" : "music",
              waveform_peaks: [],
            }));
            this.miniExtItems = [...added, ...this.miniExtItems];
            this.showToast(`已零拷贝引入 ${added.length} 条本地音频（不入母库）`);
            return;
          }
        } catch (_) {}
      }
      this.$refs.extAudioInput?.click();
    },

    async onExtAudioFileSelected(evt) {
      const files = Array.from(evt?.target?.files || []);
      evt.target.value = "";
      if (!files.length) return;
      for (const f of files) {
        const blobUrl = URL.createObjectURL(f);
        const extId = `loc_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 5)}`;
        let dur = 10;
        let peaks = [];
        try {
          if (!this._audioCtx) {
            const Ctx = window.AudioContext || window.webkitAudioContext;
            this._audioCtx = new Ctx();
          }
          const ab = await f.arrayBuffer();
          const buf = await this._audioCtx.decodeAudioData(ab);
          dur = Number((buf.duration || 10).toFixed(2));
          this._decodedBuffers[blobUrl] = buf;
          const chan = buf.getChannelData(0);
          const bins = 96;
          const step = Math.max(1, Math.floor(chan.length / bins));
          let maxPk = 0.001;
          const tmp = [];
          for (let i = 0; i < bins; i++) {
            let pk = 0;
            for (let j = i * step; j < Math.min(chan.length, (i + 1) * step); j += 8) {
              const av = Math.abs(chan[j]);
              if (av > pk) pk = av;
            }
            if (pk > maxPk) maxPk = pk;
            tmp.push(pk);
          }
          peaks = tmp.map((v) => Number(Math.max(0.06, v / maxPk).toFixed(3)));
        } catch (_) {}
        this.miniExtItems.unshift({
          ext_id: extId,
          title_cn: f.name.replace(/\.[^.]+$/, ""),
          filename: f.name,
          mac_path: "",
          duration: dur,
          stream_url: blobUrl,
          audio_kind: dur <= 6 ? "sfx" : "music",
          waveform_peaks: peaks,
        });
      }
      this.showToast(`已载入 ${files.length} 条本地临时音频（仅当前浏览器预览，绑定路径请开启 Mac 助手）`);
    },

    insertExtAudioClip(item, forcedTrack = null) {
      this.insertVaultAudioAtPlayhead({
        id: 0,
        title_cn: item.title_cn || item.filename,
        filename: item.filename,
        audio_kind: item.audio_kind || "music",
        category: "外部临时音频",
        duration: item.duration || 10,
        stream_url: item.stream_url,
        mac_path: item.mac_path || "",
        waveform_peaks: item.waveform_peaks || [],
        source_mode: "external_temp",
      }, forcedTrack);
    },

    // ------------------------------------------------------------------
    // Dual-Scheme FCPXML Export & Mac Helper Import
    // ------------------------------------------------------------------
    async exportToFcp(forceDownloadOnly = false) {
      if (!this.clips.length) {
        this.showToast("时间线上尚无配乐或音效片段，请先添加或一键 AI 配乐", "error");
        return;
      }
      this.exporting = true;
      try {
        const payload = {
          project_name: this.projectName || "AI智能包装",
          duration: this.effectiveDuration(),
          fps: this.fps,
          master_bgm_db: this.masterBgmDb,
          master_sfx_db: this.masterSfxDb,
          bgm_muted: this.bgmMuted,
          sfx_muted: this.sfxMuted,
          original_fcpxml: "",
          clips: this.clips,
        };
        const resp = await fetch("/api/packaging/export-fcpxml", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const data = await resp.json();
        if (!resp.ok || !data.ok) {
          throw new Error(data.detail || "FCPXML 生成失败");
        }

        if (!forceDownloadOnly && this.macHelperOnline) {
          const impResp = await fetch(`${this.macHelperUrl}/packaging/import-fcpxml`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              fcpxml: data.fcpxml,
              filename: data.filename,
            }),
          });
          const impData = await impResp.json();
          if (impResp.ok && impData.ok) {
            const msgTxt = data.mode === "scheme_a" ? "已合并原工程并回批至 Final Cut Pro" : "已生成纯音频时间线并回批至 Final Cut Pro";
            this.showToast(`${msgTxt}（含 ${data.clip_count} 条音轨与音量关键帧）`);
            return;
          }
        }

        // Fallback / Explicit download as .fcpxml file
        const blob = new Blob([data.fcpxml], { type: "application/xml;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = data.filename || "AI音频包装.fcpxml";
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        this.showToast(`已生成并下载 FCPXML：${data.filename}`);
      } catch (err) {
        this.showToast(err?.message || "FCPXML 回批导出失败", "error");
      } finally {
        this.exporting = false;
      }
    },
  };
}
