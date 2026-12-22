/* GTA6 Real-Time Audio Subtitle HUD Client */
(() => {
  'use strict';

  const $ = (id) => document.getElementById(id);

  const ui = {
    enginePill: $('enginePill'),
    engineStatusText: $('engineStatusText'),
    resourceSummary: $('resourceSummary'),
    inputDeviceLabel: $('inputDeviceLabel'),
    levelDbText: $('levelDbText'),
    meterFill: $('meterFill'),
    meterPeak: $('meterPeak'),
    muteBtn: $('muteBtn'),
    outputShortLabel: $('outputShortLabel'),
    phoneModalBtn: $('phoneModalBtn'),
    phoneModal: $('phoneModal'),
    closePhoneModalBtn: $('closePhoneModalBtn'),
    qrImage: $('qrImage'),
    qrTargetMobile: $('qrTargetMobile'),
    qrTargetDesktop: $('qrTargetDesktop'),
    lanIpSelect: $('lanIpSelect'),
    lanUrlInput: $('lanUrlInput'),
    copyLanUrlBtn: $('copyLanUrlBtn'),
    layoutEditBtn: $('layoutEditBtn'),
    layoutEditLabel: $('layoutEditLabel'),
    layoutToolbar: $('layoutToolbar'),
    presetPortraitBtn: $('presetPortraitBtn'),
    presetFocusBtn: $('presetFocusBtn'),
    presetGridBtn: $('presetGridBtn'),
    resetLayoutBtn: $('resetLayoutBtn'),
    doneLayoutBtn: $('doneLayoutBtn'),
    workspace: $('workspace'),
    settingsToggleBtn: $('settingsToggleBtn'),
    toggleRunBtn: $('toggleRunBtn'),
    alertBanner: $('alertBanner'),
    alertText: $('alertText'),
    alertDismiss: $('alertDismiss'),
    settingsDrawer: $('settingsDrawer'),

    inputDeviceSelect: $('inputDeviceSelect'),
    outputDeviceSelect: $('outputDeviceSelect'),
    refreshDevicesBtn: $('refreshDevicesBtn'),
    passthroughToggle: $('passthroughToggle'),
    passthroughStats: $('passthroughStats'),
    volumeSlider: $('volumeSlider'),
    volumeValueText: $('volumeValueText'),
    latencySelect: $('latencySelect'),
    loopbackNotice: $('loopbackNotice'),

    displayModeSelect: $('displayModeSelect'),
    fontScaleSelect: $('fontScaleSelect'),
    languageSelect: $('languageSelect'),
    offsetSlider: $('offsetSlider'),
    offsetValueText: $('offsetValueText'),
    npcModeSelect: $('npcModeSelect'),
    historyOrderSelect: $('historyOrderSelect'),
    chRadio: $('chRadio'),
    chMusic: $('chMusic'),
    chNpc: $('chNpc'),
    chPolice: $('chPolice'),
    policeDetailToggle: $('policeDetailToggle'),
    gamesubDirInput: $('gamesubDirInput'),
    applyPathBtn: $('applyPathBtn'),
    demoToggleBtn: $('demoToggleBtn'),
    resetLockBtn: $('resetLockBtn'),

    stagePanel: document.querySelector('.stage-panel'),
    stageBadge: $('stageBadge'),
    stageSpeaker: $('stageSpeaker'),
    stageMeta: $('stageMeta'),
    stageBody: $('stageBody'),
    stageContent: $('stageContent'),
    stagePrimary: $('stagePrimary'),
    stageSecondary: $('stageSecondary'),
    stageStandby: $('stageStandby'),
    standbyTitle: $('standbyTitle'),
    standbyHint: $('standbyHint'),

    policeSection: $('policeSection'),
    policePhasePill: $('policePhasePill'),
    policeThreatPill: $('policeThreatPill'),
    policeSuspectTag: $('policeSuspectTag'),
    policeCaptionsStack: $('policeCaptionsStack'),
    policeIntelCard: $('policeIntelCard'),
    intelVisualRow: $('intelVisualRow'),
    intelVisualVal: $('intelVisualVal'),
    intelVisualAge: $('intelVisualAge'),
    intelMobilityRow: $('intelMobilityRow'),
    intelMobilityVal: $('intelMobilityVal'),
    intelMobilityAge: $('intelMobilityAge'),
    intelLocationRow: $('intelLocationRow'),
    intelLocationKey: $('intelLocationKey'),
    intelLocationVal: $('intelLocationVal'),
    intelLocationAge: $('intelLocationAge'),
    intelClothingRow: $('intelClothingRow'),
    intelClothingList: $('intelClothingList'),
    intelDeploymentsRow: $('intelDeploymentsRow'),
    intelDeploymentsList: $('intelDeploymentsList'),
    policeIdleNote: $('policeIdleNote'),

    musicSection: $('musicSection'),
    musicMeta: $('musicMeta'),
    musicTitle: $('musicTitle'),
    musicArtist: $('musicArtist'),
    musicEq: $('musicEq'),
    lyricsBox: $('lyricsBox'),
    lyricPrev: $('lyricPrev'),
    lyricCurr: $('lyricCurr'),
    lyricNext: $('lyricNext'),
    musicIdleNote: $('musicIdleNote'),

    historyCount: $('historyCount'),
    historyList: $('historyList'),
    historyOrderBtn: $('historyOrderBtn'),
    clearHistoryBtn: $('clearHistoryBtn'),
  };

  let state = null;
  let historyFilter = 'all';
  let lastStageKey = '';
  let lastPoliceCapsKey = '';
  let lastLyricsKey = '';
  let lastHistoryKey = '';
  let lastDevicesSig = '';
  let userEditingForm = false;
  let dismissedAlert = '';
  let qrTargetKind = 'mobile';
  let latestNetwork = null;

  // ==================== CUSTOM DRAG & RESIZE LAYOUT ENGINE ====================
  const PANEL_IDS = ['stage', 'police', 'music', 'history'];
  const SNAP_PX = 12;
  const MIN_W = 260;
  const MIN_H = 120;
  let layoutEditMode = false;
  let layoutDragging = false;
  let layoutState = { mode: 'flow', panels: {} };
  let lastLayoutSig = '';
  let topZ = 10;
  let saveLayoutTimer = null;

  function getPanelElements() {
    const map = {};
    document.querySelectorAll('#workspace .panel[data-panel-id]').forEach((el) => {
      map[el.dataset.panelId] = el;
    });
    return map;
  }

  function snapVal(v, noSnap) {
    return noSnap ? Math.round(v) : Math.round(v / SNAP_PX) * SNAP_PX;
  }

  function snapshotFlowGeometry() {
    const wsRect = ui.workspace.getBoundingClientRect();
    const els = getPanelElements();
    const panels = {};
    let z = 1;
    for (const id of PANEL_IDS) {
      const el = els[id];
      if (!el) continue;
      const r = el.getBoundingClientRect();
      panels[id] = {
        x: Math.max(0, Math.round(r.left - wsRect.left)),
        y: Math.max(0, Math.round(r.top - wsRect.top)),
        w: Math.max(MIN_W, Math.round(r.width)),
        h: Math.max(MIN_H, Math.round(r.height)),
        z: z++,
      };
    }
    topZ = z + 2;
    return panels;
  }

  function renderLayout() {
    const els = getPanelElements();
    const isFree = layoutState.mode === 'free';
    ui.workspace.classList.toggle('is-free', isFree);
    ui.workspace.classList.toggle('is-editing', layoutEditMode);
    ui.layoutToolbar.hidden = !layoutEditMode;
    ui.layoutEditBtn.classList.toggle('is-active', layoutEditMode);
    ui.layoutEditBtn.setAttribute('aria-pressed', String(layoutEditMode));
    ui.layoutEditLabel.textContent = layoutEditMode ? '完成布局' : '布局编辑';

    if (!isFree) {
      ui.workspace.style.minHeight = '';
      for (const id of PANEL_IDS) {
        const el = els[id];
        if (!el) continue;
        el.style.left = '';
        el.style.top = '';
        el.style.width = '';
        el.style.height = '';
        el.style.zIndex = '';
      }
      return;
    }

    const wsW = Math.max(320, ui.workspace.clientWidth || 1000);
    let maxBottom = 600;
    for (const id of PANEL_IDS) {
      const el = els[id];
      const rect = layoutState.panels[id];
      if (!el || !rect) continue;
      const w = Math.min(wsW, Math.max(MIN_W, rect.w));
      const x = Math.max(0, Math.min(Math.max(0, wsW - w), rect.x));
      const y = Math.max(0, rect.y);
      const h = Math.max(MIN_H, rect.h);
      el.style.left = `${x}px`;
      el.style.top = `${y}px`;
      el.style.width = `${w}px`;
      el.style.height = `${h}px`;
      el.style.zIndex = String(rect.z || 1);
      if (rect.z && rect.z >= topZ) topZ = rect.z + 1;
      maxBottom = Math.max(maxBottom, y + h);
    }
    ui.workspace.style.minHeight = `${maxBottom + 48}px`;
  }

  function persistLayoutNow() {
    const payload = { mode: layoutState.mode, panels: layoutState.panels };
    lastLayoutSig = JSON.stringify(payload);
    try {
      localStorage.setItem('gta6_sub_layout_v1', lastLayoutSig);
    } catch (_) {}
    postJson('/api/config', { layout: payload });
  }

  function schedulePersistLayout() {
    if (saveLayoutTimer) clearTimeout(saveLayoutTimer);
    saveLayoutTimer = setTimeout(persistLayoutNow, 150);
  }

  function syncLayoutFromServer(cfg) {
    if (layoutDragging || layoutEditMode) return;
    const srv = cfg?.layout;
    if (!srv || typeof srv !== 'object') return;
    const sig = JSON.stringify({ mode: srv.mode || 'flow', panels: srv.panels || {} });
    if (sig === lastLayoutSig) return;
    lastLayoutSig = sig;
    layoutState = {
      mode: srv.mode === 'free' && srv.panels && Object.keys(srv.panels).length ? 'free' : 'flow',
      panels: JSON.parse(JSON.stringify(srv.panels || {})),
    };
    renderLayout();
  }

  function enterLayoutEdit() {
    if (layoutState.mode !== 'free' || Object.keys(layoutState.panels).length < PANEL_IDS.length) {
      layoutState = { mode: 'free', panels: snapshotFlowGeometry() };
    }
    layoutEditMode = true;
    renderLayout();
  }

  function exitLayoutEdit() {
    layoutEditMode = false;
    renderLayout();
    persistLayoutNow();
  }

  function applyPreset(name) {
    const wsW = Math.max(400, ui.workspace.clientWidth || 1040);
    const gap = 12;
    const halfW = Math.max(MIN_W, Math.floor((wsW - gap) / 2 / SNAP_PX) * SNAP_PX);
    const rightX = halfW + gap;
    const rightW = wsW - rightX;

    if (name === 'portrait') {
      layoutState = {
        mode: 'free',
        panels: {
          stage: { x: 0, y: 0, w: wsW, h: 300, z: 1 },
          police: { x: 0, y: 312, w: wsW, h: 480, z: 2 },
          music: { x: 0, y: 804, w: wsW, h: 288, z: 3 },
          history: { x: 0, y: 1104, w: wsW, h: 480, z: 4 },
        },
      };
    } else if (name === 'focus') {
      layoutState = {
        mode: 'free',
        panels: {
          stage: { x: 0, y: 0, w: wsW, h: 408, z: 1 },
          police: { x: 0, y: 420, w: halfW, h: 420, z: 2 },
          music: { x: rightX, y: 420, w: rightW, h: 420, z: 3 },
          history: { x: 0, y: 852, w: wsW, h: 444, z: 4 },
        },
      };
    } else if (name === 'grid') {
      layoutState = {
        mode: 'free',
        panels: {
          stage: { x: 0, y: 0, w: halfW, h: 360, z: 1 },
          police: { x: rightX, y: 0, w: rightW, h: 528, z: 2 },
          music: { x: 0, y: 372, w: halfW, h: 312, z: 3 },
          history: { x: rightX, y: 540, w: rightW, h: 396, z: 4 },
        },
      };
    }
    topZ = 10;
    renderLayout();
    schedulePersistLayout();
  }

  function bindPanelDragResize() {
    document.querySelectorAll('#workspace .panel[data-panel-id]').forEach((panel) => {
      const pid = panel.dataset.panelId;
      const head = panel.querySelector('.panel-head');
      const badge = panel.querySelector('.panel-geom-badge');

      const startGesture = (ev, kind) => {
        if (!layoutEditMode || ev.button !== 0) return;
        // Don't hijack interactive buttons inside headers (e.g. history filter tabs / clear button)
        if (kind === 'move' && ev.target.closest('button, input, select, a')) return;
        ev.preventDefault();

        if (!layoutState.panels[pid]) {
          layoutState.panels = snapshotFlowGeometry();
        }
        const startRect = { ...layoutState.panels[pid] };
        startRect.z = ++topZ;
        layoutState.panels[pid] = startRect;
        layoutDragging = true;
        panel.classList.add('is-dragging');
        panel.style.zIndex = String(startRect.z);

        const startX = ev.clientX;
        const startY = ev.clientY;
        const wsW = Math.max(320, ui.workspace.clientWidth || 1000);
        const target = ev.currentTarget;
        target.setPointerCapture(ev.pointerId);

        const updateBadge = (r) => {
          if (badge) badge.textContent = `X:${r.x} Y:${r.y} · ${r.w} × ${r.h}`;
        };
        updateBadge(startRect);

        const onMove = (me) => {
          const dx = me.clientX - startX;
          const dy = me.clientY - startY;
          const noSnap = me.altKey;
          const next = { ...startRect };

          if (kind === 'move') {
            next.x = Math.max(0, Math.min(Math.max(0, wsW - next.w), snapVal(startRect.x + dx, noSnap)));
            next.y = Math.max(0, snapVal(startRect.y + dy, noSnap));
          } else {
            if (kind === 'e' || kind === 'se') {
              const maxW = Math.max(MIN_W, wsW - next.x);
              next.w = Math.max(MIN_W, Math.min(maxW, snapVal(startRect.w + dx, noSnap)));
            }
            if (kind === 's' || kind === 'se') {
              next.h = Math.max(MIN_H, snapVal(startRect.h + dy, noSnap));
            }
          }
          layoutState.panels[pid] = next;
          updateBadge(next);
          renderLayout();
        };

        const onUp = (ue) => {
          try { target.releasePointerCapture(ue.pointerId); } catch (_) {}
          target.removeEventListener('pointermove', onMove);
          target.removeEventListener('pointerup', onUp);
          target.removeEventListener('pointercancel', onUp);
          panel.classList.remove('is-dragging');
          layoutDragging = false;
          schedulePersistLayout();
        };

        target.addEventListener('pointermove', onMove);
        target.addEventListener('pointerup', onUp);
        target.addEventListener('pointercancel', onUp);
      };

      if (head) {
        head.addEventListener('pointerdown', (ev) => startGesture(ev, 'move'));
      }
      panel.querySelectorAll('.resize-handle').forEach((handle) => {
        handle.addEventListener('pointerdown', (ev) => startGesture(ev, handle.dataset.resize));
      });
    });

    window.addEventListener('resize', () => {
      if (layoutState.mode === 'free') renderLayout();
    });
  }

  const COLOR_MAP = {
    red: '#ff6b7a',
    crimson: '#ff5c6c',
    maroon: '#e26a7a',
    orange: '#ff9f4a',
    yellow: '#ffd54f',
    gold: '#f5cb5c',
    green: '#59d98e',
    olive: '#9dc86d',
    lime: '#a6e35c',
    blue: '#66b2ff',
    navy: '#79a8ff',
    cyan: '#5ce1e6',
    teal: '#52d6c8',
    purple: '#c58fff',
    pink: '#f38dbd',
    white: '#f5f7fc',
    silver: '#cfd8e8',
    grey: '#aeb9cc',
    gray: '#aeb9cc',
    black: '#b8c3d6',
    brown: '#d29b72',
    tan: '#dfc096',
    beige: '#e5d4b3',
  };

  const ROLE_LABELS = {
    dispatch: { label: '调度中心', cls: 'role-dispatch' },
    officer: { label: '地面警员', cls: 'role-officer' },
    air: { label: '空中支援', cls: 'role-air' },
    swat: { label: '特警单位', cls: 'role-officer' },
  };

  const VISUAL_LABELS = {
    visual: '直接目视',
    regained: '重新目视',
    lost: '失去目视',
    reported: '目击通报',
    suspected: '疑似目击',
  };

  const PHASE_LABELS = {
    reported: { text: '接警通报', cls: '' },
    responding: { text: '警力响应', cls: '' },
    pursuit: { text: '追捕中', cls: 'is-pursuit' },
    visual_lost: { text: '失视搜索', cls: 'is-lost' },
    heat: { text: '热度警戒', cls: 'is-lost' },
    inactive: { text: '已解除', cls: '' },
  };

  function showAlert(msg) {
    if (!msg) {
      ui.alertBanner.hidden = true;
      return;
    }
    if (msg === dismissedAlert) return;
    ui.alertText.textContent = msg;
    ui.alertBanner.hidden = false;
  }

  async function postJson(url, body = {}) {
    try {
      const res = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok || data.ok === false) {
        dismissedAlert = '';
        showAlert(data.error || `请求失败 (${res.status})`);
        return null;
      }
      if (data.state) {
        applyState(data.state);
      }
      return data;
    } catch (err) {
      dismissedAlert = '';
      showAlert(`无法连接本地服务：${err.message || err}`);
      return null;
    }
  }

  function formatAge(updatedAt, clockSeconds) {
    if (typeof updatedAt !== 'number' || typeof clockSeconds !== 'number') return '';
    const diff = Math.max(0, Math.floor(clockSeconds - updatedAt));
    if (diff < 3) return '刚刚';
    if (diff < 60) return `${diff}秒前`;
    return `${Math.floor(diff / 60)}分钟前`;
  }

  function pickDisplayLines(zh, en, mode) {
    const cleanZh = (zh || '').trim();
    const cleanEn = (en || '').trim();
    if (mode === 'source') {
      return { primary: cleanEn || cleanZh, secondary: '' };
    }
    if (mode === 'zh') {
      return { primary: cleanZh || cleanEn, secondary: '' };
    }
    // bilingual
    if (cleanZh && cleanEn && cleanZh !== cleanEn) {
      return { primary: cleanZh, secondary: cleanEn };
    }
    return { primary: cleanZh || cleanEn, secondary: '' };
  }

  function colorForKey(key) {
    if (!key) return '';
    const k = String(key).toLowerCase().trim();
    return COLOR_MAP[k] || '';
  }

  function populateDeviceSelects(devices, cfg) {
    if (!devices) return;
    const sig = JSON.stringify([
      devices.inputs?.map((d) => d.id),
      devices.loopbacks?.map((d) => d.id),
      devices.outputs?.map((d) => d.id),
      devices.default_input_name,
      devices.default_output_name,
    ]);
    if (sig !== lastDevicesSig) {
      lastDevicesSig = sig;
      // Inputs
      const inSel = ui.inputDeviceSelect;
      inSel.innerHTML = '';
      const autoOpt = document.createElement('option');
      autoOpt.value = 'auto';
      autoOpt.textContent = `自动选择系统默认输入 (${devices.default_input_name || '未检测到'})`;
      inSel.appendChild(autoOpt);

      if (devices.inputs && devices.inputs.length) {
        const gIn = document.createElement('optgroup');
        gIn.label = '音频输入设备（推荐 · 支持低延迟监听输出）';
        for (const d of devices.inputs) {
          const opt = document.createElement('option');
          opt.value = d.id;
          opt.textContent = `${d.name} (${Math.round(d.samplerate / 1000)}kHz ${d.channels}ch)${d.is_default ? ' ★默认' : ''}`;
          gIn.appendChild(opt);
        }
        inSel.appendChild(gIn);
      }

      if (devices.loopbacks && devices.loopbacks.length) {
        const gLb = document.createElement('optgroup');
        gLb.label = '扬声器回环采集（若已开启 Windows 侦听此设备可选此项）';
        for (const d of devices.loopbacks) {
          const opt = document.createElement('option');
          opt.value = d.id;
          opt.textContent = `${d.name} (${Math.round(d.samplerate / 1000)}kHz ${d.channels}ch)`;
          gLb.appendChild(opt);
        }
        inSel.appendChild(gLb);
      }

      // Outputs
      const outSel = ui.outputDeviceSelect;
      outSel.innerHTML = '';
      const defOut = document.createElement('option');
      defOut.value = 'system_default';
      defOut.textContent = `跟随系统默认音频输出设备 (${devices.default_output_name || '未检测到'})`;
      outSel.appendChild(defOut);

      if (devices.outputs && devices.outputs.length) {
        const gOut = document.createElement('optgroup');
        gOut.label = '指定 Windows WASAPI 输出设备';
        for (const d of devices.outputs) {
          const opt = document.createElement('option');
          opt.value = d.id;
          opt.textContent = `${d.name} (${Math.round(d.samplerate / 1000)}kHz)${d.is_default ? ' ★系统默认' : ''}`;
          gOut.appendChild(opt);
        }
        outSel.appendChild(gOut);
      }
    }

    if (!userEditingForm) {
      ui.inputDeviceSelect.value = cfg.input_device || 'auto';
      if (!ui.inputDeviceSelect.value) ui.inputDeviceSelect.value = 'auto';
      ui.outputDeviceSelect.value = cfg.output_device || 'system_default';
      if (!ui.outputDeviceSelect.value) ui.outputDeviceSelect.value = 'system_default';
    }
  }

  function syncSettingsControls(cfg, audio, rec) {
    document.body.dataset.scale = cfg.font_scale || 'lg';

    if (!userEditingForm) {
      ui.passthroughToggle.checked = Boolean(cfg.passthrough_enabled);
      const volPct = Math.round((cfg.passthrough_volume ?? 1) * 100);
      ui.volumeSlider.value = String(volPct);
      ui.volumeValueText.textContent = `${volPct}%`;
      ui.latencySelect.value = String(cfg.passthrough_latency_ms || 30);

      ui.displayModeSelect.value = cfg.display_mode || 'bilingual';
      ui.fontScaleSelect.value = cfg.font_scale || 'lg';
      ui.languageSelect.value = cfg.language || 'zh-Hans';
      ui.offsetSlider.value = String(cfg.offset_ms || 0);
      ui.offsetValueText.textContent = `${cfg.offset_ms > 0 ? '+' : ''}${cfg.offset_ms || 0} ms`;
      ui.npcModeSelect.value = cfg.npc_mode || 'precision';
      ui.historyOrderSelect.value = cfg.history_order === 'top' ? 'top' : 'bottom';

      const ch = cfg.channels || {};
      ui.chRadio.checked = ch.radio !== false;
      ui.chMusic.checked = ch.music !== false;
      ui.chNpc.checked = ch.npc !== false;
      ui.chPolice.checked = ch.police !== false;
      ui.policeDetailToggle.checked = cfg.police_detail !== false;

      if (document.activeElement !== ui.gamesubDirInput) {
        ui.gamesubDirInput.value = cfg.gamesub_dir || '';
      }
    }

    ui.loopbackNotice.hidden = audio.passthrough_reason !== 'loopback_auto_disabled';
    if (audio.passthrough_active) {
      ui.passthroughStats.textContent = `缓冲 ${audio.buffer_fill_ms.toFixed(1)} ms · 欠载 ${audio.underruns}`;
    } else if (audio.running && audio.is_loopback) {
      ui.passthroughStats.textContent = '回环模式（直通已禁用）';
    } else {
      ui.passthroughStats.textContent = cfg.passthrough_enabled ? '监听输出待启动' : '监听直通已关闭';
    }

    ui.demoToggleBtn.classList.toggle('is-active', Boolean(rec.demo_active));
    ui.demoToggleBtn.textContent = rec.demo_active ? '退出演示' : '演示预览';
  }

  function renderTopbar(cfg, audio, rec, devices) {
    // Engine status pill
    const ws = rec.worker_state || 'stopped';
    const loaded = rec.resources?.loaded ?? 0;
    const loading = rec.resources?.loading ?? 0;
    const total = loaded + loading || (rec.resources?.channels?.length ?? 4);

    ui.enginePill.className = 'status-pill';
    if (rec.demo_active) {
      ui.enginePill.classList.add('is-demo');
      ui.engineStatusText.textContent = '演示预览模式';
    } else if (ws === 'running' && audio.running) {
      ui.enginePill.classList.add('is-running');
      ui.engineStatusText.textContent = audio.signal_active ? '实时监听中' : '监听中 · 静音';
    } else if (ws === 'starting' || ws === 'loading') {
      ui.enginePill.classList.add('is-loading');
      ui.engineStatusText.textContent = `加载语音库 ${loaded}/${total}`;
    } else if (ws === 'error' || audio.error) {
      ui.enginePill.classList.add('is-error');
      ui.engineStatusText.textContent = '运行异常';
    } else {
      ui.enginePill.classList.add('is-idle');
      ui.engineStatusText.textContent = '已停止';
    }

    if (rec.demo_active) {
      ui.resourceSummary.textContent = '模拟电台 · 歌词 · 路人 · 警频';
    } else if (ws === 'running') {
      ui.resourceSummary.textContent = `4 语音库已就绪 (${Math.round(audio.input_rate / 1000)}kHz ${audio.input_channels}ch)`;
    } else if (ws === 'loading') {
      ui.resourceSummary.textContent = `正在载入指纹库 (${loaded}/${total})...`;
    } else {
      ui.resourceSummary.textContent = '电台 · 歌词 · 路人 · 警频';
    }

    // Audio level meter
    const inName = audio.input_name || devices?.default_input_name || '未选择输入';
    ui.inputDeviceLabel.textContent = audio.running ? `输入: ${inName}` : `输入就绪: ${inName}`;
    const db = audio.running ? audio.level_db : -90;
    const peak = audio.running ? audio.peak_db : -90;
    ui.levelDbText.textContent = audio.running ? `${db.toFixed(1)} dB` : '-- dB';
    const pct = Math.max(0, Math.min(100, ((db + 72) / 72) * 100));
    const peakPct = Math.max(0, Math.min(100, ((peak + 72) / 72) * 100));
    ui.meterFill.style.width = `${audio.running ? pct.toFixed(1) : 0}%`;
    ui.meterPeak.style.left = `${peakPct.toFixed(1)}%`;
    ui.meterPeak.style.opacity = audio.running && peak > -65 ? '1' : '0';

    // Output mute button
    const outName = audio.output_name || devices?.default_output_name || '系统默认输出';
    const shortOut = outName.length > 18 ? outName.slice(0, 17) + '…' : outName;
    const muted = Boolean(cfg.passthrough_muted);
    ui.muteBtn.classList.toggle('is-muted', muted);
    ui.muteBtn.setAttribute('aria-pressed', String(muted));
    if (!cfg.passthrough_enabled || audio.is_loopback) {
      ui.outputShortLabel.textContent = '监听直通已关';
    } else if (muted) {
      ui.outputShortLabel.textContent = `已静音 · ${shortOut}`;
    } else {
      ui.outputShortLabel.textContent = `输出: ${shortOut}`;
    }

    // Primary run/stop button
    const active = audio.running || ws === 'starting' || ws === 'loading' || ws === 'running';
    const isActuallyRunning = audio.running || (active && !rec.demo_active);
    ui.toggleRunBtn.textContent = isActuallyRunning ? '停止监听' : '开始监听';
    ui.toggleRunBtn.classList.toggle('is-stop', isActuallyRunning);

    // Errors
    const errMsg = audio.error || rec.worker_error || (rec.resources?.issues?.length ? rec.resources.issues.map((i) => `${i.channel}: ${i.message}`).join('；') : '');
    if (errMsg) {
      showAlert(errMsg);
    }
  }

  function renderStage(cfg, audio, rec) {
    const cap = rec.caption;
    const mode = cfg.display_mode || 'bilingual';

    if (!cap || !(cap.translation || cap.source)) {
      if (lastStageKey !== '__empty__' + rec.worker_state + audio.running + audio.signal_active) {
        lastStageKey = '__empty__' + rec.worker_state + audio.running + audio.signal_active;
        ui.stagePanel.classList.remove('is-radio', 'is-npc');
        ui.stageBadge.className = 'channel-badge is-standby';
        ui.stageBadge.textContent = '实时字幕';
        ui.stageSpeaker.hidden = true;
        ui.stageContent.hidden = true;
        ui.stageStandby.hidden = false;
        ui.stageBody.classList.add('is-empty');

        if (!audio.running && !rec.demo_active) {
          ui.stageMeta.textContent = '未启动';
          ui.standbyTitle.textContent = '点击右上角「开始监听」接入 PS5 音频';
          ui.standbyHint.textContent = '启动后将自动把 PS5 声音低延迟输出到电脑系统默认扬声器，并同步匹配电台、路人与警频字幕';
        } else if (rec.worker_state === 'loading' || rec.worker_state === 'starting') {
          ui.stageMeta.textContent = '语音库初始化中...';
          ui.standbyTitle.textContent = '正在加载 GTA6 音频指纹库（约 4 秒）';
          ui.standbyHint.textContent = '音频直通已就绪，指纹库加载完成后将自动开始实时匹配';
        } else {
          ui.stageMeta.textContent = audio.signal_active ? '检测到音频信号 · 匹配中' : '等待 PS5 声音输入';
          ui.standbyTitle.textContent = audio.signal_active ? '正在实时监听 PS5 游戏语音' : '当前输入静音，等待游戏音频';
          ui.standbyHint.textContent = '电台口播、播客与街道路人对话识别后将在此处以大字实时显示';
        }
      }
      return;
    }

    const kind = cap.source_kind || 'radio';
    const lines = pickDisplayLines(cap.translation, cap.source, mode);
    const key = `${kind}|${cap.speaker}|${lines.primary}|${lines.secondary}`;
    if (key === lastStageKey) return;
    lastStageKey = key;

    ui.stagePanel.classList.toggle('is-radio', kind === 'radio' || kind === 'podcast');
    ui.stagePanel.classList.toggle('is-npc', kind === 'npc');

    ui.stageBadge.className = 'channel-badge ' + (kind === 'npc' ? 'is-npc' : 'is-radio');
    ui.stageBadge.textContent = kind === 'podcast' ? '播客' : kind === 'npc' ? '路人对话' : '电台';

    if (cap.speaker) {
      ui.stageSpeaker.textContent = cap.speaker;
      ui.stageSpeaker.hidden = false;
    } else {
      ui.stageSpeaker.hidden = true;
    }
    ui.stageMeta.textContent = '已锁定实时时间轴';

    ui.stagePrimary.textContent = lines.primary;
    ui.stageSecondary.textContent = lines.secondary;
    ui.stageStandby.hidden = true;
    ui.stageContent.hidden = false;
    ui.stageBody.classList.remove('is-empty');
  }

  function renderPolice(cfg, rec) {
    const caps = rec.police_captions || [];
    const status = cfg.police_detail ? rec.police_status : null;
    const hasAnything = caps.length > 0 || Boolean(status);

    ui.policeSection.classList.toggle('is-idle', !hasAnything);
    ui.policeIdleNote.hidden = hasAnything;

    // Captions stack
    const mode = cfg.display_mode || 'bilingual';
    const capsKey = JSON.stringify(caps.map((c) => [c.presentation_id || c.audio_id, c.translation, c.source, c.speaker_role, mode]));
    if (capsKey !== lastPoliceCapsKey) {
      lastPoliceCapsKey = capsKey;
      ui.policeCaptionsStack.innerHTML = '';
      if (caps.length > 0) {
        ui.policeCaptionsStack.hidden = false;
        for (const item of caps) {
          const role = ROLE_LABELS[item.speaker_role] || { label: '警用无线电', cls: 'role-officer' };
          const lines = pickDisplayLines(item.translation, item.source, mode);
          const card = document.createElement('div');
          card.className = `police-line ${role.cls}`;

          const roleEl = document.createElement('span');
          roleEl.className = 'police-role';
          roleEl.textContent = role.label;
          card.appendChild(roleEl);

          const zhEl = document.createElement('p');
          zhEl.className = 'police-zh';
          zhEl.textContent = lines.primary;
          card.appendChild(zhEl);

          if (lines.secondary) {
            const enEl = document.createElement('p');
            enEl.className = 'police-en';
            enEl.textContent = lines.secondary;
            card.appendChild(enEl);
          }
          ui.policeCaptionsStack.appendChild(card);
        }
      } else {
        ui.policeCaptionsStack.hidden = true;
      }
    }

    // Tactical Intel Status Card
    if (!status) {
      ui.policePhasePill.hidden = true;
      ui.policeThreatPill.hidden = true;
      ui.policeSuspectTag.textContent = caps.length ? '警频播报中' : '无活跃警情';
      ui.policeIntelCard.hidden = true;
      return;
    }

    const clockS = rec.clock_seconds;

    // Phase & Threat pills
    const phaseState = status.wantedPhase?.state || status.wantedStyle?.state;
    const phaseInfo = PHASE_LABELS[phaseState];
    if (phaseInfo) {
      ui.policePhasePill.className = `phase-pill ${phaseInfo.cls}`;
      ui.policePhasePill.textContent = phaseInfo.text;
      ui.policePhasePill.hidden = false;
    } else {
      ui.policePhasePill.hidden = true;
    }

    if (status.threat?.label) {
      ui.policeThreatPill.textContent = status.threat.label;
      ui.policeThreatPill.hidden = false;
    } else {
      ui.policeThreatPill.hidden = true;
    }

    ui.policeSuspectTag.textContent = status.suspects?.label ? `嫌犯：${status.suspects.label}` : '警方实时情报';

    let hasIntelDetail = false;

    // Visual
    if (status.visual?.state) {
      ui.intelVisualRow.hidden = false;
      ui.intelVisualVal.textContent = VISUAL_LABELS[status.visual.state] || status.visual.state;
      ui.intelVisualAge.textContent = formatAge(status.visual.updatedAt, clockS);
      hasIntelDetail = true;
    } else {
      ui.intelVisualRow.hidden = true;
    }

    // Mobility / Vehicle
    if (status.mobility?.description || status.mobility?.mode) {
      ui.intelMobilityRow.hidden = false;
      const mob = status.mobility;
      ui.intelMobilityVal.textContent = mob.description || (mob.mode === 'foot' ? '徒步' : mob.mode);
      const tint = colorForKey(mob.colorKey);
      ui.intelMobilityVal.style.color = tint || '';
      ui.intelMobilityAge.textContent = formatAge(mob.updatedAt, clockS);
      hasIntelDetail = true;
    } else {
      ui.intelMobilityRow.hidden = true;
    }

    // Location
    const loc = status.displayLocation || status.location;
    if (loc && loc.place) {
      ui.intelLocationRow.hidden = false;
      ui.intelLocationKey.textContent = loc.kind === 'deployment' ? '警力部署点' : '最后位置';
      ui.intelLocationVal.textContent = loc.place;
      ui.intelLocationAge.textContent = formatAge(loc.updatedAt, clockS);
      hasIntelDetail = true;
    } else {
      ui.intelLocationRow.hidden = true;
    }

    // Clothing / Appearance
    ui.intelClothingList.innerHTML = '';
    const garments = [];
    if (Array.isArray(status.clothing)) {
      for (const person of status.clothing) {
        const parts = person?.parts || {};
        for (const pKey of ['head', 'upper', 'lower']) {
          const item = parts[pKey];
          if (item && (item.type || item.description)) {
            garments.push({ text: item.type || item.description, color: colorForKey(item.colorKey) });
          }
        }
      }
    }
    if (!garments.length && status.appearance?.description) {
      garments.push({ text: status.appearance.description, color: '' });
    }
    if (garments.length) {
      ui.intelClothingRow.hidden = false;
      for (const g of garments) {
        const chip = document.createElement('span');
        chip.className = 'garment-chip';
        chip.textContent = g.text;
        if (g.color) chip.style.color = g.color;
        ui.intelClothingList.appendChild(chip);
      }
      hasIntelDetail = true;
    } else {
      ui.intelClothingRow.hidden = true;
    }

    // Deployments
    ui.intelDeploymentsList.innerHTML = '';
    const deps = Array.isArray(status.deployments) ? status.deployments : [];
    if (deps.length) {
      ui.intelDeploymentsRow.hidden = false;
      for (const d of deps) {
        const chip = document.createElement('span');
        const arrived = d.stage === 'on_scene' || d.stage === 'deployed';
        chip.className = `deploy-chip ${arrived ? 'is-arrived' : ''}`;
        const age = formatAge(d.updatedAt, clockS);
        chip.textContent = `${d.label || d.unit}${age ? ` · ${age}` : ''}`;
        ui.intelDeploymentsList.appendChild(chip);
      }
      hasIntelDetail = true;
    } else {
      ui.intelDeploymentsRow.hidden = true;
    }

    ui.policeIntelCard.hidden = !hasIntelDetail;
  }

  function renderMusic(cfg, rec) {
    const music = rec.music;
    const mode = cfg.display_mode || 'bilingual';

    if (!music) {
      if (lastLyricsKey !== '__empty__') {
        lastLyricsKey = '__empty__';
        ui.musicSection.classList.add('is-idle');
        ui.musicMeta.hidden = true;
        ui.musicEq.hidden = true;
        ui.lyricsBox.hidden = true;
        ui.musicIdleNote.hidden = false;
      }
      return;
    }

    const key = JSON.stringify([music.audio_id, music.title, music.artist, music.current_index, music.cues, mode]);
    if (key === lastLyricsKey) return;
    lastLyricsKey = key;

    ui.musicSection.classList.remove('is-idle');
    ui.musicMeta.hidden = false;
    ui.musicEq.hidden = false;
    ui.lyricsBox.hidden = false;
    ui.musicIdleNote.hidden = true;

    ui.musicTitle.textContent = music.title || '未知曲目';
    ui.musicArtist.textContent = music.artist ? `— ${music.artist}` : '';

    const cues = Array.isArray(music.cues) ? music.cues : [];
    const curIdx = music.current_index;
    let prevCue = null;
    let currCue = null;
    let nextCue = null;

    if (curIdx >= 0) {
      currCue = cues.find((c) => c.index === curIdx) || null;
      prevCue = cues.find((c) => c.index === curIdx - 1) || null;
      nextCue = cues.find((c) => c.index === curIdx + 1) || null;
    } else if (cues.length) {
      prevCue = cues[0] || null;
      nextCue = cues[1] || null;
    }

    const fillLine = (el, cue, emptyText = '') => {
      el.innerHTML = '';
      if (!cue) {
        if (emptyText) {
          const d = document.createElement('div');
          d.className = 'l-zh';
          d.textContent = emptyText;
          el.appendChild(d);
          el.hidden = false;
        } else {
          el.hidden = true;
        }
        return;
      }
      el.hidden = false;
      const lines = pickDisplayLines(cue.translation, cue.original, mode);
      const zh = document.createElement('div');
      zh.className = 'l-zh';
      zh.textContent = lines.primary;
      el.appendChild(zh);
      if (lines.secondary) {
        const en = document.createElement('div');
        en.className = 'l-en';
        en.textContent = lines.secondary;
        el.appendChild(en);
      }
    };

    fillLine(ui.lyricPrev, prevCue);
    fillLine(ui.lyricCurr, currCue, music.instrumental ? '纯音乐，请欣赏' : '♪ 间奏中...');
    fillLine(ui.lyricNext, nextCue);
  }

  function renderHistory(cfg, rec) {
    const items = Array.isArray(rec.history) ? rec.history : [];
    const filtered = items.filter((it) => {
      if (historyFilter === 'all') return true;
      const k = it.source_kind || it.channel;
      if (historyFilter === 'radio') return k === 'radio' || k === 'podcast';
      return k === historyFilter;
    });

    const mode = cfg.display_mode || 'bilingual';
    const order = cfg.history_order === 'top' ? 'top' : 'bottom';
    ui.historyOrderBtn.textContent = order === 'bottom' ? '最新置底 ↓' : '最新置顶 ↑';
    ui.historyList.classList.toggle('is-bottom', order === 'bottom');

    const key = `${historyFilter}|${mode}|${order}|${filtered.length}|${filtered[0]?.id || 0}`;
    if (key === lastHistoryKey) return;
    const prevOrder = lastHistoryKey.split('|')[2];
    const orderOrFilterChanged = !lastHistoryKey || prevOrder !== order || lastHistoryKey.split('|')[0] !== historyFilter;
    const listEl = ui.historyList;
    const wasNearBottom = listEl.scrollHeight - listEl.scrollTop - listEl.clientHeight < 64;
    const wasNearTop = listEl.scrollTop < 48;
    lastHistoryKey = key;

    ui.historyCount.textContent = String(filtered.length);
    listEl.innerHTML = '';

    if (!filtered.length) {
      const empty = document.createElement('div');
      empty.className = 'history-empty';
      empty.textContent = '暂无对应频道的历史字幕。';
      listEl.appendChild(empty);
      return;
    }

    const visible = filtered.slice(0, 80);
    const ordered = order === 'bottom' ? visible.slice().reverse() : visible;

    const frag = document.createDocumentFragment();
    for (const it of ordered) {
      const row = document.createElement('div');
      row.className = 'history-item';

      const meta = document.createElement('div');
      meta.className = 'history-meta';

      const t = document.createElement('span');
      t.className = 'history-time';
      t.textContent = it.time_str || '';
      meta.appendChild(t);

      const kind = it.source_kind || it.channel || 'radio';
      const tag = document.createElement('span');
      tag.className = `history-tag is-${kind === 'podcast' ? 'radio' : kind}`;
      tag.textContent =
        kind === 'npc'
          ? '路人'
          : kind === 'police'
            ? ROLE_LABELS[it.speaker_role]?.label || '警频'
            : kind === 'music'
              ? '歌词'
              : kind === 'podcast'
                ? '播客'
                : '电台';
      meta.appendChild(tag);

      const body = document.createElement('div');
      body.className = 'history-body';
      const lines = pickDisplayLines(it.translation, it.source, mode);

      const zh = document.createElement('p');
      zh.className = 'history-zh';
      zh.textContent = lines.primary;
      body.appendChild(zh);

      if (lines.secondary) {
        const en = document.createElement('p');
        en.className = 'history-en';
        en.textContent = lines.secondary;
        body.appendChild(en);
      }

      row.appendChild(meta);
      row.appendChild(body);
      frag.appendChild(row);
    }
    listEl.appendChild(frag);

    if (order === 'bottom' && (orderOrFilterChanged || wasNearBottom)) {
      listEl.scrollTop = listEl.scrollHeight;
    } else if (order === 'top' && (orderOrFilterChanged || wasNearTop)) {
      listEl.scrollTop = 0;
    }
  }

  function applyState(next) {
    state = next;
    const { config: cfg, audio, recognition: rec, devices } = next;
    populateDeviceSelects(devices, cfg);
    syncSettingsControls(cfg, audio, rec);
    syncLayoutFromServer(cfg);
    renderTopbar(cfg, audio, rec, devices);
    renderStage(cfg, audio, rec);
    renderPolice(cfg, rec);
    renderMusic(cfg, rec);
    renderHistory(cfg, rec);
  }

  // ==================== EVENT LISTENERS ====================
  ui.alertDismiss.addEventListener('click', () => {
    dismissedAlert = ui.alertText.textContent || '';
    ui.alertBanner.hidden = true;
  });

  function refreshQrDisplay() {
    const net = latestNetwork || state?.network;
    if (!net) return;
    const ips = Array.isArray(net.ips) && net.ips.length ? net.ips : ['127.0.0.1'];
    const prevIp = ui.lanIpSelect.value;
    ui.lanIpSelect.innerHTML = '';
    ips.forEach((ip, idx) => {
      const opt = document.createElement('option');
      opt.value = ip;
      opt.textContent = idx === 0 && ip !== '127.0.0.1' ? `${ip}（主局域网推荐）` : ip;
      ui.lanIpSelect.appendChild(opt);
    });
    if (ips.includes(prevIp)) {
      ui.lanIpSelect.value = prevIp;
    }
    const chosenIp = ui.lanIpSelect.value || ips[0];
    const port = net.port || 18765;
    const path = qrTargetKind === 'mobile' ? '/mobile' : '/';
    const url = `http://${chosenIp}:${port}${path}`;
    ui.lanUrlInput.value = url;
    ui.qrImage.src = `/api/qr.svg?url=${encodeURIComponent(url)}`;
    ui.qrTargetMobile.classList.toggle('is-active', qrTargetKind === 'mobile');
    ui.qrTargetDesktop.classList.toggle('is-active', qrTargetKind === 'desktop');
  }

  async function openPhoneModal() {
    ui.phoneModal.hidden = false;
    try {
      const res = await fetch('/api/network');
      if (res.ok) latestNetwork = await res.json();
    } catch (_) {}
    refreshQrDisplay();
  }

  function closePhoneModal() {
    ui.phoneModal.hidden = true;
  }

  ui.phoneModalBtn.addEventListener('click', openPhoneModal);
  ui.closePhoneModalBtn.addEventListener('click', closePhoneModal);
  ui.phoneModal.addEventListener('click', (ev) => {
    if (ev.target === ui.phoneModal) closePhoneModal();
  });
  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape' && !ui.phoneModal.hidden) closePhoneModal();
  });
  ui.qrTargetMobile.addEventListener('click', () => {
    qrTargetKind = 'mobile';
    refreshQrDisplay();
  });
  ui.qrTargetDesktop.addEventListener('click', () => {
    qrTargetKind = 'desktop';
    refreshQrDisplay();
  });
  ui.lanIpSelect.addEventListener('change', refreshQrDisplay);
  ui.copyLanUrlBtn.addEventListener('click', async () => {
    const text = ui.lanUrlInput.value;
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
    } catch (_) {
      ui.lanUrlInput.select();
      document.execCommand('copy');
    }
    ui.copyLanUrlBtn.textContent = '已复制';
    setTimeout(() => { ui.copyLanUrlBtn.textContent = '复制'; }, 1400);
  });

  ui.layoutEditBtn.addEventListener('click', () => {
    if (layoutEditMode) {
      exitLayoutEdit();
    } else {
      enterLayoutEdit();
    }
  });

  ui.doneLayoutBtn.addEventListener('click', exitLayoutEdit);
  ui.presetPortraitBtn.addEventListener('click', () => applyPreset('portrait'));
  ui.presetFocusBtn.addEventListener('click', () => applyPreset('focus'));
  ui.presetGridBtn.addEventListener('click', () => applyPreset('grid'));
  ui.resetLayoutBtn.addEventListener('click', () => {
    layoutState = { mode: 'flow', panels: {} };
    layoutEditMode = false;
    renderLayout();
    persistLayoutNow();
  });

  bindPanelDragResize();

  ui.settingsToggleBtn.addEventListener('click', () => {
    const open = ui.settingsDrawer.hidden;
    ui.settingsDrawer.hidden = !open;
    ui.settingsToggleBtn.setAttribute('aria-expanded', String(open));
    ui.settingsToggleBtn.classList.toggle('is-active', open);
  });

  ui.toggleRunBtn.addEventListener('click', async () => {
    if (!state) return;
    const running = state.audio.running || (['starting', 'loading', 'running'].includes(state.recognition.worker_state) && !state.recognition.demo_active);
    ui.toggleRunBtn.disabled = true;
    try {
      await postJson(running ? '/api/stop' : '/api/start');
    } finally {
      ui.toggleRunBtn.disabled = false;
    }
  });

  ui.muteBtn.addEventListener('click', () => {
    if (!state) return;
    postJson('/api/config', { passthrough_muted: !state.config.passthrough_muted });
  });

  ui.refreshDevicesBtn.addEventListener('click', async () => {
    const res = await fetch('/api/devices');
    if (res.ok && state) {
      state.devices = await res.json();
      lastDevicesSig = '';
      populateDeviceSelects(state.devices, state.config);
    }
  });

  ui.inputDeviceSelect.addEventListener('change', () => {
    postJson('/api/config', { input_device: ui.inputDeviceSelect.value });
  });

  ui.outputDeviceSelect.addEventListener('change', () => {
    postJson('/api/config', { output_device: ui.outputDeviceSelect.value });
  });

  ui.passthroughToggle.addEventListener('change', () => {
    postJson('/api/config', { passthrough_enabled: ui.passthroughToggle.checked });
  });

  ui.volumeSlider.addEventListener('input', () => {
    userEditingForm = true;
    ui.volumeValueText.textContent = `${ui.volumeSlider.value}%`;
  });
  ui.volumeSlider.addEventListener('change', () => {
    userEditingForm = false;
    postJson('/api/config', { passthrough_volume: Number(ui.volumeSlider.value) / 100 });
  });

  ui.latencySelect.addEventListener('change', () => {
    postJson('/api/config', { passthrough_latency_ms: Number(ui.latencySelect.value) });
  });

  ui.displayModeSelect.addEventListener('change', () => {
    postJson('/api/config', { display_mode: ui.displayModeSelect.value });
  });

  ui.fontScaleSelect.addEventListener('change', () => {
    postJson('/api/config', { font_scale: ui.fontScaleSelect.value });
  });

  ui.languageSelect.addEventListener('change', () => {
    postJson('/api/config', { language: ui.languageSelect.value });
  });

  ui.offsetSlider.addEventListener('input', () => {
    userEditingForm = true;
    const v = Number(ui.offsetSlider.value);
    ui.offsetValueText.textContent = `${v > 0 ? '+' : ''}${v} ms`;
  });
  ui.offsetSlider.addEventListener('change', () => {
    userEditingForm = false;
    postJson('/api/config', { offset_ms: Number(ui.offsetSlider.value) });
  });

  ui.npcModeSelect.addEventListener('change', () => {
    postJson('/api/config', { npc_mode: ui.npcModeSelect.value });
  });

  ui.historyOrderSelect.addEventListener('change', () => {
    postJson('/api/config', { history_order: ui.historyOrderSelect.value });
  });

  ui.historyOrderBtn.addEventListener('click', () => {
    const next = state?.config?.history_order === 'top' ? 'bottom' : 'top';
    postJson('/api/config', { history_order: next });
  });

  const pushChannels = () => {
    postJson('/api/config', {
      channels: {
        radio: ui.chRadio.checked,
        music: ui.chMusic.checked,
        npc: ui.chNpc.checked,
        police: ui.chPolice.checked,
      },
      police_detail: ui.policeDetailToggle.checked,
    });
  };
  [ui.chRadio, ui.chMusic, ui.chNpc, ui.chPolice, ui.policeDetailToggle].forEach((el) => {
    el.addEventListener('change', pushChannels);
  });

  ui.applyPathBtn.addEventListener('click', () => {
    postJson('/api/config', { gamesub_dir: ui.gamesubDirInput.value.trim() });
  });

  ui.demoToggleBtn.addEventListener('click', () => {
    const next = !(state && state.recognition.demo_active);
    postJson('/api/demo', { enabled: next });
  });

  ui.resetLockBtn.addEventListener('click', () => {
    postJson('/api/reset');
  });

  ui.clearHistoryBtn.addEventListener('click', () => {
    postJson('/api/history/clear');
  });

  document.querySelectorAll('.tab-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      historyFilter = btn.dataset.filter || 'all';
      document.querySelectorAll('.tab-btn').forEach((b) => {
        const active = b === btn;
        b.classList.toggle('is-active', active);
        b.setAttribute('aria-selected', String(active));
      });
      if (state) renderHistory(state.config, state.recognition);
    });
  });

  // ==================== SSE CONNECTION ====================
  function connectSse() {
    const es = new EventSource('/api/events');
    es.onmessage = (ev) => {
      try {
        applyState(JSON.parse(ev.data));
      } catch (_) {}
    };
    es.onerror = () => {
      es.close();
      setTimeout(connectSse, 1200);
    };
  }

  const params = new URLSearchParams(window.location.search);
  if (params.get('settings') === 'open') {
    ui.settingsDrawer.hidden = false;
    ui.settingsToggleBtn.setAttribute('aria-expanded', 'true');
    ui.settingsToggleBtn.classList.add('is-active');
  }

  fetch('/api/state')
    .then((r) => r.json())
    .then((data) => {
      applyState(data);
      if (params.get('layout') === 'edit') {
        enterLayoutEdit();
        if (params.get('preset')) applyPreset(params.get('preset'));
      }
      if (params.get('phone') === 'open') {
        openPhoneModal();
      }
    })
    .catch(() => {})
    .finally(() => {
      if (!params.has('nosse')) connectSse();
    });
})();
