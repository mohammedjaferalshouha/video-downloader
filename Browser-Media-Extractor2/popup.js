// popup.js - Browser Media Extractor (الإصدار النهائي مع دعم التبويبات)

document.addEventListener('DOMContentLoaded', function() {
    const BRIDGE_CLIENT_HEADER = 'X-Browser-Media-Extractor';
    const BRIDGE_CLIENT_VALUE = '1';
    const toast = document.getElementById('toast');
    const container = document.getElementById('sections-container');
    const diagnostic = document.getElementById('diagnostic');
    const bridgeCheckButton = document.getElementById('bridge-check');
    const saveExtensionLogButton = document.getElementById('save-extension-log');
    const clearExtensionLogButton = document.getElementById('clear-extension-log');
    let activeTabId = null;
    const POPUP_VISIBLE_LIMIT = 8;
    const expandedPopupSections = new Set();

    function recordDiagnostic(level, source, message) {
        chrome.runtime.sendMessage({ action: 'recordDiagnostic', level, source, message });
    }

    function getDiagnostics() {
        return new Promise((resolve) => {
            chrome.runtime.sendMessage({ action: 'getDiagnostics' }, (response) => {
                resolve(Array.isArray(response?.entries) ? response.entries : []);
            });
        });
    }

    async function saveExtensionLog() {
        const entries = await getDiagnostics();
        const header = [
            'Browser Media Extractor extension diagnostic log',
            `Generated: ${new Date().toISOString()}`,
            'Sensitive request values are intentionally redacted.',
            ''
        ];
        const rows = entries.map((entry) =>
            `[${entry.time}] ${entry.level.toUpperCase()} ${entry.source}: ${entry.message}`
        );
        const text = header.concat(rows.length ? rows : ['No diagnostic events recorded.']).join('\n');
        const blobUrl = URL.createObjectURL(new Blob([text], { type: 'text/plain' }));
        try {
            await chrome.downloads.download({
                url: blobUrl,
                filename: `browser-media-extractor-log-${Date.now()}.txt`,
                saveAs: true
            });
            showToast('Extension log is ready to save');
        } catch (error) {
            const detail = error?.message || 'Could not save diagnostic log';
            showToast(`Could not save extension log: ${detail}`, true);
            recordDiagnostic('error', 'export', detail);
        } finally {
            setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
        }
    }

    function clearExtensionLog() {
        chrome.runtime.sendMessage({ action: 'clearDiagnostics' }, () => {
            clearDiagnostic();
            showToast('Extension log cleared');
        });
    }

    function getMediaRequestContext(item, fallbackReferer) {
        const url = item && item.url ? item.url : item;
        return new Promise((resolve) => {
            chrome.runtime.sendMessage({
                action: 'getMediaRequestContext',
                tabId: activeTabId,
                url: url,
                fallbackReferer: fallbackReferer || ''
            }, (response) => {
                if (chrome.runtime.lastError) {
                    resolve({
                        url: url,
                        referer: (item && item.referer) || fallbackReferer || '',
                        headers: (item && item.requestHeaders) || {},
                        error: chrome.runtime.lastError.message || 'Background context request failed'
                    });
                    return;
                }
                resolve(response || {
                    url: url,
                    referer: (item && item.referer) || fallbackReferer || '',
                    headers: (item && item.requestHeaders) || {}
                });
            });
        });
    }

    async function getBridgeToken(port) {
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 2500);
        try {
            const response = await fetch(`http://127.0.0.1:${port}/bridge-info`, {
                headers: { [BRIDGE_CLIENT_HEADER]: BRIDGE_CLIENT_VALUE },
                signal: controller.signal
            });
            if (!response.ok) {
                return { token: '', error: `Bridge info returned HTTP ${response.status}` };
            }
            const data = await response.json();
            if (typeof data.token !== 'string' || !data.token) {
                return { token: '', error: 'Bridge did not return an access token' };
            }
            return { token: data.token, error: '' };
        } catch (error) {
            const detail = error?.name === 'AbortError'
                ? 'Bridge response timed out'
                : (error?.message || 'Bridge connection failed');
            return { token: '', error: detail };
        } finally {
            clearTimeout(timeout);
        }
    }

    function showToast(message, isError = false) {
        toast.textContent = message;
        toast.className = 'toast show' + (isError ? ' error' : '');
        clearTimeout(toast._timeout);
        if (isError) {
            diagnostic.textContent = message;
            diagnostic.classList.add('show');
            return;
        }
        toast._timeout = setTimeout(() => {
            toast.className = 'toast';
        }, 1500);
    }

    function clearDiagnostic() {
        diagnostic.textContent = '';
        diagnostic.classList.remove('show');
    }

    async function checkBridgeConnection() {
        clearDiagnostic();
        bridgeCheckButton.disabled = true;
        bridgeCheckButton.textContent = 'Checking connection…';
        const ports = Array.from({ length: 11 }, (_, index) => 8765 + index);
        const probes = await Promise.all(
            ports.map(async (port) => ({ port, bridge: await getBridgeToken(port) }))
        );
        const reachable = probes.find(({ bridge }) => bridge.token);
        if (reachable) {
            recordDiagnostic('info', 'bridge-check', `Local bridge responded on port ${reachable.port}`);
            showToast(`App connection is ready on port ${reachable.port}`);
            bridgeCheckButton.disabled = false;
            bridgeCheckButton.textContent = 'Check app connection';
            return;
        }
        const failures = probes.map(({ port, bridge }) => `port ${port}: ${bridge.error}`);
        showToast(`App connection failed: ${failures[0] || 'no local bridge responded'}`, true);
        recordDiagnostic('error', 'bridge-check', failures.join(' | '));
        bridgeCheckButton.disabled = false;
        bridgeCheckButton.textContent = 'Check app connection';
    }

    bridgeCheckButton.addEventListener('click', checkBridgeConnection);
    saveExtensionLogButton.addEventListener('click', saveExtensionLog);
    clearExtensionLogButton.addEventListener('click', clearExtensionLog);

    const toggleFloatingOverlay = document.getElementById('toggle-floating-overlay');
    if (toggleFloatingOverlay) {
        chrome.storage.local.get({ enableVideoOverlay: true }, (items) => {
            toggleFloatingOverlay.checked = items.enableVideoOverlay !== false;
        });
        toggleFloatingOverlay.addEventListener('change', () => {
            const enabled = toggleFloatingOverlay.checked;
            chrome.storage.local.set({ enableVideoOverlay: enabled }, () => {
                showToast(enabled ? 'Overlay Enabled' : 'Overlay Disabled');
            });
        });
    }

    const toggleDownloadIntercept = document.getElementById('toggle-download-intercept');
    if (toggleDownloadIntercept) {
        chrome.storage.local.get({ enableDownloadIntercept: true }, (items) => {
            toggleDownloadIntercept.checked = items.enableDownloadIntercept !== false;
        });
        toggleDownloadIntercept.addEventListener('change', () => {
            const enabled = toggleDownloadIntercept.checked;
            chrome.storage.local.set({ enableDownloadIntercept: enabled }, () => {
                showToast(enabled ? 'Auto-Intercept Enabled' : 'Auto-Intercept Disabled');
            });
        });
    }

    window.addEventListener('error', (event) => {
        recordDiagnostic('error', 'popup', event.message || 'Unhandled popup error');
    });
    window.addEventListener('unhandledrejection', (event) => {
        recordDiagnostic(
            'error',
            'popup',
            event.reason?.message || String(event.reason || 'Unhandled promise rejection')
        );
    });

    function copyToClipboard(text, successMessage) {
        navigator.clipboard.writeText(text).then(() => {
            showToast(successMessage);
        }).catch(() => {
            const textarea = document.createElement('textarea');
            textarea.value = text;
            document.body.appendChild(textarea);
            textarea.select();
            document.execCommand('copy');
            document.body.removeChild(textarea);
            showToast(successMessage);
        });
    }

    async function sendToDesktopDownloader(item, fallbackReferer, pageMetadata, kind = 'media', destination = 'capture') {
        clearDiagnostic();
        const endpoint = destination === 'queue' && kind === 'media' ? 'queue' : 'capture';
        const successMessage = endpoint === 'queue' ? 'Added to Download Queue' : (kind === 'playlist' ? 'Playlist Sent to Video Downloader' : 'Sent to Video Downloader');
        const diagnosticMessage = endpoint === 'queue' ? 'Media context queued' : 'Media context delivered';
        const url = item && item.url ? item.url : item;
        const safeUrl = BME_SECURITY.normalizeHttpUrl(url);
        if (!safeUrl) {
            showToast('No media URL available', true);
            return;
        }
        const context = (kind === 'page' || kind === 'playlist')
            ? { url: safeUrl, referer: '', headers: {} }
            : await getMediaRequestContext(item, fallbackReferer);
        if (context.error) {
            showToast(`Send failed: ${context.error}`, true);
            console.error('Browser Media Extractor context failure:', context.error);
            recordDiagnostic('error', 'context', context.error);
            return;
        }
        const selectedUrl = BME_SECURITY.normalizeHttpUrl(context.url || safeUrl);
        if (!selectedUrl) {
            showToast('Send failed: invalid media URL', true);
            return;
        }
        const pageUrl = fallbackReferer || context.referer || '';
        // لا نرسل رابطاً مجرداً: يحتفظ هذا العقد بنوع الوسيط وجودته وسياقه
        // الفعلي، مع بقاء التطبيق متوافقاً مع إصدارات الإضافة الأقدم.
        const payload = JSON.stringify({
            contextVersion: 2,
            kind: kind,
            media: {
                url: selectedUrl,
                referer: context.referer || '',
                headers: context.headers || {},
                contentType: (item && item.contentType) || '',
                mediaType: kind === 'playlist' ? '📋 Playlist' : ((item && item.type) || ''),
                quality: (item && item.quality) || '',
                source: 'browser-extension'
            },
            page: {
                url: pageUrl,
                metadata: pageMetadata || {}
            }
        });

        async function trySendToPort(port) {
            const bridge = await getBridgeToken(port);
            if (!bridge.token) {
                return { port, ok: false, error: bridge.error };
            }
            const response = await fetch(`http://127.0.0.1:${port}/${endpoint}`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-Bridge-Token': bridge.token,
                    [BRIDGE_CLIENT_HEADER]: BRIDGE_CLIENT_VALUE
                },
                body: payload
            });
            if (response.ok) {
                return { port, ok: true, error: '' };
            }
            return { port, ok: false, error: `${endpoint} returned HTTP ${response.status}` };
        }

        // محاولة المنفذ المحفوظ سابقاً أولاً لتسريع الإرسال.
        let cachedPort = null;
        try {
            const cached = await chrome.storage.session.get('lastBridgePort');
            cachedPort = cached.lastBridgePort || null;
        } catch { /* لا توجد جلسة محفوظة */ }

        if (cachedPort) {
            try {
                const result = await trySendToPort(cachedPort);
                if (result.ok) {
                    recordDiagnostic('info', 'send', `${diagnosticMessage} through cached port ${cachedPort}`);
                    showToast(successMessage);
                    return;
                }
            } catch { /* المنفذ المحفوظ لم يعد صالحاً */ }
        }

        // فحص متوازٍ لجميع المنافذ دفعة واحدة بدلاً من التتابع البطيء.
        const ports = Array.from({ length: 11 }, (_, i) => 8765 + i).filter(p => p !== cachedPort);
        const results = await Promise.allSettled(ports.map(p => trySendToPort(p)));
        const succeeded = results.find(r => r.status === 'fulfilled' && r.value.ok);
        if (succeeded) {
            const port = succeeded.value.port;
            try { chrome.storage.session.set({ lastBridgePort: port }); } catch {}
            recordDiagnostic('info', 'send', `${diagnosticMessage} through port ${port}`);
            showToast(successMessage);
            return;
        }
        const failures = results
            .filter(r => r.status === 'fulfilled')
            .map(r => `port ${r.value.port}: ${r.value.error}`);
        const reason = failures[0] || 'No local bridge responded';
        showToast(`Send failed: ${reason}`, true);
        console.error('Browser Media Extractor send failure:', failures);
        recordDiagnostic('error', 'send', failures.join(' | '));
    }

    function addSendButton(linkDiv, item, fallbackReferer, pageMetadata, kind = 'media') {
        const button = document.createElement('button');
        button.className = 'send-button';
        button.textContent = kind === 'page' ? 'Send Page to Video Downloader' : 'Send to Video Downloader';
        button.addEventListener('click', function(e) {
            e.stopPropagation();
            sendToDesktopDownloader(item, fallbackReferer, pageMetadata, kind);
        });
        linkDiv.appendChild(button);
    }

    function addQueueButton(linkDiv, item, fallbackReferer, pageMetadata) {
        const button = document.createElement('button');
        button.className = 'send-button';
        button.textContent = 'Add to Download Queue';
        button.addEventListener('click', function(e) {
            e.stopPropagation();
            sendToDesktopDownloader(item, fallbackReferer, pageMetadata, 'media', 'queue');
        });
        linkDiv.appendChild(button);
    }

    function isPlaylistUrl(url) {
        if (!url) return false;
        try {
            const u = new URL(url);
            return u.searchParams.has('list') || u.pathname.includes('/playlist') || u.pathname.includes('/sets/');
        } catch {
            return false;
        }
    }

    function addSendPlaylistButton(linkDiv, item, fallbackReferer, pageMetadata) {
        const button = document.createElement('button');
        button.className = 'send-button';
        button.textContent = 'Send Playlist to Video Downloader';
        button.addEventListener('click', function(e) {
            e.stopPropagation();
            sendToDesktopDownloader(item, fallbackReferer, pageMetadata, 'playlist');
        });
        linkDiv.appendChild(button);
    }

    function formatSrtTimestamp(timestamp) {
        const parts = timestamp.trim().split(':');
        let h = '00', m = '00', s = '00', ms = '000';
        if (parts.length === 2) {
            m = parts[0].padStart(2, '0');
            const secParts = parts[1].split(/[.,]/);
            s = secParts[0].padStart(2, '0');
            ms = (secParts[1] || '0').padEnd(3, '0').slice(0, 3);
        } else if (parts.length === 3) {
            h = parts[0].padStart(2, '0');
            m = parts[1].padStart(2, '0');
            const secParts = parts[2].split(/[.,]/);
            s = secParts[0].padStart(2, '0');
            ms = (secParts[1] || '0').padEnd(3, '0').slice(0, 3);
        }
        return `${h}:${m}:${s},${ms}`;
    }

    function convertVttToSrt(vtt) {
        if (!vtt) return '';
        let text = vtt.replace(/\r\n/g, '\n').replace(/\r/g, '\n');
        text = text.replace(/^WEBVTT[^\n]*\n+/i, '');
        text = text.replace(/STYLE[\s\S]*?(?=\n\n|\n[0-9]|$)/g, '');
        text = text.replace(/NOTE[\s\S]*?(?=\n\n|\n[0-9]|$)/g, '');
        text = text.replace(/REGION[\s\S]*?(?=\n\n|\n[0-9]|$)/g, '');

        const rawBlocks = text.split(/\n\s*\n/);
        const srtBlocks = [];
        let counter = 1;

        for (let block of rawBlocks) {
            block = block.trim();
            if (!block) continue;
            const lines = block.split('\n');
            let timeIndex = -1;
            for (let i = 0; i < lines.length; i++) {
                if (lines[i].includes('-->')) {
                    timeIndex = i;
                    break;
                }
            }
            if (timeIndex === -1) continue;

            const timeLine = lines[timeIndex];
            const match = /((?:\d{1,2}:)?\d{2}:\d{2}[\.,]\d{3})\s*-->\s*((?:\d{1,2}:)?\d{2}:\d{2}[\.,]\d{3})/.exec(timeLine);
            if (!match) continue;

            const start = formatSrtTimestamp(match[1]);
            const end = formatSrtTimestamp(match[2]);
            const payloadLines = lines.slice(timeIndex + 1).map(l => l.replace(/<[^>]+>/g, '').trim()).filter(Boolean);
            if (payloadLines.length === 0) continue;

            srtBlocks.push(`${counter}\n${start} --> ${end}\n${payloadLines.join('\n')}`);
            counter++;
        }
        return srtBlocks.length > 0 ? (srtBlocks.join('\n\n') + '\n') : text;
    }

    function convertAssToSrt(assText) {
        const lines = String(assText || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n').split('\n');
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
                const cols = line.replace(/^format\s*:/i, '').split(',').map(c => c.trim().toLowerCase());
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
            let textRaw = (parts[textIdx] || '')
                .replace(/\{[^}]*\}/g, '')
                .replace(/\\N/g, '\n')
                .replace(/\\n/g, '\n')
                .replace(/\\h/g, ' ')
                .trim();
            if (!textRaw) continue;
            const start = formatSrtTimestamp(parts[startIdx]);
            const end = formatSrtTimestamp(parts[endIdx]);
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

    function ensureSrtContent(text) {
        if (!text || typeof text !== 'string') return '';
        const trimmed = text.trim();
        if (/^\[script info\]/im.test(trimmed) || /^dialogue\s*:/im.test(trimmed)) {
            const assConverted = convertAssToSrt(trimmed);
            if (assConverted) return assConverted;
        }
        if (/<tt\b/i.test(trimmed) && /<p\b[^>]*\bbegin\s*=/i.test(trimmed)) {
            const ttmlConverted = convertTtmlToSrt(trimmed);
            if (ttmlConverted) return ttmlConverted;
        }
        if (trimmed.startsWith('WEBVTT') || /-->/.test(trimmed)) {
            return convertVttToSrt(trimmed);
        }
        return trimmed;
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

    function sanitizeSubtitleFilename(pageMetadata, lang, url) {
        let rawTitle = (pageMetadata && pageMetadata.title) ? pageMetadata.title : '';
        rawTitle = rawTitle.replace(/[\\/:*?"<>|\r\n\t]+/g, ' ').trim();
        if (rawTitle.length > 80) {
            rawTitle = rawTitle.substring(0, 80).trim();
        }

        let cleanLang = (lang || '')
            .replace(/📄/g, '')
            .replace(/[\\/:*?"<>|\r\n\t]+/g, ' ')
            .trim();

        if (!cleanLang) cleanLang = 'detected';

        let baseName = '';
        if (rawTitle) {
            baseName = `${rawTitle}.${cleanLang}`;
        } else {
            try {
                const pathname = new URL(url).pathname;
                const base = pathname.split('/').pop();
                if (base && (base.toLowerCase().endsWith('.srt') || base.toLowerCase().endsWith('.vtt'))) {
                    baseName = base.replace(/\.(srt|vtt)$/i, '');
                }
            } catch {}
            if (!baseName) {
                baseName = `subtitle_${cleanLang}_${Date.now()}`;
            }
        }

        if (!baseName.toLowerCase().endsWith('.srt')) {
            baseName = `${baseName}.srt`;
        }
        return baseName;
    }

    async function saveSubtitleAsSrt(item, fallbackReferer, pageMetadata, lang, button, customFilename = '') {
        const url = (item && item.url) ? item.url : item;
        const safeUrl = BME_SECURITY.normalizeHttpUrl(url);
        if (!safeUrl) {
            showToast('No subtitle URL available', true);
            return false;
        }

        const originalText = button ? button.textContent : '';
        if (button) {
            button.disabled = true;
            button.textContent = 'Saving...';
        }

        const defaultFilename = sanitizeSubtitleFilename(pageMetadata, lang, safeUrl);
        const filename = customFilename
            ? normalizeCustomSubtitleFilename(customFilename, defaultFilename)
            : defaultFilename;

        try {
            const response = await fetch(safeUrl, { signal: AbortSignal.timeout(10000) });
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            const rawText = await response.text();
            const srtContent = ensureSrtContent(rawText);
            const blob = new Blob([srtContent], { type: 'application/octet-stream;charset=utf-8' });
            const blobUrl = URL.createObjectURL(blob);
            try {
                const a = document.createElement('a');
                a.href = blobUrl;
                a.download = filename;
                a.style.display = 'none';
                document.body.appendChild(a);
                a.click();
                document.body.removeChild(a);
                showToast(`Saved: ${filename}`);
                recordDiagnostic('info', 'download', `Subtitle saved: ${filename}`);
                return true;
            } catch (aErr) {
                await chrome.downloads.download({
                    url: blobUrl,
                    filename: filename,
                    saveAs: false
                });
                showToast(`Saved: ${filename}`);
                recordDiagnostic('info', 'download', `Subtitle saved via chrome.downloads: ${filename}`);
                return true;
            } finally {
                setTimeout(() => URL.revokeObjectURL(blobUrl), 15000);
            }
        } catch (fetchErr) {
            try {
                await chrome.downloads.download({
                    url: safeUrl,
                    filename: filename,
                    saveAs: false
                });
                showToast('Subtitle download started');
                recordDiagnostic('info', 'download', `Subtitle direct download: ${filename}`);
                return true;
            } catch (dlErr) {
                const msg = dlErr?.message || fetchErr?.message || 'Could not save subtitle';
                showToast(`Save failed: ${msg}`, true);
                recordDiagnostic('error', 'download', msg);
                return false;
            }
        } finally {
            if (button) {
                button.disabled = false;
                button.textContent = originalText || 'Save as SRT';
            }
        }
    }

    function addSaveSubtitleButton(linkDiv, item, fallbackReferer, pageMetadata, lang) {
        const button = document.createElement('button');
        button.className = 'send-button';
        button.textContent = 'Save as SRT';
        button.addEventListener('click', function(e) {
            e.stopPropagation();
            saveSubtitleAsSrt(item, fallbackReferer, pageMetadata, lang, button);
        });
        linkDiv.appendChild(button);
    }

    function addRenameSaveSubtitleButton(linkDiv, item, fallbackReferer, pageMetadata, lang) {
        const renameButton = document.createElement('button');
        renameButton.className = 'send-button rename-srt-button';
        renameButton.textContent = 'Rename & Save as SRT';

        const renameRow = document.createElement('div');
        renameRow.className = 'sub-rename-row';
        renameRow.addEventListener('click', function(e) {
            e.stopPropagation();
        });

        const renameInput = document.createElement('input');
        renameInput.type = 'text';
        renameInput.className = 'sub-rename-input';
        renameInput.placeholder = 'Enter subtitle file name...';

        const extBadge = document.createElement('span');
        extBadge.className = 'sub-rename-ext';
        extBadge.textContent = '.srt';

        const confirmBtn = document.createElement('button');
        confirmBtn.type = 'button';
        confirmBtn.className = 'sub-rename-confirm';
        confirmBtn.textContent = 'Save';

        const cancelBtn = document.createElement('button');
        cancelBtn.type = 'button';
        cancelBtn.className = 'sub-rename-cancel';
        cancelBtn.textContent = 'Cancel';

        async function triggerCustomSave() {
            const ok = await saveSubtitleAsSrt(item, fallbackReferer, pageMetadata, lang, confirmBtn, renameInput.value);
            if (ok) {
                renameRow.classList.remove('open');
            }
        }

        confirmBtn.addEventListener('click', function(e) {
            e.stopPropagation();
            triggerCustomSave();
        });

        cancelBtn.addEventListener('click', function(e) {
            e.stopPropagation();
            renameRow.classList.remove('open');
        });

        renameInput.addEventListener('keydown', function(e) {
            e.stopPropagation();
            if (e.key === 'Enter') {
                e.preventDefault();
                triggerCustomSave();
            } else if (e.key === 'Escape') {
                e.preventDefault();
                renameRow.classList.remove('open');
            }
        });

        renameButton.addEventListener('click', function(e) {
            e.stopPropagation();
            const isOpening = !renameRow.classList.contains('open');
            if (isOpening) {
                const rawUrl = (item && item.url) ? item.url : item;
                const defaultFull = sanitizeSubtitleFilename(pageMetadata, lang, rawUrl || '');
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

        renameRow.append(renameInput, extBadge, confirmBtn, cancelBtn);
        linkDiv.appendChild(renameButton);
        linkDiv.appendChild(renameRow);
    }

    function getQualityOrder(quality) {
        if (!quality || quality === 'Quality Unknown') return 999;
        const map = {
            '2160p': 1,
            '1440p': 2,
            '1080p': 3,
            '720p': 4,
            '480p': 5,
            '360p': 6
        };
        return map[quality] || 999;
    }

    function sortByQuality(items) {
        if (!items) return [];
        const isMasterItem = (item) => String(item?.type || '').toLowerCase().includes('master playlist');
        return items.slice().sort((a, b) => {
            const masterA = isMasterItem(a) ? 0 : 1;
            const masterB = isMasterItem(b) ? 0 : 1;
            if (masterA !== masterB) return masterA - masterB;
            const orderA = getQualityOrder(a.quality);
            const orderB = getQualityOrder(b.quality);
            return orderA - orderB;
        });
    }

    function extractLanguageName(item) {
        const label = item.type || item.language || '📄 Unknown Language';
        if (label.startsWith('📄 ')) {
            return label.substring(2).trim();
        }
        return label || 'Unknown Language';
    }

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

    function getDirectMediaFormat(item) {
        const url = (item && item.url) ? item.url : item || '';
        if (url.startsWith('blob:')) return 'BLOB';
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

    function isUnknownSubtitleLabel(label) {
        const normalized = String(label || '').toLowerCase();
        return !normalized || normalized.includes('unknown') || normalized.includes('subtitle track');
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

    function isSpriteVttContent(content) {
        const sample = String(content || '').slice(0, 6000);
        return /#xywh=\d+,\d+,\d+,\d+/i.test(sample);
    }

    async function resolveUnknownSubtitleLanguages(data) {
        const unknownTracks = (data.subtitles || []).filter(item => isUnknownSubtitleLabel(extractLanguageName(item)));
        await Promise.all(unknownTracks.map(async (item) => {
            try {
                const response = await fetch(item.url, { signal: AbortSignal.timeout(6000) });
                if (!response.ok) return;
                const text = await response.text();
                if (isSpriteVttContent(text)) {
                    item._isSprite = true;
                    return;
                }
                const language = detectLanguageFromSubtitleText(text);
                if (language) {
                    item.type = `📄 ${language}`;
                    item.language = item.type;
                }
            } catch {
                // تبقى اللغة غير معروفة بدلاً من نسبتها إلى لغة خاطئة.
            }
        }));

        data.subtitles = (data.subtitles || []).filter(item => !item._isSprite);
        (data.subtitles || []).forEach(item => {
            item.type = (item.type || '').replace(/\s*\(detected\)/i, '').trim();
            item.language = (item.language || '').replace(/\s*\(detected\)/i, '').trim();
        });
    }

    function getTypeBadgeClass(type, fallbackClass = '') {
        const label = String(type || '').toLowerCase();
        if (label.includes('master playlist')) return 'master-playlist';
        if (label.includes('video only')) return 'video-only';
        if (label.includes('audio only')) return 'audio-only';
        if (label.includes('video + audio')) return 'video-audio';
        if (label.includes('subtitle') || label.startsWith('📄')) return 'subtitle';
        return fallbackClass || 'link';
    }

    function normalizeSubtitleUrlForComparison(rawUrl) {
        if (!rawUrl) return '';
        try {
            const parsed = new URL(String(rawUrl).trim());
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

    function createSection(title, items, badgeClass = '', isReferer = false, fallbackReferer = '', pageMetadata = {}, activeSubtitleUrl = '') {
        const section = document.createElement('div');
        section.className = 'section';
        section.dataset.sectionTitle = title;

        const header = document.createElement('div');
        header.className = 'section-header';
        const titleSpan = document.createElement('span');
        titleSpan.textContent = title;
        const countSpan = document.createElement('span');
        countSpan.className = 'count';
        countSpan.textContent = `(${items.length})`;
        header.appendChild(titleSpan);
        header.appendChild(countSpan);
        section.appendChild(header);

        const content = document.createElement('div');
        content.className = 'section-content';

        if (items.length === 0) {
            const empty = document.createElement('div');
            empty.className = 'empty-message';
            empty.textContent = 'No links found';
            content.appendChild(empty);
        } else {
            if (title === 'Subtitles') {
                const groups = {};
                items.forEach(item => {
                    const rawLang = extractLanguageName(item);
                    const cleanLang = rawLang.replace(/\s*\(detected\)/i, '').trim();
                    if (!groups[cleanLang]) groups[cleanLang] = [];
                    groups[cleanLang].push(item);
                });

                const sortedKeys = Object.keys(groups).sort((a, b) => {
                    if (a === 'Unknown Language') return 1;
                    if (b === 'Unknown Language') return -1;
                    return a.localeCompare(b);
                });

                const matchedActiveSub = activeSubtitleUrl
                    ? items.find(s => isSameSubtitleUrl((s && s.url) ? s.url : s, activeSubtitleUrl))
                    : null;
                const canonicalActiveUrl = matchedActiveSub
                    ? ((matchedActiveSub && matchedActiveSub.url) ? matchedActiveSub.url : matchedActiveSub)
                    : activeSubtitleUrl;
                let activeBadgeAssigned = false;

                sortedKeys.forEach(cleanLang => {
                    const groupItems = groups[cleanLang].slice().sort((a, b) => {
                        const aUrl = (a && a.url) ? a.url : a;
                        const bUrl = (b && b.url) ? b.url : b;
                        const aActive = (canonicalActiveUrl && aUrl === canonicalActiveUrl) ? 1 : 0;
                        const bActive = (canonicalActiveUrl && bUrl === canonicalActiveUrl) ? 1 : 0;
                        return bActive - aActive;
                    });
                    const groupDiv = document.createElement('div');
                    groupDiv.style.marginTop = '8px';
                    groupDiv.style.marginBottom = '4px';

                    const groupHeader = document.createElement('div');
                    groupHeader.style.fontWeight = 'bold';
                    groupHeader.style.color = '#8BB0CC';
                    groupHeader.style.fontSize = '12px';
                    groupHeader.style.marginBottom = '4px';
                    const langCode = getLanguageCode(cleanLang);
                    groupHeader.textContent = `[${langCode}] ${cleanLang} (${groupItems.length})`;
                    groupDiv.appendChild(groupHeader);

                    groupItems.forEach(item => {
                        const linkDiv = document.createElement('div');
                        linkDiv.className = 'link-item';

                        const itemUrl = (item && item.url) ? item.url : item;
                        const isActive = Boolean(!activeBadgeAssigned && canonicalActiveUrl && itemUrl === canonicalActiveUrl);
                        if (isActive) activeBadgeAssigned = true;

                        const badge = document.createElement('span');
                        badge.className = `badge ${getTypeBadgeClass(item.type, badgeClass)}${isActive ? ' active-track' : ''}`;
                        badge.textContent = isActive ? `📄 [${langCode}] ${cleanLang} (detected)` : `📄 [${langCode}] ${cleanLang}`;
                        linkDiv.appendChild(badge);

                        const linkText = document.createElement('span');
                        linkText.textContent = item.url || item;
                        linkDiv.appendChild(linkText);

                        linkDiv.addEventListener('click', function(e) {
                            e.stopPropagation();
                            const url = item.url || item;
                            copyToClipboard(url, 'Subtitle URL Copied');
                        });
                        addSendButton(linkDiv, item, fallbackReferer, pageMetadata, 'subtitle');
                        addSaveSubtitleButton(linkDiv, item, fallbackReferer, pageMetadata, cleanLang);
                        addRenameSaveSubtitleButton(linkDiv, item, fallbackReferer, pageMetadata, cleanLang);

                        groupDiv.appendChild(linkDiv);
                    });

                    content.appendChild(groupDiv);
                });
            } else if (title === 'Direct Media') {
                const groups = {};
                items.forEach(item => {
                    const fmt = getDirectMediaFormat(item);
                    if (!groups[fmt]) groups[fmt] = [];
                    groups[fmt].push(item);
                });

                const sortedFmtKeys = Object.keys(groups).sort((a, b) => {
                    if (a === 'MP4') return -1;
                    if (b === 'MP4') return 1;
                    return a.localeCompare(b);
                });

                sortedFmtKeys.forEach(fmt => {
                    const groupItems = groups[fmt];
                    const groupDiv = document.createElement('div');
                    groupDiv.style.marginTop = '8px';
                    groupDiv.style.marginBottom = '4px';

                    const groupHeader = document.createElement('div');
                    groupHeader.style.fontWeight = 'bold';
                    groupHeader.style.color = '#8BB0CC';
                    groupHeader.style.fontSize = '12px';
                    groupHeader.style.marginBottom = '4px';
                    groupHeader.textContent = `🎬 ${fmt} (${groupItems.length})`;
                    groupDiv.appendChild(groupHeader);

                    const buildDirectLinkDiv = (item) => {
                        const linkDiv = document.createElement('div');
                        linkDiv.className = 'link-item';

                        const quality = item.quality || detectQualityFromUrl(item.url || item);
                        const cleanName = getMediaCleanName(item.url || item);

                        const badge = document.createElement('span');
                        badge.className = `badge ${getTypeBadgeClass(item.type, badgeClass)}`;
                        badge.textContent = quality ? `🎬 ${fmt} | ${quality}` : `🎬 ${fmt}`;
                        linkDiv.appendChild(badge);

                        const nameEl = document.createElement('div');
                        nameEl.style.fontWeight = '600';
                        nameEl.style.color = 'var(--ice-blue)';
                        nameEl.style.marginTop = '2px';
                        nameEl.style.marginBottom = '2px';
                        nameEl.textContent = cleanName;
                        linkDiv.appendChild(nameEl);

                        const linkText = document.createElement('span');
                        linkText.style.opacity = '0.75';
                        linkText.style.fontSize = '11px';
                        linkText.textContent = item.url || item;
                        linkDiv.appendChild(linkText);

                        linkDiv.addEventListener('click', function(e) {
                            e.stopPropagation();
                            const url = item.url || item;
                            copyToClipboard(url, 'Media URL Copied');
                        });
                        addSendButton(linkDiv, item, fallbackReferer, pageMetadata, 'media');
                        addQueueButton(linkDiv, item, fallbackReferer, pageMetadata);
                        return linkDiv;
                    };

                    const groupExpandKey = `Direct Media::${fmt}`;
                    if (groupItems.length <= POPUP_VISIBLE_LIMIT) {
                        groupItems.forEach(item => groupDiv.appendChild(buildDirectLinkDiv(item)));
                    } else {
                        const isGroupExpanded = expandedPopupSections.has(groupExpandKey);
                        groupItems.slice(0, POPUP_VISIBLE_LIMIT).forEach(item => groupDiv.appendChild(buildDirectLinkDiv(item)));

                        const extraGroupItems = groupItems.slice(POPUP_VISIBLE_LIMIT);
                        const extraContainer = document.createElement('div');
                        extraContainer.className = 'bme-extra-links';
                        extraContainer.style.display = isGroupExpanded ? 'block' : 'none';
                        let extraRendered = false;
                        const ensureExtraRendered = () => {
                            if (extraRendered) return;
                            extraRendered = true;
                            extraGroupItems.forEach(item => extraContainer.appendChild(buildDirectLinkDiv(item)));
                        };
                        if (isGroupExpanded) ensureExtraRendered();
                        groupDiv.appendChild(extraContainer);

                        const toggleBtn = document.createElement('button');
                        toggleBtn.type = 'button';
                        toggleBtn.className = 'bme-show-more-btn';
                        toggleBtn.style.width = '100%';
                        toggleBtn.style.marginTop = '6px';
                        toggleBtn.style.padding = '7px 10px';
                        toggleBtn.style.borderRadius = '6px';
                        toggleBtn.style.border = '1px solid rgba(139, 176, 204, 0.35)';
                        toggleBtn.style.background = 'rgba(139, 176, 204, 0.12)';
                        toggleBtn.style.color = '#d8e9f8';
                        toggleBtn.style.cursor = 'pointer';
                        toggleBtn.style.fontWeight = '600';
                        toggleBtn.style.fontSize = '12px';
                        toggleBtn.textContent = isGroupExpanded
                            ? '▲ Show less'
                            : `▼ Show more (+${extraGroupItems.length} links)`;
                        toggleBtn.addEventListener('click', function(e) {
                            e.stopPropagation();
                            if (expandedPopupSections.has(groupExpandKey)) {
                                expandedPopupSections.delete(groupExpandKey);
                                extraContainer.style.display = 'none';
                                toggleBtn.textContent = `▼ Show more (+${extraGroupItems.length} links)`;
                            } else {
                                expandedPopupSections.add(groupExpandKey);
                                ensureExtraRendered();
                                extraContainer.style.display = 'block';
                                toggleBtn.textContent = '▲ Show less';
                            }
                        });
                        groupDiv.appendChild(toggleBtn);
                    }

                    content.appendChild(groupDiv);
                });
            } else {
                const buildStandardLinkDiv = (item) => {
                    const linkDiv = document.createElement('div');
                    linkDiv.className = 'link-item';

                    if (isReferer) {
                        linkDiv.textContent = item;
                        linkDiv.addEventListener('click', function(e) {
                            e.stopPropagation();
                            copyToClipboard(item, 'Referer Copied');
                        });
                    } else {
                        const isMasterItem = String(item.type || '').toLowerCase().includes('master playlist');
                        if (isMasterItem) {
                            linkDiv.style.borderLeft = '3px solid #f5c542';
                            linkDiv.style.background = 'rgba(245, 197, 66, 0.09)';
                        }
                        const badge = document.createElement('span');
                        badge.className = `badge ${getTypeBadgeClass(item.type, badgeClass)}`;

                        let label = isMasterItem ? '⭐ Master Playlist • Recommended' : (item.type || 'Link');
                        if (item.quality && item.quality !== 'Quality Unknown') {
                            label += ' | ' + item.quality;
                        }
                        badge.textContent = label;
                        linkDiv.appendChild(badge);

                        const linkText = document.createElement('span');
                        linkText.textContent = item.url || item;
                        linkDiv.appendChild(linkText);

                        linkDiv.addEventListener('click', function(e) {
                            e.stopPropagation();
                            const url = item.url || item;
                            let msg = 'URL Copied';
                            if (badgeClass === 'subtitle') msg = 'Subtitle URL Copied';
                            copyToClipboard(url, msg);
                        });
                        if (title === 'Page URL') {
                            addSendButton(
                                linkDiv,
                                { url: item.url || item, referer: '', requestHeaders: {} },
                                '',
                                pageMetadata,
                                'page'
                            );
                            if (isPlaylistUrl(item.url || item)) {
                                addSendPlaylistButton(
                                    linkDiv,
                                    { url: item.url || item, referer: '', requestHeaders: {} },
                                    '',
                                    pageMetadata
                                );
                            }
                        } else {
                            addSendButton(linkDiv, item, fallbackReferer, pageMetadata, 'media');
                            addQueueButton(linkDiv, item, fallbackReferer, pageMetadata);
                        }
                    }
                    return linkDiv;
                };

                const shouldCollapseOverflow = !isReferer && title !== 'Page URL' && items.length > POPUP_VISIBLE_LIMIT;
                if (!shouldCollapseOverflow) {
                    items.forEach(item => content.appendChild(buildStandardLinkDiv(item)));
                } else {
                    const isExpanded = expandedPopupSections.has(title);
                    items.slice(0, POPUP_VISIBLE_LIMIT).forEach(item => content.appendChild(buildStandardLinkDiv(item)));

                    const extraItems = items.slice(POPUP_VISIBLE_LIMIT);
                    const extraContainer = document.createElement('div');
                    extraContainer.className = 'bme-extra-links';
                    extraContainer.style.display = isExpanded ? 'block' : 'none';
                    let extraRendered = false;
                    const ensureExtraRendered = () => {
                        if (extraRendered) return;
                        extraRendered = true;
                        extraItems.forEach(item => extraContainer.appendChild(buildStandardLinkDiv(item)));
                    };
                    if (isExpanded) ensureExtraRendered();
                    content.appendChild(extraContainer);

                    const toggleBtn = document.createElement('button');
                    toggleBtn.type = 'button';
                    toggleBtn.className = 'bme-show-more-btn';
                    toggleBtn.style.width = '100%';
                    toggleBtn.style.marginTop = '6px';
                    toggleBtn.style.padding = '7px 10px';
                    toggleBtn.style.borderRadius = '6px';
                    toggleBtn.style.border = '1px solid rgba(139, 176, 204, 0.35)';
                    toggleBtn.style.background = 'rgba(139, 176, 204, 0.12)';
                    toggleBtn.style.color = '#d8e9f8';
                    toggleBtn.style.cursor = 'pointer';
                    toggleBtn.style.fontWeight = '600';
                    toggleBtn.style.fontSize = '12px';
                    toggleBtn.textContent = isExpanded
                        ? '▲ Show less'
                        : `▼ Show more (+${extraItems.length} links)`;
                    toggleBtn.addEventListener('click', function(e) {
                        e.stopPropagation();
                        if (expandedPopupSections.has(title)) {
                            expandedPopupSections.delete(title);
                            extraContainer.style.display = 'none';
                            toggleBtn.textContent = `▼ Show more (+${extraItems.length} links)`;
                        } else {
                            expandedPopupSections.add(title);
                            ensureExtraRendered();
                            extraContainer.style.display = 'block';
                            toggleBtn.textContent = '▲ Show less';
                        }
                    });
                    content.appendChild(toggleBtn);
                }
            }
        }

        section.appendChild(content);

        header.addEventListener('click', function(e) {
            e.stopPropagation();
            content.classList.toggle('open');
        });

        return section;
    }

    function renderSections(data, activeSubtitleUrl = '') {
        const openTitles = new Set();
        container.querySelectorAll('.section').forEach(sec => {
            const c = sec.querySelector('.section-content');
            if (c && c.classList.contains('open') && sec.dataset.sectionTitle) {
                openTitles.add(sec.dataset.sectionTitle);
            }
        });

        container.innerHTML = '';

        const pageSection = createSection('Page URL', data.pageUrl ? [data.pageUrl] : [], '', false, data.referer || data.pageUrl || '', data.pageMetadata || {});
        container.appendChild(pageSection);

        const sortedM3U8 = sortByQuality(data.m3u8 || []);
        const m3u8Section = createSection('M3U8', sortedM3U8, 'video-audio', false, data.referer || data.pageUrl || '', data.pageMetadata || {});
        container.appendChild(m3u8Section);

        const sortedMPD = sortByQuality(data.mpd || []);
        const mpdSection = createSection('MPD', sortedMPD, 'video-audio', false, data.referer || data.pageUrl || '', data.pageMetadata || {});
        container.appendChild(mpdSection);

        const sortedMP4 = sortByQuality(data.mp4 || []);
        const mp4Section = createSection('Direct Media', sortedMP4, 'video-audio', false, data.referer || data.pageUrl || '', data.pageMetadata || {});
        container.appendChild(mp4Section);

        const subSection = createSection('Subtitles', data.subtitles || [], 'subtitle', false, data.referer || data.pageUrl || '', data.pageMetadata || {}, activeSubtitleUrl);
        container.appendChild(subSection);

        const refSection = createSection('Referer', data.referer ? [data.referer] : [], 'referer', true, data.referer || data.pageUrl || '', data.pageMetadata || {});
        container.appendChild(refSection);

        if (openTitles.size > 0) {
            container.querySelectorAll('.section').forEach(sec => {
                if (openTitles.has(sec.dataset.sectionTitle)) {
                    const c = sec.querySelector('.section-content');
                    if (c) c.classList.add('open');
                }
            });
        }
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
            if (
                VIDEO_MEDIA_EXTENSIONS.has(pathExt) ||
                AUDIO_MEDIA_EXTENSIONS.has(pathExt) ||
                SUBTITLE_MEDIA_EXTENSIONS.has(pathExt) ||
                pathExt === 'm3u8' ||
                pathExt === 'mpd'
            ) {
                return pathExt;
            }
            if (['gif', 'png', 'jpg', 'jpeg', 'svg', 'ico', 'webp', 'css', 'js', 'woff', 'woff2'].includes(pathExt)) {
                return pathExt;
            }
            if (/\/w\/index\.php$/i.test(pathLower)) {
                const wikiTitle = parsed.searchParams.get('title') || '';
                const wikiExt = extractExtFromPath(wikiTitle);
                if (SUBTITLE_MEDIA_EXTENSIONS.has(wikiExt)) {
                    return wikiExt;
                }
            }
            for (const key of ['url', 'r_file', 'file', 'src', 'manifest', 'stream', 'u', 'link', 'target', 'uri']) {
                const val = parsed.searchParams.get(key);
                if (!val) continue;
                let decoded = val;
                try { decoded = decodeURIComponent(val); } catch {}
                const qExt = extractExtFromPath(decoded);
                if (
                    VIDEO_MEDIA_EXTENSIONS.has(qExt) ||
                    AUDIO_MEDIA_EXTENSIONS.has(qExt) ||
                    SUBTITLE_MEDIA_EXTENSIONS.has(qExt) ||
                    qExt === 'm3u8' ||
                    qExt === 'mpd'
                ) {
                    return qExt;
                }
            }
            if (/\/m3u8$/i.test(pathLower)) return 'm3u8';
            if (/\/mpd$/i.test(pathLower)) return 'mpd';
            const rType = (parsed.searchParams.get('r_type') || '').toLowerCase();
            if (rType.includes('mpegurl')) return 'm3u8';
            if (rType.includes('dash+xml')) return 'mpd';
            if (rType.includes('mp2t')) return 'ts';
            return pathExt;
        } catch { return ''; }
    }

    function isThumbnailSubtitleUrl(url) {
        const lower = String(url || '').toLowerCase();
        return (
            /[?&]vtt=vtt\.vtt(?:[&#]|$)/.test(lower) ||
            /\.(?:jpg|jpeg|png|webp|mp4)\?vtt=/i.test(lower) ||
            /\/(?:thumb(?:nail)?s?_?vtt|sprites?_?vtt|storyboard_?vtt)(?:\/|[?#]|$)/i.test(lower) ||
            /\/(?:episode[-_])?seek[-_]?previews?(?:\/|[?#]|$)/i.test(lower) ||
            /[._-]thumbnails?\.vtt(?:[?#]|$)/.test(lower) ||
            /(?:[\/_.-]|^)(?:thumb(?:nail)?s?|sprites?|storyboard|preview|seek|timeline|scrub|blurhash)(?:[\/_.-]|\b)[^?#]*\.vtt(?:[?#]|$)/i.test(lower)
        );
    }

    function isExcludedMediaOrSegmentUrl(url) {
        const lower = String(url || '').toLowerCase();
        if (lower.includes('/console/') || lower.includes('subtitle_select') || isThumbnailSubtitleUrl(lower)) {
            return true;
        }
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
            if (['gif', 'png', 'jpg', 'jpeg', 'svg', 'ico', 'webp', 'bmp', 'css', 'js', 'woff', 'woff2'].includes(rawPathExt)) return true;
            if (/\.(?:ts|m4s|m4f|cmfa|cmfv|m2ts)\.(?:jpg|jpeg|png|webp|gif|bmp|bin|txt)$/i.test(pathLower)) return true;
            if (/(?:^|[\/_-])(?:init|is)(?:[_-][a-z0-9]+)*\.(?:mp4|m4s|m4f|webm|jpg|png)(?:[?#]|$)/i.test(pathLower)) return true;
            if (/(?:[\/_-]|^)seg(?:ment)?[_-]?\d+(?:[_-][a-z0-9]+)*\.(?:mp4|m4s|m4f|ts|webm|jpg|png|webp)(?:[?#]|$)/i.test(pathLower)) return true;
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
        return (
            /\.(?:m4s|m4f|ts|cmfa|cmfv|m2ts)(?:[?#]|$)/i.test(lower) ||
            /\.(?:ts|m4s|m4f|cmfa|cmfv)\.(?:jpg|jpeg|png|webp|gif|bmp)(?:[?#]|$)/i.test(lower) ||
            /(?:^|\/)(?:init|is|header|fragment|seg|segment|chunk)(?:[-_.]?[a-z0-9]*)?\.(?:mp4|m4s|m4f|m4v|m4a)(?:[?#]|$)/i.test(lower) ||
            /(?:[?&]|\/)(?:range|bytes|bytestart|byteend)=\d+/i.test(lower) ||
            /[?&]r_range=\d+/i.test(lower) ||
            /\/range\/prot\//i.test(lower) ||
            /\/seg\/[^/]+\/chunk-stream/i.test(lower) ||
            /[._-]seg\.(?:mp4|m4v|m4a)(?:[?#]|$)/i.test(lower) ||
            /\.faa\.rec\.mp4(?:[?#]|$)/i.test(lower) ||
            /[?&]r_file=media-[^&]*\.ts/i.test(lower)
        );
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

    function classifyByExtension(url) {
        const extension = getMediaExtension(url);
        const lowerUrl = String(url || '').toLowerCase();
        if (AUDIO_MEDIA_EXTENSIONS.has(extension)) {
            return '🎵 Audio Only';
        }
        if (lowerUrl.includes('/audio/') || lowerUrl.includes('audio_') || lowerUrl.includes('audio-') || lowerUrl.includes('audio.')) {
            return '🎵 Audio Only';
        }
        if (lowerUrl.includes('/video/') || lowerUrl.includes('video_') || lowerUrl.includes('video-') || lowerUrl.includes('video.')) {
            return '🎥 Video Only';
        }
        if (isMasterM3U8Path(url)) {
            return '📋 Master Playlist';
        }
        if (VIDEO_MEDIA_EXTENSIONS.has(extension)) {
            return '🎬 Video + Audio';
        }
        if (extension === 'mpd' || extension === 'm3u8') {
            return '🎬 Video + Audio';
        }
        return '❓ Unknown';
    }

    function classifyUnknownM3U8(link) {
        const url = link.url;
        const type = link.type;
        if (isMasterM3U8Path(url) && (!type || type === '🎬 Video + Audio' || type === '❓ Unknown' || type === 'Unknown')) {
            return { ...link, type: '📋 Master Playlist' };
        }
        if (type !== '❓ Unknown' && type !== 'Unknown') {
            return link;
        }
        const inferred = classifyByExtension(url);
        if (inferred !== '❓ Unknown') {
            return { ...link, type: inferred };
        }
        return { ...link, type: '🎬 Video + Audio' };
    }

    function mergeMediaLists(pageData, networkUrls) {
        const result = {
            pageUrl: pageData.pageUrl || '',
            pageMetadata: pageData.pageMetadata || {},
            m3u8: [...(pageData.m3u8 || [])],
            mpd: [...(pageData.mpd || [])],
            mp4: [...(pageData.mp4 || [])],
            subtitles: [...(pageData.subtitles || [])],
            referer: pageData.referer || ''
        };

        const networkMap = {};
        networkUrls.forEach(item => {
            networkMap[item.url] = item;
        });

        function updateItemsWithNetwork(list) {
            return list.map(item => {
                const networkItem = networkMap[item.url];
                if (networkItem) {
                    const hasSpecificPageType = item.type && item.type !== 'subtitle' && !String(item.type).includes('Unknown');
                    const isGenericNetworkType = !networkItem.type || networkItem.type === 'subtitle' || String(networkItem.type).includes('Unknown');
                    return {
                        ...item,
                        type: (hasSpecificPageType && isGenericNetworkType) ? item.type : (networkItem.type || item.type),
                        quality: networkItem.quality || item.quality,
                        contentType: networkItem.contentType || item.contentType || '',
                        requestHeaders: networkItem.requestHeaders || item.requestHeaders || {},
                        referer: networkItem.referer || item.referer || result.referer || ''
                    };
                }
                return item;
            });
        }

        result.m3u8 = updateItemsWithNetwork(result.m3u8);
        result.mpd = updateItemsWithNetwork(result.mpd);
        result.mp4 = updateItemsWithNetwork(result.mp4);
        result.subtitles = updateItemsWithNetwork(result.subtitles);

        networkUrls.forEach(item => {
            const url = item.url;
            const lowerUrl = url.toLowerCase();

            if (isExcludedMediaOrSegmentUrl(url)) {
                return;
            }

            const isDuplicate = 
                result.m3u8.some(el => el.url === url) ||
                result.mpd.some(el => el.url === url) ||
                result.mp4.some(el => el.url === url) ||
                result.subtitles.some(el => el.url === url || isSameSubtitleUrl(el.url, url));

            if (isDuplicate) return;

            let type = item.type || classifyByExtension(url);
            const quality = item.quality || '';
            const ext = getMediaExtension(url);
            const ct = String(item.contentType || '').toLowerCase();
            const itemReferer = item.referer || result.referer || '';
            const itemHeaders = item.requestHeaders || {};

            const isExplicitSubtitle = (
                type === 'subtitle'
                || (type && String(type).startsWith('📄'))
                || SUBTITLE_MEDIA_EXTENSIONS.has(ext)
                || ct.includes('text/vtt')
                || ct.includes('x-subrip')
                || ct.includes('ttml+xml')
            );

            if (isExplicitSubtitle) {
                let langType = item.type;
                
                if (!langType || langType === 'subtitle' || langType === 'Unknown' || langType === '❓ Unknown') {
                    let filename = '';
                    let parentSegment = '';
                    let query = '';
                    try {
                        const urlObj = new URL(url);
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
                    if (/\b(?:persian|farsi)\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:fa|per|fas)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Persian';
                    } else if (/\burdu\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:ur|urd)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Urdu';
                    } else if (/\bbulgarian\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:bg|bul)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Bulgarian';
                    } else if (/\bhungarian\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:hu|hun)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Hungarian';
                    } else if (/\b(?:arabic|arab)\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:ar|ara)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Arabic';
                    } else if (/\bfrench\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:fr|fre|fra)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 French';
                    } else if (/\benglish\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:en|eng)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 English';
                    } else if (/\bspanish\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:es|spa)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Spanish';
                    } else if (/\b(?:german|deutsch)\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:de|ger|deu)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 German';
                    } else if (/\bitalian\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:it|ita)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Italian';
                    } else if (/\bturkish\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:tr|tur)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Turkish';
                    } else if (/\brussian\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:ru|rus)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Russian';
                    } else if (/\bportuguese\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:pt|por)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Portuguese';
                    } else if (/\bkorean\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:ko|kor)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Korean';
                    } else if (/\bjapanese\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:ja|jpn)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Japanese';
                    } else if (/\bchinese\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:zh|chi|zho)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Chinese';
                    } else if (/\bhindi\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:hi|hin)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Hindi';
                    } else if (/\bdutch\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:nl|dut|nld)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Dutch';
                    } else if (/\bpolish\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:pl|pol)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Polish';
                    } else if (/\bswedish\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:sv|swe)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Swedish';
                    } else if (/\bnorwegian\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:nor|nob|nno)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Norwegian';
                    } else if (/\bdanish\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:da|dan)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Danish';
                    } else if (/\bfinnish\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:fi|fin)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Finnish';
                    } else if (/\bgreek\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:el|gre|ell)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Greek';
                    } else if (/\bhebrew\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:he|heb)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Hebrew';
                    } else if (/\bthai\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:th|tha)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Thai';
                    } else if (/\bczech\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:cs|cze|ces)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Czech';
                    } else if (/\bukrainian\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:uk|ukr)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Ukrainian';
                    } else if (/\bromanian\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:ro|rum|ron)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Romanian';
                    } else if (/\bvietnamese\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:vi|vie)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Vietnamese';
                    } else if (/\bindonesian\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:id|ind)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Indonesian';
                    } else if (/\bmalay\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:ms|may|msa)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Malay';
                    } else if (/\b(?:filipino|tagalog)\b/i.test(scope) || /(?:^|[\/_\-\.=])(?:fil|tl)(?:[\/_\-\.&]|$)/.test(scope)) {
                        langType = '📄 Filipino';
                    } else {
                        langType = '📄 Unknown Language';
                    }
                }
                
                if (!langType.startsWith('📄 ')) {
                    langType = '📄 ' + langType;
                }
                result.subtitles.push({ url, type: langType, quality: null, contentType: item.contentType || '', requestHeaders: itemHeaders, referer: itemReferer });
            }
            else if (ext === 'm3u8' || lowerUrl.includes('.m3u8') || ct.includes('mpegurl')) {
                if (type === '❓ Unknown' || type === 'Unknown') type = '🎬 Video + Audio';
                result.m3u8.push({ url, type, quality, contentType: item.contentType || '', requestHeaders: itemHeaders, referer: itemReferer });
            }
            else if (ext === 'mpd' || lowerUrl.includes('.mpd') || ct.includes('dash+xml')) {
                if (type === '❓ Unknown' || type === 'Unknown') type = '🎬 Video + Audio';
                result.mpd.push({ url, type, quality, contentType: item.contentType || '', requestHeaders: itemHeaders, referer: itemReferer });
            }
            else if (type === '🎬 Video + Audio' || type === '🎥 Video Only') {
                if (type === '❓ Unknown' || type === 'Unknown') type = '🎬 Video + Audio';
                result.mp4.push({ url, type, quality, contentType: item.contentType || '', requestHeaders: itemHeaders, referer: itemReferer });
            }
            else if (type === '🎵 Audio Only') {
                result.mp4.push({ url, type: '🎵 Audio Only', quality, contentType: item.contentType || '', requestHeaders: itemHeaders, referer: itemReferer });
            }
            else {
                // تصفية أخر الخط دفاعي: إذا كان النوع مجهولاً تماماً ولم يطابق أي ميديا حقيقية لا تضيفه
                const finalCheckType = type !== '❓ Unknown' && type !== 'Unknown'
                    ? type
                    : classifyByExtension(url);
                if (finalCheckType !== '❓ Unknown' && finalCheckType !== 'subtitle') {
                    result.mp4.push({ url, type: finalCheckType, quality, contentType: item.contentType || '', requestHeaders: itemHeaders, referer: itemReferer });
                }
            }
        });

        result.subtitles = result.subtitles.map((sub, idx) => {
            const t = sub.type || '';
            if (t === '' || t === 'subtitle' || t.includes('Unknown Language') || t === '📄 subtitle' || t.includes('Subtitle Track')) {
                return { ...sub, type: '📄 Unknown Language' };
            }
            return sub;
        });

        result.m3u8 = result.m3u8.map(link => classifyUnknownM3U8(link));
        if (result.m3u8.length > 1) {
            const m3u8Meta = result.m3u8.map(entry => {
                try {
                    const parsed = new URL(entry.url);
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
                const hasChildOrSibling = m3u8Meta.some(other =>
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
        result.mpd = result.mpd.map(link => {
            if (link.type === '❓ Unknown' || link.type === 'Unknown') {
                const inferred = classifyByExtension(link.url);
                if (inferred !== '❓ Unknown') {
                    return { ...link, type: inferred };
                }
                return { ...link, type: '🎬 Video + Audio' };
            }
            return link;
        });

        return result;
    }

    function mergeFrameResponses(frameResults, fallbackPageUrl) {
        const merged = {
            pageUrl: fallbackPageUrl || '',
            pageMetadata: {},
            m3u8: [],
            mpd: [],
            mp4: [],
            subtitles: [],
            referer: fallbackPageUrl || '',
            activeSubtitleUrl: ''
        };
        const seenM3u8 = new Set();
        const seenMpd = new Set();
        const seenMp4 = new Set();
        const seenSubs = new Set();

        for (const res of frameResults) {
            if (!res || typeof res !== 'object') continue;
            if (!merged.pageUrl && res.pageUrl) merged.pageUrl = res.pageUrl;
            if (res.pageMetadata && Object.keys(res.pageMetadata).length && !Object.keys(merged.pageMetadata).length) {
                merged.pageMetadata = res.pageMetadata;
            }
            if (res.activeSubtitleUrl && !merged.activeSubtitleUrl) {
                merged.activeSubtitleUrl = res.activeSubtitleUrl;
            }
            for (const item of (res.m3u8 || [])) {
                if (item?.url && !seenM3u8.has(item.url)) {
                    seenM3u8.add(item.url);
                    merged.m3u8.push(item);
                }
            }
            for (const item of (res.mpd || [])) {
                if (item?.url && !seenMpd.has(item.url)) {
                    seenMpd.add(item.url);
                    merged.mpd.push(item);
                }
            }
            for (const item of (res.mp4 || [])) {
                if (item?.url && !seenMp4.has(item.url)) {
                    seenMp4.add(item.url);
                    merged.mp4.push(item);
                }
            }
            for (const item of (res.subtitles || [])) {
                if (item?.url && !seenSubs.has(item.url)) {
                    seenSubs.add(item.url);
                    merged.subtitles.push(item);
                }
            }
        }
        return merged;
    }

    function fetchDataFromPage() {
        chrome.tabs.query({ active: true, currentWindow: true }, function(tabs) {
            if (!tabs || tabs.length === 0) {
                showToast('No active tab found', true);
                return;
            }
            const tabId = tabs[0].id;
            activeTabId = tabId;
            const pageUrl = tabs[0].url || '';

            chrome.scripting.executeScript({
                target: { tabId: tabId, allFrames: true },
                files: ['content.js']
            }, function() {
                setTimeout(() => {
                    const handlePageResponse = function(pageResponse) {
                        chrome.runtime.sendMessage({ 
                            action: 'getCapturedMediaUrls', 
                            tabId: tabId 
                        }, function(networkResponse) {
                            let networkUrls = [];
                            if (networkResponse && networkResponse.urls) {
                                networkUrls = networkResponse.urls;
                            }
                            const activeSubtitleUrl = (pageResponse && pageResponse.activeSubtitleUrl)
                                || (networkResponse && networkResponse.activeSubtitleUrl) || '';

                            // Instant initial render so the popup never stays blank while slow manifests/probes run
                            const initialMerged = mergeMediaLists(pageResponse || {}, networkUrls);
                            initialMerged.pageUrl = pageUrl;
                            renderSections(initialMerged, activeSubtitleUrl);

                            const manifestItems = [];
                            networkUrls.forEach(item => {
                                if (isExcludedMediaOrSegmentUrl(item.url)) return;
                                const ext = getMediaExtension(item.url);
                                const hasMediaExtension = VIDEO_MEDIA_EXTENSIONS.has(ext)
                                    || AUDIO_MEDIA_EXTENSIONS.has(ext)
                                    || ext === 'm3u8'
                                    || ext === 'mpd';
                                const hasMediaType = /^(?:🎬|🎥|🎵|📋)/.test(item.type || '')
                                    || /^(?:video|audio)\//i.test(item.contentType || '')
                                    || /mpegurl|dash\+xml/i.test(item.contentType || '');
                                if (hasMediaExtension || hasMediaType) {
                                    manifestItems.push({
                                        url: item.url,
                                        type: item.type || '❓ Unknown',
                                        quality: item.quality || '',
                                        contentType: item.contentType || '',
                                        referer: item.referer || ''
                                    });
                                }
                            });

                            if (manifestItems.length === 0) {
                                resolveUnknownSubtitleLanguages(initialMerged).finally(() => renderSections(initialMerged, activeSubtitleUrl));
                                return;
                            }

                            chrome.runtime.sendMessage({
                                action: 'analyzeManifests',
                                items: manifestItems
                            }, function(manifestResponse) {
                                chrome.runtime.sendMessage({
                                    action: 'getCapturedMediaUrls',
                                    tabId: tabId
                                }, function(refreshedNetwork) {
                                    if (refreshedNetwork && Array.isArray(refreshedNetwork.urls)) {
                                        networkUrls = refreshedNetwork.urls;
                                    }
                                    if (manifestResponse && manifestResponse.results) {
                                        manifestResponse.results.forEach(result => {
                                            const target = networkUrls.find(x => x.url === result.url);
                                            if (target) {
                                                target.type = result.type;
                                                target.quality = result.quality;
                                            }
                                        });
                                    }

                                    const mergedData = mergeMediaLists(pageResponse || {}, networkUrls);
                                    mergedData.pageUrl = pageUrl;
                                    resolveUnknownSubtitleLanguages(mergedData).finally(() => renderSections(mergedData, activeSubtitleUrl));
                                });
                            });
                        });
                    };

                    chrome.scripting.executeScript({
                        target: { tabId: tabId, allFrames: true },
                        func: () => (typeof globalThis.extractMediaLinks === 'function' ? globalThis.extractMediaLinks() : null)
                    }, function(injectionResults) {
                        if (!chrome.runtime.lastError && Array.isArray(injectionResults) && injectionResults.length > 0) {
                            const frameDataList = injectionResults
                                .sort((a, b) => (a.frameId === 0 ? -1 : (b.frameId === 0 ? 1 : a.frameId - b.frameId)))
                                .map(entry => entry && entry.result)
                                .filter(Boolean);
                            if (frameDataList.length > 0) {
                                handlePageResponse(mergeFrameResponses(frameDataList, pageUrl));
                                return;
                            }
                        }
                        chrome.tabs.sendMessage(tabId, { action: 'extractMedia' }, { frameId: 0 }, function(pageResponse) {
                            if (chrome.runtime.lastError) {
                                handlePageResponse({ pageUrl: pageUrl });
                                return;
                            }
                            handlePageResponse(pageResponse);
                        });
                    });
                }, 300);
            });
        });
    }

    try {
        chrome.runtime.onMessage.addListener((msg) => {
            if (msg && msg.action === 'activeSubtitleUpdated' && msg.url) {
                fetchDataFromPage();
            }
        });
    } catch {}

    fetchDataFromPage();
});
