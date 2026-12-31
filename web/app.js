/* GambitFS Local Web UI — client state, API layer, and SVG chessboard inspector */
(() => {
  'use strict';

  const SVG_NS = 'http://www.w3.org/2000/svg';
  const STARTING_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
  const MAX_FILE_BYTES = 100 * 1024 * 1024;
  const PLAY_INTERVAL_MS = 650;
  const SEVEN_TAGS = ['Event', 'Site', 'Date', 'Round', 'White', 'Black', 'Result'];

  const PIECE_NAMES = {
    p: 'pawn',
    n: 'knight',
    b: 'bishop',
    r: 'rook',
    q: 'queen',
    k: 'king',
  };

  /* Crisp geometric Staunton-style SVG piece shapes (viewBox 0 0 45 45).
     Using clean unified silhouettes with high-contrast stroke/detail classes. */
  const PIECE_SVG = {
    K: `
      <path class="pc-detail" d="M22.5 11.63V6M20 8h5" stroke-width="1.8" stroke-linecap="round"/>
      <path class="pc-body" d="M22.5 25s4.5-7.5 3-10.5c0 0-1-2.5-3-2.5s-3 2.5-3 2.5c-1.5 3 3 10.5 3 10.5" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>
      <path class="pc-body" d="M11.5 37c5.5 3.5 15.5 3.5 21 0v-7s9-4.5 6-10.5c-4-6.5-13.5-3.5-16 4V27v-3.5c-3.5-7.5-13-10.5-16-4-3 6 5 10 5 10V37z" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>
      <path class="pc-detail" d="M11.5 30c5.5-3 15.5-3 21 0M11.5 33.5c5.5-3 15.5-3 21 0M11.5 37c5.5-3 15.5-3 21 0" fill="none" stroke-width="1.3" stroke-linecap="round"/>`,
    Q: `
      <circle class="pc-body" cx="6" cy="12" r="2.2" stroke-width="1.4"/>
      <circle class="pc-body" cx="14" cy="9" r="2.2" stroke-width="1.4"/>
      <circle class="pc-body" cx="22.5" cy="8" r="2.2" stroke-width="1.4"/>
      <circle class="pc-body" cx="31" cy="9" r="2.2" stroke-width="1.4"/>
      <circle class="pc-body" cx="39" cy="12" r="2.2" stroke-width="1.4"/>
      <path class="pc-body" d="M9 26c8.5-1.5 21-1.5 27 0l2-12-7 11V11l-5.5 13.5-3-15-3 15-5.5-14V25L7 14l2 12z" stroke-width="1.5" stroke-linejoin="round"/>
      <path class="pc-body" d="M9 26c0 2 1.5 2 2.5 4 1 1.5 1 1 .5 3.5-1.5 1-1.5 2.5-1.5 2.5-1.5 1.5.5 2.5.5 2.5 6.5 1 16.5 1 23 0 0 0 1.5-1 0-2.5 0 0 .5-1.5-1-2.5-.5-2.5-.5-2 .5-3.5 1-2 2.5-2 2.5-4-8.5-1.5-18.5-1.5-27 0z" stroke-width="1.5" stroke-linejoin="round"/>
      <path class="pc-detail" d="M11.5 30c3.5-1 18.5-1 22 0M12 33.5c6-1 15-1 21 0" fill="none" stroke-width="1.3" stroke-linecap="round"/>`,
    R: `
      <path class="pc-body" d="M9 39h27v-3H9v3zM12 36v-4h21v4H12zM11 14V9h4v2h5V9h5v2h5V9h4v5" stroke-width="1.5" stroke-linejoin="round"/>
      <path class="pc-body" d="M34 14l-3 3H14l-3-3" stroke-width="1.5" stroke-linejoin="round"/>
      <path class="pc-body" d="M31 17v12.5H14V17" stroke-width="1.5" stroke-linejoin="round"/>
      <path class="pc-body" d="M31 29.5l1.5 2.5h-20l1.5-2.5" stroke-width="1.5" stroke-linejoin="round"/>
      <path class="pc-detail" d="M11 14h23" fill="none" stroke-width="1.3" stroke-linecap="round"/>`,
    B: `
      <path class="pc-body" d="M9 36c3.39-.97 10.11.43 13.5-2 3.39 2.43 10.11 1.03 13.5 2 0 0 1.65.54 3 2-.68.97-1.65.99-3 .5-3.39-.97-10.11.46-13.5-1-3.39 1.46-10.11.03-13.5 1-1.354.49-2.323.47-3-.5 1.354-1.94 3-2 3-2z" stroke-width="1.5" stroke-linejoin="round"/>
      <path class="pc-body" d="M15 32c2.5 2.5 12.5 2.5 15 0 .5-1.5 0-2 0-2 0-2.5-2.5-4-2.5-4 5.5-1.5 6-11.5-5-15.5-11 4-10.5 14-5 15.5 0 0-2.5 1.5-2.5 4 0 0-.5.5 0 2z" stroke-width="1.5" stroke-linejoin="round"/>
      <circle class="pc-body" cx="22.5" cy="8" r="2.5" stroke-width="1.5"/>
      <path class="pc-detail" d="M17.5 26h10M15 30h15m-7.5-14.5v5M20 18h5" fill="none" stroke-width="1.4" stroke-linecap="round"/>`,
    N: `
      <path class="pc-body" d="M22 10c10.5 1 16.5 8 16 29H15c0-9 10-6.5 8-21" stroke-width="1.5" stroke-linejoin="round"/>
      <path class="pc-body" d="M24 18c.38 2.91-5.55 7.37-8 9-3 2-2.82 4.34-5 4-1.042-.94 1.41-3.04 0-3-1 0 .19 1.23-1 2-1 0-4.003 1-4-4 0-2 6-12 6-12s1.89-1.9 2-3.5c-.73-.994-.5-2-.5-3 1-1 3 2.5 3 2.5h2s.78-1.992 2.5-3c1 0 1 3 1 3" stroke-width="1.5" stroke-linejoin="round"/>
      <circle class="pc-eye" cx="9.5" cy="25.5" r="0.65"/>
      <circle class="pc-eye" cx="15" cy="15.5" r="1.0"/>`,
    P: `
      <path class="pc-body" d="M22.5 9c-2.21 0-4 1.79-4 4 0 .89.29 1.71.78 2.38C17.33 16.5 16 18.59 16 21c0 2.03.94 3.84 2.41 5.03-3 1.06-7.41 5.55-7.41 13.47h23c0-7.92-4.41-12.41-7.41-13.47 1.47-1.19 2.41-3 2.41-5.03 0-2.41-1.33-4.5-3.28-5.62.49-.67.78-1.49.78-2.38 0-2.21-1.79-4-4-4z" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>`,
  };

  /* App State */
  const state = {
    activeTab: 'encode',
    health: null,
    encode: {
      file: null,
      busy: false,
      result: null,
    },
    decode: {
      file: null,
      busy: false,
      result: null,
    },
    inspector: {
      mode: null, // 'job' | 'direct'
      jobId: null,
      sourceLabel: '',
      totalGames: 0,
      gameSummaries: [],
      directGames: [],
      currentGameNum: 1,
      gameData: null,
      plyIndex: 0,
      flipped: false,
      playing: false,
      playTimer: null,
      loadingGame: false,
    },
    toastTimer: null,
  };

  /* DOM Cache */
  const el = {};

  function cacheElements() {
    const ids = [
      'server-status', 'server-status-text', 'toast-region',
      // Encode
      'encode-dropzone', 'encode-file-input', 'encode-drop-empty',
      'encode-file-card', 'encode-file-name', 'encode-file-meta', 'encode-file-clear',
      'encode-options-toggle', 'encode-options-body', 'encode-options-summary',
      'opt-max-moves', 'opt-max-moves-num', 'opt-use-fec', 'opt-fec-symbols',
      'opt-compress', 'opt-file-type',
      'encode-submit', 'encode-submit-label', 'encode-error',
      'encode-result-badge', 'encode-result-empty', 'encode-result-body',
      'enc-out-filename', 'enc-out-summary', 'enc-download-btn', 'enc-inspect-btn',
      'enc-stat-games', 'enc-stat-plies', 'enc-stat-pgn-size', 'enc-stat-compression',
      'enc-stat-fec', 'enc-stat-nonces',
      'enc-sha256', 'enc-copy-sha', 'packet-total-bytes', 'packet-bar', 'packet-legend',
      'enc-pgn-preview', 'enc-copy-pgn',
      // Decode
      'decode-dropzone', 'decode-file-input', 'decode-drop-empty',
      'decode-file-card', 'decode-file-name', 'decode-file-meta', 'decode-file-clear',
      'decode-paste-toggle', 'decode-paste-body', 'decode-paste-summary', 'decode-pgn-textarea',
      'decode-submit', 'decode-submit-label', 'decode-error',
      'decode-result-badge', 'decode-result-empty', 'decode-result-body',
      'dec-verify-banner', 'dec-out-filename', 'dec-out-summary',
      'dec-download-btn', 'dec-inspect-btn',
      'dec-stat-ok', 'dec-stat-repaired', 'dec-stat-errors', 'dec-stat-missing',
      'dec-format', 'dec-size', 'dec-media-summary', 'dec-sha256', 'dec-copy-sha',
      'dec-preview-section', 'dec-preview-title', 'dec-preview-meta', 'dec-preview-frame',
      // Inspector
      'inspector-top-actions', 'insp-paste-new-btn',
      'inspector-empty', 'insp-pgn-input', 'insp-load-pgn-btn', 'insp-load-error',
      'inspector-workspace', 'board-game-title', 'board-turn-indicator',
      'board-ply-counter', 'chessboard-svg',
      'btn-ply-first', 'btn-ply-prev', 'btn-ply-play', 'btn-ply-next', 'btn-ply-last',
      'ply-scrubber', 'btn-board-flip',
      'btn-game-prev', 'insp-game-select', 'btn-game-next', 'insp-source-label',
      'insp-game-error', 'insp-last-move-info', 'move-list-scroll', 'move-list-body',
      'insp-headers-dl', 'insp-copy-pgn',
    ];
    for (const id of ids) {
      el[id] = document.getElementById(id);
    }
    el.tabs = Array.from(document.querySelectorAll('[role="tab"]'));
    el.panels = Array.from(document.querySelectorAll('[role="tabpanel"]'));
  }

  /* Helpers */
  function formatBytes(bytes) {
    if (!Number.isFinite(bytes) || bytes < 0) return '—';
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10 * 1024 ? 1 : 0)} KB`;
    if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
    return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
  }

  function formatNumber(n) {
    return Number.isFinite(n) ? n.toLocaleString('en-US') : '—';
  }

  function showToast(message) {
    if (!el['toast-region']) return;
    if (state.toastTimer) clearTimeout(state.toastTimer);
    el['toast-region'].textContent = '';
    const item = document.createElement('div');
    item.className = 'toast-item';
    item.textContent = message;
    el['toast-region'].appendChild(item);
    state.toastTimer = setTimeout(() => {
      if (el['toast-region']) el['toast-region'].textContent = '';
    }, 2400);
  }

  const CHECK_ICON_SVG = '<svg class="icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>';

  async function copyText(text, successMsg, triggerBtn = null) {
    if (!text) return;
    let ok = false;
    try {
      await navigator.clipboard.writeText(text);
      ok = true;
    } catch {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try {
        ok = document.execCommand('copy');
      } catch {
        ok = false;
      }
      document.body.removeChild(ta);
    }

    if (ok) {
      showToast(successMsg || 'Copied to clipboard');
      if (triggerBtn) {
        if (triggerBtn._copyTimer) clearTimeout(triggerBtn._copyTimer);
        if (!triggerBtn._origHtml) triggerBtn._origHtml = triggerBtn.innerHTML;
        triggerBtn.classList.add('is-copied');
        triggerBtn.innerHTML = `${CHECK_ICON_SVG}<span>Copied</span>`;
        triggerBtn._copyTimer = setTimeout(() => {
          triggerBtn.classList.remove('is-copied');
          if (triggerBtn._origHtml) triggerBtn.innerHTML = triggerBtn._origHtml;
        }, 1800);
      }
    } else {
      showToast('Copy failed — select text manually');
    }
  }

  function readFileAsBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(new Error('Could not read the selected file.'));
      reader.onload = () => {
        const result = String(reader.result || '');
        const commaIdx = result.indexOf(',');
        resolve(commaIdx >= 0 ? result.slice(commaIdx + 1) : result);
      };
      reader.readAsDataURL(file);
    });
  }

  async function apiJson(url, options = {}) {
    const res = await fetch(url, {
      headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
      ...options,
    });
    let payload = null;
    try {
      payload = await res.json();
    } catch {
      payload = null;
    }
    if (!res.ok || (payload && payload.ok === false)) {
      const msg = (payload && (payload.error || payload.message)) || `Request failed (${res.status})`;
      throw new Error(msg);
    }
    return payload;
  }

  function setBusy(button, spinnerContainer, labelEl, busy, busyText, idleText) {
    button.disabled = busy;
    button.setAttribute('aria-busy', busy ? 'true' : 'false');
    const spinner = button.querySelector('.btn-spinner');
    const icon = button.querySelector('.btn-icon');
    if (spinner) spinner.hidden = !busy;
    if (icon) icon.hidden = busy;
    if (labelEl) labelEl.textContent = busy ? busyText : idleText;
  }

  function showInlineError(container, message) {
    if (!container) return;
    if (!message) {
      container.hidden = true;
      container.textContent = '';
      return;
    }
    container.textContent = message;
    container.hidden = false;
  }

  /* ARIA APG Tabs */
  function activateTab(tabName, { focusTab = false, updateHash = true } = {}) {
    const valid = ['encode', 'decode', 'inspector'];
    if (!valid.includes(tabName)) tabName = 'encode';
    state.activeTab = tabName;

    if (tabName !== 'inspector') {
      stopPlayback();
    }

    for (const tab of el.tabs) {
      const isSelected = tab.dataset.tab === tabName;
      tab.setAttribute('aria-selected', String(isSelected));
      tab.setAttribute('tabindex', isSelected ? '0' : '-1');
      if (isSelected && focusTab) tab.focus();
    }

    for (const panel of el.panels) {
      panel.hidden = panel.id !== `panel-${tabName}`;
    }

    if (updateHash && window.location.hash !== `#${tabName}`) {
      history.replaceState(null, '', `#${tabName}`);
    }
  }

  function bindTabs() {
    el.tabs.forEach((tab, idx) => {
      tab.addEventListener('click', () => activateTab(tab.dataset.tab));
      tab.addEventListener('keydown', (e) => {
        let targetIdx = null;
        if (e.key === 'ArrowRight') targetIdx = (idx + 1) % el.tabs.length;
        else if (e.key === 'ArrowLeft') targetIdx = (idx - 1 + el.tabs.length) % el.tabs.length;
        else if (e.key === 'Home') targetIdx = 0;
        else if (e.key === 'End') targetIdx = el.tabs.length - 1;
        if (targetIdx !== null) {
          e.preventDefault();
          activateTab(el.tabs[targetIdx].dataset.tab, { focusTab: true });
        }
      });
    });

    document.querySelectorAll('[data-goto-tab], [data-nav-tab]').forEach((node) => {
      node.addEventListener('click', (e) => {
        e.preventDefault();
        activateTab(node.dataset.gotoTab || node.dataset.navTab);
      });
    });

    const initialHash = window.location.hash.replace('#', '');
    if (['encode', 'decode', 'inspector'].includes(initialHash)) {
      activateTab(initialHash, { updateHash: false });
    }
  }

  /* Health Check */
  async function checkHealth() {
    try {
      const data = await apiJson('/api/health', { method: 'GET' });
      state.health = data;
      el['server-status'].dataset.state = 'online';
      el['server-status-text'].textContent = data.fec_available ? 'Local ready' : 'Local ready (no FEC)';

      if (data.default_max_moves) {
        const clamped = Math.min(400, Math.max(60, Number(data.default_max_moves) || 200));
        el['opt-max-moves'].value = String(clamped);
        el['opt-max-moves-num'].value = String(clamped);
      }
      if (data.default_fec_symbols) {
        const sym = String(data.default_fec_symbols);
        if (Array.from(el['opt-fec-symbols'].options).some((o) => o.value === sym)) {
          el['opt-fec-symbols'].value = sym;
        }
      }
      if (data.fec_available === false) {
        el['opt-use-fec'].checked = false;
        el['opt-use-fec'].disabled = true;
        el['opt-fec-symbols'].disabled = true;
      }
      updateOptionsSummary();
    } catch {
      state.health = null;
      el['server-status'].dataset.state = 'offline';
      el['server-status-text'].textContent = 'Offline';
    }
  }

  /* Shared Drag-and-Drop Setup */
  function bindDropzone(zoneEl, inputEl, onFileSelected) {
    const prevent = (e) => {
      e.preventDefault();
      e.stopPropagation();
    };
    const titleEl = zoneEl.querySelector('.dropzone-title');
    const restoreTitle = () => {
      if (titleEl && titleEl.dataset.defaultTitle) {
        titleEl.textContent = titleEl.dataset.defaultTitle;
      }
    };
    ['dragenter', 'dragover'].forEach((evt) => {
      zoneEl.addEventListener(evt, (e) => {
        prevent(e);
        zoneEl.dataset.state = 'dragover';
        if (titleEl) titleEl.textContent = 'Drop file to select';
      });
    });
    ['dragleave', 'drop'].forEach((evt) => {
      zoneEl.addEventListener(evt, (e) => {
        prevent(e);
        zoneEl.dataset.state = 'idle';
        restoreTitle();
      });
    });
    zoneEl.addEventListener('drop', (e) => {
      const files = e.dataTransfer && e.dataTransfer.files;
      if (files && files.length > 0) {
        onFileSelected(files[0]);
      }
    });
    inputEl.addEventListener('change', () => {
      if (inputEl.files && inputEl.files.length > 0) {
        onFileSelected(inputEl.files[0]);
      }
    });
  }

  /* Drawers */
  function bindDrawer(toggleBtn, bodyEl) {
    toggleBtn.addEventListener('click', () => {
      const expanded = toggleBtn.getAttribute('aria-expanded') === 'true';
      toggleBtn.setAttribute('aria-expanded', String(!expanded));
      bodyEl.hidden = expanded;
    });
  }

  /* ENCODE VIEW */
  function setEncodeFile(file) {
    showInlineError(el['encode-error'], '');
    if (!file) {
      state.encode.file = null;
      el['encode-file-input'].value = '';
      el['encode-drop-empty'].hidden = false;
      el['encode-file-card'].hidden = true;
      el['encode-submit'].disabled = true;
      return;
    }
    if (file.size > MAX_FILE_BYTES) {
      showInlineError(el['encode-error'], 'File exceeds the 100 MB local server limit.');
      return;
    }
    state.encode.file = file;
    el['encode-file-name'].textContent = file.name;
    el['encode-file-meta'].textContent = `${formatBytes(file.size)} · ${file.type || 'application/octet-stream'}`;
    el['encode-drop-empty'].hidden = true;
    el['encode-file-card'].hidden = false;
    el['encode-submit'].disabled = false;
  }

  function updateOptionsSummary() {
    const plies = el['opt-max-moves-num'].value || '200';
    const fec = el['opt-use-fec'].checked ? `RS-${el['opt-fec-symbols'].value}` : 'No FEC';
    const comp = el['opt-compress'].checked ? 'zlib' : 'Raw';
    const typeOpt = el['opt-file-type'];
    const typeLabel = typeOpt.value === 'auto' ? 'Auto' : typeOpt.options[typeOpt.selectedIndex].text;
    el['encode-options-summary'].textContent = `${plies} plies · ${fec} · ${comp} · ${typeLabel}`;
    el['opt-fec-symbols'].disabled = !el['opt-use-fec'].checked;
  }

  function renderPacketLayout(result) {
    /* Exact BND2 per-game packet framing:
       [nonce: 1B] [flags: 1B] [game_idx: 3B] [chunk_len: 1B] [data: N B] [CRC32: 4B] [+ RS parity: S B] */
    const fecUsed = Boolean(result.fec_used);
    const rsBytes = fecUsed ? Number(result.fec_symbols || 0) : 0;
    const nonceBytes = 1;
    const headerBytes = 5; // flags (1) + game_idx (3) + chunk_len (1)
    const crcBytes = 4;

    const games = Math.max(1, Number(result.games || 1));
    const containerBytes = Number(result.container_size || result.stored_size || result.size_bytes || 0);
    const avgDataBytes = containerBytes > 0 ? Math.max(0, Math.round(containerBytes / games)) : 0;
    const totalPacketBytes = Math.max(1, nonceBytes + headerBytes + avgDataBytes + crcBytes + rsBytes);

    const segments = [
      { key: 'nonce', label: 'Nonce', bytes: nonceBytes, detail: '1 B opening retry' },
      { key: 'header', label: 'Header', bytes: headerBytes, detail: 'flags 1 B · idx 3 B · len 1 B' },
      { key: 'data', label: 'Data', bytes: avgDataBytes, detail: games > 1 ? `avg ~${avgDataBytes} B / game` : `${avgDataBytes} B payload` },
      { key: 'crc', label: 'CRC32', bytes: crcBytes, detail: '4 B checksum' },
    ];
    if (rsBytes > 0) {
      segments.push({ key: 'rs', label: `RS-${rsBytes}`, bytes: rsBytes, detail: `${rsBytes} B parity` });
    }

    el['packet-total-bytes'].textContent = games > 1
      ? `~${totalPacketBytes} B / game (${formatNumber(games)} games)`
      : `${totalPacketBytes} B packet`;

    el['packet-bar'].innerHTML = '';
    el['packet-legend'].innerHTML = '';

    for (const seg of segments) {
      const pct = seg.bytes > 0 ? Math.max(2, (seg.bytes / totalPacketBytes) * 100) : 0;
      if (seg.bytes > 0) {
        const barSeg = document.createElement('div');
        barSeg.className = `packet-seg packet-seg-${seg.key}`;
        barSeg.style.flexGrow = String(seg.bytes);
        barSeg.style.minWidth = `${Math.min(18, pct)}%`;
        barSeg.title = `${seg.label}: ${seg.bytes} B (${seg.detail})`;
        el['packet-bar'].appendChild(barSeg);
      }

      const legItem = document.createElement('div');
      legItem.className = 'packet-legend-item';
      const swatch = document.createElement('span');
      swatch.className = `packet-swatch packet-seg-${seg.key}`;
      swatch.setAttribute('aria-hidden', 'true');
      const text = document.createElement('span');
      text.className = 'packet-legend-text';
      text.innerHTML = '';
      const strong = document.createElement('strong');
      strong.textContent = seg.label;
      const val = document.createElement('span');
      val.className = 'mono tabular';
      val.textContent = ` ${seg.bytes} B`;
      text.appendChild(strong);
      text.appendChild(val);
      legItem.appendChild(swatch);
      legItem.appendChild(text);
      el['packet-legend'].appendChild(legItem);
    }

    el['packet-bar'].setAttribute(
      'aria-label',
      segments.map((s) => `${s.label} ${s.bytes} bytes`).join(', ')
    );
  }

  function renderEncodeResult(data) {
    state.encode.result = data;
    el['encode-result-empty'].hidden = true;
    el['encode-result-body'].hidden = false;
    el['encode-result-badge'].className = 'badge badge-success';
    el['encode-result-badge'].textContent = 'Encoded';

    el['enc-out-filename'].textContent = data.pgn_filename || 'output.pgn';
    const parts = [];
    if (data.format_label) parts.push(data.format_label);
    if (Number.isFinite(data.size_bytes)) parts.push(`${formatBytes(data.size_bytes)} original`);
    if (data.media_summary) parts.push(data.media_summary);
    el['enc-out-summary'].textContent = parts.join(' · ');

    el['enc-download-btn'].href = `/api/download/${encodeURIComponent(data.job_id)}`;
    el['enc-download-btn'].setAttribute('download', data.pgn_filename || 'output.pgn');

    el['enc-stat-games'].textContent = formatNumber(data.games);
    el['enc-stat-plies'].textContent = formatNumber(data.plies);
    el['enc-stat-pgn-size'].textContent = formatBytes(data.pgn_size);

    if (data.compressed && data.size_bytes > 0 && data.container_size > 0) {
      const ratio = ((1 - data.container_size / data.size_bytes) * 100);
      el['enc-stat-compression'].textContent = ratio >= 0
        ? `zlib (−${ratio.toFixed(1)}%)`
        : 'zlib applied';
    } else if (data.compressed) {
      el['enc-stat-compression'].textContent = 'zlib';
    } else {
      el['enc-stat-compression'].textContent = 'None';
    }

    el['enc-stat-fec'].textContent = data.fec_used
      ? `RS-${data.fec_symbols || 16}`
      : 'Off';
    el['enc-stat-nonces'].textContent = formatNumber(data.non_zero_nonces || 0);

    el['enc-sha256'].textContent = data.sha256 || '—';
    el['enc-pgn-preview'].textContent = data.pgn_preview || '';

    renderPacketLayout(data);
  }

  async function handleEncodeSubmit() {
    if (!state.encode.file || state.encode.busy) return;
    state.encode.busy = true;
    showInlineError(el['encode-error'], '');
    setBusy(el['encode-submit'], null, el['encode-submit-label'], true, 'Encoding...', 'Encode to PGN');
    el['encode-result-badge'].className = 'badge badge-neutral';
    el['encode-result-badge'].textContent = 'Encoding';

    try {
      const contentBase64 = await readFileAsBase64(state.encode.file);
      const maxMoves = Math.min(400, Math.max(60, parseInt(el['opt-max-moves-num'].value, 10) || 200));
      const payload = {
        filename: state.encode.file.name,
        content_base64: contentBase64,
        max_moves: maxMoves,
        use_fec: el['opt-use-fec'].checked,
        fec_symbols: parseInt(el['opt-fec-symbols'].value, 10) || 16,
        compress: el['opt-compress'].checked,
        file_type: el['opt-file-type'].value,
      };
      const data = await apiJson('/api/encode', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      renderEncodeResult(data);
      showToast(`Encoded into ${formatNumber(data.games)} ${data.games === 1 ? 'game' : 'games'}`);
    } catch (err) {
      showInlineError(el['encode-error'], err.message || 'Encoding failed.');
      el['encode-result-badge'].className = 'badge badge-error';
      el['encode-result-badge'].textContent = 'Error';
    } finally {
      state.encode.busy = false;
      setBusy(el['encode-submit'], null, el['encode-submit-label'], false, 'Encoding...', 'Encode to PGN');
      el['encode-submit'].disabled = !state.encode.file;
    }
  }

  function bindEncodeView() {
    bindDropzone(el['encode-dropzone'], el['encode-file-input'], setEncodeFile);
    el['encode-file-clear'].addEventListener('click', () => setEncodeFile(null));
    bindDrawer(el['encode-options-toggle'], el['encode-options-body']);

    el['opt-max-moves'].addEventListener('input', () => {
      el['opt-max-moves-num'].value = el['opt-max-moves'].value;
      updateOptionsSummary();
    });
    el['opt-max-moves-num'].addEventListener('input', () => {
      const val = parseInt(el['opt-max-moves-num'].value, 10);
      if (Number.isFinite(val)) {
        el['opt-max-moves'].value = String(Math.min(400, Math.max(60, val)));
      }
      updateOptionsSummary();
    });
    el['opt-use-fec'].addEventListener('change', updateOptionsSummary);
    el['opt-fec-symbols'].addEventListener('change', updateOptionsSummary);
    el['opt-compress'].addEventListener('change', updateOptionsSummary);
    el['opt-file-type'].addEventListener('change', updateOptionsSummary);

    el['encode-submit'].addEventListener('click', handleEncodeSubmit);
    el['enc-copy-sha'].addEventListener('click', () => {
      if (state.encode.result) copyText(state.encode.result.sha256, 'SHA-256 digest copied', el['enc-copy-sha']);
    });
    el['enc-copy-pgn'].addEventListener('click', () => {
      if (state.encode.result) copyText(state.encode.result.pgn_preview, 'PGN preview copied', el['enc-copy-pgn']);
    });
    el['enc-inspect-btn'].addEventListener('click', () => {
      if (!state.encode.result) return;
      loadJobIntoInspector(
        state.encode.result.job_id,
        state.encode.result.games,
        state.encode.result.game_summaries || [],
        state.encode.result.pgn_filename || 'Encoded PGN'
      );
      activateTab('inspector');
    });
  }

  /* DECODE VIEW */
  function refreshDecodeSubmitState() {
    const hasFile = Boolean(state.decode.file);
    const hasText = el['decode-pgn-textarea'].value.trim().length > 0;
    el['decode-submit'].disabled = state.decode.busy || (!hasFile && !hasText);
    el['decode-paste-summary'].textContent = hasText ? 'Text entered' : 'Optional';
  }

  function setDecodeFile(file) {
    showInlineError(el['decode-error'], '');
    if (!file) {
      state.decode.file = null;
      el['decode-file-input'].value = '';
      el['decode-drop-empty'].hidden = false;
      el['decode-file-card'].hidden = true;
      refreshDecodeSubmitState();
      return;
    }
    if (file.size > MAX_FILE_BYTES) {
      showInlineError(el['decode-error'], 'File exceeds the 100 MB local server limit.');
      return;
    }
    state.decode.file = file;
    el['decode-file-name'].textContent = file.name;
    el['decode-file-meta'].textContent = `${formatBytes(file.size)} · ${file.name.toLowerCase().endsWith('.bin') ? 'Container' : 'PGN'}`;
    el['decode-drop-empty'].hidden = true;
    el['decode-file-card'].hidden = false;
    refreshDecodeSubmitState();
  }

  function renderDecodeResult(data) {
    state.decode.result = data;
    el['decode-result-empty'].hidden = true;
    el['decode-result-body'].hidden = false;

    const missingCount = Array.isArray(data.missing_indices) ? data.missing_indices.length : 0;
    const errorCount = Number(data.error_games || 0);
    const repairedBytes = Number(data.corrected_bytes || 0);

    // Verification banner & badge
    const banner = el['dec-verify-banner'];
    if (data.sha256_ok === true && errorCount === 0 && missingCount === 0) {
      el['decode-result-badge'].className = 'badge badge-success';
      el['decode-result-badge'].textContent = 'SHA-256 verified';
      banner.className = 'inline-alert inline-alert-success';
      banner.textContent = repairedBytes > 0
        ? `SHA-256 verified. Reed-Solomon repaired ${formatNumber(repairedBytes)} ${repairedBytes === 1 ? 'byte' : 'bytes'} cleanly.`
        : 'SHA-256 verified. Restored bytes match the embedded digest bit-for-bit.';
    } else if (data.warning) {
      el['decode-result-badge'].className = data.sha256_ok ? 'badge badge-amber' : 'badge badge-error';
      el['decode-result-badge'].textContent = data.sha256_ok ? 'Verified with warnings' : 'Verification warning';
      banner.className = data.sha256_ok ? 'inline-alert inline-alert-amber' : 'inline-alert inline-alert-error';
      banner.textContent = data.warning;
    } else if (data.sha256_ok === false) {
      el['decode-result-badge'].className = 'badge badge-error';
      el['decode-result-badge'].textContent = 'Digest mismatch';
      banner.className = 'inline-alert inline-alert-error';
      banner.textContent = 'Restored bytes did not match the embedded SHA-256 digest.';
    } else {
      el['decode-result-badge'].className = 'badge badge-amber';
      el['decode-result-badge'].textContent = 'Decoded';
      banner.className = 'inline-alert inline-alert-amber';
      banner.textContent = 'Container decoded. No SHA-256 digest was present to verify.';
    }

    el['dec-out-filename'].textContent = data.restored_name || 'restored.bin';
    const metaParts = [];
    if (data.format_label) metaParts.push(data.format_label);
    if (Number.isFinite(data.restored_size)) metaParts.push(formatBytes(data.restored_size));
    el['dec-out-summary'].textContent = metaParts.join(' · ');

    el['dec-download-btn'].href = `/api/download/${encodeURIComponent(data.job_id)}`;
    el['dec-download-btn'].setAttribute('download', data.restored_name || 'restored.bin');

    const totalGames = Number(data.total_games || 0);
    el['dec-inspect-btn'].hidden = totalGames <= 0;

    el['dec-stat-ok'].textContent = formatNumber(data.ok_games || 0);
    el['dec-stat-repaired'].textContent = repairedBytes > 0 ? `${formatNumber(repairedBytes)} B` : '0 B';
    el['dec-stat-errors'].textContent = formatNumber(errorCount);
    el['dec-stat-missing'].textContent = formatNumber(missingCount);

    el['dec-format'].textContent = data.format || '—';
    el['dec-size'].textContent = formatBytes(data.restored_size);
    el['dec-media-summary'].textContent = data.media_summary || data.category || '—';
    el['dec-sha256'].textContent = data.sha256 || '—';

    // Inline media preview
    const previewSection = el['dec-preview-section'];
    const previewFrame = el['dec-preview-frame'];
    previewFrame.innerHTML = '';

    const kind = data.preview_kind || 'none';
    if (data.can_preview && kind !== 'none') {
      previewSection.hidden = false;
      el['dec-preview-meta'].textContent = data.restored_name || '';

      const previewUrl = `/api/preview/${encodeURIComponent(data.job_id)}`;
      if (kind === 'image') {
        el['dec-preview-title'].textContent = 'Image preview';
        const img = document.createElement('img');
        img.className = 'preview-image';
        img.src = previewUrl;
        img.alt = `Restored image preview of ${data.restored_name || 'decoded file'}`;
        previewFrame.appendChild(img);
      } else if (kind === 'audio') {
        el['dec-preview-title'].textContent = 'Audio preview';
        const audio = document.createElement('audio');
        audio.className = 'preview-audio';
        audio.controls = true;
        audio.preload = 'metadata';
        audio.src = previewUrl;
        previewFrame.appendChild(audio);
      } else if (kind === 'video') {
        el['dec-preview-title'].textContent = 'Video preview';
        const video = document.createElement('video');
        video.className = 'preview-video';
        video.controls = true;
        video.preload = 'metadata';
        video.src = previewUrl;
        previewFrame.appendChild(video);
      } else if (kind === 'text') {
        el['dec-preview-title'].textContent = 'Text preview';
        const pre = document.createElement('pre');
        pre.className = 'code-preview mono';
        pre.textContent = data.preview_text || '';
        previewFrame.appendChild(pre);
      } else {
        previewSection.hidden = true;
      }
    } else if (kind === 'text' && data.preview_text) {
      previewSection.hidden = false;
      el['dec-preview-title'].textContent = 'Text preview';
      el['dec-preview-meta'].textContent = data.restored_name || '';
      const pre = document.createElement('pre');
      pre.className = 'code-preview mono';
      pre.textContent = data.preview_text;
      previewFrame.appendChild(pre);
    } else if (data.restored_name && !data.can_preview) {
      const ext = (data.restored_ext || '').toLowerCase();
      if (ext === '.svg' || ext === '.html' || ext === '.htm' || ext === '.xml') {
        previewSection.hidden = false;
        el['dec-preview-title'].textContent = 'Preview disabled';
        el['dec-preview-meta'].textContent = data.restored_name;
        const note = document.createElement('p');
        note.className = 'preview-unavailable';
        note.textContent = 'Active markup files are not rendered inline for safety. Use Download restored file to save locally.';
        previewFrame.appendChild(note);
      } else {
        previewSection.hidden = true;
      }
    } else {
      previewSection.hidden = true;
    }
  }

  async function handleDecodeSubmit() {
    if (state.decode.busy) return;
    const pastedText = el['decode-pgn-textarea'].value.trim();
    if (!state.decode.file && !pastedText) return;

    state.decode.busy = true;
    showInlineError(el['decode-error'], '');
    setBusy(el['decode-submit'], null, el['decode-submit-label'], true, 'Decoding...', 'Decode and verify');
    el['decode-result-badge'].className = 'badge badge-neutral';
    el['decode-result-badge'].textContent = 'Decoding';

    try {
      let bodyObj;
      if (state.decode.file) {
        const b64 = await readFileAsBase64(state.decode.file);
        bodyObj = {
          filename: state.decode.file.name,
          content_base64: b64,
        };
      } else {
        bodyObj = {
          filename: 'pasted.pgn',
          pgn_text: pastedText,
        };
      }

      const data = await apiJson('/api/decode', {
        method: 'POST',
        body: JSON.stringify(bodyObj),
      });
      renderDecodeResult(data);
      showToast(data.sha256_ok ? 'File restored and SHA-256 verified' : 'File decoded');
    } catch (err) {
      showInlineError(el['decode-error'], err.message || 'Decoding failed.');
      el['decode-result-badge'].className = 'badge badge-error';
      el['decode-result-badge'].textContent = 'Error';
    } finally {
      state.decode.busy = false;
      setBusy(el['decode-submit'], null, el['decode-submit-label'], false, 'Decoding...', 'Decode and verify');
      refreshDecodeSubmitState();
    }
  }

  function bindDecodeView() {
    bindDropzone(el['decode-dropzone'], el['decode-file-input'], setDecodeFile);
    el['decode-file-clear'].addEventListener('click', () => setDecodeFile(null));
    bindDrawer(el['decode-paste-toggle'], el['decode-paste-body']);
    el['decode-pgn-textarea'].addEventListener('input', refreshDecodeSubmitState);
    el['decode-submit'].addEventListener('click', handleDecodeSubmit);

    el['dec-copy-sha'].addEventListener('click', () => {
      if (state.decode.result) copyText(state.decode.result.sha256, 'SHA-256 digest copied', el['dec-copy-sha']);
    });
    el['dec-inspect-btn'].addEventListener('click', () => {
      if (!state.decode.result || !state.decode.result.total_games) return;
      loadJobIntoInspector(
        state.decode.result.job_id,
        state.decode.result.total_games,
        state.decode.result.game_summaries || [],
        state.decode.file ? state.decode.file.name : 'Decoded PGN'
      );
      activateTab('inspector');
    });
  }

  /* BOARD INSPECTOR & SVG CHESSBOARD */
  function parseFenBoard(fen) {
    const placement = String(fen || STARTING_FEN).split(' ')[0];
    const rows = placement.split('/');
    const squares = new Map();
    for (let r = 0; r < 8; r++) {
      const rank = 8 - r;
      const rowStr = rows[r] || '';
      let fileIdx = 0;
      for (const ch of rowStr) {
        if (ch >= '1' && ch <= '8') {
          fileIdx += Number(ch);
        } else {
          const sq = `${String.fromCharCode(97 + fileIdx)}${rank}`;
          squares.set(sq, ch);
          fileIdx += 1;
        }
      }
    }
    return squares;
  }

  function createSvgEl(tag, attrs = {}) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) {
      node.setAttribute(k, String(v));
    }
    return node;
  }

  function renderChessboard(fen, lastMove, flipped) {
    const svg = el['chessboard-svg'];
    if (!svg) return;
    svg.innerHTML = '';

    const pad = 20;
    const sqSize = 49;
    const boardSize = sqSize * 8; // 392; 392 + 20*2 = 432
    const pieces = parseFenBoard(fen);

    const fromSq = lastMove && lastMove.from ? lastMove.from : null;
    const toSq = lastMove && lastMove.to ? lastMove.to : null;
    const isCheck = Boolean(lastMove && lastMove.san && /[+#]$/.test(lastMove.san));
    let checkSq = null;
    if (isCheck) {
      const sideToMove = String(fen || STARTING_FEN).split(' ')[1];
      const kingChar = sideToMove === 'b' ? 'k' : 'K';
      for (const [sq, ch] of pieces.entries()) {
        if (ch === kingChar) {
          checkSq = sq;
          break;
        }
      }
    }

    // Outer frame background
    svg.appendChild(createSvgEl('rect', {
      x: 0, y: 0, width: 432, height: 432, rx: 6, class: 'board-outer',
    }));

    // Board squares
    const squaresGroup = createSvgEl('g', { class: 'board-squares' });
    for (let row = 0; row < 8; row++) {
      for (let col = 0; col < 8; col++) {
        const fileIdx = flipped ? 7 - col : col;
        const rankIdx = flipped ? row : 7 - row;
        const sqName = `${String.fromCharCode(97 + fileIdx)}${rankIdx + 1}`;
        const isLight = (fileIdx + rankIdx) % 2 === 1;
        const x = pad + col * sqSize;
        const y = pad + row * sqSize;

        squaresGroup.appendChild(createSvgEl('rect', {
          x, y, width: sqSize, height: sqSize,
          class: isLight ? 'sq-light' : 'sq-dark',
          'data-square': sqName,
        }));

        if (sqName === fromSq || sqName === toSq) {
          squaresGroup.appendChild(createSvgEl('rect', {
            x, y, width: sqSize, height: sqSize,
            class: sqName === toSq ? 'sq-highlight-to' : 'sq-highlight-from',
          }));
        }

        if (sqName === checkSq) {
          squaresGroup.appendChild(createSvgEl('rect', {
            x, y, width: sqSize, height: sqSize,
            class: 'sq-check',
          }));
        }
      }
    }
    svg.appendChild(squaresGroup);

    // Subtle crisp inner board border
    svg.appendChild(createSvgEl('rect', {
      x: pad, y: pad, width: boardSize, height: boardSize,
      fill: 'none', class: 'board-grid-border', 'stroke-width': 1,
    }));

    // Coordinates a-h & 1-8
    const coordsGroup = createSvgEl('g', { class: 'board-coords' });
    for (let i = 0; i < 8; i++) {
      const fileChar = String.fromCharCode(97 + (flipped ? 7 - i : i));
      const rankChar = String(flipped ? i + 1 : 8 - i);

      const fileLabel = createSvgEl('text', {
        x: pad + i * sqSize + sqSize / 2,
        y: pad + boardSize + 14,
        'text-anchor': 'middle',
        class: 'coord-text',
      });
      fileLabel.textContent = fileChar;
      coordsGroup.appendChild(fileLabel);

      const rankLabel = createSvgEl('text', {
        x: 10,
        y: pad + i * sqSize + sqSize / 2 + 3.5,
        'text-anchor': 'middle',
        class: 'coord-text',
      });
      rankLabel.textContent = rankChar;
      coordsGroup.appendChild(rankLabel);
    }
    svg.appendChild(coordsGroup);

    // Pieces
    const piecesGroup = createSvgEl('g', { class: 'board-pieces' });
    for (let row = 0; row < 8; row++) {
      for (let col = 0; col < 8; col++) {
        const fileIdx = flipped ? 7 - col : col;
        const rankIdx = flipped ? row : 7 - row;
        const sqName = `${String.fromCharCode(97 + fileIdx)}${rankIdx + 1}`;
        const pieceChar = pieces.get(sqName);
        if (!pieceChar) continue;

        const key = pieceChar.toUpperCase();
        const isWhite = pieceChar === key;
        const markup = PIECE_SVG[key];
        if (!markup) continue;

        const x = pad + col * sqSize + 2;
        const y = pad + row * sqSize + 2;
        const scale = (sqSize - 4) / 45;

        const g = createSvgEl('g', {
          transform: `translate(${x.toFixed(2)}, ${y.toFixed(2)}) scale(${scale.toFixed(4)})`,
          class: `chess-piece ${isWhite ? 'piece-w' : 'piece-b'}`,
          'data-piece': pieceChar,
          'data-square': sqName,
        });
        g.innerHTML = markup;
        piecesGroup.appendChild(g);
      }
    }
    svg.appendChild(piecesGroup);

    const lastSan = lastMove ? lastMove.san : null;
    svg.setAttribute(
      'aria-label',
      lastSan
        ? `Chessboard after ply ${state.inspector.plyIndex}: ${lastSan}`
        : 'Chessboard at initial position'
    );
  }

  function buildGamePgn(gameData) {
    if (!gameData) return '';
    const headers = gameData.headers || {};
    const lines = [];
    const seen = new Set();
    for (const tag of SEVEN_TAGS) {
      if (headers[tag] !== undefined) {
        lines.push(`[${tag} "${headers[tag]}"]`);
        seen.add(tag);
      }
    }
    for (const [k, v] of Object.entries(headers)) {
      if (!seen.has(k)) lines.push(`[${k} "${v}"]`);
    }
    const moves = gameData.moves || [];
    const moveParts = [];
    for (let i = 0; i < moves.length; i++) {
      if (i % 2 === 0) moveParts.push(`${Math.floor(i / 2) + 1}.`);
      moveParts.push(moves[i].san);
    }
    if (gameData.result) moveParts.push(gameData.result);
    return `${lines.join('\n')}\n\n${moveParts.join(' ')}`.trim();
  }

  function renderInspectorHeaders(headers) {
    const dl = el['insp-headers-dl'];
    dl.innerHTML = '';
    const entries = SEVEN_TAGS.map((tag) => [tag, (headers && headers[tag]) || '—']);
    for (const [k, v] of entries) {
      const wrap = document.createElement('div');
      wrap.className = 'header-dl-row';
      const dt = document.createElement('dt');
      dt.textContent = k;
      const dd = document.createElement('dd');
      dd.className = k === 'Date' || k === 'Round' || k === 'Result' ? 'mono tabular' : 'mono';
      dd.textContent = v;
      wrap.appendChild(dt);
      wrap.appendChild(dd);
      dl.appendChild(wrap);
    }
  }

  function renderMoveList(moves) {
    const tbody = el['move-list-body'];
    tbody.innerHTML = '';
    if (!moves || moves.length === 0) {
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      td.colSpan = 3;
      td.className = 'move-empty';
      td.textContent = 'No moves in this game.';
      tr.appendChild(td);
      tbody.appendChild(tr);
      return;
    }

    for (let i = 0; i < moves.length; i += 2) {
      const moveNum = Math.floor(i / 2) + 1;
      const whiteMove = moves[i];
      const blackMove = moves[i + 1];
      const tr = document.createElement('tr');

      const th = document.createElement('th');
      th.scope = 'row';
      th.className = 'move-num mono tabular';
      th.textContent = `${moveNum}.`;
      tr.appendChild(th);

      const tdW = document.createElement('td');
      const btnW = document.createElement('button');
      btnW.type = 'button';
      btnW.className = 'move-btn mono';
      btnW.dataset.ply = String(i + 1);
      btnW.textContent = whiteMove.san;
      btnW.addEventListener('click', () => {
        stopPlayback();
        setPly(i + 1);
      });
      tdW.appendChild(btnW);
      tr.appendChild(tdW);

      const tdB = document.createElement('td');
      if (blackMove) {
        const btnB = document.createElement('button');
        btnB.type = 'button';
        btnB.className = 'move-btn mono';
        btnB.dataset.ply = String(i + 2);
        btnB.textContent = blackMove.san;
        btnB.addEventListener('click', () => {
          stopPlayback();
          setPly(i + 2);
        });
        tdB.appendChild(btnB);
      }
      tr.appendChild(tdB);
      tbody.appendChild(tr);
    }
  }

  function updateMoveHighlight() {
    const ply = state.inspector.plyIndex;
    const buttons = el['move-list-body'].querySelectorAll('.move-btn');
    let activeBtn = null;
    buttons.forEach((btn) => {
      const isCurrent = Number(btn.dataset.ply) === ply;
      btn.classList.toggle('is-active', isCurrent);
      btn.setAttribute('aria-current', isCurrent ? 'step' : 'false');
      if (isCurrent) activeBtn = btn;
    });
    if (activeBtn && el['move-list-scroll']) {
      const container = el['move-list-scroll'];
      const top = activeBtn.offsetTop - container.clientHeight / 2 + activeBtn.offsetHeight / 2;
      if (activeBtn.offsetTop < container.scrollTop || activeBtn.offsetTop + activeBtn.offsetHeight > container.scrollTop + container.clientHeight) {
        container.scrollTo({ top: Math.max(0, top), behavior: 'auto' });
      }
    }
  }

  function setPly(index) {
    const game = state.inspector.gameData;
    const moves = (game && game.moves) || [];
    const maxPly = moves.length;
    const clamped = Math.min(maxPly, Math.max(0, index));
    state.inspector.plyIndex = clamped;

    const initialFen = (game && game.initial_fen) || STARTING_FEN;
    const currentMove = clamped > 0 ? moves[clamped - 1] : null;
    const fen = currentMove ? currentMove.fen : initialFen;

    renderChessboard(fen, currentMove, state.inspector.flipped);

    el['ply-scrubber'].max = String(maxPly);
    el['ply-scrubber'].value = String(clamped);
    el['board-ply-counter'].textContent = currentMove
      ? `Ply ${clamped} / ${maxPly}`
      : `Start · 0 / ${maxPly}`;

    const turnParts = fen.split(' ');
    const sideToMove = turnParts[1] === 'b' ? 'Black to move' : 'White to move';
    el['board-turn-indicator'].textContent = clamped === maxPly && game && game.result && game.result !== '*'
      ? `Result ${game.result}`
      : sideToMove;

    if (currentMove) {
      const moveNum = Math.ceil(clamped / 2);
      const prefix = currentMove.color === 'b' ? `${moveNum}...` : `${moveNum}.`;
      el['insp-last-move-info'].textContent = `${prefix} ${currentMove.san}`;
    } else {
      el['insp-last-move-info'].textContent = 'Initial position';
    }

    el['btn-ply-first'].disabled = clamped <= 0;
    el['btn-ply-prev'].disabled = clamped <= 0;
    el['btn-ply-next'].disabled = clamped >= maxPly;
    el['btn-ply-last'].disabled = clamped >= maxPly;

    updateMoveHighlight();
  }

  function stopPlayback() {
    if (state.inspector.playTimer) {
      clearInterval(state.inspector.playTimer);
      state.inspector.playTimer = null;
    }
    state.inspector.playing = false;
    el['btn-ply-play'].setAttribute('aria-pressed', 'false');
    el['btn-ply-play'].setAttribute('aria-label', 'Play moves (Space)');
    el['btn-ply-play'].querySelector('.icon-play').hidden = false;
    el['btn-ply-play'].querySelector('.icon-pause').hidden = true;
    el['insp-last-move-info'].setAttribute('aria-live', 'polite');
  }

  function togglePlayback() {
    const game = state.inspector.gameData;
    const moves = (game && game.moves) || [];
    if (!moves.length) return;

    if (state.inspector.playing) {
      stopPlayback();
      return;
    }
    if (state.inspector.plyIndex >= moves.length) {
      setPly(0);
    }
    state.inspector.playing = true;
    el['btn-ply-play'].setAttribute('aria-pressed', 'true');
    el['btn-ply-play'].setAttribute('aria-label', 'Pause moves (Space)');
    el['btn-ply-play'].querySelector('.icon-play').hidden = true;
    el['btn-ply-play'].querySelector('.icon-pause').hidden = false;
    el['insp-last-move-info'].setAttribute('aria-live', 'off');

    state.inspector.playTimer = setInterval(() => {
      if (state.inspector.plyIndex >= moves.length) {
        stopPlayback();
      } else {
        setPly(state.inspector.plyIndex + 1);
      }
    }, PLAY_INTERVAL_MS);
  }

  function populateGameSelector(totalGames, summaries) {
    const select = el['insp-game-select'];
    select.innerHTML = '';
    const count = Math.max(0, Number(totalGames || 0));
    const cap = Math.min(count, 500);
    for (let i = 1; i <= cap; i++) {
      const opt = document.createElement('option');
      opt.value = String(i);
      const summary = summaries && summaries[i - 1];
      const movesCount = summary && Number.isFinite(summary.moves_count) ? ` · ${summary.moves_count} plies` : '';
      const resultStr = summary && summary.result && summary.result !== '*' ? ` · ${summary.result}` : '';
      opt.textContent = `Game ${i} of ${count}${movesCount}${resultStr}`;
      select.appendChild(opt);
    }
    if (count > cap) {
      const opt = document.createElement('option');
      opt.disabled = true;
      opt.textContent = `… ${count - cap} more games`;
      select.appendChild(opt);
    }
  }

  function applyLoadedGame(gameData, gameNum) {
    stopPlayback();
    state.inspector.currentGameNum = gameNum;
    state.inspector.gameData = gameData;
    el['inspector-empty'].hidden = true;
    el['inspector-workspace'].hidden = false;
    el['inspector-top-actions'].hidden = false;

    const total = state.inspector.totalGames || gameData.total_games || 1;
    el['board-game-title'].textContent = `Game ${gameNum} of ${total}`;
    el['insp-game-select'].value = String(gameNum);
    el['btn-game-prev'].disabled = gameNum <= 1;
    el['btn-game-next'].disabled = gameNum >= Math.min(total, 500);

    renderInspectorHeaders(gameData.headers || {});
    renderMoveList(gameData.moves || []);
    setPly(0);
  }

  async function fetchAndShowGame(gameNum) {
    if (state.inspector.mode === 'direct') {
      const direct = state.inspector.directGames[gameNum - 1];
      if (direct) applyLoadedGame(direct, gameNum);
      return;
    }
    if (!state.inspector.jobId) return;
    showInlineError(el['insp-game-error'], '');
    state.inspector.loadingGame = true;
    try {
      const data = await apiJson(`/api/game/${encodeURIComponent(state.inspector.jobId)}/${gameNum}`, {
        method: 'GET',
      });
      applyLoadedGame(data, gameNum);
    } catch (err) {
      showInlineError(el['insp-game-error'], err.message || `Could not load game ${gameNum}.`);
    } finally {
      state.inspector.loadingGame = false;
    }
  }

  async function loadJobIntoInspector(jobId, totalGames, summaries, sourceLabel) {
    state.inspector.mode = 'job';
    state.inspector.jobId = jobId;
    state.inspector.totalGames = Number(totalGames || 0);
    state.inspector.gameSummaries = summaries || [];
    state.inspector.sourceLabel = sourceLabel || '';
    el['insp-source-label'].textContent = sourceLabel || '';

    populateGameSelector(state.inspector.totalGames, state.inspector.gameSummaries);
    await fetchAndShowGame(1);
  }

  async function handleInspectPastedPgn() {
    const pgnText = el['insp-pgn-input'].value.trim();
    showInlineError(el['insp-load-error'], '');
    if (!pgnText) {
      showInlineError(el['insp-load-error'], 'Paste PGN text before loading.');
      return;
    }
    try {
      const data = await apiJson('/api/inspect-pgn', {
        method: 'POST',
        body: JSON.stringify({ pgn_text: pgnText }),
      });

      // Handle either job-backed response (job_id) or inline games array
      if (data.job_id) {
        await loadJobIntoInspector(
          data.job_id,
          data.total_games || data.games_count || (data.games && data.games.length) || 1,
          data.game_summaries || data.games || [],
          'Pasted PGN'
        );
      } else if (Array.isArray(data.games) && data.games.length > 0 && Array.isArray(data.games[0].moves)) {
        state.inspector.mode = 'direct';
        state.inspector.directGames = data.games;
        state.inspector.totalGames = data.games.length;
        state.inspector.sourceLabel = 'Pasted PGN';
        el['insp-source-label'].textContent = 'Pasted PGN';
        populateGameSelector(
          data.games.length,
          data.games.map((g, i) => ({
            index: i + 1,
            moves_count: (g.moves || []).length,
            result: g.result || '*',
          }))
        );
        applyLoadedGame(data.games[0], 1);
      } else {
        // Fallback: route pasted PGN through /api/decode only if it has GambitFS packet data, else show clear message
        const decodeRes = await apiJson('/api/decode', {
          method: 'POST',
          body: JSON.stringify({ filename: 'inspected.pgn', pgn_text: pgnText }),
        });
        if (decodeRes.total_games > 0) {
          await loadJobIntoInspector(
            decodeRes.job_id,
            decodeRes.total_games,
            decodeRes.game_summaries || [],
            'Pasted PGN'
          );
        } else {
          throw new Error('No playable chess games found in the pasted PGN.');
        }
      }
    } catch (err) {
      showInlineError(el['insp-load-error'], err.message || 'Could not parse the pasted PGN.');
    }
  }

  function bindInspectorView() {
    el['insp-load-pgn-btn'].addEventListener('click', handleInspectPastedPgn);
    el['insp-paste-new-btn'].addEventListener('click', () => {
      stopPlayback();
      el['inspector-workspace'].hidden = true;
      el['inspector-empty'].hidden = false;
      el['inspector-top-actions'].hidden = true;
      el['insp-pgn-input'].focus();
    });

    el['btn-ply-first'].addEventListener('click', () => { stopPlayback(); setPly(0); });
    el['btn-ply-prev'].addEventListener('click', () => { stopPlayback(); setPly(state.inspector.plyIndex - 1); });
    el['btn-ply-play'].addEventListener('click', togglePlayback);
    el['btn-ply-next'].addEventListener('click', () => { stopPlayback(); setPly(state.inspector.plyIndex + 1); });
    el['btn-ply-last'].addEventListener('click', () => {
      stopPlayback();
      const moves = (state.inspector.gameData && state.inspector.gameData.moves) || [];
      setPly(moves.length);
    });

    el['ply-scrubber'].addEventListener('input', () => {
      stopPlayback();
      setPly(parseInt(el['ply-scrubber'].value, 10) || 0);
    });

    el['btn-board-flip'].addEventListener('click', () => {
      state.inspector.flipped = !state.inspector.flipped;
      el['btn-board-flip'].setAttribute('aria-pressed', String(state.inspector.flipped));
      setPly(state.inspector.plyIndex);
    });

    el['insp-game-select'].addEventListener('change', () => {
      const n = parseInt(el['insp-game-select'].value, 10);
      if (Number.isFinite(n)) fetchAndShowGame(n);
    });
    el['btn-game-prev'].addEventListener('click', () => {
      if (state.inspector.currentGameNum > 1) fetchAndShowGame(state.inspector.currentGameNum - 1);
    });
    el['btn-game-next'].addEventListener('click', () => {
      const max = Math.min(state.inspector.totalGames, 500);
      if (state.inspector.currentGameNum < max) fetchAndShowGame(state.inspector.currentGameNum + 1);
    });

    el['insp-copy-pgn'].addEventListener('click', () => {
      copyText(buildGamePgn(state.inspector.gameData), 'Game PGN copied', el['insp-copy-pgn']);
    });

    // Keyboard shortcuts active when Board inspector tab is visible & not typing in an input
    document.addEventListener('keydown', (e) => {
      if (state.activeTab !== 'inspector' || !state.inspector.gameData) return;
      const tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : '';
      if (tag === 'input' || tag === 'textarea' || tag === 'select' || (e.target && e.target.isContentEditable)) {
        return;
      }
      if (e.target && e.target.getAttribute && e.target.getAttribute('role') === 'tab') {
        return;
      }
      const moves = state.inspector.gameData.moves || [];
      if (e.key === 'ArrowLeft') {
        e.preventDefault();
        stopPlayback();
        setPly(state.inspector.plyIndex - 1);
      } else if (e.key === 'ArrowRight') {
        e.preventDefault();
        stopPlayback();
        setPly(state.inspector.plyIndex + 1);
      } else if (e.key === 'Home') {
        e.preventDefault();
        stopPlayback();
        setPly(0);
      } else if (e.key === 'End') {
        e.preventDefault();
        stopPlayback();
        setPly(moves.length);
      } else if (e.key === ' ') {
        e.preventDefault();
        togglePlayback();
      }
    });
  }

  /* Init */
  function init() {
    cacheElements();
    bindTabs();
    bindEncodeView();
    bindDecodeView();
    bindInspectorView();
    updateOptionsSummary();
    renderChessboard(STARTING_FEN, null, false);
    checkHealth();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
