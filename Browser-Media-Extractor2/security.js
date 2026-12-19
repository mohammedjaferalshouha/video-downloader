(function exposeSecurityHelpers(root, factory) {
  const helpers = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = helpers;
  }
  root.BME_SECURITY = helpers;
}(typeof globalThis !== 'undefined' ? globalThis : this, function createSecurityHelpers() {
  'use strict';

  const BACKGROUND_ACTIONS = new Set([
    'recordDiagnostic',
    'getDiagnostics',
    'clearDiagnostics',
    'setActiveSubtitle',
    'markInternalSubtitleProbe',
    'getReferer',
    'extractTopPageMedia',
    'analyzeManifests',
    'getCapturedMediaUrls',
    'getMediaRequestContext',
    'recordPageMedia',
    'manifestObserved',
    'getOverlayCandidates',
    'sendOverlayMedia',
    'directDownloadRequest',
    'bypassAndBrowserDownload',
  ]);

  function isPlainObject(value) {
    return Boolean(
      value
      && typeof value === 'object'
      && !Array.isArray(value)
      && Object.getPrototypeOf(value) === Object.prototype
    );
  }

  function normalizeHttpUrl(value) {
    if (typeof value !== 'string' || value.length > 16384) return '';
    try {
      const parsed = new URL(value);
      if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return '';
      parsed.username = '';
      parsed.password = '';
      return parsed.href;
    } catch {
      return '';
    }
  }

  function normalizeActiveSubtitleUrl(value) {
    if (typeof value !== 'string' || value.length > 16384) return '';
    const trimmed = value.trim();
    const httpUrl = normalizeHttpUrl(trimmed);
    if (httpUrl) return httpUrl;
    if (/^blob:/i.test(trimmed)) {
      if (/[\s<>"]/.test(trimmed)) return '';
      const innerHttp = normalizeHttpUrl(trimmed.slice(5));
      if (!innerHttp) return '';
      return `blob:${innerHttp}`;
    }
    return '';
  }

  function normalizeMagnetUrl(value) {
    if (typeof value !== 'string' || value.length > 16384) return '';
    const trimmed = value.trim();
    if (!/^magnet:\?/i.test(trimmed)) return '';
    if (!/[?&]xt=urn:bt/i.test(trimmed)) return '';
    if (/[\s<>"]/.test(trimmed)) return '';
    return trimmed;
  }

  function sanitizeDiagnostic(value, maximumLength = 1000) {
    return String(value || '')
      .replace(/https?:\/\/[^\s"'<>]+/gi, (url) => {
        try {
          const parsed = new URL(url);
          parsed.search = parsed.search ? '?<redacted>' : '';
          return parsed.href;
        } catch {
          return '<redacted-url>';
        }
      })
      .replace(
        /\b(cookie|authorization|token|key)\s*[:=]\s*[^\s|]+/gi,
        '$1=<redacted>'
      )
      .slice(0, Math.max(1, Number(maximumLength) || 1000));
  }

  function validateBackgroundMessage(message, sender, runtimeId) {
    if (!isPlainObject(message) || !BACKGROUND_ACTIONS.has(message.action)) {
      return false;
    }
    if (!sender || sender.id !== runtimeId) return false;

    if (
      (message.action === 'recordPageMedia' || message.action === 'manifestObserved' || message.action === 'getOverlayCandidates' || message.action === 'sendOverlayMedia')
      && (!sender.tab || !Number.isInteger(sender.tab.id) || sender.tab.id < 0)
    ) return false;

    if (message.action === 'manifestObserved') {
      return Boolean(normalizeHttpUrl(message.url))
        && (message.type === undefined || (typeof message.type === 'string' && message.type.length <= 100))
        && (message.quality === undefined || (typeof message.quality === 'string' && message.quality.length <= 40))
        && (message.contentType === undefined || (typeof message.contentType === 'string' && message.contentType.length <= 160))
        && (message.referer === undefined || (typeof message.referer === 'string' && message.referer.length <= 16384))
        && (message.subtitles === undefined || (Array.isArray(message.subtitles) && message.subtitles.length <= 60))
        && (message.variants === undefined || (Array.isArray(message.variants) && message.variants.length <= 60))
        && (message.audioTracks === undefined || (Array.isArray(message.audioTracks) && message.audioTracks.length <= 40));
    }

    if (message.action === 'recordPageMedia') {
      return Array.isArray(message.items)
        && message.items.length <= 500
        && message.items.every((item) => {
          if (typeof item === 'string') return Boolean(normalizeHttpUrl(item));
          return isPlainObject(item)
            && Boolean(normalizeHttpUrl(item.url))
            && (item.type === undefined || (typeof item.type === 'string' && item.type.length <= 100));
        });
    }

    if (message.action === 'getOverlayCandidates') return true;
    if (message.action === 'sendOverlayMedia') {
      return Boolean(normalizeHttpUrl(message.url) || normalizeMagnetUrl(message.url))
        && (message.type === undefined || (typeof message.type === 'string' && message.type.length <= 100))
        && (message.quality === undefined || (typeof message.quality === 'string' && message.quality.length <= 40))
        && (message.fallbackReferer === undefined || (typeof message.fallbackReferer === 'string' && message.fallbackReferer.length <= 16384))
        && (message.pageUrl === undefined || (typeof message.pageUrl === 'string' && message.pageUrl.length <= 16384));
    }
    if (message.action === 'setActiveSubtitle') {
      return Boolean(normalizeActiveSubtitleUrl(message.url))
        && (
          message.tabId === undefined
          || (Number.isInteger(message.tabId) && message.tabId > 0)
        );
    }
    if (message.action === 'markInternalSubtitleProbe') {
      return Boolean(normalizeHttpUrl(message.url))
        && (
          message.tabId === undefined
          || (Number.isInteger(message.tabId) && message.tabId > 0)
        );
    }

    if (message.action === 'recordDiagnostic') {
      return (
        ['info', 'warning', 'error'].includes(message.level)
        && typeof message.source === 'string'
        && typeof message.message === 'string'
        && message.source.length <= 80
        && message.message.length <= 4000
      );
    }
    if (message.action === 'analyzeManifests') {
      return (
        Array.isArray(message.items)
        && message.items.length <= 500
        && message.items.every((item) => {
          const itemUrl = typeof item === 'string' ? item : item?.url;
          return Boolean(normalizeHttpUrl(itemUrl));
        })
      );
    }
    if (message.action === 'getMediaRequestContext') {
      return Boolean(normalizeHttpUrl(message.url));
    }
    if (message.action === 'bypassAndBrowserDownload') {
      return Boolean(normalizeHttpUrl(message.url));
    }
    if (message.action === 'directDownloadRequest') {
      return isPlainObject(message.payload)
        && ['prepare', 'check_duplicate', 'browse_folder', 'start', 'enqueue', 'status', 'control'].includes(message.payload.sub_action);
    }
    if (
      message.action === 'getReferer'
      || message.action === 'getCapturedMediaUrls'
      || message.action === 'extractTopPageMedia'
    ) {
      return (
        message.tabId === undefined
        || (Number.isInteger(message.tabId) && message.tabId > 0)
      );
    }
    return true;
  }

  return Object.freeze({
    isPlainObject,
    normalizeHttpUrl,
    normalizeActiveSubtitleUrl,
    normalizeMagnetUrl,
    sanitizeDiagnostic,
    validateBackgroundMessage,
  });
}));
