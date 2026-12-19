(() => {
  if (globalThis.__bmeVideoOverlayLoaded) return;
  globalThis.__bmeVideoOverlayLoaded = true;

  const observedRoots = new WeakSet();
  const registeredVideos = new WeakSet();
  let activeVideo = null;
  let hideTimer = 0;
  let positionFrame = 0;
  let userPosition = null;
  let dismissed = false;
  let overlayEnabled = true;

  try {
    if (typeof chrome !== 'undefined' && chrome.storage && chrome.storage.local) {
      chrome.storage.local.get({ enableVideoOverlay: true }, (items) => {
        overlayEnabled = items.enableVideoOverlay !== false;
        if (!overlayEnabled) hideOverlay();
      });

      chrome.storage.onChanged.addListener((changes, area) => {
        if (area === 'local' && changes.enableVideoOverlay) {
          overlayEnabled = changes.enableVideoOverlay.newValue !== false;
          if (!overlayEnabled) {
            closeCapsule();
            hideOverlay();
          } else if (activeVideo) {
            dismissed = false;
            activate(activeVideo);
          }
        }
      });
    }
  } catch {}
  let dragState = null;
  let cachedMedia = null;
  let isFetching = false;
  let activeTab = 'subtitles';
  const OVERLAY_VISIBLE_LIMIT = 8;
  const expandedOverlayTabs = new Set();
  let activeSubLang = 'ALL';
  let activeDirectFilter = 'ALL';
  let isCapsuleOpen = false;
  let capsuleGraceTimer = 0;
  const subtitleLanguageCache = new Map();

  let activeStreamRecorder = null;
  let streamRecordChunks = [];
  let streamRecordTimer = null;
  let streamRecordSeconds = 0;
  let streamRecordBytes = 0;

  function getDirectMediaFormat(item) {
    const url = (item && item.url) ? item.url : item || '';
    const ext = getMediaExtension(url).toUpperCase();
    if (ext && ext !== 'UNKNOWN') return ext;
    const type = String((item && item.type) || '').toLowerCase();
    if (type.includes('audio')) return 'AUDIO';
    return 'MP4';
  }

  function getMediaCleanName(url) {
    try {
      const u = new URL(url);
      const parts = u.pathname.split('/').filter(Boolean);
      const last = parts.pop() || '';
      const decoded = decodeURIComponent(last);
      if (decoded && /\.[a-z0-9]{2,5}$/i.test(decoded)) {
        return decoded;
      }
      if (decoded.length > 2) return decoded;
      return u.hostname;
    } catch {
      return url || 'Direct Media File';
    }
  }

  function detectQualityFromUrl(url) {
    if (!url) return '';
    const match = String(url).match(/\b(2160p|4k|1440p|2k|1080p|720p|480p|360p|240p)\b/i);
    if (match) return match[1].toLowerCase();
    const resMatch = String(url).match(/\b(?:video[_-]?)?(\d{3,4})[x_](\d{3,4})\b/i);
    if (resMatch) {
      const h = Math.min(parseInt(resMatch[1]), parseInt(resMatch[2]));
      if (h >= 2100) return '2160p';
      if (h >= 1400) return '1440p';
      if (h >= 1000) return '1080p';
      if (h >= 700) return '720p';
      if (h >= 450) return '480p';
      if (h >= 350) return '360p';
    }
    return '';
  }

  const VIDEO_MEDIA_EXTENSIONS = new Set([
    '3g2', '3gp', 'avi', 'f4v', 'flv', 'm4v', 'mkv', 'mov', 'mp4',
    'mpeg', 'mpg', 'ogm', 'ogv', 'webm', 'wmv'
  ]);
  const AUDIO_MEDIA_EXTENSIONS = new Set([
    'aac', 'ac3', 'aiff', 'alac', 'amr', 'ape', 'eac3', 'flac', 'm4a',
    'm4b', 'mka', 'mp3', 'oga', 'ogg', 'opus', 'wav', 'wma'
  ]);
  const SUBTITLE_MEDIA_EXTENSIONS = new Set([
    'ass', 'dfxp', 'lrc', 'smi', 'srt', 'ssa', 'ttml', 'vtt', 'webvtt'
  ]);

  function getLanguageCode(lang) {
    const raw = String(lang || '').toLowerCase().trim();
    const normalized = raw.replace(/\s*\(detected\)/i, '').trim();
    if (normalized.includes('arab') || normalized === 'ar' || normalized.startsWith('ar-')) return 'AR';
    if (normalized.includes('english') || normalized === 'en' || normalized.startsWith('en-')) return 'EN';
    if (normalized.includes('chinese') || normalized === 'zh' || normalized.startsWith('zh-')) return 'ZH';
    if (normalized.includes('french') || normalized === 'fr' || normalized.startsWith('fr-')) return 'FR';
    if (normalized.includes('german') || normalized.includes('deutsch') || normalized === 'de' || normalized.startsWith('de-')) return 'DE';
    if (normalized.includes('spanish') || normalized.includes('español') || normalized === 'es' || normalized.startsWith('es-')) return 'ES';
    if (normalized.includes('turkish') || normalized === 'tr' || normalized.startsWith('tr-')) return 'TR';
    if (normalized.includes('italian') || normalized === 'it' || normalized.startsWith('it-')) return 'IT';
    if (normalized.includes('portuguese') || normalized === 'pt' || normalized.startsWith('pt-')) return 'PT';
    if (normalized.includes('russian') || normalized === 'ru' || normalized.startsWith('ru-')) return 'RU';
    if (normalized.includes('korean') || normalized === 'ko' || normalized.startsWith('ko-')) return 'KO';
    if (normalized.includes('japanese') || normalized === 'ja' || normalized.startsWith('ja-')) return 'JA';
    if (normalized.includes('ukrain') || normalized === 'uk' || normalized.startsWith('uk-')) return 'UK';
    if (normalized.includes('thai') || normalized === 'th' || normalized.startsWith('th-')) return 'TH';
    if (normalized.includes('hindi') || normalized === 'hi' || normalized.startsWith('hi-')) return 'HI';
    if (normalized.includes('indonesian') || normalized === 'id' || normalized.startsWith('id-')) return 'ID';
    if (normalized.includes('vietnamese') || normalized === 'vi' || normalized.startsWith('vi-')) return 'VI';
    if (normalized.includes('polish') || normalized === 'pl' || normalized.startsWith('pl-')) return 'PL';
    if (normalized.includes('dutch') || normalized === 'nl' || normalized.startsWith('nl-')) return 'NL';
    if (normalized.includes('greek') || normalized === 'el' || normalized.startsWith('el-')) return 'EL';
    if (normalized.includes('swedish') || normalized === 'sv' || normalized.startsWith('sv-')) return 'SV';
    if (normalized.includes('romanian') || normalized === 'ro' || normalized.startsWith('ro-')) return 'RO';
    if (normalized.includes('czech') || normalized === 'cs' || normalized.startsWith('cs-')) return 'CS';
    if (normalized.includes('hungarian') || normalized === 'hu' || normalized.startsWith('hu-')) return 'HU';
    if (normalized.includes('danish') || normalized === 'da' || normalized.startsWith('da-')) return 'DA';
    if (normalized.includes('finnish') || normalized === 'fi' || normalized.startsWith('fi-')) return 'FI';
    if (normalized.includes('norwegian') || normalized === 'no' || normalized.startsWith('no-')) return 'NO';
    if (normalized.includes('hebrew') || normalized === 'he' || normalized.startsWith('he-')) return 'HE';
    if (normalized.includes('persian') || normalized.includes('farsi') || normalized === 'fa' || normalized.startsWith('fa-')) return 'FA';
    if (normalized.includes('urdu') || normalized === 'ur' || normalized.startsWith('ur-')) return 'UR';
    if (normalized.includes('bulgarian') || normalized === 'bg' || normalized.startsWith('bg-')) return 'BG';
    if (normalized.includes('croatian') || normalized === 'hr' || normalized.startsWith('hr-')) return 'HR';
    if (normalized.includes('serbian') || normalized === 'sr' || normalized.startsWith('sr-')) return 'SR';
    if (normalized.includes('slovak') || normalized === 'sk' || normalized.startsWith('sk-')) return 'SK';
    if (normalized.includes('slovenian') || normalized === 'sl' || normalized.startsWith('sl-')) return 'SL';
    if (normalized.includes('estonian') || normalized === 'et' || normalized.startsWith('et-')) return 'ET';
    if (normalized.includes('latvian') || normalized === 'lv' || normalized.startsWith('lv-')) return 'LV';
    if (normalized.includes('lithuanian') || normalized === 'lt' || normalized.startsWith('lt-')) return 'LT';
    if (normalized.includes('bengali') || normalized === 'bn' || normalized.startsWith('bn-')) return 'BN';
    if (normalized.includes('khmer') || normalized === 'km' || normalized.startsWith('km-')) return 'KM';
    if (normalized.includes('malay') || normalized === 'ms' || normalized.startsWith('ms-')) return 'MS';
    if (normalized.includes('filipino') || normalized.includes('tagalog') || normalized === 'tl' || normalized.startsWith('tl-')) return 'TL';
    if (normalized.length >= 2 && normalized.length <= 3 && /^[a-z]+$/i.test(normalized)) {
      return normalized.toUpperCase();
    }
    return '🌐';
  }

  function normalizeSubtitleUrlForComparison(rawUrl) {
    if (!rawUrl) return '';
    try {
      const parsed = new URL(String(rawUrl).trim(), window.location.href);
      parsed.hash = '';
      return parsed.href;
    } catch {
      return String(rawUrl).split('#')[0].trim();
    }
  }

  function isSameSubtitleUrl(urlA, urlB) {
    if (!urlA || !urlB) return false;
    if (urlA === urlB) return true;
    const normA = normalizeSubtitleUrlForComparison(urlA);
    const normB = normalizeSubtitleUrlForComparison(urlB);
    if (normA && normB && normA === normB) return true;
    try {
      const parsedA = new URL(normA);
      const parsedB = new URL(normB);
      if (
        parsedA.pathname === parsedB.pathname &&
        parsedA.search === parsedB.search &&
        parsedA.pathname.length > 1
      ) {
        return true;
      }
    } catch {}
    return false;
  }

  const host = document.createElement('div');
  host.setAttribute('data-browser-media-extractor-overlay', '');
  host.style.cssText = 'position:fixed;left:0;top:0;z-index:2147483647;pointer-events:none;visibility:hidden;';
  const shadow = host.attachShadow({ mode: 'closed' });

  const style = document.createElement('style');
  style.textContent = `
    :host {
      all: initial;
      direction: ltr;
      color-scheme: dark;
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
      --night: #0C0B16;
      --midnight: #10111F;
      --deep-navy: #192240;
      --navy: #22364F;
      --storm-blue: #385474;
      --cloud-blue: #6D8BA7;
      --mist-blue: #8BB0CC;
      --ice-blue: #CEDFF3;
      --accent: #3b82f6;
      --accent-hover: #60a5fa;
      --success: #10b981;
      --danger: #ef4444;
      color: var(--ice-blue);
    }

    * {
      box-sizing: border-box;
      user-select: none;
    }

    .overlay-container {
      position: relative;
      width: 48px;
      height: 48px;
      pointer-events: auto;
    }

    /* ===== Main Draggable Bubble ===== */
    .main-bubble {
      width: 48px;
      height: 48px;
      box-sizing: border-box;
      border-radius: 50%;
      border: 1.5px solid rgba(139,176,204,.6);
      color: var(--ice-blue);
      background: linear-gradient(135deg, var(--storm-blue), var(--navy) 48%, var(--deep-navy));
      box-shadow: 0 4px 20px rgba(12,11,22,.85), inset 0 1px 0 rgba(206,223,243,.25);
      cursor: grab;
      display: flex;
      align-items: center;
      justify-content: center;
      position: relative;
      pointer-events: auto;
      touch-action: none;
      transition: transform .2s cubic-bezier(.34,1.56,.64,1), background .2s, border-color .2s, box-shadow .2s;
      z-index: 100;
    }
    .main-bubble:hover {
      transform: scale(1.08);
      background: linear-gradient(135deg, var(--cloud-blue), var(--storm-blue) 48%, var(--navy));
      border-color: rgba(206,223,243,.9);
      box-shadow: 0 6px 24px rgba(12,11,22,.95), 0 0 16px rgba(139,176,204,.5);
    }
    .main-bubble.dragging {
      cursor: grabbing;
      transform: scale(0.95);
    }
    .bubble-icon {
      font-size: 20px;
      line-height: 1;
      pointer-events: none;
    }
    .bubble-badge {
      position: absolute;
      top: -3px;
      right: -3px;
      min-width: 18px;
      height: 18px;
      padding: 0 4px;
      border-radius: 9px;
      background: var(--accent);
      color: #fff;
      font-size: 10px;
      font-weight: 700;
      display: flex;
      align-items: center;
      justify-content: center;
      border: 1.5px solid var(--deep-navy);
      box-shadow: 0 2px 6px rgba(0,0,0,.5);
      pointer-events: none;
    }

    .capsule-hide-btn {
      width: 26px;
      height: 26px;
      border-radius: 6px;
      background: rgba(109, 139, 167, 0.12);
      border: 1px solid rgba(109, 139, 167, 0.3);
      color: var(--cloud-blue);
      font-size: 13px;
      display: flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      transition: all .15s ease;
      padding: 0;
      line-height: 1;
    }
    .capsule-hide-btn:hover {
      background: rgba(239, 68, 68, 0.25);
      border-color: rgba(239, 68, 68, 0.6);
      color: #ef4444;
    }

    /* ===== Smart Floating Capsule ===== */
    .capsule {
      position: absolute;
      width: 445px;
      max-height: 485px;
      background: linear-gradient(145deg, rgba(25, 34, 64, 0.97), rgba(16, 17, 31, 0.98));
      backdrop-filter: blur(18px);
      -webkit-backdrop-filter: blur(18px);
      border: 1px solid rgba(139, 176, 204, 0.45);
      border-radius: 20px;
      box-shadow: 0 12px 38px rgba(12, 11, 22, 0.92), inset 0 1px 0 rgba(206, 223, 243, 0.2);
      display: flex;
      flex-direction: column;
      overflow: hidden;
      opacity: 0;
      visibility: hidden;
      transform: scale(0.92) translateY(6px);
      transition: opacity .24s cubic-bezier(.16, 1, .3, 1), transform .24s cubic-bezier(.16, 1, .3, 1), visibility .24s;
      z-index: 90;
      pointer-events: none;
    }
    .capsule.open {
      opacity: 1;
      visibility: visible;
      transform: scale(1) translateY(0);
      pointer-events: auto;
    }

    /* Docking Positions */
    .capsule.dock-left {
      right: 56px;
      left: auto;
    }
    .capsule.dock-right {
      left: 56px;
      right: auto;
    }
    .capsule.dock-top {
      top: 0;
      bottom: auto;
    }
    .capsule.dock-bottom {
      bottom: 0;
      top: auto;
    }

    /* Capsule Header & Wrapping Category Tabs */
    .capsule-header {
      display: flex;
      flex-direction: column;
      gap: 8px;
      padding: 10px 14px 8px;
      background: rgba(12, 11, 22, 0.55);
      border-bottom: 1px solid rgba(109, 139, 167, 0.25);
    }
    .capsule-header-top {
      display: flex;
      align-items: center;
      justify-content: space-between;
      width: 100%;
    }
    .capsule-brand {
      display: flex;
      align-items: center;
      gap: 6px;
      font-size: 12px;
      font-weight: 700;
      color: var(--ice-blue);
      letter-spacing: 0.3px;
    }
    .capsule-close-btn {
      width: 24px;
      height: 24px;
      min-width: 24px;
      border-radius: 50%;
      border: 1px solid rgba(109, 139, 167, 0.4);
      background: rgba(34, 54, 79, 0.5);
      color: var(--mist-blue);
      font-size: 13px;
      display: flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      transition: all .18s ease;
    }
    .capsule-close-btn:hover {
      color: #ff9494;
      border-color: rgba(255, 148, 148, 0.7);
      background: rgba(239, 68, 68, 0.25);
    }

    .category-tabs {
      display: flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap; /* Guarantees ALL tabs wrap and are ALWAYS visible! */
      width: 100%;
    }
    .cat-tab-btn {
      display: flex;
      align-items: center;
      gap: 5px;
      padding: 4px 9px;
      border-radius: 10px;
      border: 1px solid rgba(109, 139, 167, 0.4);
      background: rgba(34, 54, 79, 0.5);
      color: var(--ice-blue);
      font-size: 11px;
      font-weight: 600;
      cursor: pointer;
      transition: all .18s ease;
      white-space: nowrap;
    }
    .cat-tab-btn:hover {
      background: rgba(56, 84, 116, 0.7);
      border-color: rgba(206, 223, 243, 0.6);
    }
    .cat-tab-btn.active {
      background: linear-gradient(135deg, var(--storm-blue), var(--accent));
      border-color: rgba(206, 223, 243, 0.85);
      color: #fff;
      box-shadow: 0 2px 10px rgba(59, 130, 246, 0.35);
    }
    .cat-badge {
      padding: 1px 5px;
      border-radius: 8px;
      background: rgba(0, 0, 0, 0.3);
      font-size: 9px;
      font-weight: 700;
    }

    /* Subtitle Language Filters (Wrapping with Flags) */
    .sub-filter-row {
      display: flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap; /* WRAP: guarantees all flags wrap and are 100% visible! */
      padding: 8px 14px;
      background: rgba(16, 17, 31, 0.6);
      border-bottom: 1px solid rgba(109, 139, 167, 0.2);
      width: 100%;
    }
    .sub-filter-chip {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 4px 8px;
      border-radius: 8px;
      font-size: 11px;
      font-weight: 600;
      color: var(--mist-blue);
      background: rgba(34, 54, 79, 0.55);
      border: 1px solid rgba(109, 139, 167, 0.35);
      cursor: pointer;
      white-space: nowrap;
      transition: all .16s ease;
    }
    .sub-filter-chip:hover {
      color: var(--ice-blue);
      border-color: var(--cloud-blue);
      background: rgba(56, 84, 116, 0.65);
    }
    .sub-filter-chip.active {
      color: #fff;
      background: linear-gradient(135deg, var(--storm-blue), var(--accent));
      border-color: var(--ice-blue);
      box-shadow: 0 2px 6px rgba(59, 130, 246, 0.35);
    }
    .chip-code {
      font-size: 11px;
      font-weight: 800;
      letter-spacing: 0.5px;
      line-height: 1;
      color: var(--ice-blue);
    }
    .sub-filter-chip.active .chip-code {
      color: #ffffff;
    }
    .chip-count {
      font-size: 10px;
      font-weight: 700;
      opacity: 0.95;
    }

    /* Capsule Content List */
    .capsule-list {
      flex: 1;
      padding: 8px 14px;
      overflow-y: auto;
      max-height: 350px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      scrollbar-width: thin;
      scrollbar-color: var(--cloud-blue) rgba(12, 11, 22, 0.3);
    }
    .capsule-list::-webkit-scrollbar {
      width: 6px;
    }
    .capsule-list::-webkit-scrollbar-thumb {
      background: var(--storm-blue);
      border-radius: 4px;
    }
    .capsule-list::-webkit-scrollbar-thumb:hover {
      background: var(--cloud-blue);
    }

    /* Subtitle Group Header */
    .sub-group-header {
      font-weight: 700;
      color: var(--mist-blue);
      font-size: 12px;
      margin: 8px 2px 2px;
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .sub-group-code {
      font-weight: 800;
      color: var(--ice-blue);
      background: rgba(34, 54, 79, 0.6);
      padding: 1px 5px;
      border-radius: 4px;
      font-size: 10px;
      border: 1px solid rgba(109, 139, 167, 0.3);
      letter-spacing: 0.5px;
    }
    .sub-group-header::after {
      content: '';
      flex: 1;
      height: 1px;
      background: rgba(109, 139, 167, 0.25);
    }

    /* Standard Card (Page URL / Referer / M3U8 / Direct Media / MPD) */
    .capsule-card {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 8px 12px;
      border-radius: 12px;
      background: rgba(34, 54, 79, 0.4);
      border: 1px solid rgba(109, 139, 167, 0.28);
      transition: background .16s ease, border-color .16s ease;
      width: 100%;
    }
    .capsule-card:hover {
      background: rgba(56, 84, 116, 0.5);
      border-color: rgba(206, 223, 243, 0.55);
    }

    .card-left {
      display: flex;
      align-items: center;
      gap: 8px;
      min-width: 0;
      flex: 1;
      cursor: pointer;
    }
    .card-badge {
      padding: 3px 6px;
      border-radius: 6px;
      background: linear-gradient(135deg, var(--storm-blue), var(--deep-navy));
      border: 1px solid rgba(139, 176, 204, 0.5);
      color: var(--ice-blue);
      font-size: 10px;
      font-weight: 700;
      line-height: 1;
      white-space: nowrap;
    }
    .card-badge.gold {
      background: linear-gradient(135deg, #b45309, #78350f);
      border-color: #f59e0b;
      color: #fef3c7;
    }
    .card-info {
      display: flex;
      flex-direction: column;
      min-width: 0;
    }
    .card-title {
      font-size: 11px;
      font-weight: 600;
      color: var(--ice-blue);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .card-sub {
      font-size: 9px;
      color: var(--cloud-blue);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .card-actions {
      display: flex;
      align-items: center;
      gap: 5px;
      flex-shrink: 0;
    }
    .action-btn {
      padding: 5px 9px;
      border-radius: 8px;
      font-size: 10px;
      font-weight: 600;
      cursor: pointer;
      border: 1px solid rgba(109, 139, 167, 0.4);
      background: rgba(34, 54, 79, 0.6);
      color: var(--ice-blue);
      display: flex;
      align-items: center;
      gap: 3px;
      transition: all .16s ease;
    }
    .action-btn:hover {
      background: var(--storm-blue);
      border-color: var(--ice-blue);
      color: #fff;
    }
    .action-btn.send-btn {
      background: linear-gradient(135deg, var(--storm-blue), var(--accent));
      border-color: rgba(206, 223, 243, 0.6);
      color: #fff;
    }
    .action-btn.send-btn:hover {
      background: linear-gradient(135deg, var(--accent), var(--accent-hover));
      box-shadow: 0 2px 8px rgba(59, 130, 246, 0.4);
    }

    /* Subtitle Card (Matching popup.js structure with ample breathing space) */
    .capsule-card.sub-card {
      display: flex;
      flex-direction: column;
      align-items: stretch;
      gap: 7px;
      padding: 10px 12px;
      background: linear-gradient(115deg, rgba(34, 54, 79, 0.55), rgba(25, 34, 64, 0.65));
      border: 1px solid rgba(109, 139, 167, 0.35);
      border-radius: 11px;
      width: 100%;
    }
    .capsule-card.sub-card:hover {
      background: linear-gradient(115deg, rgba(56, 84, 116, 0.65), rgba(34, 54, 79, 0.75));
      border-color: rgba(139, 176, 204, 0.6);
    }
    .sub-card-top {
      display: flex;
      flex-direction: column;
      gap: 5px;
      cursor: pointer;
    }
    .sub-card-badge.active-track {
      color: #4ade80 !important;
      background: rgba(34, 197, 94, 0.22) !important;
      border: 1px solid #22c55e !important;
      box-shadow: 0 0 6px rgba(34, 197, 94, 0.4);
    }
    .sub-card-badge {
      display: inline-flex;
      align-self: flex-start;
      font-size: 11px;
      font-weight: 600;
      padding: 2px 8px;
      border-radius: 5px;
      color: var(--ice-blue);
      background: linear-gradient(112deg, var(--storm-blue), var(--navy) 55%, var(--deep-navy));
      border: 1px solid rgba(139, 176, 204, 0.4);
    }
    .sub-card-url {
      font-size: 11px;
      line-height: 1.45;
      color: var(--ice-blue);
      word-break: break-all;
      opacity: 0.92;
    }
    .sub-card-url:hover {
      color: #fff;
      text-decoration: underline;
    }
    .sub-card-actions {
      display: flex;
      flex-direction: column;
      gap: 5px;
      margin-top: 4px;
    }
    .sub-btn {
      width: 100%;
      padding: 6px 10px;
      border-radius: 6px;
      font-size: 11px;
      font-weight: 600;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 5px;
      border: 1px solid rgba(109, 139, 167, 0.46);
      background: linear-gradient(115deg, var(--storm-blue), var(--navy) 48%, var(--deep-navy));
      color: var(--ice-blue);
      transition: background .18s, border-color .18s, box-shadow .18s;
    }
    .sub-btn:hover:not(:disabled) {
      background: linear-gradient(115deg, var(--cloud-blue), var(--storm-blue) 48%, var(--navy));
      border-color: rgba(206, 223, 243, 0.65);
      color: #fff;
    }
    .sub-btn.srt-btn {
      background: linear-gradient(115deg, #059669, #047857);
      border-color: rgba(167, 243, 208, 0.5);
      color: #fff;
    }
    .sub-btn.srt-btn:hover:not(:disabled) {
      background: linear-gradient(115deg, #10b981, #059669);
      box-shadow: 0 2px 8px rgba(16, 185, 129, 0.35);
    }
    .sub-btn:disabled {
      color: var(--cloud-blue);
      cursor: wait;
      opacity: 0.6;
    }
    .sub-btn.rename-srt-btn {
      background: linear-gradient(115deg, #0d9488, #0f766e);
      border-color: rgba(153, 246, 228, 0.48);
      color: #fff;
    }
    .sub-btn.rename-srt-btn:hover:not(:disabled) {
      background: linear-gradient(115deg, #14b8a6, #0d9488);
      box-shadow: 0 2px 8px rgba(20, 184, 166, 0.35);
    }
    .sub-rename-row {
      display: none;
      align-items: center;
      gap: 5px;
      margin-top: 4px;
      width: 100%;
    }
    .sub-rename-row.open {
      display: flex;
    }
    .sub-rename-input {
      flex: 1;
      min-width: 0;
      padding: 5px 8px;
      border-radius: 6px;
      border: 1px solid rgba(139, 176, 204, 0.55);
      background: rgba(12, 11, 22, 0.78);
      color: var(--ice-blue);
      font-size: 11px;
      outline: none;
    }
    .sub-rename-input:focus {
      border-color: #2dd4bf;
      box-shadow: 0 0 0 1px rgba(45, 212, 191, 0.35);
    }
    .sub-rename-ext {
      font-size: 11px;
      font-weight: 700;
      color: #6ee7b7;
      user-select: none;
    }
    .sub-rename-confirm-btn,
    .sub-rename-cancel-btn {
      padding: 5px 8px;
      border-radius: 6px;
      font-size: 11px;
      font-weight: 600;
      cursor: pointer;
      border: 1px solid rgba(109, 139, 167, 0.46);
      color: #fff;
    }
    .sub-rename-confirm-btn {
      background: linear-gradient(115deg, #059669, #047857);
      border-color: rgba(167, 243, 208, 0.5);
    }
    .sub-rename-confirm-btn:hover:not(:disabled) {
      background: linear-gradient(115deg, #10b981, #059669);
    }
    .sub-rename-cancel-btn {
      background: rgba(34, 54, 79, 0.85);
      color: var(--ice-blue);
    }
    .sub-rename-cancel-btn:hover {
      background: rgba(56, 84, 116, 0.95);
    }

    /* Single Item View (for Page URL / Referer) */
    .single-full-card {
      display: flex;
      flex-direction: column;
      gap: 8px;
      padding: 10px 12px;
      border-radius: 12px;
      background: rgba(34, 54, 79, 0.5);
      border: 1px solid rgba(109, 139, 167, 0.38);
      width: 100%;
    }
    .single-full-url {
      font-size: 12px;
      line-height: 1.5;
      color: var(--ice-blue);
      word-break: break-all;
      cursor: pointer;
    }
    .single-full-url:hover {
      text-decoration: underline;
    }

    .empty-state {
      padding: 24px 12px;
      text-align: center;
      color: var(--cloud-blue);
      font-size: 11px;
    }

    /* Capsule Footer Status */
    .capsule-footer {
      padding: 6px 14px;
      background: rgba(12, 11, 22, 0.5);
      border-top: 1px solid rgba(109, 139, 167, 0.2);
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 10px;
      color: var(--mist-blue);
    }
    .capsule-status {
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
      max-width: 260px;
    }
    .capsule-status.error {
      color: #fca5a5;
    }
    .capsule-status.success {
      color: #6ee7b7;
    }

    /* Status Toast (Floating) */
    .status-toast {
      position: absolute;
      top: 54px;
      left: 50%;
      transform: translateX(-50%);
      white-space: nowrap;
      padding: 6px 13px;
      border: 1px solid rgba(109,139,167,.6);
      border-radius: 15px;
      color: var(--ice-blue);
      background: linear-gradient(125deg, rgba(56,84,116,.96), rgba(25,34,64,.98) 50%, rgba(12,11,22,.99));
      box-shadow: 0 4px 18px rgba(12,11,22,.8);
      font: 600 12px/1.3 Arial, sans-serif;
      pointer-events: none;
      opacity: 0;
      transition: opacity .25s ease;
      z-index: 210;
    }
    .status-toast.show {
      opacity: 1;
    }
    .status-toast.error {
      border-color: rgba(255,123,123,.8);
      color: #ffd8d8;
    }
  `;

  // Root container
  const root = document.createElement('div');
  root.className = 'overlay-container';

  // Draggable Bubble
  const mainBubble = document.createElement('button');
  mainBubble.type = 'button';
  mainBubble.className = 'main-bubble';
  mainBubble.setAttribute('aria-label', 'Media Extractor');

  const bubbleIcon = document.createElement('span');
  bubbleIcon.className = 'bubble-icon';
  bubbleIcon.textContent = '⬇';

  const bubbleBadge = document.createElement('span');
  bubbleBadge.className = 'bubble-badge';
  bubbleBadge.style.display = 'none';

  mainBubble.append(bubbleIcon, bubbleBadge);

  mainBubble.addEventListener('contextmenu', (e) => {
    e.preventDefault();
    e.stopPropagation();
    dismissed = true;
    closeCapsule();
    hideOverlay();
  });

  // Status Toast
  const statusToast = document.createElement('div');
  statusToast.className = 'status-toast';
  statusToast.setAttribute('role', 'status');

  // Capsule Shell
  const capsule = document.createElement('div');
  capsule.className = 'capsule dock-left dock-top';

  const capsuleHeader = document.createElement('div');
  capsuleHeader.className = 'capsule-header';

  const capsuleHeaderTop = document.createElement('div');
  capsuleHeaderTop.className = 'capsule-header-top';

  const capsuleBrand = document.createElement('div');
  capsuleBrand.className = 'capsule-brand';
  capsuleBrand.textContent = 'Browser Media Extractor';

  const capsuleHideBubbleBtn = document.createElement('button');
  capsuleHideBubbleBtn.type = 'button';
  capsuleHideBubbleBtn.className = 'capsule-hide-btn';
  capsuleHideBubbleBtn.textContent = '👁';
  capsuleHideBubbleBtn.title = 'Hide floating bubble on this page';
  capsuleHideBubbleBtn.setAttribute('aria-label', 'Hide floating overlay');
  capsuleHideBubbleBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    dismissed = true;
    closeCapsule();
    hideOverlay();
  });

  const capsuleCloseBtn = document.createElement('button');
  capsuleCloseBtn.type = 'button';
  capsuleCloseBtn.className = 'capsule-close-btn';
  capsuleCloseBtn.textContent = '✕';
  capsuleCloseBtn.title = 'Close Capsule';

  capsuleHeaderTop.append(capsuleBrand, capsuleHideBubbleBtn, capsuleCloseBtn);

  const categoryTabs = document.createElement('div');
  categoryTabs.className = 'category-tabs';

  capsuleHeader.append(capsuleHeaderTop, categoryTabs);

  const subFilterRow = document.createElement('div');
  subFilterRow.className = 'sub-filter-row';
  subFilterRow.style.display = 'none';

  const capsuleList = document.createElement('div');
  capsuleList.className = 'capsule-list';

  const capsuleFooter = document.createElement('div');
  capsuleFooter.className = 'capsule-footer';

  const capsuleStatus = document.createElement('div');
  capsuleStatus.className = 'capsule-status';
  capsuleStatus.textContent = 'Ready';

  const capsuleItemCount = document.createElement('div');
  capsuleItemCount.textContent = '0 items';

  capsuleFooter.append(capsuleStatus, capsuleItemCount);

  capsule.append(capsuleHeader, subFilterRow, capsuleList, capsuleFooter);
  root.append(mainBubble, capsule, statusToast);
  shadow.append(style, root);

  // Communication helper
  function runtimeMessage(message) {
    return new Promise((resolve) => {
      try {
        chrome.runtime.sendMessage(message, (response) => {
          const error = chrome.runtime.lastError;
          resolve(error ? { ok: false, error: error.message } : (response || { ok: false }));
        });
      } catch (error) {
        resolve({ ok: false, error: error?.message || 'Could not connect to the extension.' });
      }
    });
  }

  const NON_MEDIA_PATH_EXTS = new Set([
    'gif', 'png', 'jpg', 'jpeg', 'svg', 'ico', 'webp', 'bmp', 'css', 'js', 'mjs',
    'woff', 'woff2', 'ttf', 'otf', 'eot', 'map', 'htm', 'html'
  ]);

  function extractExtFromPath(pathValue) {
    const clean = String(pathValue || '').split(/[?#]/)[0];
    const disguisedMatch = clean.match(/\.(m3u8|mpd|vtt|webvtt|srt|ass|ssa|ttml|dfxp)\.(?:png|jpg|jpeg|webp|gif|bmp|txt|bin)$/i);
    if (disguisedMatch) {
      return disguisedMatch[1].toLowerCase();
    }
    const match = clean.match(/\.([a-z0-9]{2,8})$/i);
    return match ? match[1].toLowerCase() : '';
  }

  function getMediaExtension(url) {
    try {
      const parsed = new URL(url, document.baseURI);
      const pathLower = parsed.pathname.toLowerCase();
      if (/\/ts$/i.test(pathLower) && parsed.searchParams.has('url')) return 'ts';
      const pathExt = extractExtFromPath(parsed.pathname);
      if (NON_MEDIA_PATH_EXTS.has(pathExt)) return pathExt;
      if (
        VIDEO_MEDIA_EXTENSIONS.has(pathExt)
        || AUDIO_MEDIA_EXTENSIONS.has(pathExt)
        || SUBTITLE_MEDIA_EXTENSIONS.has(pathExt)
        || pathExt === 'm3u8'
        || pathExt === 'mpd'
      ) {
        return pathExt;
      }
      if (/\/w\/index\.php$/i.test(pathLower)) {
        const wikiTitle = parsed.searchParams.get('title') || '';
        const wikiExt = extractExtFromPath(wikiTitle);
        if (SUBTITLE_MEDIA_EXTENSIONS.has(wikiExt)) return wikiExt;
      }
      for (const key of ['url', 'r_file', 'file', 'src', 'manifest', 'stream', 'u', 'link', 'target', 'uri']) {
        const nested = parsed.searchParams.get(key);
        if (!nested) continue;
        let decoded = nested;
        try { decoded = decodeURIComponent(nested); } catch {}
        const nestedExt = extractExtFromPath(decoded);
        if (nestedExt && !NON_MEDIA_PATH_EXTS.has(nestedExt)) return nestedExt;
      }
      if (/\/m3u8$/i.test(pathLower)) return 'm3u8';
      if (/\/mpd$/i.test(pathLower)) return 'mpd';
      const rType = (parsed.searchParams.get('r_type') || '').toLowerCase();
      if (rType.includes('mpegurl')) return 'm3u8';
      if (rType.includes('dash+xml')) return 'mpd';
      if (rType.includes('mp2t')) return 'ts';
      return pathExt;
    } catch {
      return '';
    }
  }

  function isThumbnailSubtitleUrl(url) {
    if (!url) return false;
    const lower = String(url).toLowerCase();
    if (/[?&]vtt=vtt\.vtt(?:[&#]|$)/i.test(lower)) return true;
    if (/\.(?:jpg|jpeg|png|webp|mp4)\?vtt=/i.test(lower)) return true;
    if (/\/(?:thumb(?:nail)?s?_?vtt|sprites?_?vtt|storyboard_?vtt)(?:\/|[?#]|$)/i.test(lower)) return true;
    if (/\/(?:episode[-_])?seek[-_]?previews?(?:\/|[?#]|$)/i.test(lower)) return true;
    if (/(?:[\/_.-]|^)(?:thumb(?:nail)?s?|sprites?|storyboard|preview|seek|timeline|scrub|blurhash)(?:[\/_.-]|\b)[^?#]*\.vtt(?:[?#]|$)/i.test(lower)) {
      return true;
    }
    return false;
  }

  function isSpriteVttContent(content) {
    if (!content || typeof content !== 'string') return false;
    return /\.(?:jpg|jpeg|png|webp)(?:#xywh=\d+,\d+,\d+,\d+|\?[^\s]*#xywh=)/i.test(content.slice(0, 4000));
  }

  function isExcludedMediaOrSegmentUrl(url) {
    if (!url) return true;
    const lower = String(url).toLowerCase();
    if (lower.includes('/console/') || lower.includes('subtitle_select') || isThumbnailSubtitleUrl(url)) return true;
    if (/\/\d{2,4}x\d{2,4}_\d+x\d+\/[^?#]*\.m3u8(?:[?#]|$)/i.test(lower)) return true;
    if (/(?:[\/_.-]|^)(?:sprites?|thumb(?:nail)?s?|storyboard|scrub|trickplay)[\/_.-][^?#]*\.m3u8(?:[?#]|$)/i.test(lower)) return true;
    if (/(?:[\/_.-])(?:vtt|subtitles?|captions?|cc)[\/_.-][a-z0-9_-]*\.m3u8(?:[?#]|$)/i.test(lower)) return true;
    try {
      const parsed = new URL(url, document.baseURI);
      const pathLower = parsed.pathname.toLowerCase();
      if (/\/ts$/i.test(pathLower) && parsed.searchParams.has('url')) return true;
      if (/^\/f\/[a-z0-9_-]{12,}\/[a-z0-9_-]{10,}$/i.test(pathLower)) return true;
      if (/\/proxy\/dash\/s\/[^/]+\/[^/]+\/\d+\/(?:video|audio)\/\d+\/\d+(?:[?#]|$)/i.test(pathLower)) return true;
      if (/\/(?:\d+x\/)?segment\d+(?:[?#]|$)/i.test(pathLower)) return true;
      const rawPathExt = extractExtFromPath(pathLower);
      if (NON_MEDIA_PATH_EXTS.has(rawPathExt)) return true;
      if (/\.(?:ts|m4s|m4f|cmfa|cmfv|m2ts)\.(?:jpg|jpeg|png|webp|gif|bmp|bin|txt)$/i.test(pathLower)) return true;
      if (/(?:^|[\/_-])(?:init|is)(?:[_-][a-z0-9]+)*\.(?:mp4|m4s|m4f|webm|jpg|png)(?:[?#]|$)/i.test(pathLower)) return true;
      if (/\/range\/prot\/|\/seg\/[^/]+\/(?:init|chunk)-stream/i.test(pathLower)) return true;
      if (/(?:[\/_-]|^)seg(?:ment)?[_-]?\d+(?:[_-][a-z0-9]+)*\.(?:mp4|m4s|m4f|ts|webm|jpg|png|webp)(?:[?#]|$)/i.test(pathLower)) return true;
      if (/_seg\.mp4$|\.faa\.rec\.mp4$/i.test(pathLower)) return true;
      if (/[?&](?:range|bytes|r_range|bytestart|byteend)=\d+-\d+/i.test(parsed.search)) {
        const ext = getMediaExtension(url);
        if (ext !== 'm3u8' && ext !== 'mpd') return true;
      }
      const rFile = (parsed.searchParams.get('r_file') || '').toLowerCase();
      if (rFile && /\.(?:ts|m4s|m4f|cmfa|cmfv|m2ts)$/i.test(rFile)) return true;
      const nestedUrl = (parsed.searchParams.get('url') || '').toLowerCase();
      if (nestedUrl) {
        let decodedNested = nestedUrl;
        try { decodedNested = decodeURIComponent(nestedUrl).toLowerCase(); } catch {}
        const cleanNested = decodedNested.split(/[?#]/)[0];
        if (/\.(?:ts|m4s|m4f|cmfa|cmfv|m2ts)(?:\.(?:png|jpg|jpeg|webp|gif|bmp|bin|txt))?$/i.test(cleanNested)) return true;
        if (/(?:^|[\/_-])(?:init|is|seg|segment|chunk)(?:[_-][a-z0-9]+)*\.(?:mp4|m4s|m4f)(?:\.(?:png|jpg|jpeg|webp))?$/i.test(cleanNested)) return true;
        if (!/\.(?:m3u8|mpd|vtt|webvtt|srt|ass|ssa|ttml|dfxp)\.(?:png|jpg|jpeg|webp)$/i.test(cleanNested) && /\.(?:jpg|jpeg|png|webp)$/i.test(cleanNested)) {
          return true;
        }
      }
    } catch {}
    if (/\.(?:m4s|m4f|cmfa|cmfv|m2ts|ts)(?:[?#]|$)/i.test(lower)) return true;
    return false;
  }

  function safeHttpUrl(value) {
    if (typeof value !== 'string') return '';
    try {
      const url = new URL(value, window.location.href);
      return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : '';
    } catch {
      return '';
    }
  }

  function sanitizeCandidateTitle(raw) {
    const cleaned = String(raw || '').replace(/^\(\d+\)\s*(?:new\s+messages?!\s*)?/i, '').trim();
    if (/^(?:new\s+messages?!|tt\d{6,10})$/i.test(cleaned)) return '';
    return cleaned;
  }

  function getPageMetadata(video) {
    const mergedMeta = cachedMedia?.pageMetadata || {};
    const dataSigEl = document.querySelector('[data-sig]');
    const dataSigTitle = dataSigEl
      ? (dataSigEl.getAttribute('data-sig') || '').split('|').map((s) => s.trim()).filter(Boolean).join(' - ')
      : '';
    const domTitle = sanitizeCandidateTitle(document.querySelector('.ep-float-playing, .cz-ftitle, h1')?.textContent?.trim())
      || sanitizeCandidateTitle(dataSigTitle)
      || sanitizeCandidateTitle(document.querySelector('meta[property="og:title"]')?.content?.trim())
      || sanitizeCandidateTitle(document.title?.trim())
      || '';
    const isGenericDomTitle = !domTitle || /^(?:player|arrowtv player|video player|embed|watch|tt\d{6,10})$/i.test(domTitle);
    const cleanMergedTitle = sanitizeCandidateTitle(mergedMeta.title);
    const title = (!isGenericDomTitle ? domTitle : (cleanMergedTitle || domTitle)) || cleanMergedTitle || '';
    const liveDuration = Number.isFinite(video?.duration) && video.duration > 0
      ? String(Math.round(video.duration))
      : '';
    const duration = liveDuration || mergedMeta.duration || '';
    const thumbnail = safeHttpUrl(
      video?.poster
      || mergedMeta.thumbnail
      || document.querySelector('meta[property="og:image"]')?.content
      || ''
    );
    return {
      title: String(title || '').slice(0, 500),
      thumbnail,
      duration: String(duration || '')
    };
  }

  function showStatus(message, isError = false) {
    capsuleStatus.textContent = message;
    capsuleStatus.className = `capsule-status ${isError ? 'error' : 'success'}`;
    statusToast.textContent = message;
    statusToast.className = `status-toast show${isError ? ' error' : ''}`;
    clearTimeout(statusToast._hideTimer);
    statusToast._hideTimer = setTimeout(() => {
      statusToast.classList.remove('show');
      capsuleStatus.className = 'capsule-status';
      capsuleStatus.textContent = 'Ready';
    }, isError ? 4500 : 3000);
  }

  // Language Detection Logic
  function extractLanguageName(item) {
    const label = item.type || item.language || '📄 Unknown Language';
    if (label.startsWith('📄 ')) {
      return label.substring(2).trim();
    }
    return label || 'Unknown Language';
  }

  function isUnknownSubtitleLabel(label) {
    const normalized = String(label || '').toLowerCase();
    return !normalized || normalized.includes('unknown') || normalized.includes('subtitle') || normalized === 'other';
  }

  function detectLanguageFromSubtitleText(content) {
    if (!content) return '';
    const rawStr = String(content);
    const headerSlice = rawStr.slice(0, 800);
    const vttHeaderLang = headerSlice.match(/^\s*(?:Language|Lang)\s*:\s*([a-z]{2,3})(?:[-_][a-z0-9]+)?\s*$/im);
    const xmlHeaderLang = headerSlice.match(/\b(?:xml:)?lang\s*=\s*["']([a-z]{2,3})(?:[-_][a-z0-9]+)?["']/i);
    const explicitCode = (vttHeaderLang?.[1] || xmlHeaderLang?.[1] || '').toLowerCase();
    const headerMap = {
      ar: 'Arabic', ara: 'Arabic', en: 'English', eng: 'English', fa: 'Persian', per: 'Persian', fas: 'Persian',
      ur: 'Urdu', urd: 'Urdu', fr: 'French', fre: 'French', fra: 'French', es: 'Spanish', spa: 'Spanish',
      de: 'German', ger: 'German', deu: 'German', it: 'Italian', ita: 'Italian', pt: 'Portuguese', por: 'Portuguese',
      tr: 'Turkish', tur: 'Turkish', ru: 'Russian', rus: 'Russian', uk: 'Ukrainian', ukr: 'Ukrainian',
      bg: 'Bulgarian', bul: 'Bulgarian', sr: 'Serbian', srp: 'Serbian', ko: 'Korean', kor: 'Korean',
      ja: 'Japanese', jpn: 'Japanese', zh: 'Chinese', chi: 'Chinese', zho: 'Chinese', hi: 'Hindi', hin: 'Hindi',
      nl: 'Dutch', dut: 'Dutch', nld: 'Dutch', pl: 'Polish', pol: 'Polish', sv: 'Swedish', swe: 'Swedish',
      no: 'Norwegian', nor: 'Norwegian', da: 'Danish', dan: 'Danish', fi: 'Finnish', fin: 'Finnish',
      el: 'Greek', gre: 'Greek', ell: 'Greek', he: 'Hebrew', heb: 'Hebrew', th: 'Thai', tha: 'Thai',
      vi: 'Vietnamese', vie: 'Vietnamese', id: 'Indonesian', ind: 'Indonesian', ms: 'Malay', may: 'Malay', msa: 'Malay',
      ro: 'Romanian', rum: 'Romanian', ron: 'Romanian', hu: 'Hungarian', hun: 'Hungarian', cs: 'Czech', cze: 'Czech', ces: 'Czech',
      sk: 'Slovak', slo: 'Slovak', slk: 'Slovak', hr: 'Croatian', hrv: 'Croatian', sl: 'Slovenian', slv: 'Slovenian',
      fil: 'Filipino', tl: 'Filipino', km: 'Khmer',
    };
    if (explicitCode && headerMap[explicitCode]) return headerMap[explicitCode];

    const text = rawStr
      .replace(/[\u200B-\u200F\u202A-\u202E\u2066-\u2069\uFEFF]/g, ' ')
      .replace(/\{[^}]*\}/g, ' ')
      .replace(/<[^>]+>/g, ' ')
      .replace(/^\s*WEBVTT.*$/gim, ' ')
      .replace(/^\s*\d+\s*$/gm, ' ')
      .replace(/^\s*\d{1,2}:\d{2}(?::\d{2})?[\s,.-]+-->.*$/gm, ' ')
      .slice(0, 24000);

    const countMatches = (re) => (text.match(re) || []).length;

    const arabicScriptCount = countMatches(/[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]/g);
    if (arabicScriptCount >= 8) {
      const urduChars = countMatches(/[\u0679\u0688\u0691\u06BA\u06D2\u06BE]/g);
      const urduWords = countMatches(/(?:^|[^\u0600-\u06FF])(?:ہے|ہیں|اور|میں|کی|کو|سے|آپ|یہ|تھا|تھی|تھے|نہیں|کیا|رہا|رہی|رہے|سکتا|سکتی|لیے|اپنے|اپنی|مجھے|تمہیں|ہمیں|کیوں|کہاں|کچھ)(?=$|[^\u0600-\u06FF])/g);
      const persianUniqueChars = countMatches(/[\u067E\u0686\u0698\u06AF]/g);
      const persianKafYeh = countMatches(/[\u06A9\u06CC]/g);
      const persianWords = countMatches(/(?:^|[^\u0600-\u06FF])(?:این|است|نیست|شما|برای|چطور|خیلی|دارد|دارم|داری|دارند|شود|بشود|میشود|می‌شود|همین|آنها|وقتی|چرا|کجا|چیز|چیزی|کسی|هیچ|شاید|باید|میکنم|می‌کنم|میکند|می‌کند|امروز|دیروز|فردا|خودم|خودت|خودش)(?=$|[^\u0600-\u06FF])/g);
      const arabicSpecificChars = countMatches(/[\u0629\u0649\u0643\u064A\u0623\u0625\u0624\u0626]/g);
      const arabicAlPrefix = countMatches(/(?:^|[^\u0600-\u06FF])(?:و|ف|ب|ك|ل|لل)?ال[\u0621-\u064A]{2,}/g);
      const arabicWords = countMatches(/(?:^|[^\u0600-\u06FF])(?:في|من|على|إلى|الى|هذا|هذه|ذلك|تلك|الذي|التي|الذين|كان|كانت|يكون|ليس|ليست|لا|لم|لن|هل|ماذا|لماذا|كيف|أين|اين|متى|نحن|أنت|انت|أنتم|أنا|انا|هو|هي|هم|مع|عن|عند|قبل|بعد|حتى|لكن|لأن|أو|او|ثم|قد|لقد|سوف|يا|كل|بعض|غير|فقط|الآن|الان|هنا|هناك|جدا|جداً|أيضا|أيضاً)(?=$|[^\u0600-\u06FF])/g);

      const urduScore = (urduChars * 5) + (urduWords * 6);
      const persianScore = (persianUniqueChars * 5) + (persianKafYeh * 2) + (persianWords * 6);
      const arabicScore = (arabicSpecificChars * 2) + (arabicAlPrefix * 3) + (arabicWords * 5);

      if (urduScore > arabicScore && urduScore > persianScore && (urduChars >= 2 || urduWords >= 2)) {
        return 'Urdu';
      }
      if (persianScore > arabicScore && persianScore >= urduScore && (persianUniqueChars >= 2 || persianWords >= 2 || persianKafYeh >= 5)) {
        return 'Persian';
      }
      return 'Arabic';
    }

    const cyrillicCount = countMatches(/[\u0400-\u04FF]/g);
    if (cyrillicCount >= 8) {
      const ukScore = (countMatches(/[іїєґІЇЄҐ]/g) * 5) + (countMatches(/(?:^|[^\u0400-\u04FF])(?:що|це|він|вона|вони|але|або|як|для|від|так|немає|бути|мене|тобі|його|її|коли|тут|дуже|тільки|вже|ще)(?=$|[^\u0400-\u04FF])/gi) * 6);
      const srScore = (countMatches(/[ђјљњћџЂЈЉЊЋЏ]/g) * 6) + (countMatches(/(?:^|[^\u0400-\u04FF])(?:шта|ово|али|како|није|сам|смо|сте|ће|бих|који|која|овде|сада|већ|још|само|све|ништа)(?=$|[^\u0400-\u04FF])/gi) * 6);
      const bgScore = countMatches(/(?:^|[^\u0400-\u04FF])(?:какво|това|защо|когато|къде|съм|сме|сте|ще|няма|само|още|всичко|нищо|които|която|който|защото|много|тук|сега|вече)(?=$|[^\u0400-\u04FF])/gi) * 6;
      const ruScore = (countMatches(/[ыэёЫЭЁ]/g) * 3) + (countMatches(/(?:^|[^\u0400-\u04FF])(?:что|это|как|для|его|она|они|мы|вы|ты|нет|быть|меня|тебя|очень|только|уже|еще|ещё|здесь|сейчас|когда|где|почему|все|всё|ничего|если|или)(?=$|[^\u0400-\u04FF])/gi) * 5);
      const bestCyrillic = [
        ['Ukrainian', ukScore],
        ['Serbian', srScore],
        ['Bulgarian', bgScore],
        ['Russian', ruScore],
      ].sort((a, b) => b[1] - a[1])[0];
      return bestCyrillic[1] > 0 ? bestCyrillic[0] : 'Russian';
    }

    if (countMatches(/[\u0590-\u05FF]/g) >= 5) return 'Hebrew';
    if (countMatches(/[\u0370-\u03FF]/g) >= 5) return 'Greek';
    if (countMatches(/[\uAC00-\uD7AF\u1100-\u11FF\u3130-\u318F]/g) >= 5) return 'Korean';
    if (countMatches(/[\u3040-\u309F\u30A0-\u30FF]/g) >= 3) return 'Japanese';
    if (countMatches(/[\u4E00-\u9FFF]/g) >= 5) return 'Chinese';
    if (countMatches(/[\u0E00-\u0E7F]/g) >= 5) return 'Thai';
    if (countMatches(/[\u0900-\u097F]/g) >= 5) return 'Hindi';
    if (countMatches(/[\u1780-\u17FF]/g) >= 5) return 'Khmer';

    const latinProfiles = [
      ['English', /\b(the|and|that|this|with|from|have|you|for|not|are|was|were|what|when|where|your|they|will|would|could|should|about|there)\b/gi, null],
      ['Spanish', /\b(el|la|los|las|que|una|uno|para|con|por|est[aá]|est[aá]n|estoy|como|c[oó]mo|pero|m[aá]s|esto|eso|todo|nada|muy|bien|aqu[ií]|ahora|cuando|donde|porque|tiene|tengo|vamos)\b/gi, /[ñÑ¡¿]/g],
      ['French', /\b(le|la|les|des|une|que|qui|pour|avec|pas|est|dans|sur|plus|mais|nous|vous|ils|elle|sont|tout|bien|fait|[eê]tre|avoir|cette|m[eê]me|aussi|alors|encore|jamais|rien|tr[eè]s)\b/gi, /[œæŒÆ]/g],
      ['German', /\b(der|die|das|und|nicht|mit|ist|ich|ein|eine|einen|einem|f[uü]r|auf|wir|sie|was|wie|aber|oder|wenn|noch|nur|schon|mehr|haben|hat|sind|war|wird|kann|muss|hier|jetzt|immer|alles|nichts)\b/gi, /[ßäöüÄÖÜ]/g],
      ['Italian', /\b(il|lo|gli|che|non|con|per|una|uno|sono|sei|siamo|come|del|della|dei|degli|nel|nella|questo|questa|quello|quella|tutto|tutti|molto|bene|pi[uù]|anche|ancora|solo|quando|dove|perch[eé]|cosa|fatto|essere)\b/gi, null],
      ['Portuguese', /\b(que|n[aã]o|com|para|uma|est[aá]|est[aã]o|estou|como|dos|das|nos|nas|pelo|pela|isso|isto|aquilo|tudo|nada|muito|bem|mais|mas|voc[eê]|voc[eê]s|eles|elas|n[oó]s|meu|minha|seu|sua|tem|tenho|fazer|quando|onde|porque|ent[aã]o|agora|aqui|tamb[eé]m)\b/gi, /[ãõÃÕ]/g],
      ['Turkish', /\b(bir|ve|bu|ben|sen|biz|siz|onlar|i[cç]in|[cç]ok|mi|mı|mu|mü|değil|ile|olarak|ama|daha|kadar|gibi|var|yok|nasıl|neden|zaman|şimdi|burada|hi[cç]|şey|bunu|bana|sana|evet|hayır)\b/gi, /[ğşıĞŞİ]/g],
      ['Dutch', /\b(de|het|een|van|en|in|is|dat|op|te|voor|met|zijn|niet|aan|ook|als|maar|om|dan|of|wat|bij|nog|wel|geen|kan|naar|hem|haar|hun|wij|jij|jullie|deze|dit|heb|heeft|hebben|worden)\b/gi, null],
      ['Polish', /\b(nie|to|się|na|co|że|jak|ale|za|od|po|jest|są|był|była|będzie|mnie|ciebie|jego|jej|nas|was|tylko|już|jeszcze|bardzo|tutaj|teraz|kiedy|gdzie|dlaczego|wszystko|nic|mam|masz|może)\b/gi, /[ąćęłńśźżĄĆĘŁŃŚŹŻ]/g],
      ['Swedish', /\b(och|att|det|som|en|på|är|för|med|till|den|har|de|inte|om|ett|han|hon|men|var|jag|du|vi|ni|vad|hur|när|här|där|nu|bara|också|mycket|från|kan|ska|vill|måste|något|inget)\b/gi, /[åäöÅÄÖ]/g],
      ['Norwegian', /\b(og|det|som|til|på|for|med|har|den|ikke|om|ett|han|hun|men|var|jeg|du|vi|dere|hva|hvordan|når|hvor|her|der|nå|bare|også|mye|fra|kan|skal|vil|må|noe|ingenting|eller|dette)\b/gi, /[æøåÆØÅ]/g],
      ['Danish', /\b(og|det|som|til|på|for|med|har|den|ikke|om|han|hun|men|var|jeg|du|vi|hvad|hvordan|hvornår|hvor|her|der|nu|bare|også|meget|fra|kan|skal|vil|må|noget|intet|eller|dette|bliver|være)\b/gi, /[æøåÆØÅ]/g],
      ['Finnish', /\b(ja|on|ei|että|se|hän|mutta|kun|kuin|mitä|mikä|vain|nyt|tämä|tuo|minä|sinä|me|he|ovat|oli|ole|voi|pitää|kanssa|täällä|siellä|koska|jos|kuinka|miksi|kaikki|mitään|vielä|myös)\b/gi, null],
      ['Indonesian', /\b(yang|dan|di|ini|itu|untuk|dengan|tidak|bisa|ada|dari|dalam|akan|pada|juga|saya|aku|kamu|dia|mereka|kita|kami|apa|siapa|kapan|bagaimana|karena|tapi|sudah|belum|hanya|harus)\b/gi, null],
      ['Malay', /\b(yang|dan|di|ini|itu|untuk|dengan|tidak|boleh|ada|dari|daripada|dalam|akan|pada|juga|saya|awak|engkau|dia|mereka|kita|kami|apa|siapa|bila|bagaimana|kerana|tetapi|sudah|belum|hanya|tiada|kenapa)\b/gi, null],
      ['Vietnamese', /\b(và|của|là|có|trong|được|cho|không|người|với|một|những|này|đó|đã|sẽ|đang|tôi|bạn|anh|em|chúng|họ|gì|sao|khi|nào|đây|rất|như|nhưng|vì|nếu|phải|cũng|chỉ)\b/gi, /[ăâđêôơưĂÂĐÊÔƠƯ]/g],
      ['Romanian', /\b(și|în|de|la|cu|pe|pentru|nu|este|sunt|era|fost|că|ce|cum|când|unde|care|un|din|mai|dar|sau|dacă|eu|tu|el|ea|noi|voi|ei|acum|aici|tot|nimic|foarte|doar)\b/gi, /[ăâîșțĂÂÎȘȚşţ]/g],
      ['Hungarian', /\b(és|az|nem|hogy|egy|van|volt|lesz|mit|ki|mi|ez|de|vagy|ha|mert|én|te|még|már|csak|itt|ott|most|minden|semmi|nagyon|kell|tud|mikor|hol)\b/gi, /[őűŐŰ]/g],
      ['Czech', /\b(se|na|to|že|je|jsou|byl|byla|bude|do|pro|jak|co|kdo|kdy|kde|proč|ale|nebo|když|už|ještě|jen|tady|teď|všechno|nic|mám|máš|může|musí|jsme|jste|velmi)\b/gi, /[ěščřžůďťňĚŠČŘŽŮĎŤŇ]/g],
      ['Slovak', /\b(sa|na|to|že|je|sú|bol|bola|bude|do|pre|ako|čo|kto|kedy|kde|prečo|ale|alebo|keď|už|ešte|len|tu|teraz|všetko|nič|mám|máš|môže|musí|sme|ste|veľmi)\b/gi, /[ľščťžäňôŕĽŠČŤŽÄŇÔŔ]/g],
      ['Croatian', /\b(je|se|na|da|su|za|sa|od|do|što|tko|kako|kada|gdje|zašto|ali|ili|ako|nije|sam|si|smo|ste|ću|će|bio|bila|ovo|to|sve|ništa|samo|još|već|ovdje|sada)\b/gi, null],
      ['Slovenian', /\b(in|je|se|na|da|so|za|od|do|kaj|kdo|kako|kdaj|kje|zakaj|ampak|ali|če|ni|sem|si|smo|ste|bom|bo|bil|bila|to|vse|nič|samo|še|že|tukaj|zdaj|zelo)\b/gi, null],
      ['Filipino', /\b(ang|ng|mga|sa|na|at|ay|ko|mo|niya|namin|natin|nila|kayo|sila|ako|ikaw|siya|ito|iyan|iyon|hindi|wala|may|para|kung|bakit|saan|kailan|paano|lang|din|rin)\b/gi, null],
    ];
    let bestLanguage = '';
    let bestScore = 0;
    for (const [language, wordRe, charRe] of latinProfiles) {
      const wordHits = countMatches(wordRe);
      const charHits = charRe ? countMatches(charRe) : 0;
      const score = (wordHits * 3) + (charHits * 2);
      if (score > bestScore && wordHits >= 2) {
        bestLanguage = language;
        bestScore = score;
      }
    }
    return bestScore >= 6 ? bestLanguage : '';
  }

  async function resolveUnknownSubtitleLanguages(data) {
    const unknownTracks = (data.subtitles || []).filter((item) => {
      if (subtitleLanguageCache.has(item.url)) {
        const lang = subtitleLanguageCache.get(item.url);
        item.type = `📄 ${lang}`;
        item.language = lang;
        return false;
      }
      return isUnknownSubtitleLabel(extractLanguageName(item));
    });

    if (unknownTracks.length === 0) return;

    await Promise.all(unknownTracks.map(async (item) => {
      try {
        if (typeof globalThis.markInternalProbedSubtitleUrl === 'function') {
          await globalThis.markInternalProbedSubtitleUrl(item.url);
        }
        const response = await fetch(item.url, { signal: AbortSignal.timeout(6000) });
        if (!response.ok) return;
        const bodyText = await response.text();
        if (isSpriteVttContent(bodyText)) {
          item._isSprite = true;
          return;
        }
        if (typeof globalThis.cacheSubtitleText === 'function' && bodyText) {
          globalThis.cacheSubtitleText(item.url, bodyText);
        }
        const language = detectLanguageFromSubtitleText(bodyText);
        if (language) {
          item.type = `📄 ${language}`;
          item.language = language;
          subtitleLanguageCache.set(item.url, language);
        }
      } catch {}
    }));
    data.subtitles = (data.subtitles || []).filter((item) => !item._isSprite);
  }

  // Subtitle conversion & download helpers
  function formatSrtTimestamp(vttTime) {
    const parts = vttTime.trim().split(':');
    let h = '00', m = '00', s = '00', ms = '000';
    if (parts.length === 2) {
      m = parts[0].padStart(2, '0');
      const secParts = parts[1].split(/[\.,]/);
      s = secParts[0].padStart(2, '0');
      ms = (secParts[1] || '000').padEnd(3, '0').slice(0, 3);
    } else if (parts.length === 3) {
      h = parts[0].padStart(2, '0');
      m = parts[1].padStart(2, '0');
      const secParts = parts[2].split(/[\.,]/);
      s = secParts[0].padStart(2, '0');
      ms = (secParts[1] || '000').padEnd(3, '0').slice(0, 3);
    }
    return `${h}:${m}:${s},${ms}`;
  }

  function convertAssToSrt(assText) {
    const lines = String(assText || '').split('\n');
    let formatFields = ['layer', 'start', 'end', 'style', 'name', 'marginl', 'marginr', 'marginv', 'effect', 'text'];
    let inEvents = false;
    const srtBlocks = [];
    let counter = 1;
    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line) continue;
      if (/^\[events\]$/i.test(line)) {
        inEvents = true;
        continue;
      }
      if (inEvents && /^\[.*\]$/.test(line)) {
        inEvents = false;
        continue;
      }
      if (/^format\s*:/i.test(line)) {
        const cols = line.replace(/^format\s*:/i, '').split(',').map((c) => c.trim().toLowerCase());
        if (cols.includes('start') && cols.includes('end') && cols.includes('text')) {
          formatFields = cols;
        }
        continue;
      }
      if (!/^dialogue\s*:/i.test(line)) continue;
      const body = line.replace(/^dialogue\s*:\s*/i, '');
      const parts = [];
      let current = body;
      for (let i = 0; i < formatFields.length - 1; i++) {
        const commaIdx = current.indexOf(',');
        if (commaIdx === -1) break;
        parts.push(current.slice(0, commaIdx).trim());
        current = current.slice(commaIdx + 1);
      }
      parts.push(current);
      const startIdx = formatFields.indexOf('start');
      const endIdx = formatFields.indexOf('end');
      const textIdx = formatFields.indexOf('text');
      if (startIdx === -1 || endIdx === -1 || textIdx === -1 || parts.length <= textIdx) continue;
      const startRaw = parts[startIdx];
      const endRaw = parts[endIdx];
      let textRaw = parts[textIdx] || '';
      textRaw = textRaw
        .replace(/\{[^}]*\}/g, '')
        .replace(/\\N/g, '\n')
        .replace(/\\n/g, '\n')
        .replace(/\\h/g, ' ')
        .trim();
      if (!textRaw) continue;
      const start = formatSrtTimestamp(startRaw);
      const end = formatSrtTimestamp(endRaw);
      srtBlocks.push(`${counter}\n${start} --> ${end}\n${textRaw}`);
      counter++;
    }
    return srtBlocks.length > 0 ? (srtBlocks.join('\n\n') + '\n') : '';
  }

  function convertTtmlToSrt(xmlText) {
    const pRegex = /<p\b([^>]*)>([\s\S]*?)<\/p>/gi;
    const srtBlocks = [];
    let counter = 1;
    let match;
    while ((match = pRegex.exec(xmlText)) !== null) {
      const attrs = match[1] || '';
      const beginMatch = attrs.match(/\bbegin\s*=\s*["']([^"']+)["']/i);
      const endMatch = attrs.match(/\bend\s*=\s*["']([^"']+)["']/i);
      if (!beginMatch || !endMatch) continue;
      const cleanBody = (match[2] || '')
        .replace(/<br\s*\/?>/gi, '\n')
        .replace(/<[^>]+>/g, '')
        .replace(/&amp;/g, '&')
        .replace(/&lt;/g, '<')
        .replace(/&gt;/g, '>')
        .replace(/&quot;/g, '"')
        .replace(/&#39;/g, "'")
        .trim();
      if (!cleanBody) continue;
      const start = formatSrtTimestamp(beginMatch[1].replace(/s$/i, ''));
      const end = formatSrtTimestamp(endMatch[1].replace(/s$/i, ''));
      srtBlocks.push(`${counter}\n${start} --> ${end}\n${cleanBody}`);
      counter++;
    }
    return srtBlocks.length > 0 ? (srtBlocks.join('\n\n') + '\n') : '';
  }

  function convertVttToSrt(vttText) {
    if (!vttText || typeof vttText !== 'string') return '';
    const cleanText = vttText.replace(/\r\n/g, '\n').replace(/\r/g, '\n').replace(/^\uFEFF/, '');
    if (/^\[script info\]/im.test(cleanText) || /^dialogue\s*:/im.test(cleanText)) {
      const assConverted = convertAssToSrt(cleanText);
      if (assConverted) return assConverted;
    }
    if (/<tt\b/i.test(cleanText) && /<p\b[^>]*\bbegin\s*=/i.test(cleanText)) {
      const ttmlConverted = convertTtmlToSrt(cleanText);
      if (ttmlConverted) return ttmlConverted;
    }
    const rawBlocks = cleanText.split(/\n\n+/);
    const srtBlocks = [];
    let counter = 1;
    for (const block of rawBlocks) {
      const lines = block.split('\n').map((l) => l.trim()).filter(Boolean);
      if (lines.length === 0) continue;
      if (lines[0].startsWith('WEBVTT') || lines[0].startsWith('NOTE') || lines[0].startsWith('STYLE')) continue;
      let timeIndex = -1;
      for (let i = 0; i < lines.length; i++) {
        if (/-->/.test(lines[i])) { timeIndex = i; break; }
      }
      if (timeIndex === -1) continue;
      const match = /((?:\d{1,2}:)?\d{2}:\d{2}[\.,]\d{1,3})\s*-->\s*((?:\d{1,2}:)?\d{2}:\d{2}[\.,]\d{1,3})/.exec(lines[timeIndex]);
      if (!match) continue;
      const start = formatSrtTimestamp(match[1]);
      const end = formatSrtTimestamp(match[2]);
      const payloadLines = lines.slice(timeIndex + 1).map((l) => l.replace(/<[^>]+>/g, '').trim()).filter(Boolean);
      if (payloadLines.length === 0) continue;
      srtBlocks.push(`${counter}\n${start} --> ${end}\n${payloadLines.join('\n')}`);
      counter++;
    }
    return srtBlocks.length > 0 ? (srtBlocks.join('\n\n') + '\n') : vttText;
  }

  function sanitizeSubtitleFilename(pageMetadata, lang, url) {
    let rawTitle = (pageMetadata && pageMetadata.title) ? pageMetadata.title : '';
    rawTitle = rawTitle.replace(/[\\/:*?"<>|\r\n\t]+/g, ' ').trim();
    if (rawTitle.length > 80) rawTitle = rawTitle.substring(0, 80).trim();
    let cleanLang = (lang || '').replace(/📄/g, '').replace(/[\\/:*?"<>|\r\n\t]+/g, ' ').trim();
    if (!cleanLang) cleanLang = 'detected';
    let baseName = rawTitle ? `${rawTitle}.${cleanLang}` : `subtitle_${cleanLang}_${Date.now()}`;
    if (!baseName.toLowerCase().endsWith('.srt')) baseName = `${baseName}.srt`;
    return baseName;
  }

  function normalizeCustomSubtitleFilename(customName, defaultFilename) {
    let cleaned = String(customName || '')
      .replace(/[\u0000-\u001f\\/:*?"<>|\r\n\t]+/g, ' ')
      .replace(/\s+/g, ' ')
      .trim();
    cleaned = cleaned.replace(/\.(?:srt|vtt|webvtt|ass|ssa|sub|ttml|smi|lrc|txt)$/i, '').trim();
    cleaned = cleaned.replace(/[. ]+$/g, '').trim();
    if (cleaned.length > 140) {
      cleaned = cleaned.substring(0, 140).replace(/[. ]+$/g, '').trim();
    }
    if (!cleaned) {
      return defaultFilename;
    }
    return `${cleaned}.srt`;
  }

  async function downloadSubtitleDirectly(candidate, video, button, customFilename = '') {
    const url = candidate?.url;
    if (!url) return false;
    const originalText = button ? button.textContent : '';
    if (button) {
      button.disabled = true;
      button.textContent = 'Saving...';
    }
    try {
      const pageMeta = getPageMetadata(video);
      const defaultFilename = sanitizeSubtitleFilename(pageMeta, extractLanguageName(candidate), url);
      const filename = customFilename
        ? normalizeCustomSubtitleFilename(customFilename, defaultFilename)
        : defaultFilename;
      if (typeof globalThis.markInternalProbedSubtitleUrl === 'function') {
        await globalThis.markInternalProbedSubtitleUrl(url);
      }
      const res = await fetch(url);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const rawText = await res.text();
      if (typeof globalThis.cacheSubtitleText === 'function' && rawText) {
        globalThis.cacheSubtitleText(url, rawText);
      }
      const srtText = convertVttToSrt(rawText);
      const blob = new Blob([srtText], { type: 'application/octet-stream;charset=utf-8' });
      const blobUrl = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = blobUrl;
      a.download = filename;
      a.style.display = 'none';
      (shadow.host || document.body).appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
      showStatus(`Saved: ${filename}`);
      return true;
    } catch (err) {
      showStatus('Failed to download subtitle', true);
      return false;
    } finally {
      if (button) {
        button.disabled = false;
        button.textContent = originalText || 'Save as SRT';
      }
    }
  }

  function isPlaylistUrl(url) {
    if (!url) return false;
    try {
      const u = new URL(url, window.location.href);
      return u.searchParams.has('list') || u.pathname.includes('/playlist') || u.pathname.includes('/sets/');
    } catch {
      return false;
    }
  }

  async function sendCandidate(candidate, video, button, kind = 'media', destination = 'capture') {
    const originalText = button ? button.textContent : '';
    if (button) {
      button.disabled = true;
      button.classList.add('sending');
      button.textContent = 'Sending...';
    }
    const pageUrl = cachedMedia?.pageUrl || window.location.href;
    const referer = (candidate && typeof candidate === 'object' && candidate.referer)
      || cachedMedia?.referer
      || '';
    const itemUrl = candidate && candidate.url ? candidate.url : candidate;

    const response = await runtimeMessage({
      action: 'sendOverlayMedia',
      kind: kind,
      destination: destination,
      url: itemUrl,
      type: candidate?.type || (kind === 'playlist' ? '📋 Playlist' : (kind === 'page' ? 'Page URL' : '🎬 Video + Audio')),
      quality: candidate?.quality || '',
      fallbackReferer: referer || pageUrl,
      pageUrl: pageUrl,
      pageMetadata: getPageMetadata(video)
    });

    if (button) {
      button.disabled = false;
      button.classList.remove('sending');
      button.textContent = originalText;
    }
    if (response?.ok) {
      showStatus(destination === 'queue' ? 'Added to download queue.' : 'Sent to Video Downloader.');
    } else {
      showStatus(response?.error || 'Open Video Downloader and try again.', true);
    }
  }

  function copyCandidateUrl(url, successMessage = 'Link copied to clipboard.') {
    navigator.clipboard.writeText(url).then(() => {
      showStatus(successMessage);
    }).catch(() => {
      showStatus('Could not copy link.', true);
    });
  }

  function dedupeMediaItems(items, isSubtitleList = false) {
    const seen = new Set();
    const out = [];
    for (const item of items || []) {
      if (!item) continue;
      const rawUrl = item.url || item;
      if (!rawUrl) continue;
      if (isSubtitleList && out.some((el) => el.url === rawUrl || isSameSubtitleUrl(el.url, rawUrl))) {
        continue;
      }
      const key = isSubtitleList ? (normalizeSubtitleUrlForComparison(rawUrl) || rawUrl) : rawUrl;
      if (seen.has(key)) continue;
      seen.add(key);
      out.push(item);
    }
    return out;
  }

  // Unified Media Data Merging (Matching popup.js mergeMediaLists)
  function mergeCapturedMedia(pageData, networkUrls, pageUrl, referer) {
    const result = {
      pageUrl: pageUrl || pageData.pageUrl || window.location.href,
      referer: referer || pageData.referer || '',
      m3u8: dedupeMediaItems(pageData.m3u8),
      mpd: dedupeMediaItems(pageData.mpd),
      mp4: dedupeMediaItems(pageData.mp4), // All direct media!
      subtitles: dedupeMediaItems(pageData.subtitles, true)
    };

    const isDuplicate = (url) => (
      result.m3u8.some((el) => el.url === url) ||
      result.mpd.some((el) => el.url === url) ||
      result.mp4.some((el) => el.url === url) ||
      result.subtitles.some((el) => el.url === url || isSameSubtitleUrl(el.url, url))
    );

    (networkUrls || []).forEach((item) => {
      if (!item || !item.url) return;
      const url = item.url;
      const lowerUrl = url.toLowerCase();

      // Skip image, beacon, thumbnail sprite, and chunk segment assets
      if (isExcludedMediaOrSegmentUrl(url)) return;

      if (isDuplicate(url)) return;

      const ext = getMediaExtension(url);
      const contentType = String(item.contentType || '').toLowerCase();
      let type = item.type || '';
      const quality = item.quality || '';
      const itemReferer = item.referer || result.referer || '';
      const itemHeaders = item.requestHeaders || {};

      const isExplicitSubtitle = (
        type === 'subtitle'
        || (type && String(type).startsWith('📄'))
        || SUBTITLE_MEDIA_EXTENSIONS.has(ext)
        || contentType.includes('text/vtt')
        || contentType.includes('x-subrip')
        || contentType.includes('ttml+xml')
      );
      if (isExplicitSubtitle) {
        let lang = type || '📄 Subtitle';
        if (!lang.startsWith('📄')) {
          let filename = '';
          let parentSegment = '';
          let query = '';
          try {
            const urlObj = new URL(url, window.location.href);
            query = urlObj.search || '';
            const segments = urlObj.pathname.split('/').filter(Boolean);
            filename = segments.pop() || '';
            parentSegment = segments.pop() || '';
          } catch {
            const cleanUrl = lowerUrl.split('?')[0].split('#')[0];
            query = lowerUrl.includes('?') ? '?' + lowerUrl.split('?')[1].split('#')[0] : '';
            const segments = cleanUrl.split('/').filter(Boolean);
            filename = segments.pop() || '';
            parentSegment = segments.pop() || '';
          }
          const hasSubExtension = SUBTITLE_MEDIA_EXTENSIONS.has(ext);
          let decodedB64 = '';
          try {
            let decFile = filename;
            try { decFile = decodeURIComponent(filename); } catch {}
            const stem = decFile.replace(/\.(?:srt|vtt|webvtt|ass|ssa|sub|ttml|dfxp|smi|lrc|txt)(?:\.(?:png|jpg|jpeg|webp))?$/i, '');
            if (/^[A-Za-z0-9+/]{8,}={0,2}$/.test(stem) && stem.length % 4 === 0) {
              const raw = atob(stem);
              if (/^[\x20-\x7E]+$/.test(raw)) decodedB64 = raw;
            }
          } catch {}
          const scope = `${hasSubExtension ? parentSegment : ''} ${filename} ${decodedB64} ${query}`.toLowerCase();
          if (/\b(?:persian|farsi)\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:fa|per|fas)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Persian';
          else if (/\burdu\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:ur|urd)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Urdu';
          else if (/\bbulgarian\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:bg|bul)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Bulgarian';
          else if (/\bhungarian\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:hu|hun)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Hungarian';
          else if (/\b(?:arabic|arab)\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:ar|ara)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Arabic';
          else if (/\bfrench\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:fr|fre|fra)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 French';
          else if (/\benglish\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:en|eng)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 English';
          else if (/\bspanish\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:es|spa)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Spanish';
          else if (/\b(?:german|deutsch)\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:de|ger|deu)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 German';
          else if (/\bitalian\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:it|ita)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Italian';
          else if (/\bturkish\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:tr|tur)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Turkish';
          else if (/\brussian\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:ru|rus)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Russian';
          else if (/\bportuguese\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:pt|por)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Portuguese';
          else if (/\bkorean\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:ko|kor)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Korean';
          else if (/\bjapanese\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:ja|jpn)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Japanese';
          else if (/\bchinese\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:zh|chi|zho)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Chinese';
          else if (/\bhindi\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:hi|hin)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Hindi';
          else if (/\bdutch\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:nl|dut|nld)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Dutch';
          else if (/\bpolish\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:pl|pol)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Polish';
          else if (/\bswedish\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:sv|swe)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Swedish';
          else if (/\bnorwegian\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:nor|nob|nno)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Norwegian';
          else if (/\bdanish\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:da|dan)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Danish';
          else if (/\bfinnish\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:fi|fin)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Finnish';
          else if (/\bgreek\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:el|gre|ell)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Greek';
          else if (/\bhebrew\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:he|heb)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Hebrew';
          else if (/\bthai\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:th|tha)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Thai';
          else if (/\bczech\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:cs|cze|ces)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Czech';
          else if (/\bukrainian\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:uk|ukr)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Ukrainian';
          else if (/\bromanian\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:ro|rum|ron)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Romanian';
          else if (/\bvietnamese\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:vi|vie)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Vietnamese';
          else if (/\bindonesian\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:id|ind)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Indonesian';
          else if (/\bmalay\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:ms|may|msa)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Malay';
          else if (/\b(?:filipino|tagalog)\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:fil|tl)(?:[\/_\-\.&]|$)/.test(scope)) lang = '📄 Filipino';
          else lang = '📄 Unknown Language';
        }
        result.subtitles.push({ url, type: lang, quality: '', referer: itemReferer, requestHeaders: itemHeaders });
      } else if (ext === 'm3u8' || lowerUrl.includes('.m3u8') || contentType.includes('mpegurl')) {
        const isMasterName = (() => {
          try {
            const p = new URL(url, window.location.href).pathname.toLowerCase();
            return /(?:^|\/)master(?:[_-][^/]*)?\.(?:m3u8(?:\.(?:png|jpg|jpeg|webp|txt|bin))?|txt)$/.test(p);
          } catch { return false; }
        })();
        if (isMasterName && (!type || type === '🎬 Video + Audio' || type === 'Unknown' || type === '❓ Unknown')) {
          type = '📋 Master Playlist';
        } else if (!type || type === 'Unknown' || type === '❓ Unknown') {
          type = '🎬 Video + Audio';
        }
        result.m3u8.push({ url, type, quality, referer: itemReferer, requestHeaders: itemHeaders, contentType: item.contentType || '' });
      } else if (ext === 'mpd' || lowerUrl.includes('.mpd') || contentType.includes('dash+xml')) {
        if (!type || type === 'Unknown' || type === '❓ Unknown') type = '🎬 Video + Audio';
        result.mpd.push({ url, type, quality, referer: itemReferer, requestHeaders: itemHeaders, contentType: item.contentType || '' });
      } else {
        // Direct media (both video and audio together, matching popup.js)
        if (!type || type === 'Unknown' || type === '❓ Unknown') {
          type = (AUDIO_MEDIA_EXTENSIONS.has(ext) || contentType.startsWith('audio/')) ? '🎵 Audio Only' : '🎬 Video + Audio';
        }
        result.mp4.push({ url, type, quality, referer: itemReferer, requestHeaders: itemHeaders, contentType: item.contentType || '' });
      }
    });

    if (result.m3u8.length > 1) {
      const m3u8Meta = result.m3u8.map((entry) => {
        try {
          const parsed = new URL(entry.url, window.location.href);
          const lowerPath = parsed.pathname.toLowerCase();
          const lastSlash = lowerPath.lastIndexOf('/');
          return {
            entry,
            dirKey: `${parsed.origin}${lastSlash >= 0 ? lowerPath.slice(0, lastSlash + 1) : '/'}`,
            filename: lastSlash >= 0 ? lowerPath.slice(lastSlash + 1) : lowerPath
          };
        } catch {
          return null;
        }
      }).filter(Boolean);
      for (const meta of m3u8Meta) {
        if (!/^(?:index|playlist|manifest)\.(?:m3u8|txt)$/i.test(meta.filename)) continue;
        const hasChildOrSibling = m3u8Meta.some((other) =>
          other.entry !== meta.entry && (
            (other.dirKey === meta.dirKey && other.filename !== meta.filename)
            || (other.dirKey.length > meta.dirKey.length && other.dirKey.startsWith(meta.dirKey))
          )
        );
        if (hasChildOrSibling && (!meta.entry.type || meta.entry.type === '🎬 Video + Audio' || meta.entry.type === '❓ Unknown' || meta.entry.type === 'Unknown')) {
          meta.entry.type = '📋 Master Playlist';
        }
      }
    }

    // Always place Master Playlist at Position #1 (top of the M3U8 & MPD lists)
    const sortMasterFirst = (list) => {
      if (!Array.isArray(list) || list.length <= 1) return;
      list.sort((a, b) => {
        const ma = String(a?.type || '').toLowerCase().includes('master playlist') ? 0 : 1;
        const mb = String(b?.type || '').toLowerCase().includes('master playlist') ? 0 : 1;
        return ma - mb;
      });
    };
    sortMasterFirst(result.m3u8);
    sortMasterFirst(result.mpd);

    return result;
  }

  // Capsule Auto-Docking Calculator
  function updateCapsuleDocking() {
    const hostRect = host.getBoundingClientRect();
    const vw = window.innerWidth || document.documentElement.clientWidth;
    const vh = window.innerHeight || document.documentElement.clientHeight;

    const isRightSide = hostRect.left > vw * 0.5;
    const isBottomSide = hostRect.top > vh * 0.5;

    capsule.classList.remove('dock-left', 'dock-right', 'dock-top', 'dock-bottom');

    if (isRightSide) {
      capsule.classList.add('dock-left'); // expand to the left of the bubble
    } else {
      capsule.classList.add('dock-right'); // expand to the right of the bubble
    }

    if (isBottomSide) {
      capsule.classList.add('dock-bottom'); // expand upwards
    } else {
      capsule.classList.add('dock-top'); // expand downwards
    }
  }

  function openCapsule() {
    if (dismissed) return;
    clearTimeout(capsuleGraceTimer);
    updateCapsuleDocking();
    if (cachedMedia && activeVideo) {
      if (typeof globalThis.setKnownSubtitlesList === 'function' && Array.isArray(cachedMedia.subtitles)) {
        globalThis.setKnownSubtitlesList(cachedMedia.subtitles);
      }
      const liveDetected = (globalThis.detectActiveSubtitleTrack && globalThis.detectActiveSubtitleTrack(cachedMedia.subtitles, { liveOnly: true })) || '';
      const resolvedActive = liveDetected
        || (globalThis.getActiveSubtitleUrl && globalThis.getActiveSubtitleUrl())
        || cachedMedia.activeSubtitleUrl
        || '';
      if (resolvedActive && !isSameSubtitleUrl(cachedMedia.activeSubtitleUrl, resolvedActive)) {
        cachedMedia.activeSubtitleUrl = resolvedActive;
        renderCapsule(cachedMedia, activeVideo);
      }
      if (!liveDetected && typeof globalThis.resolveActiveSubtitleByCueAsync === 'function' && Array.isArray(cachedMedia.subtitles) && cachedMedia.subtitles.length > 0) {
        const snapshotMedia = cachedMedia;
        const snapshotVideo = activeVideo;
        globalThis.resolveActiveSubtitleByCueAsync(snapshotMedia.subtitles).then((matchedUrl) => {
          if (matchedUrl && cachedMedia === snapshotMedia && !isSameSubtitleUrl(cachedMedia.activeSubtitleUrl, matchedUrl)) {
            cachedMedia.activeSubtitleUrl = matchedUrl;
            renderCapsule(cachedMedia, snapshotVideo);
          }
        }).catch(() => {});
      }
    }
    capsule.classList.add('open');
    isCapsuleOpen = true;
  }

  function closeCapsule() {
    capsule.classList.remove('open');
    isCapsuleOpen = false;
  }

  // Render Capsule Tabs & Content
  function renderCapsule(mediaData, video) {
    if (!mediaData) return;

    // Calculate total count (Page URL + Referer + M3U8 + MPD + Direct Media + Subtitles + Stream Capture)
    const hasActiveVideo = Boolean(video || activeVideo || document.querySelector('video'));
    const totalCount = (mediaData.pageUrl ? 1 : 0) +
      (mediaData.referer ? 1 : 0) +
      (mediaData.m3u8?.length || 0) +
      (mediaData.mpd?.length || 0) +
      (mediaData.mp4?.length || 0) +
      (mediaData.subtitles?.length || 0) +
      (hasActiveVideo ? 1 : 0);

    if (totalCount > 0) {
      bubbleBadge.textContent = totalCount > 99 ? '99+' : String(totalCount);
      bubbleBadge.style.display = 'flex';
    } else {
      bubbleBadge.style.display = 'none';
    }

    // Determine available categories matching popup.js
    const availableCategories = [];

    // 1. Page URL
    if (mediaData.pageUrl) {
      availableCategories.push({ id: 'pageUrl', icon: '🔗', label: 'Page URL', count: 1 });
      if (isPlaylistUrl(mediaData.pageUrl || window.location.href)) {
        availableCategories.push({ id: 'playlist', icon: '📋', label: 'Playlist', count: 1 });
      }
    }

    // 2. M3U8
    if (mediaData.m3u8 && mediaData.m3u8.length > 0) {
      availableCategories.push({ id: 'm3u8', icon: '👑', label: 'M3U8', count: mediaData.m3u8.length, items: mediaData.m3u8 });
    }

    // 3. MPD
    if (mediaData.mpd && mediaData.mpd.length > 0) {
      availableCategories.push({ id: 'mpd', icon: '⚡', label: 'MPD', count: mediaData.mpd.length, items: mediaData.mpd });
    }

    // 4. Direct Media (Unified)
    if (mediaData.mp4 && mediaData.mp4.length > 0) {
      availableCategories.push({ id: 'directMedia', icon: '🎬', label: 'Direct Media', count: mediaData.mp4.length, items: mediaData.mp4 });
    }

    // 5. Stream Capture (Blob / MSE / Live / WebRTC)
    if (hasActiveVideo) {
      availableCategories.push({ id: 'streamCapture', icon: '🔴', label: 'Stream Capture', count: 1 });
    }

    // 6. Subtitles
    if (mediaData.subtitles && mediaData.subtitles.length > 0) {
      availableCategories.push({ id: 'subtitles', icon: '📄', label: 'Subtitles', count: mediaData.subtitles.length, items: mediaData.subtitles });
    }

    // 7. Referer
    if (mediaData.referer) {
      availableCategories.push({ id: 'referer', icon: '🌐', label: 'Referer', count: 1 });
    }

    // Default to subtitles or first available category
    if (!availableCategories.some((c) => c.id === activeTab)) {
      if (availableCategories.some((c) => c.id === 'subtitles')) {
        activeTab = 'subtitles';
      } else if (availableCategories.length > 0) {
        activeTab = availableCategories[0].id;
      }
    }

    // Render category tabs (WRAPPED: ALL TABS FULLY VISIBLE)
    categoryTabs.innerHTML = '';
    availableCategories.forEach((cat) => {
      const tabBtn = document.createElement('button');
      tabBtn.type = 'button';
      tabBtn.className = `cat-tab-btn${cat.id === activeTab ? ' active' : ''}`;
      tabBtn.innerHTML = `<span>${cat.icon}</span> <span>${cat.label}</span> <span class="cat-badge">${cat.count}</span>`;
      tabBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        activeTab = cat.id;
        renderCapsule(mediaData, video);
      });
      categoryTabs.appendChild(tabBtn);
    });

    // Subtitles Language Grouping & Filter Chips with Flags
    if (activeTab === 'subtitles' && mediaData.subtitles && mediaData.subtitles.length > 0) {
      subFilterRow.style.display = 'flex';
      subFilterRow.innerHTML = '';

      // Group subtitles by clean language name
      const langGroups = {};
      mediaData.subtitles.forEach((s) => {
        const rawLang = extractLanguageName(s);
        const cleanLang = rawLang.replace(/\s*\(detected\)/i, '').trim();
        if (!langGroups[cleanLang]) langGroups[cleanLang] = [];
        langGroups[cleanLang].push(s);
      });

      const langKeys = Object.keys(langGroups).sort((a, b) => {
        if (a === 'Unknown Language') return 1;
        if (b === 'Unknown Language') return -1;
        return a.localeCompare(b);
      });
      if (activeSubLang !== 'ALL' && !langGroups[activeSubLang]) {
        activeSubLang = 'ALL';
      }

      // ALL chip
      const allChip = document.createElement('button');
      allChip.type = 'button';
      allChip.className = `sub-filter-chip${activeSubLang === 'ALL' ? ' active' : ''}`;
      allChip.innerHTML = `<span>ALL</span> <span class="chip-count">(${mediaData.subtitles.length})</span>`;
      allChip.title = `All Subtitles (${mediaData.subtitles.length})`;
      allChip.addEventListener('click', (e) => {
        e.stopPropagation();
        activeSubLang = 'ALL';
        renderCapsule(mediaData, video);
      });
      subFilterRow.appendChild(allChip);

      // Code chips for each language
      langKeys.forEach((langKey) => {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = `sub-filter-chip${activeSubLang === langKey ? ' active' : ''}`;
        const langCode = getLanguageCode(langKey);
        const count = langGroups[langKey].length;
        chip.innerHTML = `<span class="chip-code">${langCode}</span> <span class="chip-count">${count}</span>`;
        chip.title = `${langKey} (${count})`;
        chip.addEventListener('click', (e) => {
          e.stopPropagation();
          activeSubLang = (activeSubLang === langKey) ? 'ALL' : langKey;
          renderCapsule(mediaData, video);
        });
        subFilterRow.appendChild(chip);
      });

      // Render Subtitle Items with Groups
      capsuleList.innerHTML = '';
      const visibleGroups = activeSubLang === 'ALL' ? langKeys : [activeSubLang].filter((k) => langGroups[k]);
      let totalVisibleSubtitles = 0;

      if (typeof globalThis.setKnownSubtitlesList === 'function' && Array.isArray(mediaData.subtitles)) {
        globalThis.setKnownSubtitlesList(mediaData.subtitles);
      }
      const liveDetected = (globalThis.detectActiveSubtitleTrack && globalThis.detectActiveSubtitleTrack(mediaData.subtitles, { liveOnly: true })) || '';
      const activeSubtitleUrl = liveDetected
        || (globalThis.getActiveSubtitleUrl && globalThis.getActiveSubtitleUrl())
        || mediaData.activeSubtitleUrl
        || '';
      mediaData.activeSubtitleUrl = activeSubtitleUrl;
      if (
        liveDetected
        && typeof globalThis.setCurrentActiveSubtitleUrl === 'function'
        && !isSameSubtitleUrl(globalThis.getActiveSubtitleUrl && globalThis.getActiveSubtitleUrl(), liveDetected)
      ) {
        globalThis.setCurrentActiveSubtitleUrl(liveDetected);
      }
      const matchedActiveSub = activeSubtitleUrl
        ? (mediaData.subtitles || []).find((s) => isSameSubtitleUrl((s && s.url) ? s.url : s, activeSubtitleUrl))
        : null;
      const canonicalActiveUrl = matchedActiveSub
        ? ((matchedActiveSub && matchedActiveSub.url) ? matchedActiveSub.url : matchedActiveSub)
        : activeSubtitleUrl;
      let activeBadgeAssigned = false;
      visibleGroups.forEach((langKey) => {
        const groupItems = (langGroups[langKey] || []).slice().sort((a, b) => {
          const aUrl = (a && a.url) ? a.url : a;
          const bUrl = (b && b.url) ? b.url : b;
          const aActive = (canonicalActiveUrl && aUrl === canonicalActiveUrl) ? 1 : 0;
          const bActive = (canonicalActiveUrl && bUrl === canonicalActiveUrl) ? 1 : 0;
          return bActive - aActive;
        });
        totalVisibleSubtitles += groupItems.length;

        // Group Header with Code and Count
        const groupHeader = document.createElement('div');
        groupHeader.className = 'sub-group-header';
        const langCode = getLanguageCode(langKey);
        groupHeader.innerHTML = `<span class="sub-group-code">[${langCode}]</span> <span>${langKey}</span> <span style="opacity:0.8;">(${groupItems.length})</span>`;
        capsuleList.appendChild(groupHeader);

        groupItems.forEach((subItem) => {
          const card = document.createElement('div');
          card.className = 'capsule-card sub-card';

          const topPart = document.createElement('div');
          topPart.className = 'sub-card-top';

          const itemUrl = (subItem && subItem.url) ? subItem.url : subItem;
          const isActive = Boolean(!activeBadgeAssigned && canonicalActiveUrl && itemUrl === canonicalActiveUrl);
          if (isActive) activeBadgeAssigned = true;

          const badge = document.createElement('span');
          badge.className = `sub-card-badge${isActive ? ' active-track' : ''}`;
          badge.textContent = isActive ? `[${langCode}] ${langKey} (detected)` : `[${langCode}] ${langKey}`;

          const urlText = document.createElement('span');
          urlText.className = 'sub-card-url';
          urlText.textContent = subItem.url || '';
          urlText.title = 'Click to copy subtitle URL';

          topPart.append(badge, urlText);

          topPart.addEventListener('click', (e) => {
            e.stopPropagation();
            copyCandidateUrl(subItem.url, 'Subtitle URL Copied');
          });

          // Action Buttons (Matching popup.js)
          const actions = document.createElement('div');
          actions.className = 'sub-card-actions';

          const sendBtn = document.createElement('button');
          sendBtn.type = 'button';
          sendBtn.className = 'sub-btn';
          sendBtn.textContent = 'Send to Video Downloader';
          sendBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            sendCandidate(subItem, video, sendBtn, 'subtitle');
          });

          const srtBtn = document.createElement('button');
          srtBtn.type = 'button';
          srtBtn.className = 'sub-btn srt-btn';
          srtBtn.textContent = 'Save as SRT';
          srtBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            downloadSubtitleDirectly(subItem, video, srtBtn);
          });

          const renameSrtBtn = document.createElement('button');
          renameSrtBtn.type = 'button';
          renameSrtBtn.className = 'sub-btn rename-srt-btn';
          renameSrtBtn.textContent = 'Rename & Save as SRT';

          const renameRow = document.createElement('div');
          renameRow.className = 'sub-rename-row';
          renameRow.addEventListener('click', (e) => e.stopPropagation());

          const renameInput = document.createElement('input');
          renameInput.type = 'text';
          renameInput.className = 'sub-rename-input';
          renameInput.placeholder = 'Enter subtitle file name...';

          const extBadge = document.createElement('span');
          extBadge.className = 'sub-rename-ext';
          extBadge.textContent = '.srt';

          const confirmRenameBtn = document.createElement('button');
          confirmRenameBtn.type = 'button';
          confirmRenameBtn.className = 'sub-rename-confirm-btn';
          confirmRenameBtn.textContent = 'Save';

          const cancelRenameBtn = document.createElement('button');
          cancelRenameBtn.type = 'button';
          cancelRenameBtn.className = 'sub-rename-cancel-btn';
          cancelRenameBtn.textContent = 'Cancel';

          const triggerCustomSave = async () => {
            const ok = await downloadSubtitleDirectly(subItem, video, confirmRenameBtn, renameInput.value);
            if (ok) {
              renameRow.classList.remove('open');
            }
          };

          confirmRenameBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            triggerCustomSave();
          });

          cancelRenameBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            renameRow.classList.remove('open');
          });

          renameInput.addEventListener('keydown', (e) => {
            e.stopPropagation();
            if (e.key === 'Enter') {
              e.preventDefault();
              triggerCustomSave();
            } else if (e.key === 'Escape') {
              e.preventDefault();
              renameRow.classList.remove('open');
            }
          });

          renameSrtBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            const isOpening = !renameRow.classList.contains('open');
            if (isOpening) {
              const defaultFull = sanitizeSubtitleFilename(getPageMetadata(video), extractLanguageName(subItem), subItem.url || '');
              renameInput.value = defaultFull.replace(/\.srt$/i, '');
              renameRow.classList.add('open');
              setTimeout(() => {
                renameInput.focus();
                renameInput.select();
              }, 10);
            } else {
              renameRow.classList.remove('open');
            }
          });

          renameRow.append(renameInput, extBadge, confirmRenameBtn, cancelRenameBtn);
          actions.append(sendBtn, srtBtn, renameSrtBtn, renameRow);
          card.append(topPart, actions);
          capsuleList.appendChild(card);
        });
      });

      capsuleItemCount.textContent = `${totalVisibleSubtitles} subtitle${totalVisibleSubtitles === 1 ? '' : 's'}`;
      return;
    }

    // Direct Media Format Filter Chips & Card View
    if (activeTab === 'directMedia' && mediaData.mp4 && mediaData.mp4.length > 0) {
      subFilterRow.style.display = 'flex';
      subFilterRow.innerHTML = '';

      const formatGroups = {};
      mediaData.mp4.forEach((item) => {
        const fmt = getDirectMediaFormat(item);
        if (!formatGroups[fmt]) formatGroups[fmt] = [];
        formatGroups[fmt].push(item);
      });

      const formatKeys = Object.keys(formatGroups).sort((a, b) => {
        if (a === 'MP4') return -1;
        if (b === 'MP4') return 1;
        return a.localeCompare(b);
      });

      // ALL chip
      const allChip = document.createElement('button');
      allChip.type = 'button';
      allChip.className = `sub-filter-chip${activeDirectFilter === 'ALL' ? ' active' : ''}`;
      allChip.innerHTML = `<span>ALL</span> <span class="chip-count">(${mediaData.mp4.length})</span>`;
      allChip.title = `All Direct Media (${mediaData.mp4.length})`;
      allChip.addEventListener('click', (e) => {
        e.stopPropagation();
        activeDirectFilter = 'ALL';
        renderCapsule(mediaData, video);
      });
      subFilterRow.appendChild(allChip);

      // Chips for each format
      formatKeys.forEach((fmt) => {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = `sub-filter-chip${activeDirectFilter === fmt ? ' active' : ''}`;
        const count = formatGroups[fmt].length;
        chip.innerHTML = `<span class="chip-code">${fmt}</span> <span class="chip-count">${count}</span>`;
        chip.title = `${fmt} (${count})`;
        chip.addEventListener('click', (e) => {
          e.stopPropagation();
          activeDirectFilter = (activeDirectFilter === fmt) ? 'ALL' : fmt;
          renderCapsule(mediaData, video);
        });
        subFilterRow.appendChild(chip);
      });

      // Direct media items to display
      const directItems = activeDirectFilter === 'ALL'
        ? mediaData.mp4
        : (formatGroups[activeDirectFilter] || []);

      capsuleList.innerHTML = '';
      capsuleItemCount.textContent = `${directItems.length} item${directItems.length === 1 ? '' : 's'}`;

      if (directItems.length === 0) {
        const empty = document.createElement('div');
        empty.className = 'empty-state';
        empty.textContent = 'No media found in this format.';
        capsuleList.appendChild(empty);
        return;
      }

      const directExpandKey = `directMedia::${activeDirectFilter}`;
      const isDirectExpanded = expandedOverlayTabs.has(directExpandKey);
      const hasDirectOverflow = directItems.length > OVERLAY_VISIBLE_LIMIT;
      const visibleDirectItems = (hasDirectOverflow && !isDirectExpanded)
        ? directItems.slice(0, OVERLAY_VISIBLE_LIMIT)
        : directItems;

      visibleDirectItems.forEach((item, idx) => {
        const card = document.createElement('div');
        card.className = 'capsule-card';

        const left = document.createElement('div');
        left.className = 'card-left';
        left.addEventListener('click', () => copyCandidateUrl(item.url, 'Media URL Copied'));

        const fmt = getDirectMediaFormat(item);
        const quality = item.quality || detectQualityFromUrl(item.url);
        const cleanName = getMediaCleanName(item.url);

        const badge = document.createElement('span');
        badge.className = 'card-badge';
        badge.textContent = fmt;
        if (fmt === 'MP4' || fmt === 'MKV' || fmt === 'WEBM') {
          badge.classList.add('gold');
        }

        const info = document.createElement('div');
        info.className = 'card-info';

        const title = document.createElement('div');
        title.className = 'card-title';
        title.textContent = quality ? `[${quality}] ${cleanName}` : cleanName;
        title.title = cleanName;

        const sub = document.createElement('div');
        sub.className = 'card-sub';
        let hostDomain = '';
        try {
          const u = new URL(item.url);
          hostDomain = u.hostname + (u.pathname.length > 25 ? u.pathname.slice(0, 25) + '...' : u.pathname);
        } catch {
          hostDomain = item.url;
        }
        sub.textContent = `${item.type || 'Direct Media'} • ${hostDomain}`;

        info.append(title, sub);
        left.append(badge, info);

        const right = document.createElement('div');
        right.className = 'card-actions';

        const sendBtn = document.createElement('button');
        sendBtn.type = 'button';
        sendBtn.className = 'action-btn';
        sendBtn.textContent = '⬇ Send';
        sendBtn.title = 'Send to Video Downloader';
        sendBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          sendCandidate(item, video, sendBtn, 'media');
        });

        const queueBtn = document.createElement('button');
        queueBtn.type = 'button';
        queueBtn.className = 'action-btn queue-btn';
        queueBtn.textContent = '＋ Queue';
        queueBtn.title = 'Add to Video Downloader Queue';
        queueBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          sendCandidate(item, video, queueBtn, 'media', 'queue');
        });

        const copyBtn = document.createElement('button');
        copyBtn.type = 'button';
        copyBtn.className = 'action-btn';
        copyBtn.textContent = '📋';
        copyBtn.title = 'Copy URL';
        copyBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          copyCandidateUrl(item.url, 'Media URL Copied');
        });

        right.append(sendBtn, queueBtn, copyBtn);
        card.append(left, right);
        capsuleList.appendChild(card);
      });

      if (hasDirectOverflow) {
        const hiddenCount = directItems.length - OVERLAY_VISIBLE_LIMIT;
        const toggleBtn = document.createElement('button');
        toggleBtn.type = 'button';
        toggleBtn.className = 'action-btn bme-show-more-btn';
        toggleBtn.style.width = '100%';
        toggleBtn.style.marginTop = '4px';
        toggleBtn.style.padding = '7px 10px';
        toggleBtn.style.justifyContent = 'center';
        toggleBtn.style.fontWeight = '600';
        toggleBtn.textContent = isDirectExpanded
          ? '▲ Show less'
          : `▼ Show more (+${hiddenCount} links)`;
        toggleBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          if (expandedOverlayTabs.has(directExpandKey)) {
            expandedOverlayTabs.delete(directExpandKey);
          } else {
            expandedOverlayTabs.add(directExpandKey);
          }
          renderCapsule(mediaData, video);
        });
        capsuleList.appendChild(toggleBtn);
      }

      return;
    } else {
      subFilterRow.style.display = 'none';
    }

    // View for Page URL
    if (activeTab === 'pageUrl') {
      capsuleList.innerHTML = '';
      capsuleItemCount.textContent = '1 item';
      const pageCard = document.createElement('div');
      pageCard.className = 'single-full-card';

      const badge = document.createElement('span');
      badge.className = 'card-badge';
      badge.textContent = '🔗 Page URL';
      badge.style.alignSelf = 'flex-start';

      const urlText = document.createElement('div');
      urlText.className = 'single-full-url';
      urlText.textContent = mediaData.pageUrl || '';
      urlText.title = 'Click to copy Page URL';
      urlText.addEventListener('click', () => copyCandidateUrl(mediaData.pageUrl, 'Page URL Copied'));

      const actions = document.createElement('div');
      actions.style.display = 'flex';
      actions.style.gap = '6px';
      actions.style.marginTop = '4px';

      const sendBtn = document.createElement('button');
      sendBtn.type = 'button';
      sendBtn.className = 'sub-btn';
      sendBtn.textContent = 'Send to Video Downloader';
      sendBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        sendCandidate({ url: mediaData.pageUrl, type: 'Page URL' }, video, sendBtn, 'page');
      });

      const copyBtn = document.createElement('button');
      copyBtn.type = 'button';
      copyBtn.className = 'action-btn';
      copyBtn.textContent = '📋 Copy';
      copyBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        copyCandidateUrl(mediaData.pageUrl, 'Page URL Copied');
      });

      actions.append(sendBtn, copyBtn);
      if (isPlaylistUrl(mediaData.pageUrl)) {
        const playlistBtn = document.createElement('button');
        playlistBtn.type = 'button';
        playlistBtn.className = 'sub-btn';
        playlistBtn.textContent = 'Send Playlist';
        playlistBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          sendCandidate({ url: mediaData.pageUrl, type: '📋 Playlist' }, video, playlistBtn, 'playlist');
        });
        actions.append(playlistBtn);
      }
      pageCard.append(badge, urlText, actions);
      capsuleList.appendChild(pageCard);
      return;
    }

    // View for Playlist
    if (activeTab === 'playlist') {
      capsuleList.innerHTML = '';
      capsuleItemCount.textContent = '1 playlist';
      const plCard = document.createElement('div');
      plCard.className = 'single-full-card';

      const badge = document.createElement('span');
      badge.className = 'card-badge';
      badge.textContent = '📋 Playlist';

      const urlText = document.createElement('div');
      urlText.className = 'single-full-url';
      urlText.textContent = mediaData.pageUrl || window.location.href;
      urlText.addEventListener('click', () => copyCandidateUrl(mediaData.pageUrl || window.location.href, 'Playlist URL Copied'));

      const actions = document.createElement('div');
      actions.style.display = 'flex';
      actions.style.gap = '6px';
      actions.style.marginTop = '4px';

      const sendBtn = document.createElement('button');
      sendBtn.type = 'button';
      sendBtn.className = 'sub-btn';
      sendBtn.textContent = 'Send Playlist to Video Downloader';
      sendBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        sendCandidate({ url: mediaData.pageUrl || window.location.href, type: '📋 Playlist' }, video, sendBtn, 'playlist');
      });

      const copyBtn = document.createElement('button');
      copyBtn.type = 'button';
      copyBtn.className = 'action-btn';
      copyBtn.textContent = '📋 Copy';
      copyBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        copyCandidateUrl(mediaData.pageUrl || window.location.href, 'Playlist URL Copied');
      });

      actions.append(sendBtn, copyBtn);
      plCard.append(badge, urlText, actions);
      capsuleList.appendChild(plCard);
      return;
    }

    // View for Referer
    if (activeTab === 'referer') {
      capsuleList.innerHTML = '';
      capsuleItemCount.textContent = '1 item';
      const refCard = document.createElement('div');
      refCard.className = 'single-full-card';

      const badge = document.createElement('span');
      badge.className = 'card-badge';
      badge.textContent = '🌐 Referer';
      badge.style.alignSelf = 'flex-start';

      const urlText = document.createElement('div');
      urlText.className = 'single-full-url';
      urlText.textContent = mediaData.referer || '';
      urlText.title = 'Click to copy Referer URL';
      urlText.addEventListener('click', () => copyCandidateUrl(mediaData.referer, 'Referer Copied'));

      const actions = document.createElement('div');
      actions.style.display = 'flex';
      actions.style.gap = '6px';
      actions.style.marginTop = '4px';

      const sendBtn = document.createElement('button');
      sendBtn.type = 'button';
      sendBtn.className = 'sub-btn';
      sendBtn.textContent = 'Send to Video Downloader';
      sendBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        sendCandidate({ url: mediaData.referer, type: 'Referer' }, video, sendBtn, 'media');
      });

      const copyBtn = document.createElement('button');
      copyBtn.type = 'button';
      copyBtn.className = 'action-btn';
      copyBtn.textContent = '📋 Copy';
      copyBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        copyCandidateUrl(mediaData.referer, 'Referer Copied');
      });

      actions.append(sendBtn, copyBtn);
      refCard.append(badge, urlText, actions);
      capsuleList.appendChild(refCard);
      return;
    }

    if (activeTab === 'streamCapture') {
      capsuleList.innerHTML = '';
      capsuleItemCount.textContent = 'Live Capture';
      renderStreamCaptureCard(video || activeVideo, mediaData);
      return;
    }

    // View for Direct Media / M3U8 / MPD
    capsuleList.innerHTML = '';
    const currentCategory = availableCategories.find((c) => c.id === activeTab);
    const itemsToDisplay = currentCategory ? currentCategory.items : [];

    capsuleItemCount.textContent = `${itemsToDisplay.length} item${itemsToDisplay.length === 1 ? '' : 's'}`;

    if (!itemsToDisplay || itemsToDisplay.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'empty-state';
      empty.textContent = 'No media found in this category.';
      capsuleList.appendChild(empty);
      return;
    }

    const isTabExpanded = expandedOverlayTabs.has(activeTab);
    const hasOverflowItems = itemsToDisplay.length > OVERLAY_VISIBLE_LIMIT;
    const visibleItems = (hasOverflowItems && !isTabExpanded)
      ? itemsToDisplay.slice(0, OVERLAY_VISIBLE_LIMIT)
      : itemsToDisplay;

    visibleItems.forEach((item, idx) => {
      const card = document.createElement('div');
      card.className = 'capsule-card';

      const left = document.createElement('div');
      left.className = 'card-left';
      left.addEventListener('click', () => copyCandidateUrl(item.url, 'Media URL Copied'));

      // Badge
      const badge = document.createElement('span');
      badge.className = 'card-badge';

      const isMasterItem = String(item.type || '').toLowerCase().includes('master playlist');
      if (isMasterItem) {
        card.style.borderColor = 'rgba(245, 197, 66, 0.72)';
        card.style.background = 'rgba(245, 197, 66, 0.09)';
      }

      let badgeText = '';
      if (activeTab === 'm3u8') {
        badgeText = isMasterItem ? '★ MASTER' : 'M3U8';
        badge.classList.add('gold');
      } else if (activeTab === 'mpd') {
        badgeText = isMasterItem ? '★ MASTER' : 'MPD';
        if (isMasterItem) badge.classList.add('gold');
      } else {
        const q = String(item.quality || '').trim();
        const match = /(\d{3,4})/.exec(q);
        const t = String(item.type || '').toLowerCase();
        if (t.includes('audio')) {
          badgeText = 'AUD';
        } else if (match) {
          badgeText = `${match[1]}p`;
        } else if (/4k/i.test(q)) {
          badgeText = '4K';
        } else {
          badgeText = item.url.includes('.mp4') ? 'MP4' : `#${idx + 1}`;
        }
      }
      badge.textContent = badgeText;

      // Info
      const info = document.createElement('div');
      info.className = 'card-info';

      const title = document.createElement('div');
      title.className = 'card-title';
      let titleText = item.type || 'Media Link';
      if (isMasterItem) {
        const qLabel = (item.quality && item.quality !== 'Quality Unknown') ? ` (${item.quality})` : '';
        titleText = `⭐ Master Playlist${qLabel} • Recommended`;
      } else if (item.quality && item.quality !== 'Quality Unknown') {
        titleText = `${item.quality} - ${item.type || 'Video'}`;
      }
      title.textContent = titleText;

      const sub = document.createElement('div');
      sub.className = 'card-sub';
      let hostDomain = '';
      try {
        const u = new URL(item.url);
        hostDomain = u.hostname + (u.pathname.length > 25 ? u.pathname.slice(0, 25) + '...' : u.pathname);
      } catch {
        hostDomain = item.url.slice(0, 35) + '...';
      }
      sub.textContent = hostDomain;

      info.append(title, sub);
      left.append(badge, info);

      // Actions
      const actions = document.createElement('div');
      actions.className = 'card-actions';

      const sendBtn = document.createElement('button');
      sendBtn.type = 'button';
      sendBtn.className = 'action-btn send-btn';
      sendBtn.innerHTML = '⬇ Send';
      sendBtn.title = 'Send to Video Downloader desktop app';
      sendBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        sendCandidate(item, video, sendBtn, 'media');
      });

      const queueBtn = document.createElement('button');
      queueBtn.type = 'button';
      queueBtn.className = 'action-btn';
      queueBtn.textContent = '＋ Queue';
      queueBtn.title = 'Add to the Video Downloader queue';
      queueBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        sendCandidate(item, video, queueBtn, 'media', 'queue');
      });

      const copyBtn = document.createElement('button');
      copyBtn.type = 'button';
      copyBtn.className = 'action-btn';
      copyBtn.textContent = '📋';
      copyBtn.title = 'Copy Link';
      copyBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        copyCandidateUrl(item.url, 'Media URL Copied');
      });

      actions.append(sendBtn, queueBtn, copyBtn);
      card.append(left, actions);
      capsuleList.appendChild(card);
    });

    if (hasOverflowItems) {
      const hiddenCount = itemsToDisplay.length - OVERLAY_VISIBLE_LIMIT;
      const toggleBtn = document.createElement('button');
      toggleBtn.type = 'button';
      toggleBtn.className = 'action-btn bme-show-more-btn';
      toggleBtn.style.width = '100%';
      toggleBtn.style.marginTop = '4px';
      toggleBtn.style.padding = '7px 10px';
      toggleBtn.style.justifyContent = 'center';
      toggleBtn.style.fontWeight = '600';
      toggleBtn.textContent = isTabExpanded
        ? '▲ Show less'
        : `▼ Show more (+${hiddenCount} links)`;
      toggleBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        if (expandedOverlayTabs.has(activeTab)) {
          expandedOverlayTabs.delete(activeTab);
        } else {
          expandedOverlayTabs.add(activeTab);
        }
        renderCapsule(mediaData, video);
      });
      capsuleList.appendChild(toggleBtn);
    }
  }

  function renderStreamCaptureCard(targetVideo, mediaData) {
    targetVideo = targetVideo || activeVideo || document.querySelector('video');
    const isDrm = Boolean((targetVideo && targetVideo.mediaKeys != null) || mediaData?.drmDetected);

    const card = document.createElement('div');
    card.className = 'capsule-card stream-capture-card';
    card.style.flexDirection = 'column';
    card.style.alignItems = 'stretch';
    card.style.gap = '10px';
    card.style.padding = '14px';

    const header = document.createElement('div');
    header.style.display = 'flex';
    header.style.justifyContent = 'space-between';
    header.style.alignItems = 'center';
    header.style.width = '100%';

    const titleBox = document.createElement('div');
    titleBox.style.display = 'flex';
    titleBox.style.alignItems = 'center';
    titleBox.style.gap = '8px';

    const iconBadge = document.createElement('span');
    iconBadge.className = 'card-badge';
    iconBadge.style.background = '#ef4444';
    iconBadge.style.color = '#fff';
    iconBadge.textContent = 'REC';

    const titleText = document.createElement('div');
    titleText.className = 'card-title';
    titleText.textContent = 'Stream Capture (Live / Blob / MSE)';
    titleBox.append(iconBadge, titleText);

    const statusBadge = document.createElement('span');
    statusBadge.className = 'card-sub';
    let resolution = 'Active Player';
    if (targetVideo && targetVideo.videoWidth && targetVideo.videoHeight) {
      resolution = `${targetVideo.videoWidth}x${targetVideo.videoHeight}`;
    }
    statusBadge.textContent = resolution;
    header.append(titleBox, statusBadge);
    card.appendChild(header);

    if (isDrm) {
      const drmBox = document.createElement('div');
      drmBox.className = 'stream-drm-warn';
      drmBox.style.background = 'rgba(239, 68, 68, 0.15)';
      drmBox.style.border = '1px solid rgba(239, 68, 68, 0.4)';
      drmBox.style.borderRadius = '6px';
      drmBox.style.padding = '10px';
      drmBox.style.fontSize = '12px';
      drmBox.style.color = '#fca5a5';
      drmBox.style.lineHeight = '1.4';
      drmBox.innerHTML = '<strong>🔒 DRM Security Alert:</strong> This player uses Digital Rights Management (DRM) encryption. Media streams are hardware-locked from source and cannot be captured or decrypted.';
      card.appendChild(drmBox);
      capsuleList.appendChild(card);
      return;
    }

    const descBox = document.createElement('div');
    descBox.className = 'card-sub';
    descBox.style.lineHeight = '1.4';
    descBox.textContent = 'Capture and record live video streams, blob/MSE memory streams, and WebRTC as a standard media file.';
    card.appendChild(descBox);

    const controlsBox = document.createElement('div');
    controlsBox.style.display = 'flex';
    controlsBox.style.justifyContent = 'space-between';
    controlsBox.style.alignItems = 'center';
    controlsBox.style.marginTop = '6px';
    controlsBox.style.width = '100%';

    const statsLabel = document.createElement('div');
    statsLabel.style.fontSize = '12px';
    statsLabel.style.fontWeight = 'bold';
    statsLabel.style.color = '#38bdf8';

    const actionBtn = document.createElement('button');
    actionBtn.type = 'button';
    actionBtn.className = 'action-btn send-btn';
    actionBtn.style.padding = '6px 14px';
    actionBtn.style.fontWeight = '600';

    const isRecording = activeStreamRecorder && activeStreamRecorder.state === 'recording';

    function updateStatsDisplay() {
      const mins = String(Math.floor(streamRecordSeconds / 60)).padStart(2, '0');
      const secs = String(streamRecordSeconds % 60).padStart(2, '0');
      const mb = (streamRecordBytes / (1024 * 1024)).toFixed(1);
      statsLabel.textContent = `⏱️ ${mins}:${secs} | 📦 ${mb} MB`;
    }

    if (isRecording) {
      actionBtn.textContent = '⏹️ Stop & Save Video';
      actionBtn.style.background = '#ef4444';
      updateStatsDisplay();
    } else {
      actionBtn.textContent = '🔴 Start Stream Capture';
      statsLabel.textContent = 'Ready to capture';
    }

    actionBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      if (activeStreamRecorder && activeStreamRecorder.state === 'recording') {
        try {
          activeStreamRecorder.stop();
        } catch {}
        clearInterval(streamRecordTimer);
        showStatus('✅ Processing and saving captured video...');
        setTimeout(() => {
          renderCapsule(cachedMedia, targetVideo);
        }, 500);
      } else {
        if (!targetVideo) {
          showStatus('❌ No active video player found.', true);
          return;
        }
        try {
          const stream = targetVideo.captureStream ? targetVideo.captureStream() : (targetVideo.mozCaptureStream ? targetVideo.mozCaptureStream() : null);
          if (!stream) {
            showStatus('⚠️ Browser does not support stream capture for this player.', true);
            return;
          }
          streamRecordChunks = [];
          streamRecordSeconds = 0;
          streamRecordBytes = 0;

          let mimeType = 'video/webm;codecs=vp9,opus';
          if (typeof MediaRecorder !== 'undefined') {
            if (!MediaRecorder.isTypeSupported(mimeType)) mimeType = 'video/webm';
            if (!MediaRecorder.isTypeSupported(mimeType)) mimeType = '';
          }
          const options = mimeType ? { mimeType } : {};
          activeStreamRecorder = new MediaRecorder(stream, options);

          activeStreamRecorder.ondataavailable = (event) => {
            if (event.data && event.data.size > 0) {
              streamRecordChunks.push(event.data);
              streamRecordBytes += event.data.size;
              updateStatsDisplay();
            }
          };

          activeStreamRecorder.onstop = () => {
            clearInterval(streamRecordTimer);
            if (streamRecordChunks.length > 0) {
              const recordedBlob = new Blob(streamRecordChunks, { type: mimeType || 'video/webm' });
              const downloadUrl = URL.createObjectURL(recordedBlob);
              const a = document.createElement('a');
              a.style.display = 'none';
              a.href = downloadUrl;
              a.download = `captured_stream_${Date.now()}.webm`;
              document.body.appendChild(a);
              a.click();
              setTimeout(() => {
                document.body.removeChild(a);
                URL.revokeObjectURL(downloadUrl);
              }, 4000);
            }
          };

          activeStreamRecorder.start(1000);
          streamRecordTimer = setInterval(() => {
            streamRecordSeconds++;
            updateStatsDisplay();
          }, 1000);

          showStatus('🔴 Stream capture started...');
          renderCapsule(cachedMedia, targetVideo);
        } catch (err) {
          console.error('Capture error:', err);
          showStatus('❌ Recording error: ' + err.message, true);
        }
      }
    });

    controlsBox.append(statsLabel, actionBtn);
    card.appendChild(controlsBox);
    capsuleList.appendChild(card);
  }

  let mediaLoadSeq = 0;

  async function loadMedia(video) {
    if (!video || isFetching) return;
    isFetching = true;
    const mySeq = ++mediaLoadSeq;
    try {
      const currentSrc = safeHttpUrl(video.currentSrc || video.getAttribute('src') || '');

      const isTopFrame = (window === window.top);
      // Kick off slow manifest/probe enrichment in background so the capsule populates immediately!
      const enrichPromise = runtimeMessage({ action: 'getOverlayCandidates', currentSrc }).catch(() => null);

      const [capResponse, topPageResponse, localPageData, refResponse] = await Promise.all([
        runtimeMessage({ action: 'getCapturedMediaUrls' }),
        (isTopFrame && typeof globalThis.extractMediaLinks === 'function')
          ? Promise.resolve({ ok: true, data: null })
          : runtimeMessage({ action: 'extractTopPageMedia' }),
        (async () => {
          try {
            if (typeof globalThis.extractMediaLinks === 'function') {
              return await globalThis.extractMediaLinks();
            }
          } catch {}
          return null;
        })(),
        runtimeMessage({ action: 'getReferer' })
      ]);

      if (mySeq !== mediaLoadSeq) return;

      // Combine page-scraped media from both top frame and local frame
      const topData = topPageResponse?.data || {};
      const localData = localPageData || {};

      const topMeta = topData.pageMetadata || {};
      const localMeta = localData.pageMetadata || {};
      const isGenericLocalTitle = !localMeta.title || /^(?:player|arrowtv player|video player|embed|watch)$/i.test(localMeta.title.trim());
      const mergedPageMetadata = {
        title: (!isGenericLocalTitle ? localMeta.title : (topMeta.title || localMeta.title)) || topMeta.title || '',
        thumbnail: topMeta.thumbnail || localMeta.thumbnail || '',
        duration: localMeta.duration || topMeta.duration || ''
      };

      const combinedPageData = {
        pageUrl: topData.pageUrl || localData.pageUrl || window.top?.location?.href || window.location.href,
        referer: refResponse?.referer || localData.referer || topData.referer || document.referrer || '',
        pageMetadata: mergedPageMetadata,
        m3u8: [...(topData.m3u8 || []), ...(localData.m3u8 || [])],
        mpd: [...(topData.mpd || []), ...(localData.mpd || [])],
        mp4: [...(topData.mp4 || []), ...(localData.mp4 || [])],
        subtitles: [...(topData.subtitles || []), ...(localData.subtitles || [])]
      };

      const buildAndRender = (netResponse) => {
        if (mySeq !== mediaLoadSeq) return;
        const netItems = [
          ...(Array.isArray(netResponse?.items) ? netResponse.items : []),
          ...(Array.isArray(capResponse?.urls) ? capResponse.urls : [])
        ];
        cachedMedia = mergeCapturedMedia(combinedPageData, netItems, combinedPageData.pageUrl, combinedPageData.referer);
        cachedMedia.pageMetadata = mergedPageMetadata;
        if (typeof globalThis.setKnownSubtitlesList === 'function' && Array.isArray(cachedMedia.subtitles)) {
          globalThis.setKnownSubtitlesList(cachedMedia.subtitles);
        }
        const liveDetected = (globalThis.detectActiveSubtitleTrack && globalThis.detectActiveSubtitleTrack(cachedMedia.subtitles, { liveOnly: true })) || '';
        const activeSubtitleUrl = liveDetected
          || localData?.activeSubtitleUrl
          || (globalThis.getActiveSubtitleUrl && globalThis.getActiveSubtitleUrl())
          || capResponse?.activeSubtitleUrl
          || netResponse?.activeSubtitleUrl
          || topData?.activeSubtitleUrl
          || '';
        cachedMedia.activeSubtitleUrl = activeSubtitleUrl;
        if (
          liveDetected
          && typeof globalThis.setCurrentActiveSubtitleUrl === 'function'
          && !isSameSubtitleUrl(globalThis.getActiveSubtitleUrl && globalThis.getActiveSubtitleUrl(), liveDetected)
        ) {
          globalThis.setCurrentActiveSubtitleUrl(liveDetected);
        }
        (cachedMedia.subtitles || []).forEach(item => {
          item.type = (item.type || '').replace(/\s*\(detected\)/i, '').trim();
          item.language = (item.language || '').replace(/\s*\(detected\)/i, '').trim();
        });
        renderCapsule(cachedMedia, video);
      };

      // Stage 1: Instant render from captured storage + page DOM (< 50ms)
      buildAndRender(null);

      // Stage 2: Background manifest enrichment & subtitle language resolution
      enrichPromise.then((netResponse) => {
        if (mySeq !== mediaLoadSeq) return;
        if (netResponse && Array.isArray(netResponse.items) && netResponse.items.length > 0) {
          buildAndRender(netResponse);
        }
        return resolveUnknownSubtitleLanguages(cachedMedia).then(async () => {
          if (mySeq !== mediaLoadSeq || !cachedMedia) return;
          if (typeof globalThis.setKnownSubtitlesList === 'function' && Array.isArray(cachedMedia.subtitles)) {
            globalThis.setKnownSubtitlesList(cachedMedia.subtitles);
          }
          if (typeof globalThis.resolveActiveSubtitleByCueAsync === 'function' && Array.isArray(cachedMedia.subtitles) && cachedMedia.subtitles.length > 0) {
            const matchedUrl = await globalThis.resolveActiveSubtitleByCueAsync(cachedMedia.subtitles).catch(() => '');
            if (mySeq === mediaLoadSeq && cachedMedia && matchedUrl) {
              cachedMedia.activeSubtitleUrl = matchedUrl;
            }
          }
          if (mySeq === mediaLoadSeq && cachedMedia) {
            renderCapsule(cachedMedia, video);
          }
        });
      }).catch(() => {});
    } catch (e) {
      console.error('Error loading media in overlay:', e);
    } finally {
      isFetching = false;
    }
  }

  // Bubble Drag and Click Handling
  mainBubble.addEventListener('pointerdown', (event) => {
    if (event.button !== 0 || dismissed) return;
    const rect = host.getBoundingClientRect();
    dragState = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      left: rect.left,
      top: rect.top,
      moved: false
    };
    try { mainBubble.setPointerCapture(event.pointerId); } catch {}
  });

  mainBubble.addEventListener('pointermove', (event) => {
    if (!dragState || dragState.pointerId !== event.pointerId) return;
    const deltaX = event.clientX - dragState.startX;
    const deltaY = event.clientY - dragState.startY;
    if (!dragState.moved && Math.hypot(deltaX, deltaY) < 5) return;
    if (!dragState.moved) {
      dragState.moved = true;
      mainBubble.classList.add('dragging');
      closeCapsule();
    }
    userPosition = clampPosition(dragState.left + deltaX, dragState.top + deltaY);
    positionAtUserPoint();
  });

  const finishDrag = (event) => {
    if (dragState?.pointerId !== event.pointerId) return;
    mainBubble.classList.remove('dragging');
    const wasMoved = dragState.moved;
    dragState = null;

    // If click without dragging, toggle capsule
    if (!wasMoved) {
      if (isCapsuleOpen) {
        closeCapsule();
      } else {
        if (activeVideo) loadMedia(activeVideo);
        openCapsule();
      }
    }
  };
  mainBubble.addEventListener('pointerup', finishDrag);
  mainBubble.addEventListener('pointercancel', finishDrag);

  // Hover Interactions with Grace Timer
  mainBubble.addEventListener('mouseenter', () => {
    clearTimeout(capsuleGraceTimer);
    if (activeVideo) loadMedia(activeVideo);
    openCapsule();
  });

  capsule.addEventListener('mouseenter', () => {
    clearTimeout(capsuleGraceTimer);
  });

  capsule.addEventListener('mouseleave', () => {
    clearTimeout(capsuleGraceTimer);
    if (capsule.querySelector('.sub-rename-row.open')) return;
    capsuleGraceTimer = setTimeout(() => {
      if (capsule.querySelector('.sub-rename-row.open')) return;
      closeCapsule();
    }, 650);
  });

  mainBubble.addEventListener('mouseleave', () => {
    clearTimeout(capsuleGraceTimer);
    if (capsule.querySelector('.sub-rename-row.open')) return;
    capsuleGraceTimer = setTimeout(() => {
      if (!capsule.matches(':hover') && !capsule.querySelector('.sub-rename-row.open')) {
        closeCapsule();
      }
    }, 650);
  });

  capsuleCloseBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    closeCapsule();
  });

  host.addEventListener('pointerenter', () => clearTimeout(hideTimer));
  host.addEventListener('pointerleave', () => {
    hideTimer = setTimeout(() => {
      if (!userPosition && (!activeVideo || activeVideo.paused)) hideOverlay();
    }, 900);
  });

  function hideOverlay() {
    host.style.visibility = 'hidden';
    closeCapsule();
  }

  function clampPosition(left, top) {
    const viewportWidth = window.innerWidth || document.documentElement.clientWidth;
    const viewportHeight = window.innerHeight || document.documentElement.clientHeight;
    return {
      x: Math.max(20, Math.min(left, viewportWidth - 68)),
      y: Math.max(20, Math.min(top, viewportHeight - 68))
    };
  }

  function positionAtUserPoint() {
    if (!userPosition || dismissed) return;
    const fullscreenElement = document.fullscreenElement;
    const fullscreenParent = fullscreenElement && activeVideo && fullscreenElement !== activeVideo && fullscreenElement.contains(activeVideo)
      ? fullscreenElement
      : null;
    const parent = fullscreenParent || document.documentElement;
    if (host.parentElement !== parent) parent.appendChild(host);
    host.style.position = fullscreenParent ? 'absolute' : 'fixed';
    const baseRect = fullscreenParent ? fullscreenParent.getBoundingClientRect() : { left: 0, top: 0 };
    const safePoint = clampPosition(userPosition.x, userPosition.y);
    userPosition = safePoint;
    host.style.left = `${safePoint.x - baseRect.left}px`;
    host.style.top = `${safePoint.y - baseRect.top}px`;
    host.style.visibility = 'visible';
    updateCapsuleDocking();
  }

  function positionOverlay(video) {
    if (dismissed || !overlayEnabled) {
      hideOverlay();
      return;
    }
    const fullscreenElement = document.fullscreenElement;
    if (fullscreenElement === video) {
      hideOverlay();
      return;
    }
    if (userPosition) {
      positionAtUserPoint();
      return;
    }
    if (!video?.isConnected) {
      hideOverlay();
      return;
    }
    const rect = video.getBoundingClientRect();
    const width = window.innerWidth || document.documentElement.clientWidth;
    const height = window.innerHeight || document.documentElement.clientHeight;
    if (rect.width < 80 || rect.height < 45 || rect.bottom <= 0 || rect.right <= 0 || rect.top >= height || rect.left >= width) {
      hideOverlay();
      return;
    }

    const fullscreenParent = fullscreenElement && fullscreenElement.contains(video) ? fullscreenElement : null;
    const parent = fullscreenParent || document.documentElement;
    if (host.parentElement !== parent) parent.appendChild(host);
    host.style.position = fullscreenParent ? 'absolute' : 'fixed';
    const baseRect = fullscreenParent ? fullscreenParent.getBoundingClientRect() : { left: 0, top: 0 };
    const left = Math.max(20, Math.min(rect.right - baseRect.left - 65, width - 68));
    const top = Math.max(20, Math.min(rect.top - baseRect.top + 25, height - 68));
    host.style.left = `${left}px`;
    host.style.top = `${top}px`;
    host.style.visibility = 'visible';
    updateCapsuleDocking();
  }

  function activate(video) {
    if (dismissed || !overlayEnabled) return;
    activeVideo = video;
    clearTimeout(hideTimer);
    loadMedia(video);
    positionOverlay(video);
  }

  function schedulePosition() {
    if (positionFrame) return;
    positionFrame = requestAnimationFrame(() => {
      positionFrame = 0;
      if (activeVideo) positionOverlay(activeVideo);
    });
  }

  function registerVideo(video) {
    if (!(video instanceof HTMLVideoElement) || registeredVideos.has(video)) return;
    registeredVideos.add(video);
    video.addEventListener('pointerenter', () => activate(video));
    video.addEventListener('play', () => activate(video));
    video.addEventListener('playing', () => activate(video));
    video.addEventListener('loadedmetadata', schedulePosition);
    video.addEventListener('timeupdate', schedulePosition);
    video.addEventListener('resize', schedulePosition);
    video.addEventListener('emptied', () => {
      if (activeVideo === video) {
        cachedMedia = null;
        closeCapsule();
      }
    });
    if (!video.paused && video.readyState >= HTMLMediaElement.HAVE_METADATA) activate(video);
  }

  function scanNode(node) {
    if (!node) return;
    if (node instanceof HTMLVideoElement) registerVideo(node);
    if (node instanceof Element && node.shadowRoot) observeRoot(node.shadowRoot);
    if (node.querySelectorAll) {
      for (const video of node.querySelectorAll('video')) registerVideo(video);
      for (const element of node.querySelectorAll('*')) {
        if (element.shadowRoot) observeRoot(element.shadowRoot);
      }
    }
  }

  function observeRoot(root) {
    if (!root || observedRoots.has(root)) return;
    observedRoots.add(root);
    scanNode(root);
    const observer = new MutationObserver((mutations) => {
      for (const mutation of mutations) {
        if (mutation.type === 'attributes') scanNode(mutation.target);
        for (const node of mutation.addedNodes) scanNode(node);
      }
      schedulePosition();
    });
    observer.observe(root, {
      subtree: true,
      childList: true,
      attributes: true,
      attributeFilter: ['src']
    });
  }

  try {
    chrome.runtime.onMessage.addListener((msg) => {
      if (msg && msg.action === 'activeSubtitleUpdated' && msg.url) {
        if (cachedMedia) {
          const exists = (cachedMedia.subtitles || []).some((s) => isSameSubtitleUrl((s && s.url) ? s.url : s, msg.url));
          const liveDetected = (globalThis.detectActiveSubtitleTrack && globalThis.detectActiveSubtitleTrack(cachedMedia.subtitles, { liveOnly: true })) || '';
          const preferredUrl = liveDetected || msg.url;
          const changed = !isSameSubtitleUrl(cachedMedia.activeSubtitleUrl, preferredUrl);
          cachedMedia.activeSubtitleUrl = preferredUrl;
          if (!exists && activeVideo) {
            loadMedia(activeVideo);
          } else if (changed && activeTab === 'subtitles' && activeVideo) {
            renderCapsule(cachedMedia, activeVideo);
          }
        }
      }
      if (msg && msg.action === 'bmeShowDownloadInterceptModal' && msg.initialData) {
        openInterceptDownloadModal(msg.initialData);
      }
    });
  } catch {}

  // =========================================================================
  // ===== In-Page Intercepted Download Manager Modal (IDM-Style Window) =====
  // =========================================================================
  const dlModalHost = document.createElement('div');
  dlModalHost.setAttribute('data-bme-download-intercept-host', '');
  dlModalHost.style.cssText = 'position:fixed;inset:0;z-index:2147483646;pointer-events:none;display:none;';
  const dlShadow = dlModalHost.attachShadow({ mode: 'closed' });

  const dlStyle = document.createElement('style');
  dlStyle.textContent = `
    :host {
      all: initial;
      direction: ltr;
      color-scheme: dark;
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
      --night: #0C0B16;
      --midnight: #10111F;
      --deep-navy: #192240;
      --navy: #22364F;
      --storm-blue: #385474;
      --cloud-blue: #6D8BA7;
      --mist-blue: #8BB0CC;
      --ice-blue: #CEDFF3;
      --accent: #3b82f6;
      --accent-hover: #60a5fa;
      --success: #10b981;
      --warning: #f59e0b;
      --danger: #ef4444;
      color: var(--ice-blue);
    }
    * {
      box-sizing: border-box;
    }
    .dl-backdrop {
      position: fixed;
      inset: 0;
      background: rgba(12, 11, 22, 0.58);
      backdrop-filter: blur(4px);
      -webkit-backdrop-filter: blur(4px);
      display: flex;
      align-items: center;
      justify-content: center;
      pointer-events: auto;
      opacity: 0;
      transition: opacity .22s ease;
    }
    .dl-backdrop.visible {
      opacity: 1;
    }
    .dl-backdrop.minimized-mode {
      background: transparent;
      backdrop-filter: none;
      -webkit-backdrop-filter: none;
      pointer-events: none;
    }
    .dl-window {
      position: fixed;
      width: 520px;
      max-width: calc(100vw - 28px);
      max-height: calc(100vh - 32px);
      background: linear-gradient(145deg, rgba(25, 34, 64, 0.97), rgba(16, 17, 31, 0.99));
      backdrop-filter: blur(18px);
      -webkit-backdrop-filter: blur(18px);
      border: 1.5px solid rgba(139, 176, 204, 0.5);
      border-radius: 20px;
      box-shadow: 0 18px 48px rgba(12, 11, 22, 0.95), inset 0 1px 0 rgba(206, 223, 243, 0.22);
      display: flex;
      flex-direction: column;
      overflow: hidden;
      pointer-events: auto;
      transform: scale(0.95) translateY(8px);
      transition: transform .22s cubic-bezier(.16, 1, .3, 1), opacity .22s ease;
    }
    .dl-backdrop.visible .dl-window {
      transform: scale(1) translateY(0);
    }
    .dl-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 12px 16px;
      background: linear-gradient(135deg, rgba(56, 84, 116, 0.42), rgba(12, 11, 22, 0.72));
      border-bottom: 1px solid rgba(139, 176, 204, 0.28);
      cursor: grab;
      user-select: none;
    }
    .dl-header:active {
      cursor: grabbing;
    }
    .dl-brand {
      display: flex;
      align-items: center;
      gap: 9px;
      font-size: 13.5px;
      font-weight: 700;
      color: var(--ice-blue);
      letter-spacing: 0.3px;
    }
    .dl-brand-icon {
      width: 28px;
      height: 28px;
      border-radius: 8px;
      background: linear-gradient(135deg, var(--storm-blue), var(--navy));
      border: 1px solid rgba(206, 223, 243, 0.4);
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 15px;
      box-shadow: 0 2px 8px rgba(0, 0, 0, 0.35);
    }
    .dl-header-actions {
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .dl-icon-btn {
      width: 26px;
      height: 26px;
      border-radius: 8px;
      border: 1px solid rgba(109, 139, 167, 0.4);
      background: rgba(34, 54, 79, 0.55);
      color: var(--mist-blue);
      font-size: 13px;
      display: flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      transition: all .16s ease;
      padding: 0;
    }
    .dl-icon-btn:hover {
      background: rgba(56, 84, 116, 0.8);
      border-color: var(--ice-blue);
      color: #fff;
    }
    .dl-icon-btn.close:hover {
      background: rgba(239, 68, 68, 0.28);
      border-color: rgba(239, 68, 68, 0.75);
      color: #fca5a5;
    }
    .dl-body {
      padding: 15px 16px;
      display: flex;
      flex-direction: column;
      gap: 12px;
      overflow-y: auto;
      max-height: calc(100vh - 155px);
    }
    .dl-file-summary {
      display: flex;
      align-items: center;
      gap: 12px;
      padding: 11px 13px;
      border-radius: 14px;
      background: linear-gradient(132deg, rgba(56, 84, 116, 0.34), rgba(25, 34, 64, 0.78));
      border: 1px solid rgba(139, 176, 204, 0.32);
    }
    .dl-ext-badge {
      min-width: 52px;
      height: 46px;
      padding: 0 8px;
      border-radius: 12px;
      background: linear-gradient(135deg, var(--storm-blue), var(--deep-navy));
      border: 1px solid rgba(206, 223, 243, 0.45);
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      font-size: 11px;
      font-weight: 800;
      color: var(--ice-blue);
      letter-spacing: 0.6px;
      box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.15);
    }
    .dl-summary-info {
      flex: 1;
      min-width: 0;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    .dl-summary-url {
      font-size: 11px;
      color: var(--mist-blue);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .dl-badges-row {
      display: flex;
      align-items: center;
      flex-wrap: wrap;
      gap: 6px;
    }
    .dl-pill-badge {
      padding: 2px 8px;
      border-radius: 8px;
      font-size: 11px;
      font-weight: 600;
      background: rgba(34, 54, 79, 0.78);
      border: 1px solid rgba(139, 176, 204, 0.36);
      color: var(--ice-blue);
    }
    .dl-pill-badge.fast {
      background: rgba(16, 185, 129, 0.16);
      border-color: rgba(16, 185, 129, 0.5);
      color: #6ee7b7;
    }
    .dl-field-group {
      display: flex;
      flex-direction: column;
      gap: 5px;
    }
    .dl-label {
      font-size: 11.5px;
      font-weight: 600;
      color: var(--mist-blue);
      display: flex;
      align-items: center;
      justify-content: space-between;
    }
    .dl-input-row {
      display: flex;
      align-items: center;
      gap: 7px;
    }
    .dl-input {
      flex: 1;
      min-width: 0;
      padding: 8px 11px;
      border-radius: 10px;
      border: 1px solid rgba(109, 139, 167, 0.48);
      background: rgba(12, 11, 22, 0.72);
      color: var(--ice-blue);
      font-size: 12.5px;
      outline: none;
      transition: border-color .16s, box-shadow .16s;
      user-select: text;
    }
    .dl-input:focus {
      border-color: var(--ice-blue);
      box-shadow: 0 0 0 2px rgba(139, 176, 204, 0.22);
    }
    .dl-btn {
      padding: 8px 13px;
      border-radius: 10px;
      border: 1px solid rgba(139, 176, 204, 0.45);
      background: linear-gradient(122deg, var(--storm-blue) 0%, var(--navy) 48%, var(--deep-navy) 100%);
      color: var(--ice-blue);
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      white-space: nowrap;
      transition: all .18s ease;
    }
    .dl-btn:hover:not(:disabled) {
      background: linear-gradient(122deg, var(--cloud-blue) 0%, var(--storm-blue) 48%, var(--navy) 100%);
      border-color: rgba(206, 223, 243, 0.8);
      color: #fff;
    }
    .dl-btn:disabled {
      opacity: 0.55;
      cursor: wait;
    }
    .dl-btn.primary {
      background: linear-gradient(135deg, #2563eb, var(--storm-blue));
      border-color: rgba(206, 223, 243, 0.85);
      color: #fff;
      box-shadow: 0 4px 14px rgba(37, 99, 235, 0.35);
    }
    .dl-btn.primary:hover:not(:disabled) {
      background: linear-gradient(135deg, #3b82f6, var(--cloud-blue));
      box-shadow: 0 6px 18px rgba(59, 130, 246, 0.48);
    }
    .dl-btn.success {
      background: linear-gradient(135deg, #059669, #047857);
      border-color: rgba(110, 231, 183, 0.7);
      color: #fff;
    }
    .dl-btn.danger {
      background: rgba(239, 68, 68, 0.18);
      border-color: rgba(239, 68, 68, 0.55);
      color: #fca5a5;
    }
    .dl-btn.danger:hover:not(:disabled) {
      background: rgba(239, 68, 68, 0.32);
      border-color: #f87171;
      color: #fff;
    }
    .dl-conn-selector {
      display: flex;
      gap: 6px;
    }
    .dl-conn-option {
      flex: 1;
      padding: 6px 8px;
      border-radius: 9px;
      border: 1px solid rgba(109, 139, 167, 0.38);
      background: rgba(25, 34, 64, 0.65);
      color: var(--mist-blue);
      font-size: 11.5px;
      font-weight: 700;
      text-align: center;
      cursor: pointer;
      transition: all .15s ease;
    }
    .dl-conn-option:hover {
      border-color: var(--ice-blue);
      color: var(--ice-blue);
    }
    .dl-conn-option.active {
      background: linear-gradient(135deg, var(--storm-blue), var(--accent));
      border-color: var(--ice-blue);
      color: #fff;
      box-shadow: 0 2px 10px rgba(59, 130, 246, 0.3);
    }
    .dl-duplicate-alert {
      padding: 10px 12px;
      border-radius: 12px;
      background: linear-gradient(135deg, rgba(245, 158, 11, 0.16), rgba(34, 54, 79, 0.75));
      border: 1px solid rgba(245, 158, 11, 0.6);
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .dl-duplicate-title {
      font-size: 12px;
      font-weight: 700;
      color: #fcd34d;
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .dl-duplicate-meta {
      font-size: 11px;
      color: var(--ice-blue);
      line-height: 1.4;
      word-break: break-all;
    }
    .dl-duplicate-modes {
      display: flex;
      gap: 6px;
      flex-wrap: wrap;
    }
    .dl-mode-chip {
      padding: 5px 9px;
      border-radius: 8px;
      border: 1px solid rgba(139, 176, 204, 0.4);
      background: rgba(16, 17, 31, 0.7);
      color: var(--ice-blue);
      font-size: 11px;
      font-weight: 600;
      cursor: pointer;
    }
    .dl-mode-chip.active {
      background: rgba(245, 158, 11, 0.28);
      border-color: #fbbf24;
      color: #fff;
    }
    /* Progress & Telemetry View */
    .dl-progress-wrap {
      display: flex;
      flex-direction: column;
      gap: 7px;
      padding: 12px;
      border-radius: 14px;
      background: rgba(12, 11, 22, 0.6);
      border: 1px solid rgba(109, 139, 167, 0.32);
    }
    .dl-progress-top {
      display: flex;
      align-items: baseline;
      justify-content: space-between;
    }
    .dl-percent-big {
      font-size: 20px;
      font-weight: 800;
      color: var(--ice-blue);
    }
    .dl-status-tag {
      font-size: 11.5px;
      font-weight: 600;
      color: var(--mist-blue);
    }
    .dl-bar-track {
      width: 100%;
      height: 12px;
      border-radius: 999px;
      background: rgba(25, 34, 64, 0.9);
      border: 1px solid rgba(109, 139, 167, 0.35);
      overflow: hidden;
    }
    .dl-bar-fill {
      height: 100%;
      width: 0%;
      border-radius: 999px;
      background: linear-gradient(90deg, var(--storm-blue), var(--accent), #38bdf8);
      box-shadow: 0 0 12px rgba(59, 130, 246, 0.6);
      transition: width .18s ease;
    }
    .dl-metrics-grid {
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 8px;
    }
    .dl-metric-card {
      padding: 8px 10px;
      border-radius: 11px;
      background: rgba(25, 34, 64, 0.62);
      border: 1px solid rgba(109, 139, 167, 0.28);
      display: flex;
      flex-direction: column;
      gap: 2px;
    }
    .dl-metric-label {
      font-size: 10.5px;
      color: var(--mist-blue);
    }
    .dl-metric-value {
      font-size: 13px;
      font-weight: 700;
      color: var(--ice-blue);
    }
    .dl-connections-box {
      padding: 10px 12px;
      border-radius: 12px;
      background: rgba(12, 11, 22, 0.52);
      border: 1px solid rgba(109, 139, 167, 0.26);
      display: flex;
      flex-direction: column;
      gap: 7px;
    }
    .dl-conn-grid {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 6px;
    }
    .dl-conn-cell {
      padding: 5px 6px;
      border-radius: 8px;
      background: rgba(25, 34, 64, 0.72);
      border: 1px solid rgba(109, 139, 167, 0.25);
      display: flex;
      flex-direction: column;
      gap: 3px;
    }
    .dl-conn-cell-top {
      display: flex;
      justify-content: space-between;
      font-size: 9.5px;
      color: var(--mist-blue);
      font-weight: 600;
    }
    .dl-conn-mini-track {
      height: 5px;
      border-radius: 4px;
      background: rgba(12, 11, 22, 0.85);
      overflow: hidden;
    }
    .dl-conn-mini-fill {
      height: 100%;
      width: 0%;
      background: linear-gradient(90deg, var(--cloud-blue), #38bdf8);
      transition: width .15s ease;
    }
    .dl-conn-mini-fill.done {
      background: var(--success);
    }
    .dl-footer {
      display: flex;
      align-items: center;
      justify-content: flex-end;
      flex-wrap: wrap;
      gap: 8px;
      padding: 11px 16px;
      background: rgba(12, 11, 22, 0.65);
      border-top: 1px solid rgba(109, 139, 167, 0.26);
    }
    /* Non-blocking handoff confirmation badge */
    .dl-handoff-notice {
      position: fixed;
      right: 22px;
      bottom: 22px;
      max-width: min(420px, calc(100vw - 44px));
      padding: 9px 14px;
      border-radius: 999px;
      background: linear-gradient(135deg, var(--storm-blue), var(--navy), var(--deep-navy));
      border: 1.5px solid rgba(206, 223, 243, 0.65);
      box-shadow: 0 10px 28px rgba(12, 11, 22, 0.92);
      color: var(--ice-blue);
      font-size: 12px;
      font-weight: 700;
      display: none;
      align-items: center;
      gap: 8px;
      pointer-events: none;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .dl-handoff-notice.visible {
      display: inline-flex;
    }
  `;

  const dlBackdrop = document.createElement('div');
  dlBackdrop.className = 'dl-backdrop';
  const dlWindow = document.createElement('div');
  dlWindow.className = 'dl-window';
  const dlHandoffNotice = document.createElement('div');
  dlHandoffNotice.className = 'dl-handoff-notice';
  dlBackdrop.appendChild(dlWindow);
  dlShadow.append(dlStyle, dlBackdrop, dlHandoffNotice);

  let dlHandoffHideTimer = 0;
  let dlModalHideTimer = 0;

  let dlState = {
    phase: 'prepare', // 'prepare' | 'error'
    url: '',
    referer: '',
    filename: '',
    extension: 'FILE',
    folder: '',
    sizeBytes: 0,
    sizeFormatted: 'Checking...',
    supportsRanges: true,
    isTorrent: false,
    maxDownloadLimit: '',
    maxUploadLimit: '',
    connections: 8,
    duplicateMode: 'rename',
    duplicate: null,
    errorText: '',
    dragOffset: null
  };

  function sendDirectBridgeAction(payload) {
    return new Promise((resolve) => {
      try {
        chrome.runtime.sendMessage(
          { action: 'directDownloadRequest', payload },
          (response) => {
            if (chrome.runtime.lastError) {
              resolve({ ok: false, error: chrome.runtime.lastError.message || 'Extension communication failed' });
              return;
            }
            resolve(response || { ok: false, error: 'No response from background' });
          }
        );
      } catch (err) {
        resolve({ ok: false, error: err?.message || 'Send failed' });
      }
    });
  }

  function closeInterceptDownloadModal(handoffMessage = '') {
    clearTimeout(dlModalHideTimer);
    dlBackdrop.classList.remove('visible');
    dlBackdrop.style.display = 'none';
    if (handoffMessage) {
      clearTimeout(dlHandoffHideTimer);
      dlModalHost.style.display = 'block';
      dlHandoffNotice.textContent = handoffMessage;
      dlHandoffNotice.classList.add('visible');
      dlHandoffHideTimer = setTimeout(() => {
        dlHandoffNotice.classList.remove('visible');
        if (!dlBackdrop.classList.contains('visible')) {
          dlModalHost.style.display = 'none';
        }
      }, 2400);
    } else {
      dlHandoffNotice.classList.remove('visible');
      dlModalHideTimer = setTimeout(() => {
        if (!dlBackdrop.classList.contains('visible') && !dlHandoffNotice.classList.contains('visible')) {
          dlModalHost.style.display = 'none';
        }
      }, 180);
    }
  }

  function attachHeaderDrag(headerEl) {
    headerEl.addEventListener('pointerdown', (e) => {
      if (e.target.closest('button')) return;
      const rect = dlWindow.getBoundingClientRect();
      dlState.dragOffset = {
        dx: e.clientX - rect.left,
        dy: e.clientY - rect.top
      };
      dlWindow.style.left = `${rect.left}px`;
      dlWindow.style.top = `${rect.top}px`;
      dlWindow.style.transform = 'none';
      headerEl.setPointerCapture(e.pointerId);
    });
    headerEl.addEventListener('pointermove', (e) => {
      if (!dlState.dragOffset) return;
      const maxX = Math.max(20, window.innerWidth - dlWindow.offsetWidth - 10);
      const maxY = Math.max(20, window.innerHeight - dlWindow.offsetHeight - 10);
      const nx = Math.min(maxX, Math.max(10, e.clientX - dlState.dragOffset.dx));
      const ny = Math.min(maxY, Math.max(10, e.clientY - dlState.dragOffset.dy));
      dlWindow.style.left = `${nx}px`;
      dlWindow.style.top = `${ny}px`;
    });
    const endDrag = () => { dlState.dragOffset = null; };
    headerEl.addEventListener('pointerup', endDrag);
    headerEl.addEventListener('pointercancel', endDrag);
  }

  function isMagnetUri(url) {
    const text = String(url || '').trim().toLowerCase();
    return text.startsWith('magnet:?') && text.includes('xt=urn:bt');
  }

  function isTorrentSourceUrl(url) {
    const text = String(url || '').trim();
    if (!text) return false;
    if (isMagnetUri(text)) return true;
    try {
      const parsed = new URL(text, window.location.href);
      return parsed.pathname.toLowerCase().endsWith('.torrent');
    } catch {
      return text.toLowerCase().endsWith('.torrent');
    }
  }

  async function openInterceptDownloadModal(initialData) {
    clearTimeout(dlModalHideTimer);
    clearTimeout(dlHandoffHideTimer);
    dlHandoffNotice.classList.remove('visible');
    if (!dlModalHost.isConnected && document.documentElement) {
      document.documentElement.appendChild(dlModalHost);
    }
    const isTor = isTorrentSourceUrl(initialData.url);
    const rawName = initialData.filename || getMediaCleanName(initialData.url) || (isTor ? 'Torrent-Package' : 'download.bin');
    const extMatch = String(rawName).match(/\.([a-z0-9]{1,8})$/i);
    dlState = {
      phase: 'prepare',
      url: initialData.url || '',
      referer: initialData.referer || window.location.href,
      filename: rawName,
      extension: isMagnetUri(initialData.url) ? 'MAGNET' : (isTor ? 'TORRENT' : (extMatch ? extMatch[1].toUpperCase() : 'FILE')),
      folder: '',
      sizeBytes: Number(initialData.file_size || 0),
      sizeFormatted: isTor ? 'BitTorrent / Magnet P2P' : (initialData.file_size > 0 ? `${(initialData.file_size / (1024 * 1024)).toFixed(2)} MB` : 'Probing server...'),
      supportsRanges: !isTor,
      isTorrent: isTor,
      maxDownloadLimit: '',
      maxUploadLimit: '',
      connections: 8,
      duplicateMode: 'rename',
      duplicate: null,
      errorText: '',
      dragOffset: null
    };

    dlWindow.style.left = '';
    dlWindow.style.top = '';
    dlWindow.style.transform = '';
    dlWindow.style.display = 'flex';
    dlBackdrop.style.display = 'flex';
    dlModalHost.style.display = 'block';
    requestAnimationFrame(() => dlBackdrop.classList.add('visible'));
    renderInterceptModal();

    const prepared = await sendDirectBridgeAction({
      sub_action: 'prepare',
      url: dlState.url,
      referer: dlState.referer,
      filename: initialData.filename || '',
      file_size: initialData.file_size || 0,
      mime: initialData.mime || ''
    });

    if (prepared && prepared.ok && dlState.phase === 'prepare') {
      dlState.filename = prepared.filename || dlState.filename;
      dlState.extension = prepared.extension || dlState.extension;
      dlState.folder = prepared.folder || dlState.folder;
      dlState.sizeBytes = Number(prepared.size_bytes || dlState.sizeBytes);
      dlState.sizeFormatted = prepared.size_formatted || dlState.sizeFormatted;
      dlState.isTorrent = Boolean(prepared.is_torrent || dlState.isTorrent);
      dlState.supportsRanges = Boolean(prepared.supports_ranges) && !dlState.isTorrent;
      dlState.maxDownloadLimit = prepared.max_download_limit || '';
      dlState.maxUploadLimit = prepared.max_upload_limit || '';
      dlState.connections = dlState.supportsRanges ? 8 : 1;
      dlState.duplicate = prepared.duplicate || null;
      renderInterceptModal();
    } else if (prepared && !prepared.ok && dlState.phase === 'prepare') {
      dlState.sizeFormatted = dlState.isTorrent ? 'P2P Swarm' : 'Unknown size';
      renderInterceptModal();
    }
  }

  async function refreshDuplicateCheck() {
    if (!dlState.folder || !dlState.filename) return;
    const res = await sendDirectBridgeAction({
      sub_action: 'check_duplicate',
      url: dlState.url,
      folder: dlState.folder,
      filename: dlState.filename
    });
    if (res && res.ok && dlState.phase === 'prepare') {
      dlState.duplicate = res.duplicate || null;
      dlState.filename = res.filename || dlState.filename;
      renderInterceptModal();
    }
  }

  async function startInPageDirectDownload(triggerBtn) {
    dlState.errorText = '';
    if (triggerBtn) {
      triggerBtn.disabled = true;
      triggerBtn.textContent = '⏳ Starting...';
    }

    const res = await sendDirectBridgeAction({
      sub_action: 'start',
      url: dlState.url,
      referer: dlState.referer,
      filename: dlState.filename,
      folder: dlState.folder,
      connections: dlState.connections,
      duplicate_mode: dlState.duplicateMode,
      size_bytes: dlState.sizeBytes,
      supports_ranges: dlState.supportsRanges,
      max_download_limit: dlState.maxDownloadLimit || '',
      max_upload_limit: dlState.maxUploadLimit || ''
    });

    if (triggerBtn) {
      triggerBtn.disabled = false;
      triggerBtn.textContent = '⬇ Start Download Now';
    }

    if (!res || !res.ok || !res.job_id) {
      dlState.phase = 'error';
      dlState.errorText = res?.error || 'Could not start download. Make sure Video Downloader is running.';
      renderInterceptModal();
      return;
    }

    const startedName = res.job?.filename || dlState.filename || 'Download';
    showStatus('Download started in Video Downloader.');
    closeInterceptDownloadModal(`⬇ Downloading in Video Downloader: ${startedName}`);
  }

  function renderInterceptModal() {
    dlWindow.replaceChildren();

    // Header
    const header = document.createElement('div');
    header.className = 'dl-header';
    const brand = document.createElement('div');
    brand.className = 'dl-brand';
    const brandIcon = document.createElement('div');
    brandIcon.className = 'dl-brand-icon';
    brandIcon.textContent = '⬇';
    const brandTitle = document.createElement('span');
    brandTitle.textContent = dlState.phase === 'prepare'
      ? 'Direct Download Manager'
      : 'Download Error';
    brand.append(brandIcon, brandTitle);

    const headerActions = document.createElement('div');
    headerActions.className = 'dl-header-actions';
    const closeBtn = document.createElement('button');
    closeBtn.className = 'dl-icon-btn close';
    closeBtn.title = 'Close';
    closeBtn.textContent = '✕';
    closeBtn.addEventListener('click', () => {
      closeInterceptDownloadModal();
    });
    headerActions.appendChild(closeBtn);
    header.append(brand, headerActions);
    attachHeaderDrag(header);

    const body = document.createElement('div');
    body.className = 'dl-body';
    const footer = document.createElement('div');
    footer.className = 'dl-footer';

    if (dlState.phase === 'prepare') {
      // Summary Card
      const summary = document.createElement('div');
      summary.className = 'dl-file-summary';
      const extBadge = document.createElement('div');
      extBadge.className = 'dl-ext-badge';
      extBadge.textContent = dlState.extension || 'FILE';
      const summaryInfo = document.createElement('div');
      summaryInfo.className = 'dl-summary-info';
      const badgesRow = document.createElement('div');
      badgesRow.className = 'dl-badges-row';
      const sizeBadge = document.createElement('span');
      sizeBadge.className = 'dl-pill-badge';
      sizeBadge.textContent = `📦 Size: ${dlState.sizeFormatted}`;
      const rangeBadge = document.createElement('span');
      rangeBadge.className = 'dl-pill-badge' + ((dlState.supportsRanges || dlState.isTorrent) ? ' fast' : '');
      rangeBadge.textContent = dlState.isTorrent
        ? '🧲 P2P BitTorrent / Magnet (DHT + PEX + Trackers)'
        : dlState.supportsRanges
          ? '⚡ Multi-Connection Supported'
          : '🔗 Single Stream';
      badgesRow.append(sizeBadge, rangeBadge);
      const urlText = document.createElement('div');
      urlText.className = 'dl-summary-url';
      urlText.textContent = dlState.url;
      summaryInfo.append(badgesRow, urlText);
      summary.append(extBadge, summaryInfo);
      body.appendChild(summary);

      // File Name Input
      const nameGroup = document.createElement('div');
      nameGroup.className = 'dl-field-group';
      const nameLabel = document.createElement('label');
      nameLabel.className = 'dl-label';
      nameLabel.textContent = 'File Name';
      const nameInput = document.createElement('input');
      nameInput.className = 'dl-input';
      nameInput.type = 'text';
      nameInput.value = dlState.filename;
      nameInput.addEventListener('input', () => {
        dlState.filename = nameInput.value.trim() || dlState.filename;
      });
      nameInput.addEventListener('change', () => refreshDuplicateCheck());
      nameGroup.append(nameLabel, nameInput);
      body.appendChild(nameGroup);

      // Folder Path & Browse
      const folderGroup = document.createElement('div');
      folderGroup.className = 'dl-field-group';
      const folderLabel = document.createElement('label');
      folderLabel.className = 'dl-label';
      folderLabel.textContent = 'Save Folder Location';
      const folderRow = document.createElement('div');
      folderRow.className = 'dl-input-row';
      const folderInput = document.createElement('input');
      folderInput.className = 'dl-input';
      folderInput.type = 'text';
      folderInput.value = dlState.folder || 'Default Downloads Folder';
      folderInput.addEventListener('change', () => {
        dlState.folder = folderInput.value.trim();
        refreshDuplicateCheck();
      });
      const browseBtn = document.createElement('button');
      browseBtn.className = 'dl-btn';
      browseBtn.type = 'button';
      browseBtn.textContent = '📁 Browse...';
      browseBtn.addEventListener('click', async () => {
        browseBtn.disabled = true;
        browseBtn.textContent = 'Opening...';
        const res = await sendDirectBridgeAction({
          sub_action: 'browse_folder',
          url: dlState.url,
          folder: dlState.folder,
          filename: dlState.filename
        });
        browseBtn.disabled = false;
        browseBtn.textContent = '📁 Browse...';
        if (res && res.ok && res.folder) {
          dlState.folder = res.folder;
          dlState.duplicate = res.duplicate || null;
          renderInterceptModal();
        }
      });
      folderRow.append(folderInput, browseBtn);
      folderGroup.append(folderLabel, folderRow);
      body.appendChild(folderGroup);

      // Parallel Connections Selector
      if (dlState.supportsRanges && !dlState.isTorrent) {
        const connGroup = document.createElement('div');
        connGroup.className = 'dl-field-group';
        const connLabel = document.createElement('label');
        connLabel.className = 'dl-label';
        connLabel.textContent = 'Parallel Connections';
        const connSelector = document.createElement('div');
        connSelector.className = 'dl-conn-selector';
        for (const count of [1, 4, 8, 16]) {
          const opt = document.createElement('div');
          opt.className = 'dl-conn-option' + (dlState.connections === count ? ' active' : '');
          opt.textContent = `${count}x Connections`;
          opt.addEventListener('click', () => {
            dlState.connections = count;
            renderInterceptModal();
          });
          connSelector.appendChild(opt);
        }
        connGroup.append(connLabel, connSelector);
        body.appendChild(connGroup);
      }

      // P2P Speed Limits (Download & Upload) for Torrents / Magnets
      if (dlState.isTorrent) {
        const limitsRow = document.createElement('div');
        limitsRow.style.cssText = 'display:grid;grid-template-columns:1fr 1fr;gap:10px;';

        const dlLimGroup = document.createElement('div');
        dlLimGroup.className = 'dl-field-group';
        const dlLimLabel = document.createElement('label');
        dlLimLabel.className = 'dl-label';
        dlLimLabel.textContent = 'Max DL Speed (e.g. 5M, 0=Full)';
        const dlLimInput = document.createElement('input');
        dlLimInput.className = 'dl-input';
        dlLimInput.type = 'text';
        dlLimInput.placeholder = 'Unlimited (0)';
        dlLimInput.value = dlState.maxDownloadLimit || '';
        dlLimInput.addEventListener('input', () => {
          dlState.maxDownloadLimit = dlLimInput.value.trim();
        });
        dlLimGroup.append(dlLimLabel, dlLimInput);

        const ulLimGroup = document.createElement('div');
        ulLimGroup.className = 'dl-field-group';
        const ulLimLabel = document.createElement('label');
        ulLimLabel.className = 'dl-label';
        ulLimLabel.textContent = 'Max UL Speed (e.g. 500K, 0=Full)';
        const ulLimInput = document.createElement('input');
        ulLimInput.className = 'dl-input';
        ulLimInput.type = 'text';
        ulLimInput.placeholder = 'Unlimited (0)';
        ulLimInput.value = dlState.maxUploadLimit || '';
        ulLimInput.addEventListener('input', () => {
          dlState.maxUploadLimit = ulLimInput.value.trim();
        });
        ulLimGroup.append(ulLimLabel, ulLimInput);

        limitsRow.append(dlLimGroup, ulLimGroup);
        body.appendChild(limitsRow);
      }

      // Duplicate / Previous Download Alert Banner
      if (dlState.duplicate && dlState.duplicate.exists) {
        const dupAlert = document.createElement('div');
        dupAlert.className = 'dl-duplicate-alert';
        const dupTitle = document.createElement('div');
        dupTitle.className = 'dl-duplicate-title';
        dupTitle.textContent = '⚠️ Previously Downloaded File Detected';
        const dupMeta = document.createElement('div');
        dupMeta.className = 'dl-duplicate-meta';
        const metaParts = [];
        if (dlState.duplicate.existing_path) metaParts.push(`Path: ${dlState.duplicate.existing_path}`);
        if (dlState.duplicate.existing_size_formatted) metaParts.push(`Size: ${dlState.duplicate.existing_size_formatted}`);
        if (dlState.duplicate.completed_at) metaParts.push(`Date: ${dlState.duplicate.completed_at}`);
        dupMeta.textContent = metaParts.join('  •  ');

        const dupModes = document.createElement('div');
        dupModes.className = 'dl-duplicate-modes';
        const renameChip = document.createElement('button');
        renameChip.type = 'button';
        renameChip.className = 'dl-mode-chip' + (dlState.duplicateMode === 'rename' ? ' active' : '');
        renameChip.textContent = `Auto-Rename (${dlState.duplicate.suggested_new_filename || 'New Copy'})`;
        renameChip.addEventListener('click', () => {
          dlState.duplicateMode = 'rename';
          renderInterceptModal();
        });

        const overwriteChip = document.createElement('button');
        overwriteChip.type = 'button';
        overwriteChip.className = 'dl-mode-chip' + (dlState.duplicateMode === 'overwrite' ? ' active' : '');
        overwriteChip.textContent = 'Overwrite Existing File';
        overwriteChip.addEventListener('click', () => {
          dlState.duplicateMode = 'overwrite';
          renderInterceptModal();
        });

        const openExistBtn = document.createElement('button');
        openExistBtn.type = 'button';
        openExistBtn.className = 'dl-mode-chip';
        openExistBtn.textContent = '▶ Open Existing File';
        openExistBtn.addEventListener('click', () => {
          sendDirectBridgeAction({
            sub_action: 'control',
            command: 'open_file',
            path: dlState.duplicate.existing_path
          });
        });

        const openExistFolderBtn = document.createElement('button');
        openExistFolderBtn.type = 'button';
        openExistFolderBtn.className = 'dl-mode-chip';
        openExistFolderBtn.textContent = '📂 Open Existing Folder';
        openExistFolderBtn.addEventListener('click', () => {
          sendDirectBridgeAction({
            sub_action: 'control',
            command: 'open_folder',
            path: dlState.duplicate.existing_path
          });
        });

        dupModes.append(renameChip, overwriteChip, openExistBtn, openExistFolderBtn);
        dupAlert.append(dupTitle, dupMeta, dupModes);
        body.appendChild(dupAlert);
      }

      // Footer Buttons
      const browserDlBtn = document.createElement('button');
      browserDlBtn.className = 'dl-btn';
      browserDlBtn.type = 'button';
      browserDlBtn.textContent = '🌐 Browser Download';
      browserDlBtn.addEventListener('click', () => {
        chrome.runtime.sendMessage({ action: 'bypassAndBrowserDownload', url: dlState.url });
        closeInterceptDownloadModal();
      });

      const queueBtn = document.createElement('button');
      queueBtn.className = 'dl-btn';
      queueBtn.type = 'button';
      queueBtn.textContent = '📥 Add to Queue';
      queueBtn.addEventListener('click', async () => {
        queueBtn.disabled = true;
        queueBtn.textContent = '📥 Adding...';
        const response = await sendDirectBridgeAction({
          sub_action: 'enqueue',
          url: dlState.url,
          referer: dlState.referer,
          filename: dlState.filename,
          folder: dlState.folder,
          connections: dlState.connections,
          duplicate_mode: dlState.duplicateMode,
          size_bytes: dlState.sizeBytes,
          supports_ranges: dlState.supportsRanges,
          max_download_limit: dlState.maxDownloadLimit || '',
          max_upload_limit: dlState.maxUploadLimit || ''
        });
        queueBtn.disabled = false;
        queueBtn.textContent = '📥 Add to Queue';
        if (response && response.ok) {
          const queuedName = response.filename || dlState.filename || 'Download';
          showStatus('Added to download queue.');
          closeInterceptDownloadModal(`📥 Queued in Video Downloader: ${queuedName}`);
        } else {
          dlState.phase = 'error';
          dlState.errorText = response?.error || 'Could not add item to Video Downloader queue. Make sure Video Downloader is running.';
          renderInterceptModal();
        }
      });

      const startBtn = document.createElement('button');
      startBtn.className = 'dl-btn primary';
      startBtn.type = 'button';
      startBtn.textContent = '⬇ Start Download Now';
      startBtn.addEventListener('click', () => startInPageDirectDownload(startBtn));

      if (!isMagnetUri(dlState.url)) {
        footer.append(browserDlBtn);
      }
      footer.append(queueBtn, startBtn);
    } else if (dlState.phase === 'error') {
      const errBox = document.createElement('div');
      errBox.className = 'dl-duplicate-alert';
      errBox.style.borderColor = 'rgba(239, 68, 68, 0.7)';
      const errTitle = document.createElement('div');
      errTitle.className = 'dl-duplicate-title';
      errTitle.style.color = '#fca5a5';
      errTitle.textContent = '❌ Download Failed';
      const errDesc = document.createElement('div');
      errDesc.className = 'dl-duplicate-meta';
      errDesc.textContent = dlState.errorText || 'An error occurred during download.';
      errBox.append(errTitle, errDesc);
      body.appendChild(errBox);

      const retryBtn = document.createElement('button');
      retryBtn.className = 'dl-btn primary';
      retryBtn.type = 'button';
      retryBtn.textContent = '🔄 Back to Options';
      retryBtn.addEventListener('click', () => {
        dlState.phase = 'prepare';
        renderInterceptModal();
      });

      const browserFallbackBtn = document.createElement('button');
      browserFallbackBtn.className = 'dl-btn';
      browserFallbackBtn.type = 'button';
      browserFallbackBtn.textContent = '🌐 Browser Download';
      browserFallbackBtn.addEventListener('click', () => {
        chrome.runtime.sendMessage({ action: 'bypassAndBrowserDownload', url: dlState.url });
        closeInterceptDownloadModal();
      });

      if (!isMagnetUri(dlState.url)) {
        footer.append(browserFallbackBtn);
      }
      footer.append(retryBtn);
    }

    dlWindow.append(header, body, footer);
  }

  document.addEventListener('click', (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }
    const path = typeof event.composedPath === 'function' ? event.composedPath() : [event.target];
    let anchor = null;
    for (const node of path) {
      if (node && node.tagName === 'A' && node.href) {
        anchor = node;
        break;
      }
    }
    if (!anchor) return;
    const href = String(anchor.href || '').trim();
    if (!isMagnetUri(href)) return;

    event.preventDefault();
    event.stopPropagation();
    try {
      chrome.storage.local.get({ enableDownloadIntercept: true }, (res) => {
        if (res && res.enableDownloadIntercept === false) {
          window.location.href = href;
          return;
        }
        openInterceptDownloadModal({
          url: href,
          referer: window.location.href,
          filename: '',
          sizeBytes: 0,
          mime: 'application/x-bittorrent'
        });
      });
    } catch {
      openInterceptDownloadModal({
        url: href,
        referer: window.location.href,
        filename: '',
        sizeBytes: 0,
        mime: 'application/x-bittorrent'
      });
    }
  }, true);

  if (document.documentElement) document.documentElement.appendChild(dlModalHost);
  else document.addEventListener('DOMContentLoaded', () => document.documentElement?.appendChild(dlModalHost), { once: true });

  window.addEventListener('bme-active-subtitle-changed', (event) => {
    if (event && event.detail && event.detail.url) {
      if (cachedMedia && !isSameSubtitleUrl(cachedMedia.activeSubtitleUrl, event.detail.url)) {
        cachedMedia.activeSubtitleUrl = event.detail.url;
        if (activeTab === 'subtitles' && activeVideo) {
          renderCapsule(cachedMedia, activeVideo);
        }
      }
    }
  });

  document.addEventListener('fullscreenchange', schedulePosition, true);
  window.addEventListener('scroll', schedulePosition, true);
  window.addEventListener('resize', schedulePosition, { passive: true });
  window.addEventListener('orientationchange', schedulePosition, { passive: true });
  observeRoot(document);
  if (document.documentElement) document.documentElement.appendChild(host);
  else document.addEventListener('DOMContentLoaded', () => document.documentElement?.appendChild(host), { once: true });
})();
