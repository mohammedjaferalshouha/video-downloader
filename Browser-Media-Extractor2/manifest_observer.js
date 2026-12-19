// manifest_observer.js - Passive MAIN-world manifest reader for Browser Media Extractor.
// Observes HLS (#EXTM3U) and DASH (<MPD) manifest text already fetched by the page player
// without modifying requests, headers, or responses, so opaque/proxied master playlists
// are classified accurately as Master Playlist even when background fetches are blocked.
(() => {
  if (globalThis.__bmeManifestObserverLoaded) return;
  globalThis.__bmeManifestObserverLoaded = true;

  const MAX_MANIFEST_BYTES = 512 * 1024;
  const MAX_BUFFER_ITEMS = 40;
  const observedByUrl = new Map();

  function qualityFromHeight(h) {
    if (!Number.isFinite(h) || h < 100) return '';
    if (h >= 2100) return '2160p';
    if (h >= 1400) return '1440p';
    if (h >= 1000) return '1080p';
    if (h >= 700) return '720p';
    if (h >= 450) return '480p';
    if (h >= 340) return '360p';
    return `${h}p`;
  }

  function inferQualityFromUrlOrLabel(str) {
    if (!str) return '';
    const m = String(str).match(/(?:^|[\/_.-]|\b)(2160|1440|1080|720|480|360|240)p?(?:[\/_.-]|\b|$)/i);
    if (m) return `${m[1]}p`;
    if (/\b4k\b/i.test(str)) return '2160p';
    if (/\b2k\b/i.test(str)) return '1440p';
    return '';
  }

  function isSkippedContentType(ct) {
    const low = String(ct || '').toLowerCase();
    if (!low) return false;
    // Never skip HLS (audio/mpegurl, audio/x-mpegurl, application/vnd.apple.mpegurl) or DASH manifests!
    if (low.includes('mpegurl') || low.includes('dash+xml')) return false;
    return (
      low.startsWith('image/')
      || low.startsWith('font/')
      || low.startsWith('audio/')
      || low.startsWith('video/mp4')
      || low.startsWith('video/mp2t')
      || low.startsWith('video/webm')
      || low.includes('javascript')
      || low.includes('text/css')
      || low.includes('text/html')
      || low.includes('application/json')
    );
  }

  function resolveAbsoluteUrl(raw, base) {
    try {
      const u = new URL(raw, base || window.location.href);
      if (u.protocol === 'http:' || u.protocol === 'https:') return u.href;
    } catch {}
    return '';
  }

  function inspectManifestText(rawUrl, text, contentType) {
    if (!rawUrl || !text || typeof text !== 'string') return;
    const url = resolveAbsoluteUrl(rawUrl, window.location.href);
    if (!url) return;
    const trimmed = text.trimStart();
    if (!trimmed) return;

    let payload = null;

    if (trimmed.startsWith('#EXTM3U')) {
      const isMaster = /^#EXT-X-(?:STREAM-INF|I-FRAME-STREAM-INF):/mi.test(trimmed);
      if (isMaster) {
        const heights = [];
        const resRe = /RESOLUTION\s*=\s*\d+\s*x\s*(\d+)/gi;
        let m;
        while ((m = resRe.exec(trimmed)) !== null) {
          const h = parseInt(m[1], 10);
          if (h >= 100) heights.push(h);
        }
        const subtitles = [];
        const audioTracks = [];
        const audioGroupsWithUri = new Set();
        const variants = [];
        const lines = trimmed.split(/\r?\n/);
        for (const rawLine of lines) {
          const line = rawLine.trim();
          if (/^#EXT-X-MEDIA:/i.test(line)) {
            const uriMatch = line.match(/(?:^|,)URI\s*=\s*(?:"([^"]+)"|'([^']+)'|([^,]+))/i);
            const mediaUri = uriMatch && (uriMatch[1] || uriMatch[2] || uriMatch[3] || '').trim();
            const absMedia = mediaUri ? resolveAbsoluteUrl(mediaUri, url) : '';
            const nameMatch = line.match(/\bNAME\s*=\s*(?:"([^"]+)"|([^,]+))/i);
            const langMatch = line.match(/\bLANGUAGE\s*=\s*(?:"([^"]+)"|([^,]+))/i);
            const groupMatch = line.match(/\bGROUP-ID\s*=\s*(?:"([^"]+)"|([^,]+))/i);
            const label = ((nameMatch && (nameMatch[1] || nameMatch[2])) || (langMatch && (langMatch[1] || langMatch[2])) || '').trim();
            const groupId = ((groupMatch && (groupMatch[1] || groupMatch[2])) || '').trim();

            if (/\bTYPE\s*=\s*SUBTITLES\b/i.test(line)) {
              if (absMedia && !/(?:thumb|sprite|storyboard|trickplay)/i.test(absMedia)) {
                subtitles.push({ url: absMedia, label });
              }
            } else if (/\bTYPE\s*=\s*AUDIO\b/i.test(line)) {
              if (absMedia) {
                if (groupId) audioGroupsWithUri.add(groupId);
                audioTracks.push({ url: absMedia, quality: label, type: '🎵 Audio Only' });
              }
            }
          }
        }

        let pendingInf = null;
        for (const rawLine of lines) {
          const line = rawLine.trim();
          if (/^#EXT-X-STREAM-INF:/i.test(line)) {
            const resM = line.match(/RESOLUTION\s*=\s*\d+\s*x\s*(\d+)/i);
            const nameM = line.match(/\bNAME\s*=\s*(?:"([^"]+)"|([^,]+))/i);
            const audioM = line.match(/\bAUDIO\s*=\s*(?:"([^"]+)"|([^,]+))/i);
            const codecsM = line.match(/\bCODECS\s*=\s*"([^"]+)"/i);
            const hVal = resM ? parseInt(resM[1], 10) : 0;
            const nameVal = ((nameM && (nameM[1] || nameM[2])) || '').trim();
            const qVal = (hVal >= 100 ? qualityFromHeight(hVal) : '') || inferQualityFromUrlOrLabel(nameVal);
            if (qVal) {
              const parsedH = parseInt(qVal, 10);
              if (parsedH >= 100) heights.push(parsedH);
            }
            const audioGroup = ((audioM && (audioM[1] || audioM[2])) || '').trim();
            const codecsRaw = (codecsM ? codecsM[1] : '').toLowerCase();
            const hasVideoCodec = /(?:avc1|h264|hev1|hvc1|hevc|vp09|vp9|av01)/.test(codecsRaw);
            const hasAudioCodec = /(?:mp4a|ac-3|ec-3|opus|vorbis|flac|mp3)/.test(codecsRaw);
            const isVideoOnly = Boolean(
              (audioGroup && audioGroupsWithUri.has(audioGroup))
              || (audioTracks.length > 0 && audioGroup)
              || (hasVideoCodec && !hasAudioCodec)
            );
            pendingInf = { quality: qVal, type: isVideoOnly ? '🎥 Video Only' : '🎬 Video + Audio' };
          } else if (pendingInf && line && !line.startsWith('#')) {
            const absVar = resolveAbsoluteUrl(line, url);
            if (absVar) {
              const varQ = pendingInf.quality || inferQualityFromUrlOrLabel(absVar);
              if (varQ) {
                const parsedH = parseInt(varQ, 10);
                if (parsedH >= 100) heights.push(parsedH);
              }
              variants.push({ url: absVar, quality: varQ, type: pendingInf.type });
            }
            pendingInf = null;
          }
        }

        const quality = heights.length ? qualityFromHeight(Math.max(...heights)) : inferQualityFromUrlOrLabel(url);
        payload = {
          __bmeManifestMeta: true,
          url,
          isMaster: true,
          type: '📋 Master Playlist',
          quality,
          contentType: contentType || 'application/vnd.apple.mpegurl',
          subtitles: subtitles.slice(0, 40),
          variants: variants.slice(0, 40),
          audioTracks: audioTracks.slice(0, 25)
        };
      } else if (/^#EXTINF:/mi.test(trimmed)) {
        const mediaLines = trimmed.split(/\r?\n/).map((l) => l.trim()).filter((l) => l && !l.startsWith('#'));
        if (mediaLines.length > 0 && mediaLines.every((l) => /\.(?:vtt|webvtt|srt|ttml|dfxp|jpg|jpeg|png|webp)(?:[?#]|$)/i.test(l))) {
          return;
        }
        const lower = url.toLowerCase();
        const isAudioSegments = mediaLines.length > 0 && mediaLines.every((l) => /\.(?:aac|m4a|mp3|ac3|eac3|opus|ogg|wav|flac|cmfa)(?:[?#]|$)/i.test(l));
        const isVideoOnlySegments = mediaLines.length > 0 && mediaLines.every((l) => /\.(?:cmfv|m4v|h264|264|265|hevc)(?:[?#]|$)/i.test(l));
        let variantType = '🎬 Video + Audio';
        if (isAudioSegments || /(?:^|[\/_.-])(?:audio|aud|sound|a\d+)(?:[\/_.-]|$)/i.test(lower)) {
          variantType = '🎵 Audio Only';
        } else if (isVideoOnlySegments || /(?:^|[\/_.-])(?:video_only|videoonly|vid_only)(?:[\/_.-]|$)/i.test(lower)) {
          variantType = '🎥 Video Only';
        }
        payload = {
          __bmeManifestMeta: true,
          url,
          isMaster: false,
          type: variantType,
          quality: variantType === '🎵 Audio Only' ? '' : inferQualityFromUrlOrLabel(url),
          contentType: contentType || 'application/vnd.apple.mpegurl',
          subtitles: []
        };
      }
    } else if (/^\s*(?:<\?xml[^>]*>\s*)?<MPD[\s>]/i.test(trimmed.slice(0, 600))) {
      const heights = [];
      const hRe = /\bheight\s*=\s*["'](\d+)["']/gi;
      let m;
      while ((m = hRe.exec(trimmed)) !== null) {
        const h = parseInt(m[1], 10);
        if (h >= 100) heights.push(h);
      }
      payload = {
        __bmeManifestMeta: true,
        url,
        isMaster: true,
        type: '📋 Master Playlist',
        quality: heights.length ? qualityFromHeight(Math.max(...heights)) : '',
        contentType: contentType || 'application/dash+xml',
        subtitles: []
      };
    }

    if (!payload) return;
    if (observedByUrl.size >= MAX_BUFFER_ITEMS && !observedByUrl.has(url)) {
      const firstKey = observedByUrl.keys().next().value;
      if (firstKey) observedByUrl.delete(firstKey);
    }
    observedByUrl.set(url, payload);
    try {
      window.postMessage(payload, '*');
    } catch {}
  }

  function inspectBufferIfManifest(url, buf, contentType) {
    if (!buf || typeof buf.byteLength !== 'number') return;
    if (buf.byteLength < 16 || buf.byteLength > MAX_MANIFEST_BYTES) return;
    try {
      const headBytes = new Uint8Array(buf, 0, Math.min(256, buf.byteLength));
      let headStr = '';
      for (let i = 0; i < headBytes.length; i++) {
        headStr += String.fromCharCode(headBytes[i]);
      }
      const trimmedHead = headStr.trimStart();
      if (!trimmedHead.startsWith('#EXTM3U') && !/^(?:<\?xml[^>]*>\s*)?<MPD[\s>]/i.test(trimmedHead)) {
        return;
      }
      const text = new TextDecoder('utf-8').decode(buf);
      inspectManifestText(url, text, contentType);
    } catch {}
  }

  // Replay buffered manifests when content.js initializes at document_idle
  window.addEventListener('message', (event) => {
    if (event.source !== window || !event.data || event.data.__bmeManifestReplay !== true) return;
    for (const payload of observedByUrl.values()) {
      try {
        window.postMessage(payload, '*');
      } catch {}
    }
  });

  // 1. Passive window.fetch observer
  if (typeof window.fetch === 'function') {
    const origFetch = window.fetch;
    window.fetch = function(...args) {
      const reqUrl = typeof args[0] === 'string'
        ? args[0]
        : (args[0] && typeof args[0].url === 'string' ? args[0].url : '');
      const promise = origFetch.apply(this, args);
      try {
        if (promise && typeof promise.then === 'function') {
          promise.then((response) => {
            try {
              if (!response || !response.ok || response.type === 'opaque') return;
              const ct = response.headers ? (response.headers.get('content-type') || '') : '';
              if (isSkippedContentType(ct)) return;
              const cl = response.headers ? parseInt(response.headers.get('content-length') || '0', 10) : 0;
              if (cl > MAX_MANIFEST_BYTES) return;
              const finalUrl = response.url || reqUrl;
              const clone = response.clone();
              clone.arrayBuffer().then((buf) => {
                inspectBufferIfManifest(finalUrl, buf, ct);
              }).catch(() => {});
            } catch {}
          }).catch(() => {});
        }
      } catch {}
      return promise;
    };
  }

  // 2. Passive XMLHttpRequest observer
  if (typeof XMLHttpRequest !== 'undefined' && XMLHttpRequest.prototype) {
    const origOpen = XMLHttpRequest.prototype.open;
    const origSend = XMLHttpRequest.prototype.send;

    XMLHttpRequest.prototype.open = function(method, url, ...rest) {
      try {
        this.__bmeUrl = typeof url === 'string' ? url : String(url || '');
      } catch {}
      return origOpen.call(this, method, url, ...rest);
    };

    XMLHttpRequest.prototype.send = function(...args) {
      try {
        this.addEventListener('load', function() {
          try {
            if (this.status < 200 || this.status >= 300) return;
            const ct = this.getResponseHeader ? (this.getResponseHeader('content-type') || '') : '';
            if (isSkippedContentType(ct)) return;
            const finalUrl = this.responseURL || this.__bmeUrl || '';
            if (!finalUrl) return;
            const rt = this.responseType || '';
            if (rt === '' || rt === 'text') {
              const txt = this.responseText;
              if (txt && txt.length >= 16 && txt.length <= MAX_MANIFEST_BYTES) {
                inspectManifestText(finalUrl, txt, ct);
              }
            } else if (rt === 'arraybuffer' && this.response instanceof ArrayBuffer) {
              inspectBufferIfManifest(finalUrl, this.response, ct);
            }
          } catch {}
        }, { once: true });
      } catch {}
      return origSend.apply(this, args);
    };
  }
})();
