// background.js - Browser Media Extractor (متوافق مع Manifest V3)
importScripts('security.js');

let capturedReferer = null;
// رابط الوسائط والسياق المؤقت يبقيان في ذاكرة جلسة الإضافة، ولا يكتبان إلى التخزين الدائم.
// عند فتح قائمة الروابط قد يُرسل السياق إلى جسر التطبيق المحلي لفحص الملف المباشر؛
// أما بدء التنزيل فيظل بعد اختيار الرابط وإرساله.
const REQUEST_CONTEXT_TTL_MS = 10 * 60 * 1000;
const DIAGNOSTIC_STORAGE_KEY = 'extension_diagnostics';
const MAX_DIAGNOSTIC_ENTRIES = 200;
const DIRECT_VIDEO_EXTENSIONS = new Set([
  '3g2', '3gp', 'avi', 'f4v', 'flv', 'm4v', 'mkv', 'mov', 'mp4',
  'mpeg', 'mpg', 'mts', 'ogm', 'ogv', 'webm', 'wmv'
]);
const VIDEO_EXTENSIONS = new Set([
  '3g2', '3gp', 'avi', 'f4v', 'flv', 'm4v', 'mkv', 'mov', 'mp4',
  'mpeg', 'mpg', 'mts', 'm2ts', 'ogm', 'ogv', 'ts', 'webm', 'wmv'
]);
const AUDIO_EXTENSIONS = new Set([
  'aac', 'aiff', 'alac', 'amr', 'ape', 'ac3', 'eac3', 'flac', 'm4a',
  'm4b', 'mka', 'mp3', 'oga', 'ogg', 'opus', 'wav', 'wma'
]);
const MANIFEST_EXTENSIONS = new Set(['m3u8', 'mpd']);
const SUBTITLE_EXTENSIONS = new Set(['ass', 'dfxp', 'lrc', 'smi', 'srt', 'ssa', 'ttml', 'vtt', 'webvtt']);
const SEGMENT_EXTENSIONS = new Set(['cmfa', 'cmfv', 'm4f', 'm4s', 'm2ts', 'ts']);
const GENERAL_DOWNLOAD_EXTENSIONS = new Set([
  'exe', 'msi', 'msix', 'appx', 'cab', 'iso', 'img', 'bin', 'dmg', 'pkg',
  'deb', 'rpm', 'apk', 'aab', 'ipa', 'zip', 'rar', '7z', 'tar', 'gz',
  'tgz', 'bz2', 'xz', 'zst', 'lzma', 'pdf', 'doc', 'docx', 'xls', 'xlsx',
  'ppt', 'pptx', 'odt', 'ods', 'odp', 'epub', 'mobi', 'torrent', 'ova',
  'ovf', 'vmdk', 'vhd', 'vhdx', 'jar', 'war', 'whl', 'nupkg', 'vsix',
  'crx', 'xpi', 'sql', 'db', 'sqlite', 'bak', 'psd', 'ai', 'blend', 'fbx',
  'obj', 'stl', 'ttf', 'otf', 'woff', 'woff2'
]);
const bypassedDownloadUrls = new Map();

const NON_MEDIA_PATH_EXTENSIONS = new Set([
  'gif', 'png', 'jpg', 'jpeg', 'svg', 'ico', 'webp', 'bmp', 'css', 'js', 'mjs',
  'woff', 'woff2', 'ttf', 'otf', 'eot', 'map', 'htm', 'html'
]);
const IDENTITY_QUERY_PARAMS = new Set([
  'url', 'file', 'r_file', 'src', 'manifest', 'stream', 'u', 'link', 'target', 'uri',
  'id', 'mid', 'subid', 'ct', 'type', 'ix', 'v', 'ep', 'episode', 'season', 'quality',
  'format', 'itag', 'lang', 'language', 'sub_lang', 'locale', 'prefix', 'vs'
]);

function extractExtensionFromPathString(pathValue) {
  const clean = String(pathValue || '').split(/[?#]/)[0];
  const disguisedMatch = clean.match(/\.(m3u8|mpd|vtt|webvtt|srt|ass|ssa|ttml|dfxp)\.(?:png|jpg|jpeg|webp|gif|bmp|txt|bin)$/i);
  if (disguisedMatch) {
    return disguisedMatch[1].toLowerCase();
  }
  const match = clean.match(/\.([a-z0-9]{2,8})$/i);
  return match ? match[1].toLowerCase() : '';
}

function getUrlExtension(url) {
  try {
    const parsed = new URL(url);
    const pathLower = parsed.pathname.toLowerCase();
    if (/\/ts$/i.test(pathLower) && parsed.searchParams.has('url')) {
      return 'ts';
    }
    const pathExt = extractExtensionFromPathString(parsed.pathname);
    if (NON_MEDIA_PATH_EXTENSIONS.has(pathExt)) {
      return pathExt;
    }
    if (
      VIDEO_EXTENSIONS.has(pathExt)
      || AUDIO_EXTENSIONS.has(pathExt)
      || MANIFEST_EXTENSIONS.has(pathExt)
      || SUBTITLE_EXTENSIONS.has(pathExt)
      || SEGMENT_EXTENSIONS.has(pathExt)
    ) {
      return pathExt;
    }
    if (/\/w\/index\.php$/i.test(pathLower)) {
      const wikiTitle = parsed.searchParams.get('title') || '';
      const wikiExt = extractExtensionFromPathString(wikiTitle);
      if (SUBTITLE_EXTENSIONS.has(wikiExt)) {
        return wikiExt;
      }
    }
    for (const key of ['url', 'r_file', 'file', 'src', 'manifest', 'stream', 'u', 'link', 'target', 'uri']) {
      const nested = parsed.searchParams.get(key);
      if (!nested) continue;
      let decoded = nested;
      try { decoded = decodeURIComponent(nested); } catch {}
      const nestedExt = extractExtensionFromPathString(decoded);
      if (nestedExt && !NON_MEDIA_PATH_EXTENSIONS.has(nestedExt)) {
        return nestedExt;
      }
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

function isNonMediaWikiPageUrl(url) {
  if (!url) return false;
  try {
    const parsed = new URL(url);
    let decodedPath = parsed.pathname || '';
    try { decodedPath = decodeURIComponent(decodedPath); } catch {}
    if (/^\/wiki\/(?:File|Special|TimedText|Category|Help|Talk|File_talk|Commons|Wikipedia|MediaWiki):/i.test(decodedPath)) {
      return true;
    }
    if (/\/w\/index\.php$/i.test(decodedPath)) {
      const action = (parsed.searchParams.get('action') || '').toLowerCase();
      if (action !== 'raw') return true;
    }
  } catch {}
  return false;
}

function isAnalyticsOrTelemetryUrl(url) {
  if (!url) return false;
  try {
    const parsed = new URL(url);
    const host = (parsed.hostname || '').toLowerCase();
    const path = (parsed.pathname || '').toLowerCase();
    if (
      /(?:^|\.)(?:metrics\.brightcove\.com|google-analytics\.com|analytics\.google\.com|doubleclick\.net|googlesyndication\.com|googletagmanager\.com|sentry\.io|datadoghq\.com|nr-data\.net|newrelic\.com|conviva\.com|litix\.io|jwpltx\.com|scorecardresearch\.com|quantserve\.com|chartbeat\.net|hotjar\.com|clarity\.ms)$/i.test(host)
    ) {
      return true;
    }
    if (/\/(?:v\d+\/)?(?:tracker|telemetry|beacon|analytics|metrics)(?:\/|$)/i.test(path)) {
      return true;
    }
    if ((host === 'static.a-ads.com' || host.endsWith('.a-ads.com')) && path.startsWith('/a-ads-video-banners/')) {
      return true;
    }
    if ((host === 'www.youtube.com' || host === 'youtube.com') && path.startsWith('/s/search/audio/')) {
      return true;
    }
  } catch {}
  return false;
}

function isFalsePositiveM3U8Url(url, manifestContent = '') {
  if (!url) return false;
  const lower = String(url).toLowerCase();
  if (/\/\d{2,4}x\d{2,4}_\d+x\d+\/[^?#]*\.m3u8(?:[?#]|$)/i.test(lower)) return true;
  if (/(?:[\/_.-]|^)(?:sprites?|thumb(?:nail)?s?|storyboard|scrub|trickplay)[\/_.-][^?#]*\.m3u8(?:[?#]|$)/i.test(lower)) return true;
  if (/(?:[\/_.-])(?:vtt|subtitles?|captions?|cc)[\/_.-][a-z0-9_-]*\.m3u8(?:[?#]|$)/i.test(lower)) return true;
  if (manifestContent) {
    const mediaLines = String(manifestContent)
      .split(/\r?\n/)
      .map(l => l.trim())
      .filter(l => l && !l.startsWith('#'));
    if (
      mediaLines.length > 0 &&
      mediaLines.every(l => /\.(?:vtt|webvtt|srt|ttml|dfxp|jpg|jpeg|png|webp)(?:[?#]|$)/i.test(l))
    ) {
      return true;
    }
  }
  return false;
}

function isSegmentUrl(url) {
  if (!url) return false;
  const lower = String(url).toLowerCase();
  if (isFalsePositiveM3U8Url(url)) return true;
  try {
    const parsed = new URL(url);
    const pathLower = parsed.pathname.toLowerCase();
    if (/\/ts$/i.test(pathLower) && parsed.searchParams.has('url')) return true;
    if (/^\/f\/[a-z0-9_-]{12,}\/[a-z0-9_-]{10,}$/i.test(pathLower)) return true;
    if (/\/proxy\/dash\/s\/[^/]+\/[^/]+\/\d+\/(?:video|audio)\/\d+\/\d+(?:[?#]|$)/i.test(pathLower)) return true;
    if (/\/(?:\d+x\/)?segment\d+(?:[?#]|$)/i.test(pathLower)) return true;
    const rawPathExt = extractExtensionFromPathString(pathLower);
    if (NON_MEDIA_PATH_EXTENSIONS.has(rawPathExt)) return true;
    if (/\.(?:ts|m4s|m4f|cmfa|cmfv|m2ts)\.(?:jpg|jpeg|png|webp|gif|bmp|bin|txt)$/i.test(pathLower)) return true;
    if (/(?:^|[\/_-])(?:init|is)(?:[_-][a-z0-9]+)*\.(?:mp4|m4s|m4f|webm|jpg|png)(?:[?#]|$)/i.test(pathLower)) return true;
    if (/\/range\/prot\/|\/seg\/[^/]+\/(?:init|chunk)-stream/i.test(pathLower)) return true;
    if (/(?:[\/_-]|^)seg(?:ment)?[_-]?\d+(?:[_-][a-z0-9]+)*\.(?:mp4|m4s|m4f|ts|webm|jpg|png|webp)(?:[?#]|$)/i.test(pathLower)) return true;
    if (/_seg\.mp4$|\.faa\.rec\.mp4$/i.test(pathLower)) return true;
    if (/[?&](?:range|bytes|r_range|bytestart|byteend)=\d+-\d+/i.test(parsed.search)) {
      const ext = getUrlExtension(url);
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
  const ext = getUrlExtension(url);
  if (SEGMENT_EXTENSIONS.has(ext)) return true;
  if (/\.(?:m4s|m4f|ts|cmfa|cmfv|m2ts)(?:[?#]|$)/i.test(lower)) return true;
  return false;
}

function extensionFromContentDisposition(value) {
  const match = String(value || '').match(/filename\*?=(?:UTF-8''|"|')?([^;"']+)/i);
  if (!match) return '';
  let filename = match[1].trim();
  try { filename = decodeURIComponent(filename); } catch {}
  const extension = filename.match(/\.([a-z0-9]{2,8})$/i);
  return extension ? extension[1].toLowerCase() : '';
}

function isMediaRequestCandidate(details) {
  if (details.type === 'main_frame' || details.type === 'sub_frame') return false;
  const extension = getUrlExtension(details.url);
  if (isSegmentUrl(details.url) || isThumbnailSubtitleUrl(details.url) || isAnalyticsOrTelemetryUrl(details.url)) return false;
  return (
    VIDEO_EXTENSIONS.has(extension) || AUDIO_EXTENSIONS.has(extension)
    || MANIFEST_EXTENSIONS.has(extension) || SUBTITLE_EXTENSIONS.has(extension)
    || details.type === 'media'
  );
}

function classifyMediaType(contentType, extension, url = '') {
  if (url && (isSegmentUrl(url) || isThumbnailSubtitleUrl(url) || isAnalyticsOrTelemetryUrl(url))) return null;
  const mime = String(contentType || '').split(';', 1)[0].trim().toLowerCase();
  if (
    mime === 'application/xml'
    || mime === 'text/xml'
    || mime === 'text/html'
    || mime.startsWith('image/')
    || (mime.endsWith('+xml') && mime !== 'application/ttml+xml' && mime !== 'application/dash+xml')
  ) {
    return null;
  }
  if (
    SUBTITLE_EXTENSIONS.has(extension)
    || mime === 'text/vtt'
    || mime === 'application/x-subrip'
    || mime === 'application/ttml+xml'
  ) return 'subtitle';
  if (
    MANIFEST_EXTENSIONS.has(extension)
    || mime.includes('mpegurl')
    || mime === 'application/dash+xml'
  ) {
    if (url && isMasterM3U8Path(url)) return '📋 Master Playlist';
    return '🎬 Video + Audio';
  }
  if (AUDIO_EXTENSIONS.has(extension) || mime.startsWith('audio/')) return '🎵 Audio Only';
  if (VIDEO_EXTENSIONS.has(extension) || mime.startsWith('video/')) return '🎬 Video + Audio';
  return null;
}

// Older builds stored signed media URLs in persistent local storage. Remove those
// URL records on install/update; only non-sensitive diagnostics remain persistent.
chrome.runtime.onInstalled.addListener(() => {
  chrome.storage.local.get(null, (data) => {
    const staleKeys = Object.keys(data || {}).filter((key) =>
      key === 'referer'
      || key === 'captured_media_urls'
      || key.startsWith('captured_media_urls_')
    );
    if (staleKeys.length) chrome.storage.local.remove(staleKeys);
  });
});

function redactDiagnosticText(value) {
  return String(value || '')
    .replace(/https?:\/\/[^\s'"<>]+/gi, '<url-redacted>')
    .replace(/\b(cookie|authorization|token|key)\s*[:=]\s*[^\s,;]+/gi, '$1=<redacted>')
    .slice(0, 600);
}

function recordDiagnostic(level, source, message) {
  const entry = {
    time: new Date().toISOString(),
    level: String(level || 'info').slice(0, 20),
    source: String(source || 'extension').slice(0, 40),
    message: redactDiagnosticText(message)
  };
  chrome.storage.local.get(DIAGNOSTIC_STORAGE_KEY, (data) => {
    const entries = Array.isArray(data[DIAGNOSTIC_STORAGE_KEY])
      ? data[DIAGNOSTIC_STORAGE_KEY]
      : [];
    entries.push(entry);
    chrome.storage.local.set({
      [DIAGNOSTIC_STORAGE_KEY]: entries.slice(-MAX_DIAGNOSTIC_ENTRIES)
    });
  });
}

function getStorageKeyForTab(tabId) {
  return `captured_media_urls_${tabId}`;
}

function normalizeMediaUrl(url) {
  try {
    const u = new URL(url);
    const kept = [];
    for (const [rawKey, rawVal] of u.searchParams.entries()) {
      const key = rawKey.toLowerCase();
      if (!IDENTITY_QUERY_PARAMS.has(key) || !rawVal) continue;
      let val = rawVal;
      if (key === 'url' || key === 'src' || key === 'file' || key === 'manifest' || key === 'stream') {
        try {
          const nested = new URL(rawVal);
          val = `${nested.origin}${nested.pathname}`;
        } catch {
          val = String(rawVal).split(/[?#]/)[0];
        }
      }
      kept.push(`${key}=${val}`);
    }
    kept.sort();
    return kept.length ? `${u.origin}${u.pathname}?${kept.join('&')}` : `${u.origin}${u.pathname}`;
  } catch {
    return url;
  }
}

chrome.webRequest.onBeforeRequest.addListener(
  function(details) {
    if (details.type === 'main_frame' || details.type === 'sub_frame') return;
    const url = details.url;
    if (isMediaRequestCandidate(details)) {
      capturedReferer = details.initiator || details.documentUrl || null;
      if (capturedReferer) {
        const tabId = details.tabId;
        if (tabId && tabId !== -1) {
          const key = getStorageKeyForTab(tabId);
          chrome.storage.session.get(key, (data) => {
            const tabData = data[key] || {};
            tabData.referer = capturedReferer;
            chrome.storage.session.set({ [key]: tabData });
          });
        } else {
          chrome.storage.session.set({ referer: capturedReferer });
        }
      }
    }
  },
  { urls: ["<all_urls>"] },
  ["extraHeaders"]
);

function getUsefulRequestHeaders(requestHeaders) {
  const usefulHeaders = {};
  for (const header of requestHeaders || []) {
    if (!header.name || typeof header.value !== 'string') continue;
    const name = header.name.trim();
    const normalized = name.toLowerCase();
    if (
      normalized === 'referer' ||
      normalized === 'origin' ||
      normalized === 'user-agent' ||
      normalized === 'cookie' ||
      normalized === 'authorization' ||
      normalized.startsWith('x-')
    ) {
      usefulHeaders[name] = header.value;
    }
  }
  return usefulHeaders;
}

function getContextKey(tabId, url) {
  return `${tabId}:${normalizeMediaUrl(url)}`;
}

function rememberRequestContext(tabId, url, headers, referer) {
  if (!tabId || tabId === -1 || !url) return;
  const key = getContextKey(tabId, url);
  const entry = {
    url,
    headers: headers || {},
    referer: referer || '',
    expiresAt: Date.now() + REQUEST_CONTEXT_TTL_MS
  };
  chrome.storage.session.get('requestContexts', (data) => {
    const contexts = data.requestContexts || {};
    contexts[key] = entry;
    chrome.storage.session.set({ requestContexts: contexts });
  });
}

async function getRememberedRequestContext(tabId, url) {
  const key = getContextKey(tabId, url);
  const data = await chrome.storage.session.get('requestContexts');
  const contexts = data.requestContexts || {};
  const context = contexts[key];
  if (!context) return null;
  if (context.expiresAt <= Date.now()) {
    delete contexts[key];
    chrome.storage.session.set({ requestContexts: contexts });
    return null;
  }
  return context;
}

function getStorageSafeHeaders(headers) {
  const safeHeaders = {};
  for (const [name, value] of Object.entries(headers || {})) {
    const normalized = name.toLowerCase();
    if (normalized === 'referer' || normalized === 'origin' || normalized === 'user-agent') {
      safeHeaders[name] = value;
    }
  }
  return safeHeaders;
}

const recentRequestHeadersCache = new Map();

function cacheRecentRequestHeaders(tabId, url, headers, referer) {
  if (!tabId || tabId === -1 || !url) return;
  const cacheKey = `${tabId}:${url}`;
  recentRequestHeadersCache.set(cacheKey, { headers, referer, ts: Date.now() });
  if (recentRequestHeadersCache.size > 400) {
    const firstKey = recentRequestHeadersCache.keys().next().value;
    if (firstKey) recentRequestHeadersCache.delete(firstKey);
  }
}

// حفظ السياق الفعلي للطلب من المتصفح مع رابط الوسيط. هذا هو الفرق بين
// نسخ الرابط وحده وبين إرساله إلى التطبيق مع البيانات اللازمة له.
chrome.webRequest.onBeforeSendHeaders.addListener(
  function(details) {
    const url = details.url;
    const tabId = details.tabId;
    const ext = getUrlExtension(url);
    if (tabId === -1) return;
    const isCandidate = isMediaRequestCandidate(details);
    const shouldCacheXhr = (
      (details.type === 'xmlhttprequest' || details.type === 'other')
      && !NON_MEDIA_PATH_EXTENSIONS.has(ext)
      && !isSegmentUrl(url)
    );
    if (isCandidate || GENERAL_DOWNLOAD_EXTENSIONS.has(ext) || details.type === 'main_frame' || details.type === 'sub_frame' || shouldCacheXhr) {
      const headers = getUsefulRequestHeaders(details.requestHeaders);
      const referer = headers.Referer || headers.referer || details.initiator || details.documentUrl || null;
      cacheRecentRequestHeaders(tabId, url, headers, referer);
      if (isCandidate || GENERAL_DOWNLOAD_EXTENSIONS.has(ext) || details.type === 'main_frame' || details.type === 'sub_frame') {
        rememberRequestContext(tabId, url, headers, referer);
      }
      if (isCandidate) {
        saveMediaUrl(url, tabId, details.frameId, null, null, getStorageSafeHeaders(headers), referer);
      }
    }
  },
  { urls: ["<all_urls>"] },
  ["requestHeaders", "extraHeaders"]
);

chrome.webRequest.onBeforeRequest.addListener(
  function(details) {
    if (details.type === 'main_frame' || details.type === 'sub_frame') return;
    const url = details.url;
    const tabId = details.tabId;
    const extension = getUrlExtension(url);
    const isSegment = isSegmentUrl(url);
    if (
      !isSegment
      && (
        VIDEO_EXTENSIONS.has(extension) || AUDIO_EXTENSIONS.has(extension)
        || MANIFEST_EXTENSIONS.has(extension)
      )
    ) {
      if (tabId && tabId !== -1) {
        saveMediaUrl(url, tabId, details.frameId, null, null);
      }
    }
    if (!isSegment && SUBTITLE_EXTENSIONS.has(extension)) {
      if (tabId && tabId !== -1) {
        saveMediaUrl(url, tabId, details.frameId, null, 'subtitle');
      }
    }
  },
  { urls: ["<all_urls>"] },
  ["extraHeaders"]
);

chrome.webRequest.onHeadersReceived.addListener(
  function(details) {
    const url = details.url;
    const tabId = details.tabId;
    const headers = details.responseHeaders || [];

    let contentType = '';
    let contentDisposition = '';
    for (const header of headers) {
      if (header.name && header.name.toLowerCase() === 'content-type') {
        contentType = header.value || '';
      }
      if (header.name && header.name.toLowerCase() === 'content-disposition') {
        contentDisposition = header.value || '';
      }
    }

    const urlExtension = getUrlExtension(url);
    const dispositionExtension = extensionFromContentDisposition(contentDisposition);
    const extension = urlExtension || dispositionExtension;
    const mediaType = classifyMediaType(contentType, extension, url);
    const isSegment = isSegmentUrl(url) || SEGMENT_EXTENSIONS.has(extension);
    if (isSegment || isThumbnailSubtitleUrl(url)) return;
    const isAttachment = /\battachment\b/i.test(contentDisposition);
    const mimeLower = String(contentType || '').split(';', 1)[0].trim().toLowerCase();

    if (
      !mediaType
      && tabId !== -1
      && (
        mimeLower === 'application/xml'
        || mimeLower === 'text/xml'
        || mimeLower === 'text/html'
        || mimeLower.startsWith('image/')
      )
    ) {
      removeCapturedMediaUrl(tabId, url);
      return;
    }

    // Media MIME types also catch extensionless CDN URLs. Skip ordinary
    // fragmented segments unless the browser treats them as a standalone media file.
    if (
      mediaType
      && !(isSegment && details.type !== 'media' && !isAttachment)
      && tabId !== -1
    ) {
      const cached = recentRequestHeadersCache.get(`${tabId}:${url}`);
      const effectiveHeaders = cached?.headers || null;
      const referer = cached?.referer || details.initiator || details.documentUrl || '';
      if (effectiveHeaders) {
        rememberRequestContext(tabId, url, effectiveHeaders, referer);
      }
      const fromPageNetwork = !isInternalProbedSubtitle(url)
        && !String(details.initiator || '').startsWith('chrome-extension://');
      saveMediaUrl(
        url,
        tabId,
        details.frameId,
        null,
        mediaType,
        effectiveHeaders ? getStorageSafeHeaders(effectiveHeaders) : null,
        referer,
        contentType,
        fromPageNetwork
      );
    }
  },
  { urls: ["<all_urls>"] },
  ["responseHeaders", "extraHeaders"]
);

function removeCapturedMediaUrl(tabId, url) {
  if (!tabId || tabId === -1 || !url) return;
  const key = getStorageKeyForTab(tabId);
  const normalizedTarget = normalizeMediaUrl(url);
  chrome.storage.session.get(key, (data) => {
    const tabData = data[key];
    if (!tabData || !Array.isArray(tabData.mediaUrls)) return;
    const filtered = tabData.mediaUrls.filter(
      (entry) => entry.url !== url && entry.normalizedUrl !== normalizedTarget
    );
    if (filtered.length !== tabData.mediaUrls.length) {
      tabData.mediaUrls = filtered;
      chrome.storage.session.set({ [key]: tabData });
    }
  });
}

function saveMediaUrl(
  url,
  tabId,
  frameId = null,
  quality = null,
  type = null,
  requestHeaders = null,
  referer = null,
  contentType = '',
  fromPageNetwork = false
) {
  return saveMediaUrlBatch(tabId, [{ url, frameId, quality, type, requestHeaders, referer, contentType, fromPageNetwork }]);
}

const mediaWriteQueues = new Map();
const internalProbedSubtitleUrls = new Set();

function isInternalProbedSubtitle(url, normalizedUrl = '') {
  if (!url) return false;
  if (internalProbedSubtitleUrls.has(url)) return true;
  const norm = normalizedUrl || normalizeMediaUrl(url);
  return Boolean(norm && internalProbedSubtitleUrls.has(norm));
}

function saveMediaUrlBatch(tabId, items) {
  const key = getStorageKeyForTab(tabId);
  const queueKey = String(tabId);
  const previous = mediaWriteQueues.get(queueKey) || Promise.resolve();
  const next = previous.catch(() => {}).then(() => new Promise((resolve) => {
    chrome.storage.session.get(key, (data) => {
      const tabData = data[key] || {};
      let urls = Array.isArray(tabData.mediaUrls) ? tabData.mediaUrls : [];
      let newActiveSubtitleUrl = '';
      for (const item of items) {
        if (!item || !item.url || isSegmentUrl(item.url) || isThumbnailSubtitleUrl(item.url) || isNonMediaWikiPageUrl(item.url) || isAnalyticsOrTelemetryUrl(item.url)) continue;
        const normalizedUrl = normalizeMediaUrl(item.url);
        const existing = urls.find((entry) => entry.normalizedUrl === normalizedUrl);
        const now = Date.now();
        const fallbackType = (() => {
          const ext = getUrlExtension(item.url);
          if (SUBTITLE_EXTENSIONS.has(ext)) return 'subtitle';
          return classifyMediaType(item.contentType || '', ext, item.url) || '🎬 Video + Audio';
        })();
        if (existing) {
          existing.timestamp = now;
          if (item.quality) existing.quality = item.quality;
          if (item.masterVerified) existing.masterVerified = true;
          if (item.type) {
            const keepMaster = (existing.masterVerified || existing.type === '📋 Master Playlist') && item.type === '🎬 Video + Audio';
            const keepSpecific = (existing.type === '🎥 Video Only' || existing.type === '🎵 Audio Only') && item.type === '🎬 Video + Audio';
            if (!keepMaster && !keepSpecific) existing.type = item.type;
          } else if (!existing.type) {
            existing.type = fallbackType;
          }
          if (item.requestHeaders && Object.keys(item.requestHeaders).length) {
            existing.requestHeaders = getStorageSafeHeaders(item.requestHeaders);
          }
          if (item.referer) existing.referer = item.referer;
          if (item.contentType) existing.contentType = String(item.contentType).split(';', 1)[0];
          if (Number.isInteger(item.frameId)) existing.frameId = item.frameId;
          existing.url = item.url;
          if (item.fromPageNetwork && !isInternalProbedSubtitle(item.url, normalizedUrl) && (item.type === 'subtitle' || String(item.type || '').startsWith('📄'))) {
            tabData.activeSubtitleUrl = item.url;
            newActiveSubtitleUrl = item.url;
          }
        } else {
          urls.push({
            url: item.url,
            normalizedUrl,
            timestamp: now,
            quality: item.quality || null,
            type: item.type || fallbackType,
            masterVerified: Boolean(item.masterVerified),
            requestHeaders: getStorageSafeHeaders(item.requestHeaders || {}),
            referer: item.referer || null,
            contentType: item.contentType ? String(item.contentType).split(';', 1)[0] : '',
            frameId: Number.isInteger(item.frameId) ? item.frameId : null
          });
          if (item.fromPageNetwork && !isInternalProbedSubtitle(item.url, normalizedUrl) && (item.type === 'subtitle' || String(item.type || '').startsWith('📄'))) {
            tabData.activeSubtitleUrl = item.url;
            newActiveSubtitleUrl = item.url;
          }
        }
      }
      urls.sort((a, b) => b.timestamp - a.timestamp);
      if (urls.length > 500) {
        // Keep video/audio/manifest streams in their own quota so sites with hundreds of subtitles never evict them.
        const mediaStreams = [];
        const subtitleStreams = [];
        for (const entry of urls) {
          const t = String(entry.type || '');
          const isSub = t === 'subtitle' || t.startsWith('📄') || SUBTITLE_EXTENSIONS.has(getUrlExtension(entry.url));
          if (isSub) {
            if (subtitleStreams.length < 350) subtitleStreams.push(entry);
          } else if (mediaStreams.length < 200) {
            mediaStreams.push(entry);
          }
        }
        urls = mediaStreams.concat(subtitleStreams).sort((a, b) => b.timestamp - a.timestamp);
      }
      tabData.mediaUrls = urls;
      chrome.storage.session.set({ [key]: tabData }, () => {
        if (newActiveSubtitleUrl) {
          try {
            chrome.tabs.sendMessage(tabId, { action: 'activeSubtitleUpdated', url: newActiveSubtitleUrl });
          } catch {}
        }
        resolve();
      });
    });
  }));
  mediaWriteQueues.set(queueKey, next);
  next.then(
    () => { if (mediaWriteQueues.get(queueKey) === next) mediaWriteQueues.delete(queueKey); },
    () => { if (mediaWriteQueues.get(queueKey) === next) mediaWriteQueues.delete(queueKey); }
  );
  return next;
}

chrome.tabs.onRemoved.addListener((tabId, removeInfo) => {
  const key = getStorageKeyForTab(tabId);
  chrome.storage.session.remove(key);
  chrome.storage.session.get('requestContexts', (data) => {
    const contexts = data.requestContexts || {};
    let changed = false;
    for (const contextKey of Object.keys(contexts)) {
      if (contextKey.startsWith(`${tabId}:`)) {
        delete contexts[contextKey];
        changed = true;
      }
    }
    if (changed) chrome.storage.session.set({ requestContexts: contexts });
  });
});

if (typeof chrome !== 'undefined' && chrome.webNavigation && chrome.webNavigation.onCommitted) {
  chrome.webNavigation.onCommitted.addListener((details) => {
    if (details.frameId !== 0) return;
    const tabId = details.tabId;
    const key = getStorageKeyForTab(tabId);
    chrome.storage.session.remove(key);
    chrome.storage.session.get('requestContexts', (data) => {
      const contexts = data.requestContexts || {};
      let changed = false;
      for (const contextKey of Object.keys(contexts)) {
        if (contextKey.startsWith(`${tabId}:`)) {
          delete contexts[contextKey];
          changed = true;
        }
      }
      if (changed) chrome.storage.session.set({ requestContexts: contexts });
    });
  });
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (!BME_SECURITY.validateBackgroundMessage(message, sender, chrome.runtime.id)) {
    sendResponse({ ok: false, error: 'Invalid extension message' });
    return false;
  }

  if (message.action === 'recordDiagnostic') {
    recordDiagnostic(
      message.level,
      message.source,
      BME_SECURITY.sanitizeDiagnostic(message.message)
    );
    sendResponse({ ok: true });
    return;
  }

  if (message.action === 'getDiagnostics') {
    chrome.storage.local.get(DIAGNOSTIC_STORAGE_KEY, (data) => {
      const entries = Array.isArray(data[DIAGNOSTIC_STORAGE_KEY])
        ? data[DIAGNOSTIC_STORAGE_KEY]
        : [];
      sendResponse({ entries });
    });
    return true;
  }

  if (message.action === 'clearDiagnostics') {
    chrome.storage.local.remove(DIAGNOSTIC_STORAGE_KEY, () => sendResponse({ ok: true }));
    return true;
  }

  if (message.action === 'recordPageMedia') {
    (async () => {
      const tabId = sender.tab.id;
      const frameId = Number.isInteger(sender.frameId) ? sender.frameId : null;
      const referer = BME_SECURITY.normalizeHttpUrl(sender.url || '');
      const items = message.items.map((entry) => {
        const url = typeof entry === 'string' ? entry : entry.url;
        const explicitType = typeof entry === 'object' && entry && typeof entry.type === 'string'
          ? entry.type.trim()
          : '';
        const extension = getUrlExtension(url);
        const type = explicitType
          || (SUBTITLE_EXTENSIONS.has(extension)
            ? 'subtitle'
            : (classifyMediaType('', extension, url) || '🎬 Video + Audio'));
        return { url, frameId, type, referer };
      });
      await saveMediaUrlBatch(tabId, items);
      sendResponse({ ok: true });
    })().catch(() => sendResponse({ ok: false }));
    return true;
  }

  if (message.action === 'getOverlayCandidates') {
    (async () => {
      const tabId = await resolveTargetTabId(message.tabId, sender);
      if (!tabId) {
        sendResponse({ items: [] });
        return;
      }
      await (mediaWriteQueues.get(String(tabId)) || Promise.resolve());
      const key = getStorageKeyForTab(tabId);
      const data = await chrome.storage.session.get(key);
      const tabData = data[key] || {};
      const stored = Array.isArray(tabData.mediaUrls) ? tabData.mediaUrls : [];
      const usable = stored.filter((item) => {
        const extension = getUrlExtension(item.url || '');
        return Boolean(BME_SECURITY.normalizeHttpUrl(item.url))
          && !SEGMENT_EXTENSIONS.has(extension)
          && !isSegmentUrl(item.url)
          && !isThumbnailSubtitleUrl(item.url);
      });
      const sortedUsable = usable.sort((a, b) => (b.timestamp || 0) - (a.timestamp || 0));
      const usableMedia = [];
      const usableSubs = [];
      for (const item of sortedUsable) {
        const t = String(item.type || '');
        const isSub = t === 'subtitle' || t.startsWith('📄') || SUBTITLE_EXTENSIONS.has(getUrlExtension(item.url));
        if (isSub) {
          if (usableSubs.length < 250) usableSubs.push(item);
        } else if (usableMedia.length < 150) {
          usableMedia.push(item);
        }
      }
      const items = usableMedia.concat(usableSubs)
        .sort((a, b) => (b.timestamp || 0) - (a.timestamp || 0))
        .map((item) => ({
          url: item.url,
          type: item.type || classifyMediaType(item.contentType, getUrlExtension(item.url), item.url),
          quality: item.quality || '',
          contentType: item.contentType || '',
          referer: item.referer || '',
          requestHeaders: item.requestHeaders || {},
          timestamp: item.timestamp || 0
        }));
      const currentSrc = BME_SECURITY.normalizeHttpUrl(message.currentSrc || '');
      if (currentSrc && !items.some((item) => item.url === currentSrc)) {
        items.unshift({
          url: currentSrc,
          type: classifyMediaType('', getUrlExtension(currentSrc)) || '🎬 Video + Audio',
          quality: '',
          referer: BME_SECURITY.normalizeHttpUrl(sender.url || ''),
          timestamp: Date.now()
        });
      }
      const manifestItems = items
        .filter((item) => {
          const t = String(item.type || '');
          if (t === 'subtitle' || t.startsWith('📄')) return false;
          return /m3u8|mpd/i.test(item.url || '') || /mpegurl|dash/i.test(item.contentType || '');
        })
        .slice(0, 25);
      let analyzedByUrl = new Map();
      if (manifestItems.length > 0) {
        const analyzed = await analyzeManifestsInParallel(manifestItems, tabId);
        analyzedByUrl = new Map(analyzed.map((item) => [item.url, item]));
      }
      sendResponse({
        items: items.map((item) => ({ ...item, ...(analyzedByUrl.get(item.url) || {}) })),
        activeSubtitleUrl: tabData.activeSubtitleUrl || ''
      });
    })().catch(() => sendResponse({ items: [] }));
    return true;
  }

  if (message.action === 'sendOverlayMedia') {
    sendOverlayMediaToApp(message, sender)
      .then(sendResponse)
      .catch((error) => sendResponse({ ok: false, error: error?.message || 'Could not send media to the app' }));
    return true;
  }

  async function resolveTargetTabId(providedTabId, sender) {
    if (Number.isInteger(providedTabId)) return providedTabId;
    if (Number.isInteger(sender?.tab?.id)) return sender.tab.id;
    try {
      const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      if (tabs && tabs.length > 0 && Number.isInteger(tabs[0].id)) return tabs[0].id;
    } catch {}
    return null;
  }

  if (message.action === 'markInternalSubtitleProbe' && message.url) {
    const clean = BME_SECURITY.normalizeHttpUrl(message.url);
    if (clean) {
      internalProbedSubtitleUrls.add(clean);
      internalProbedSubtitleUrls.add(normalizeMediaUrl(clean));
    }
    sendResponse({ ok: true });
    return false;
  }

  if (message.action === 'setActiveSubtitle' && message.url) {
    (async () => {
      if (isThumbnailSubtitleUrl(message.url)) {
        sendResponse({ ok: false });
        return;
      }
      const tabId = await resolveTargetTabId(message.tabId, sender);
      if (tabId) {
        const key = getStorageKeyForTab(tabId);
        const data = await chrome.storage.session.get(key);
        const tabData = data[key] || {};
        tabData.activeSubtitleUrl = message.url;
        await chrome.storage.session.set({ [key]: tabData });
        try {
          chrome.tabs.sendMessage(tabId, { action: 'activeSubtitleUpdated', url: message.url });
        } catch {}
      }
      sendResponse({ ok: true });
    })();
    return true;
  }

  if (message.action === 'getReferer') {
    (async () => {
      const tabId = await resolveTargetTabId(message.tabId, sender);
      if (tabId) {
        const key = getStorageKeyForTab(tabId);
        const data = await chrome.storage.session.get(key);
        const tabData = data[key] || {};
        sendResponse({ referer: tabData.referer || null });
      } else {
        const data = await chrome.storage.session.get('referer');
        sendResponse({ referer: data.referer || null });
      }
    })();
    return true;
  }

  if (message.action === 'extractTopPageMedia') {
    (async () => {
      const tabId = await resolveTargetTabId(message.tabId, sender);
      if (!tabId) {
        sendResponse({ ok: false, data: null });
        return;
      }
      try {
        await chrome.scripting.executeScript({
          target: { tabId: tabId, frameIds: [0] },
          files: ['content.js']
        });
      } catch {}
      chrome.tabs.sendMessage(tabId, { action: 'extractMedia' }, { frameId: 0 }, (response) => {
        const err = chrome.runtime.lastError;
        sendResponse({ ok: !err, data: response || null });
      });
    })();
    return true;
  }

  if (message.action === 'manifestObserved') {
    (async () => {
      const tabId = await resolveTargetTabId(null, sender);
      const url = BME_SECURITY.normalizeHttpUrl(message.url || '');
      if (!tabId || !url || isSegmentUrl(url) || isThumbnailSubtitleUrl(url) || isAnalyticsOrTelemetryUrl(url)) {
        sendResponse({ ok: false });
        return;
      }
      const remembered = await getRememberedRequestContext(tabId, url).catch(() => null);
      const referer = remembered?.referer || BME_SECURITY.normalizeHttpUrl(message.referer || sender?.url || '');
      const batch = [{
        url,
        frameId: Number.isInteger(sender?.frameId) ? sender.frameId : null,
        quality: message.quality || null,
        type: message.isMaster ? '📋 Master Playlist' : (message.type || '🎬 Video + Audio'),
        masterVerified: Boolean(message.isMaster),
        requestHeaders: remembered?.headers || {},
        referer,
        contentType: message.contentType || 'application/vnd.apple.mpegurl',
        fromPageNetwork: false
      }];
      if (Array.isArray(message.subtitles)) {
        for (const sub of message.subtitles.slice(0, 40)) {
          const subUrl = BME_SECURITY.normalizeHttpUrl(sub?.url || '');
          if (!subUrl || isThumbnailSubtitleUrl(subUrl)) continue;
          batch.push({
            url: subUrl,
            frameId: Number.isInteger(sender?.frameId) ? sender.frameId : null,
            quality: null,
            type: sub?.label ? `📄 ${sub.label}` : 'subtitle',
            requestHeaders: remembered?.headers || {},
            referer,
            contentType: 'text/vtt',
            fromPageNetwork: false
          });
        }
      }
      if (Array.isArray(message.variants)) {
        for (const variant of message.variants.slice(0, 40)) {
          const varUrl = BME_SECURITY.normalizeHttpUrl(variant?.url || '');
          if (!varUrl || isSegmentUrl(varUrl)) continue;
          batch.push({
            url: varUrl,
            frameId: Number.isInteger(sender?.frameId) ? sender.frameId : null,
            quality: variant?.quality || null,
            type: variant?.type || '🎬 Video + Audio',
            masterVerified: false,
            requestHeaders: remembered?.headers || {},
            referer,
            contentType: 'application/vnd.apple.mpegurl',
            fromPageNetwork: false
          });
        }
      }
      if (Array.isArray(message.audioTracks)) {
        for (const audio of message.audioTracks.slice(0, 25)) {
          const audioUrl = BME_SECURITY.normalizeHttpUrl(audio?.url || '');
          if (!audioUrl || isSegmentUrl(audioUrl)) continue;
          batch.push({
            url: audioUrl,
            frameId: Number.isInteger(sender?.frameId) ? sender.frameId : null,
            quality: audio?.quality || null,
            type: audio?.type || '🎵 Audio Only',
            masterVerified: false,
            requestHeaders: remembered?.headers || {},
            referer,
            contentType: 'application/vnd.apple.mpegurl',
            fromPageNetwork: false
          });
        }
      }
      await saveMediaUrlBatch(tabId, batch);
      sendResponse({ ok: true });
    })().catch(() => sendResponse({ ok: false }));
    return true;
  }

  if (message.action === 'analyzeManifests') {
    (async () => {
      const tabId = await resolveTargetTabId(null, sender);
      const results = await analyzeManifestsInParallel(message.items, tabId);
      sendResponse({ results: results });
    })();
    return true;
  }

  if (message.action === 'getCapturedMediaUrls') {
    (async () => {
      const tabId = await resolveTargetTabId(message.tabId, sender);
      if (tabId) {
        const key = getStorageKeyForTab(tabId);
        const data = await chrome.storage.session.get(key);
        const tabData = data[key] || {};
        sendResponse({ urls: tabData.mediaUrls || [], activeSubtitleUrl: tabData.activeSubtitleUrl || '' });
      } else {
        const data = await chrome.storage.session.get(['captured_media_urls', 'active_subtitle_url']);
        sendResponse({ urls: data.captured_media_urls || [], activeSubtitleUrl: data.active_subtitle_url || '' });
      }
    })();
    return true;
  }

  if (message.action === 'getMediaRequestContext') {
    (async () => {
      const tabId = message.tabId;
      const requestedUrl = BME_SECURITY.normalizeHttpUrl(message.url);
      const remembered = await getRememberedRequestContext(tabId, requestedUrl);
      const response = {
        url: remembered?.url || requestedUrl,
        referer: remembered?.referer || message.fallbackReferer || '',
        headers: { ...(remembered?.headers || {}) }
      };

      // الكوكيز تُقرأ الآن فقط، ولا تدخل التخزين الدائم في الإضافة.
      try {
        const cookies = await chrome.cookies.getAll({ url: response.url });
        if (cookies.length) {
          response.headers.Cookie = cookies.map(cookie => `${cookie.name}=${cookie.value}`).join('; ');
        }
      } catch (error) {
        // بعض الروابط غير قابلة لقراءة الكوكيز؛ يبقى السياق المتاح صالحاً.
      }
      sendResponse(response);
    })();
    return true;
  }

  if (message.action === 'bypassAndBrowserDownload') {
    (async () => {
      const url = BME_SECURITY.normalizeHttpUrl(message.url);
      if (!url) {
        sendResponse({ ok: false, error: 'Invalid URL' });
        return;
      }
      bypassedDownloadUrls.set(url, Date.now() + 60000);
      try {
        await chrome.downloads.download({ url });
        sendResponse({ ok: true });
      } catch (err) {
        sendResponse({ ok: false, error: err?.message || 'Browser download failed' });
      }
    })();
    return true;
  }

  if (message.action === 'directDownloadRequest') {
    handleDirectDownloadBridgeRequest(message.payload, sender)
      .then(sendResponse)
      .catch((err) => sendResponse({ ok: false, error: err?.message || 'Bridge request failed' }));
    return true;
  }
});

const OVERLAY_BRIDGE_CLIENT_HEADER = 'X-Browser-Media-Extractor';
const OVERLAY_BRIDGE_CLIENT_VALUE = '1';

async function sendOverlayMediaToApp(message, sender) {
  const tabId = sender.tab?.id;
  const httpUrl = BME_SECURITY.normalizeHttpUrl(message.url);
  const magnetUrl = !httpUrl && BME_SECURITY.normalizeMagnetUrl
    ? BME_SECURITY.normalizeMagnetUrl(message.url)
    : '';
  const url = httpUrl || magnetUrl;
  const isMagnet = Boolean(magnetUrl);
  if (!Number.isInteger(tabId) || !url) return { ok: false, error: 'Invalid media link' };

  let referer = '';
  let headers = {};
  let contentType = String(message.contentType || '').slice(0, 120);
  if (!isMagnet) {
    const remembered = await getRememberedRequestContext(tabId, url);
    referer = remembered?.referer
      || BME_SECURITY.normalizeHttpUrl(message.fallbackReferer || '')
      || BME_SECURITY.normalizeHttpUrl(sender.url || '')
      || '';
    headers = { ...(remembered?.headers || {}) };
    if (!contentType) {
      try {
        const key = getStorageKeyForTab(tabId);
        const stored = await chrome.storage.session.get(key);
        const items = Array.isArray(stored[key]?.mediaUrls) ? stored[key].mediaUrls : [];
        const normTarget = normalizeMediaUrl(url);
        const matched = items.find((entry) => entry && (entry.url === url || entry.normalizedUrl === normTarget));
        if (matched && matched.contentType) {
          contentType = String(matched.contentType).slice(0, 120);
        }
      } catch {}
    }
    try {
      const cookies = await chrome.cookies.getAll({ url });
      if (cookies.length) headers.Cookie = cookies.map((cookie) => `${cookie.name}=${cookie.value}`).join('; ');
    } catch { /* Some media hosts do not expose cookies to extensions. */ }
  }

  const pageUrl = BME_SECURITY.normalizeHttpUrl(message.pageUrl || '')
    || BME_SECURITY.normalizeHttpUrl(sender.url || '')
    || referer;
  const rawMetadata = message.pageMetadata && typeof message.pageMetadata === 'object'
    ? message.pageMetadata
    : {};
  const metadata = {
    title: String(rawMetadata.title || '').slice(0, 500),
    thumbnail: BME_SECURITY.normalizeHttpUrl(rawMetadata.thumbnail || ''),
    duration: String(rawMetadata.duration || '').slice(0, 40)
  };
  const payload = JSON.stringify({
    contextVersion: 2,
    kind: ['page', 'subtitle', 'playlist'].includes(message.kind) ? message.kind : 'media',
    media: {
      url,
      referer,
      headers,
      contentType,
      mediaType: String(message.type || '🎬 Video + Audio').slice(0, 100),
      quality: String(message.quality || '').slice(0, 40),
      source: 'browser-video-overlay'
    },
    page: { url: pageUrl, metadata }
  });
  const destination = message.destination === 'queue' && message.kind === 'media'
    ? 'queue'
    : 'capture';

  async function tryPort(port) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 3500);
    try {
      const bridgeResponse = await fetch(`http://127.0.0.1:${port}/bridge-info`, {
        headers: { [OVERLAY_BRIDGE_CLIENT_HEADER]: OVERLAY_BRIDGE_CLIENT_VALUE },
        signal: controller.signal
      });
      if (!bridgeResponse.ok) return { port, ok: false };
      const bridge = await bridgeResponse.json();
      if (typeof bridge.token !== 'string' || !bridge.token) return { port, ok: false };
      const response = await fetch(`http://127.0.0.1:${port}/${destination}`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Bridge-Token': bridge.token,
          [OVERLAY_BRIDGE_CLIENT_HEADER]: OVERLAY_BRIDGE_CLIENT_VALUE
        },
        body: payload,
        signal: controller.signal
      });
      return { port, ok: response.ok, error: response.ok ? '' : `${destination} returned HTTP ${response.status}` };
    } catch (error) {
      return { port, ok: false, error: error?.name === 'AbortError' ? 'App connection timed out' : 'App is not running' };
    } finally {
      clearTimeout(timeout);
    }
  }

  let cachedPort = null;
  try {
    const cached = await chrome.storage.session.get('lastBridgePort');
    cachedPort = cached.lastBridgePort || null;
  } catch { /* Continue by probing the supported local ports. */ }
  if (cachedPort) {
    const cachedResult = await tryPort(cachedPort);
    if (cachedResult.ok) return { ok: true, port: cachedResult.port };
  }
  const ports = Array.from({ length: 11 }, (_, index) => 8765 + index).filter((port) => port !== cachedPort);
  const results = await Promise.all(ports.map(tryPort));
  const succeeded = results.find((result) => result.ok);
  if (!succeeded) return { ok: false, error: results[0]?.error || 'Open the desktop downloader and try again' };
  try { await chrome.storage.session.set({ lastBridgePort: succeeded.port }); } catch {}
  return { ok: true, port: succeeded.port };
}

function qualityLabelFromHeight(height) {
  const value = Number(height);
  return Number.isInteger(value) && value >= 100 ? `${value}p` : '';
}

function extractQualityFromM3U8(content) {
  const heights = [...String(content || '').matchAll(/RESOLUTION=(\d+)x(\d+)/gi)]
    .map((match) => Number(match[2]))
    .filter((height) => Number.isInteger(height) && height >= 100);
  return heights.length ? qualityLabelFromHeight(Math.max(...heights)) : '';
}

function extractQualityFromMPD(content) {
  const heights = [];
  const tagPattern = /<(?:[\w.-]+:)?(?:AdaptationSet|Representation)\b([^>]*)>/gi;
  for (const match of String(content || '').matchAll(tagPattern)) {
    const heightMatch = match[1].match(/\bheight\s*=\s*["'](\d+)["']/i);
    if (heightMatch) heights.push(Number(heightMatch[1]));
  }
  const validHeights = heights.filter((height) => Number.isInteger(height) && height >= 100);
  return validHeights.length ? qualityLabelFromHeight(Math.max(...validHeights)) : '';
}

function isMasterM3U8Path(url) {
  let pathname = '';
  try {
    pathname = new URL(url).pathname.toLowerCase();
  } catch {
    pathname = String(url || '').split(/[?#]/)[0].toLowerCase();
  }
  return /(?:^|\/)master(?:[_-][^/]*)?\.(?:m3u8(?:\.(?:png|jpg|jpeg|webp|txt|bin))?|txt)$/.test(pathname);
}

function inferTypeFromUrl(url) {
  const lower = url.toLowerCase();
  if (lower.includes('/audio/') || lower.includes('audio_') || lower.includes('audio-')) return '🎵 Audio Only';
  if (lower.includes('/video/') || lower.includes('video_') || lower.includes('video-')) return '🎥 Video Only';
  if (isMasterM3U8Path(url)) return '📋 Master Playlist';
  if (lower.includes('.mp4') || lower.includes('.mpd') || lower.includes('.m3u8')) return '🎬 Video + Audio';
  return null;
}

async function fetchManifestWithContext(url, tabId, timeoutMs = 5000, fallbackReferer = '') {
  const remembered = tabId ? await getRememberedRequestContext(tabId, url).catch(() => null) : null;
  const headers = {};
  for (const [name, value] of Object.entries(remembered?.headers || {})) {
    const normalized = name.toLowerCase();
    if ((normalized === 'authorization' || normalized.startsWith('x-')) && typeof value === 'string') {
      headers[name] = value;
    }
  }

  const referrer = BME_SECURITY.normalizeHttpUrl(remembered?.referer || fallbackReferer || '');
  const options = {
    signal: AbortSignal.timeout(timeoutMs),
    credentials: 'include',
    headers
  };
  if (referrer) {
    options.referrer = referrer;
    options.referrerPolicy = 'no-referrer-when-downgrade';
  }
  return fetch(url, options);
}

function isDirectMediaInspectionCandidate(item) {
  if (!item?.url || isManifestCandidate(item)) return false;
  const extension = getUrlExtension(item.url);
  const contentType = String(item.contentType || '').toLowerCase();
  if (/^(?:aac|aiff|alac|amr|ape|ac3|eac3|flac|m4a|m4b|mka|mp2|mp3|oga|ogg|opus|wav|wma)$/.test(extension)) return false;
  if (/\.(?:m4s|cmfa|cmfv|m2ts|ts)(?:[?#]|$)/i.test(item.url)) return false;
  return DIRECT_VIDEO_EXTENSIONS.has(extension) || contentType.startsWith('video/');
}

function isManifestCandidate(item) {
  const itemType = String(item?.type || '');
  if (itemType === 'subtitle' || itemType.startsWith('📄')) return false;
  const extension = getUrlExtension(item?.url || '');
  const contentType = String(item?.contentType || '').toLowerCase();
  return extension === 'm3u8' || extension === 'mpd'
    || contentType.includes('mpegurl') || contentType.includes('dash+xml');
}

function isAudioMediaCandidate(item) {
  const extension = getUrlExtension(item?.url || '');
  const contentType = String(item?.contentType || '').toLowerCase();
  const type = String(item?.type || '').toLowerCase();
  return /^(?:aac|aiff|alac|amr|ape|ac3|eac3|flac|m4a|m4b|mka|mp2|mp3|oga|ogg|opus|wav|wma)$/.test(extension)
    || contentType.startsWith('audio/')
    || type.includes('audio only');
}

function getCandidateBaseType(item) {
  const currentType = String(item?.type || '');
  if (currentType && !currentType.includes('Unknown')) return currentType;
  const extension = getUrlExtension(item?.url || '');
  const contentType = String(item?.contentType || '').toLowerCase();
  if (isAudioMediaCandidate(item)) return '🎵 Audio Only';
  if (contentType.startsWith('video/') || DIRECT_VIDEO_EXTENSIONS.has(extension)) return '🎬 Video + Audio';
  return inferTypeFromUrl(item?.url || '') || '🎬 Video + Audio';
}

let localInspectionBridgeCache = null;
let localInspectionBridgePromise = null;
let activeLocalInspections = 0;
const localInspectionWaiters = [];

async function getLocalInspectionBridge() {
  if (localInspectionBridgeCache) {
    if (localInspectionBridgeCache.expiresAt > Date.now()) return localInspectionBridgeCache;
    localInspectionBridgeCache = null;
  }
  if (localInspectionBridgePromise) return localInspectionBridgePromise;

  localInspectionBridgePromise = (async () => {
    let cachedPort = null;
    try {
      const cached = await chrome.storage.session.get('lastBridgePort');
      cachedPort = cached.lastBridgePort || null;
    } catch { /* Probe the supported local ports. */ }
    const ports = Array.from({ length: 11 }, (_, index) => 8765 + index)
      .sort((a, b) => (a === cachedPort ? -1 : b === cachedPort ? 1 : 0));
    const results = await Promise.all(ports.map(async (port) => {
      try {
        const response = await fetch(`http://127.0.0.1:${port}/bridge-info`, {
          headers: { [OVERLAY_BRIDGE_CLIENT_HEADER]: OVERLAY_BRIDGE_CLIENT_VALUE },
          signal: AbortSignal.timeout(1200)
        });
        if (!response.ok) return null;
        const data = await response.json();
        return typeof data.token === 'string' && data.token ? { port, token: data.token } : null;
      } catch { return null; }
    }));
    const bridge = results.find(Boolean) || null;
    if (bridge) {
      try { await chrome.storage.session.set({ lastBridgePort: bridge.port }); } catch {}
      localInspectionBridgeCache = { ...bridge, expiresAt: Date.now() + 5000 };
    }
    return localInspectionBridgeCache;
  })();

  try {
    return await localInspectionBridgePromise;
  } finally {
    localInspectionBridgePromise = null;
  }
}

async function withLocalInspectionSlot(operation) {
  if (activeLocalInspections >= 3) {
    await new Promise((resolve) => localInspectionWaiters.push(resolve));
  }
  activeLocalInspections += 1;
  try {
    return await operation();
  } finally {
    activeLocalInspections -= 1;
    localInspectionWaiters.shift()?.();
  }
}

async function inspectDirectMediaInApp(items, tabId) {
  if (!items.length) return [];
  const bridge = await getLocalInspectionBridge();
  if (!bridge) return [];

  const inspected = [];
  let nextIndex = 0;
  async function worker() {
    while (nextIndex < items.length) {
      const item = items[nextIndex++];
      const url = BME_SECURITY.normalizeHttpUrl(item.url || '');
      if (!url) continue;
      try {
        const remembered = tabId ? await getRememberedRequestContext(tabId, url) : null;
        const referer = remembered?.referer
          || BME_SECURITY.normalizeHttpUrl(item.referer || '')
          || '';
        const headers = { ...(item.requestHeaders || {}), ...(remembered?.headers || {}) };
        try {
          const cookies = await chrome.cookies.getAll({ url });
          if (cookies.length) headers.Cookie = cookies.map((cookie) => `${cookie.name}=${cookie.value}`).join('; ');
        } catch { /* The media host may not expose cookies to the extension. */ }

        const payload = {
          contextVersion: 2,
          kind: 'media',
          media: {
            url,
            referer,
            headers,
            contentType: String(item.contentType || '').slice(0, 120),
            mediaType: String(item.type || '').slice(0, 100),
            quality: String(item.quality || '').slice(0, 40),
            source: 'browser-media-classifier'
          }
        };
        const response = await withLocalInspectionSlot(() => fetch(`http://127.0.0.1:${bridge.port}/inspect`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-Bridge-Token': bridge.token,
            [OVERLAY_BRIDGE_CLIENT_HEADER]: OVERLAY_BRIDGE_CLIENT_VALUE
          },
          body: JSON.stringify(payload),
          signal: AbortSignal.timeout(13000)
        }));
        if (response.status === 403) localInspectionBridgeCache = null;
        if (!response.ok) continue;
        const result = await response.json();
        if (result?.ok && result.type) {
          inspected.push({ url, type: result.type, quality: result.quality || '' });
        }
      } catch { /* Keep the captured classification when local probing is unavailable. */ }
    }
  }
  await Promise.all(Array.from({ length: Math.min(3, items.length) }, worker));
  return inspected;
}

function promoteDirectoryMasterPlaylists(items) {
  const m3u8Entries = [];
  for (const item of items || []) {
    if (!item || !item.url) continue;
    try {
      const parsed = new URL(item.url);
      const lowerPath = parsed.pathname.toLowerCase();
      const ct = String(item.contentType || '').toLowerCase();
      if (!lowerPath.endsWith('.m3u8') && !lowerPath.endsWith('.txt') && !ct.includes('mpegurl')) continue;
      const lastSlash = lowerPath.lastIndexOf('/');
      const dirKey = `${parsed.origin}${lastSlash >= 0 ? lowerPath.slice(0, lastSlash + 1) : '/'}`;
      const filename = lastSlash >= 0 ? lowerPath.slice(lastSlash + 1) : lowerPath;
      m3u8Entries.push({ item, dirKey, filename });
    } catch {}
  }
  for (const entry of m3u8Entries) {
    if (!/^(?:index|playlist|manifest)\.(?:m3u8|txt)$/i.test(entry.filename)) continue;
    const hasChildOrSiblingVariant = m3u8Entries.some(
      (other) => other.item !== entry.item && (
        (other.dirKey === entry.dirKey && other.filename !== entry.filename)
        || (other.dirKey.length > entry.dirKey.length && other.dirKey.startsWith(entry.dirKey))
      )
    );
    if (
      hasChildOrSiblingVariant
      && (!entry.item.type || entry.item.type === '🎬 Video + Audio' || entry.item.type === '❓ Unknown' || entry.item.type === 'Unknown')
    ) {
      entry.item.type = '📋 Master Playlist';
    }
  }
  return items;
}

async function analyzeManifestsInParallel(items, tabId) {
  const manifests = items.filter(isManifestCandidate);
  const directMedia = items.filter(isDirectMediaInspectionCandidate);
  const audioMedia = items.filter((item) => isAudioMediaCandidate(item) && !isManifestCandidate(item));
  const [manifestGroups, probeResults] = await Promise.all([
    Promise.all(manifests.map((item) => analyzeManifests([item], tabId))),
    inspectDirectMediaInApp(directMedia, tabId)
  ]);
  const probedByUrl = new Map(probeResults.map((item) => [
    BME_SECURITY.normalizeHttpUrl(item.url) || item.url,
    item
  ]));
  const directResults = directMedia.map((item) => {
    const key = BME_SECURITY.normalizeHttpUrl(item.url) || item.url;
    const probed = probedByUrl.get(key);
    return probed
      ? { ...probed, url: item.url }
      : { url: item.url, type: getCandidateBaseType(item), quality: '' };
  });
  const audioResults = audioMedia.map((item) => ({
    url: item.url,
    type: getCandidateBaseType(item),
    quality: ''
  }));
  const flattenedManifests = promoteDirectoryMasterPlaylists(manifestGroups.flat());
  return flattenedManifests.concat(directResults, audioResults);
}

async function analyzeManifests(items, tabId) {
  const results = [];

  for (const item of items || []) {
    const url = String(item?.url || '');
    const extension = getUrlExtension(url);
    const contentType = String(item?.contentType || '').toLowerCase();
    const isM3U8 = extension === 'm3u8' || contentType.includes('mpegurl');
    const isMPD = extension === 'mpd' || contentType.includes('dash+xml');
    let type = item.type && !String(item.type).includes('Unknown')
      ? item.type
      : (inferTypeFromUrl(url) || '🎬 Video + Audio');
    let quality = item.quality || '';

    if (isM3U8) {
      if (isMasterM3U8Path(url) && (type === '🎬 Video + Audio' || type === '❓ Unknown')) {
        type = '📋 Master Playlist';
      }
      try {
        const response = await fetchManifestWithContext(url, tabId, 5000, item.referer || '');
        if (!response.ok) {
          recordDiagnostic('warn', 'manifest-analyze', `M3U8 fetch HTTP ${response.status} for ${url}`);
          const inspected = await inspectDirectMediaInApp([{
            url,
            type,
            contentType: item.contentType || '',
            referer: item.referer || '',
            requestHeaders: item.requestHeaders || {}
          }], tabId);
          if (inspected[0]?.quality) quality = inspected[0].quality;
          if (inspected[0]?.type && type !== '📋 Master Playlist' && !(type === '🎥 Video Only' && inspected[0].type === '🎬 Video + Audio') && !(type === '🎵 Audio Only' && inspected[0].type === '🎬 Video + Audio')) {
            type = inspected[0].type;
          }
        } else {
          const content = await response.text();
          const isMaster = /^#EXT-X-(?:STREAM-INF|I-FRAME-STREAM-INF):/mi.test(content);

          if (isMaster) {
            type = '📋 Master Playlist';
            const manifestContext = tabId
              ? await getRememberedRequestContext(tabId, url).catch(() => null)
              : null;
            let manifestOrigin = '';
            try { manifestOrigin = new URL(url).origin; } catch {}
            const heights = [];
            const variants = [];
            const discoveredSubtitles = [];
            const discoveredStreams = [];
            const audioGroupIdsWithUri = new Set();
            const lines = content.split(/\r?\n/);
            let pendingVariant = null;

            for (const rawLine of lines) {
              const line = rawLine.trim();
              if (/^#EXT-X-MEDIA:/i.test(line)) {
                const uriMatch = line.match(/(?:^|,)URI\s*=\s*(?:"([^"]+)"|'([^']+)'|([^,]+))/i);
                const rawUri = uriMatch && (uriMatch[1] || uriMatch[2] || uriMatch[3] || '').trim();
                const nameMatch = line.match(/(?:^|,)NAME\s*=\s*"([^"]+)"/i);
                const langMatch = line.match(/(?:^|,)LANGUAGE\s*=\s*"([^"]+)"/i);
                const groupMatch = line.match(/(?:^|,)GROUP-ID\s*=\s*"([^"]+)"/i);
                const rawLabel = (nameMatch?.[1] || langMatch?.[1] || '').replace(/^['"]+|['"]+$/g, '').trim();
                const groupId = (groupMatch?.[1] || '').trim();

                if (/\bTYPE\s*=\s*SUBTITLES\b/i.test(line) && rawUri) {
                  try {
                    const resolvedSubUrl = new URL(rawUri, url).href;
                    if (!isThumbnailSubtitleUrl(resolvedSubUrl)) {
                      discoveredSubtitles.push({
                        url: resolvedSubUrl,
                        type: rawLabel ? `📄 ${rawLabel}` : 'subtitle',
                        referer: manifestContext?.referer || item.referer || ''
                      });
                    }
                  } catch {}
                } else if (/\bTYPE\s*=\s*AUDIO\b/i.test(line) && rawUri) {
                  if (groupId) audioGroupIdsWithUri.add(groupId);
                  try {
                    const resolvedAudioUrl = new URL(rawUri, url).href;
                    const sameOrigin = new URL(resolvedAudioUrl).origin === manifestOrigin;
                    discoveredStreams.push({
                      url: resolvedAudioUrl,
                      type: '🎵 Audio Only',
                      quality: rawLabel || null,
                      referer: manifestContext?.referer || item.referer || '',
                      requestHeaders: sameOrigin ? (manifestContext?.headers || {}) : {},
                      contentType: 'application/vnd.apple.mpegurl'
                    });
                  } catch {}
                }
              }
              const streamInfo = line.match(/^#EXT-X-STREAM-INF:(.*)$/i);
              if (streamInfo) {
                const attrs = streamInfo[1];
                const resolution = attrs.match(/RESOLUTION\s*=\s*(\d+)x(\d+)/i);
                const nameQ = attrs.match(/(?:^|,)NAME\s*=\s*"?(\d{3,4}p|4k|2k)"?/i);
                const resolvedQuality = resolution
                  ? qualityLabelFromHeight(resolution[2])
                  : (nameQ ? nameQ[1].toLowerCase() : '');
                if (resolvedQuality) heights.push(resolvedQuality);
                const audioGroupMatch = attrs.match(/(?:^|,)AUDIO\s*=\s*"([^"]+)"/i);
                const codecsMatch = attrs.match(/(?:^|,)CODECS\s*=\s*"([^"]+)"/i);
                pendingVariant = {
                  url: '',
                  quality: resolvedQuality,
                  audioGroupId: (audioGroupMatch?.[1] || '').trim(),
                  codecs: (codecsMatch?.[1] || '').trim()
                };
                continue;
              }

              const iframeInfo = line.match(/^#EXT-X-I-FRAME-STREAM-INF:(.*)$/i);
              if (iframeInfo) {
                const attributes = iframeInfo[1];
                const resolution = attributes.match(/RESOLUTION\s*=\s*(\d+)x(\d+)/i);
                const resolvedQuality = resolution ? qualityLabelFromHeight(resolution[2]) : '';
                const uri = attributes.match(/(?:^|,)URI\s*=\s*(?:"([^"]+)"|'([^']+)'|([^,]+))/i);
                const variantUrl = uri && (uri[1] || uri[2] || uri[3] || '').trim();
                if (resolvedQuality) heights.push(resolvedQuality);
                if (variantUrl) variants.push({ url: variantUrl, quality: resolvedQuality, isIframe: true });
                continue;
              }

              if (pendingVariant && line && !line.startsWith('#')) {
                pendingVariant.url = line;
                if (!pendingVariant.quality) {
                  const urlQ = line.match(/(?:^|[\/_\-\.=])(2160p|1440p|1080p|720p|480p|360p|240p|144p)(?:[\/_\-\.&?]|$)/i);
                  if (urlQ) {
                    pendingVariant.quality = urlQ[1].toLowerCase();
                    heights.push(pendingVariant.quality);
                  }
                }
                const hasSeparateAudio = (pendingVariant.audioGroupId && audioGroupIdsWithUri.has(pendingVariant.audioGroupId))
                  || audioGroupIdsWithUri.size > 0;
                const hasVideoOnlyCodec = Boolean(
                  pendingVariant.codecs
                  && /(?:avc1|hev1|hvc1|vp0?9|av01)/i.test(pendingVariant.codecs)
                  && !/(?:mp4a|ac-3|ec-3|opus|vorbis|flac)/i.test(pendingVariant.codecs)
                );
                const variantType = (hasSeparateAudio || hasVideoOnlyCodec) ? '🎥 Video Only' : '🎬 Video + Audio';
                pendingVariant.type = variantType;
                variants.push(pendingVariant);
                try {
                  const resolvedVarUrl = new URL(line, url).href;
                  const sameOrigin = new URL(resolvedVarUrl).origin === manifestOrigin;
                  discoveredStreams.push({
                    url: resolvedVarUrl,
                    type: variantType,
                    quality: pendingVariant.quality || null,
                    referer: manifestContext?.referer || item.referer || '',
                    requestHeaders: sameOrigin ? (manifestContext?.headers || {}) : {},
                    contentType: 'application/vnd.apple.mpegurl'
                  });
                } catch {}
                pendingVariant = null;
              }
            }

            if (discoveredSubtitles.length && tabId) {
              await saveMediaUrlBatch(tabId, discoveredSubtitles);
            }
            if (discoveredStreams.length && tabId) {
              await saveMediaUrlBatch(tabId, discoveredStreams);
            }
            const variantsNeedingProbe = variants
              .filter((variant) => !variant.quality && variant.url)
              .map((variant) => {
                try {
                  const resolvedUrl = new URL(variant.url, url).href;
                  const sameOrigin = new URL(resolvedUrl).origin === manifestOrigin;
                  return {
                    url: resolvedUrl,
                    type: variant.type || '🎥 Video Only',
                    referer: manifestContext?.referer || item.referer || '',
                    requestHeaders: sameOrigin ? (manifestContext?.headers || {}) : {}
                  };
                } catch { return null; }
              })
              .filter(Boolean);
            if (variantsNeedingProbe.length) {
              const probedVariants = await inspectDirectMediaInApp(variantsNeedingProbe, tabId);
              probedVariants.forEach((variant) => {
                if (variant.quality) heights.push(variant.quality);
              });
            }
            quality = heights.length
              ? heights.sort((a, b) => Number.parseInt(b, 10) - Number.parseInt(a, 10))[0]
              : (quality || '');
          } else {
            if (isFalsePositiveM3U8Url(url, content)) {
              if (tabId) removeCapturedMediaUrl(tabId, url);
              continue;
            }
            quality = extractQualityFromM3U8(content) || quality;
            if (!quality) {
              const inspected = await inspectDirectMediaInApp([{
                url,
                type,
                referer: item.referer || ''
              }], tabId);
              if (inspected[0]?.quality) quality = inspected[0].quality;
              if (inspected[0]?.type && type !== '📋 Master Playlist' && !(type === '🎥 Video Only' && inspected[0].type === '🎬 Video + Audio') && !(type === '🎵 Audio Only' && inspected[0].type === '🎬 Video + Audio')) {
                type = inspected[0].type;
              }
            }
            if (type === '❓ Unknown' || type === '🎬 Video + Audio') {
              type = inferTypeFromUrl(url) || type;
            }
          }
        }
      } catch (error) {
        // Preserve the existing media type; a quality is shown only when source metadata supplies it.
        recordDiagnostic('error', 'manifest-analyze', error?.message || `M3U8 fetch failed for ${url}`);
        try {
          const inspected = await inspectDirectMediaInApp([{
            url,
            type,
            contentType: item.contentType || '',
            referer: item.referer || '',
            requestHeaders: item.requestHeaders || {}
          }], tabId);
          if (inspected[0]?.quality) quality = inspected[0].quality;
          if (inspected[0]?.type && type !== '📋 Master Playlist' && !(type === '🎥 Video Only' && inspected[0].type === '🎬 Video + Audio') && !(type === '🎵 Audio Only' && inspected[0].type === '🎬 Video + Audio')) {
            type = inspected[0].type;
          }
        } catch {}
      }
    } else if (isMPD) {
      try {
        const response = await fetchManifestWithContext(url, tabId, 5000, item.referer || '');
        if (!response.ok) {
          recordDiagnostic('warn', 'manifest-analyze', `MPD fetch HTTP ${response.status} for ${url}`);
          const inspected = await inspectDirectMediaInApp([{
            url,
            type,
            contentType: item.contentType || '',
            referer: item.referer || '',
            requestHeaders: item.requestHeaders || {}
          }], tabId);
          if (inspected[0]?.quality) quality = inspected[0].quality;
          if (inspected[0]?.type && type !== '📋 Master Playlist') type = inspected[0].type;
        } else {
          const content = await response.text();
          let hasVideo = false;
          let hasAudio = false;
          const tagPattern = /<(?:[\w.-]+:)?(?:AdaptationSet|Representation)\b([^>]*)>/gi;
          for (const match of content.matchAll(tagPattern)) {
            const attributes = match[1];
            const mimeType = (attributes.match(/\bmimeType\s*=\s*["']([^"']+)["']/i) || [])[1] || '';
            const contentTypeValue = (attributes.match(/\bcontentType\s*=\s*["']([^"']+)["']/i) || [])[1] || '';
            const streamKind = `${mimeType} ${contentTypeValue}`.toLowerCase();
            if (streamKind.includes('video')) hasVideo = true;
            if (streamKind.includes('audio')) hasAudio = true;
          }
          if (/\bcontentType\s*=\s*["']video["']|\bmimeType\s*=\s*["'][^"']*video/i.test(content)) hasVideo = true;
          if (/\bcontentType\s*=\s*["']audio["']|\bmimeType\s*=\s*["'][^"']*audio/i.test(content)) hasAudio = true;
          if (/<(?:[\w.-]+:)?MPD\b/i.test(content) && ((hasVideo && hasAudio) || /<(?:[\w.-]+:)?AdaptationSet\b/i.test(content))) {
            type = '📋 Master Playlist';
          } else if (hasVideo && hasAudio) type = '🎬 Video + Audio';
          else if (hasVideo) type = '🎥 Video Only';
          else if (hasAudio) type = '🎵 Audio Only';
          quality = extractQualityFromMPD(content) || quality;
        }
      } catch (error) {
        // Preserve the existing media type and leave quality blank without source metadata.
        recordDiagnostic('error', 'manifest-analyze', error?.message || `MPD fetch failed for ${url}`);
      }
    }

    results.push({ url, type, quality });
  }

  return results;
}

// ===== Direct Browser Download Interception & In-Page Modal Bridge =====
function isBypassedDownloadUrl(url) {
  if (!url) return false;
  const now = Date.now();
  for (const [key, expiresAt] of bypassedDownloadUrls.entries()) {
    if (expiresAt <= now) bypassedDownloadUrls.delete(key);
  }
  if (bypassedDownloadUrls.has(url)) {
    bypassedDownloadUrls.delete(url);
    return true;
  }
  return false;
}

async function buildDirectDownloadContext(url, tabId, fallbackReferer = '') {
  const cleanUrl = BME_SECURITY.normalizeHttpUrl(url);
  if (!cleanUrl) return { url: '', referer: '', headers: {} };
  const remembered = tabId ? await getRememberedRequestContext(tabId, cleanUrl).catch(() => null) : null;
  const referer = remembered?.referer
    || BME_SECURITY.normalizeHttpUrl(fallbackReferer || '')
    || '';
  const headers = { ...(remembered?.headers || {}) };
  try {
    const cookies = await chrome.cookies.getAll({ url: cleanUrl });
    if (cookies.length) {
      headers.Cookie = cookies.map((cookie) => `${cookie.name}=${cookie.value}`).join('; ');
    }
  } catch {}
  return { url: cleanUrl, referer, headers };
}

async function handleDirectDownloadBridgeRequest(payload, sender) {
  if (!payload || typeof payload !== 'object') {
    return { ok: false, error: 'Invalid request payload' };
  }
  const bridge = await getLocalInspectionBridge();
  if (!bridge) {
    return { ok: false, error: 'Desktop downloader bridge is not running' };
  }
  const tabId = sender?.tab?.id || null;
  const enriched = { ...payload };
  if (['prepare', 'start', 'enqueue'].includes(enriched.sub_action) && enriched.url) {
    const ctx = await buildDirectDownloadContext(
      enriched.url,
      tabId,
      enriched.referer || sender?.url || ''
    );
    enriched.url = ctx.url || enriched.url;
    enriched.referer = enriched.referer || ctx.referer;
    enriched.headers = { ...(ctx.headers || {}), ...(enriched.headers || {}) };
  }

  const timeoutMs = enriched.sub_action === 'browse_folder' ? 125000 : 18000;
  try {
    const response = await fetch(`http://127.0.0.1:${bridge.port}/direct-download`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Bridge-Token': bridge.token,
        [OVERLAY_BRIDGE_CLIENT_HEADER]: OVERLAY_BRIDGE_CLIENT_VALUE
      },
      body: JSON.stringify(enriched),
      signal: AbortSignal.timeout(timeoutMs)
    });
    if (response.status === 403) {
      localInspectionBridgeCache = null;
    }
    const data = await response.json();
    return data || { ok: false, error: 'Empty bridge response' };
  } catch (error) {
    return {
      ok: false,
      error: error?.name === 'AbortError' ? 'Bridge request timed out' : (error?.message || 'Bridge connection failed')
    };
  }
}

if (typeof chrome !== 'undefined' && chrome.downloads && chrome.downloads.onCreated) {
  chrome.downloads.onCreated.addListener(async (downloadItem) => {
    try {
      if (!downloadItem || downloadItem.state && downloadItem.state !== 'in_progress') return;
      const rawUrl = downloadItem.finalUrl || downloadItem.url || '';
      const cleanUrl = BME_SECURITY.normalizeHttpUrl(rawUrl) || BME_SECURITY.normalizeHttpUrl(downloadItem.url || '');
      if (!cleanUrl) return;
      if (isBypassedDownloadUrl(cleanUrl) || isBypassedDownloadUrl(downloadItem.url || '')) return;
      if (downloadItem.byExtensionId === chrome.runtime.id && /browser-media-extractor-log/i.test(downloadItem.filename || '')) {
        return;
      }

      const settings = await chrome.storage.local.get({ enableDownloadIntercept: true });
      if (settings.enableDownloadIntercept === false) return;

      const bridge = await getLocalInspectionBridge();
      if (!bridge) return;

      try { await chrome.downloads.cancel(downloadItem.id); } catch {}
      try { await chrome.downloads.erase({ id: downloadItem.id }); } catch {}

      const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      const activeTab = tabs && tabs.length ? tabs[0] : null;
      if (!activeTab || !Number.isInteger(activeTab.id) || activeTab.id < 0) return;

      const rawFilename = String(downloadItem.filename || '').split(/[\\/]/).pop() || '';
      const fileSize = Math.max(0, Number(downloadItem.totalBytes || downloadItem.fileSize || 0));
      const mime = String(downloadItem.mime || '');
      const fallbackReferer = downloadItem.referrer || activeTab.url || '';

      try {
        await chrome.scripting.executeScript({
          target: { tabId: activeTab.id, frameIds: [0] },
          files: ['overlay.js']
        });
      } catch {}

      chrome.tabs.sendMessage(
        activeTab.id,
        {
          action: 'bmeShowDownloadInterceptModal',
          initialData: {
            url: cleanUrl,
            referer: fallbackReferer,
            filename: rawFilename,
            file_size: fileSize,
            mime: mime
          }
        },
        { frameId: 0 },
        () => { void chrome.runtime.lastError; }
      );
    } catch (error) {
      recordDiagnostic('error', 'download-intercept', error?.message || 'Intercept error');
    }
  });
}
