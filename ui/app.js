document.addEventListener('DOMContentLoaded', () => {
    // DOM elements
    const urlInput = document.getElementById('url-input');
    const browseTorrentBtn = document.getElementById('browse-torrent-btn');
    const useReferer = document.getElementById('use-referer');
    const refererInput = document.getElementById('referer-input');

    const advancedToggle = document.getElementById('advanced-toggle');
    const advancedPanel = document.getElementById('advanced-panel');
    const useBrowserCookies = document.getElementById('use-browser-cookies');
    const browserCookiesSelect = document.getElementById('browser-cookies-select');
    const useCookieFile = document.getElementById('use-cookie-file');
    const cookieFileInput = document.getElementById('cookie-file-input');
    const browseCookieBtn = document.getElementById('browse-cookie-btn');
    const customHeadersInput = document.getElementById('custom-headers-input');

    const subtitlesCard = document.getElementById('subtitles-card');
    const normalSubs = document.getElementById('normal-subs');
    const autoSubs = document.getElementById('auto-subs');
    const embedSubs = document.getElementById('embed-subs');
    const subLangSelect = document.getElementById('sub-lang-select');
    const languagePickerWrap = document.getElementById('language-picker-wrap');
    const languagePickerButton = document.getElementById('language-picker-button');
    const languagePickerLabel = document.getElementById('language-picker-label');
    const languagePickerMenu = document.getElementById('language-picker-menu');

    const folderInput = document.getElementById('folder-input');
    const browseFolderBtn = document.getElementById('browse-folder-btn');
    const filenameInput = document.getElementById('filename-input');

    const statSpeed = document.getElementById('stat-speed');
    const statSize = document.getElementById('stat-size');
    const statEta = document.getElementById('stat-eta');
    const statP2p = document.getElementById('stat-p2p');
    const maxDlLimitInput = document.getElementById('max-dl-limit-input');
    const maxUlLimitInput = document.getElementById('max-ul-limit-input');
    const statAvg = document.getElementById('stat-avg');
    const statTime = document.getElementById('stat-time');
    const progressFill = document.getElementById('progress-fill');

    const btnAnalyze = document.getElementById('btn-analyze');
    const btnDownload = document.getElementById('btn-download');
    const btnPlaylist = document.getElementById('btn-playlist');
    const btnSub = document.getElementById('btn-sub');
    const btnMergeAv = document.getElementById('btn-merge-av');
    const btnMergeAll = document.getElementById('btn-merge-all');
    const mergeActionToggle = document.getElementById('merge-action-toggle');
    const btnQueue = document.getElementById('btn-queue');
    const btnPauseDownload = document.getElementById('btn-pause-download');
    const btnHistory = document.getElementById('btn-history');
    const subtitleInlinePanel = document.getElementById('subtitle-inline-panel');
    const subtitleDirectUrl = document.getElementById('subtitle-direct-url');
    const subtitleDirectDownload = document.getElementById('subtitle-direct-download');
    const subtitleDirectClose = document.getElementById('subtitle-direct-close');
    const btnCancel = document.getElementById('btn-cancel');
    const verifyFileContainer = document.getElementById('verify-file-container');
    const btnOpenFile = document.getElementById('btn-open-file');
    const btnOpenLocation = document.getElementById('btn-open-location');
    const btnVerifyFile = document.getElementById('btn-verify-file');

    const infoCard = document.getElementById('info-formats-card');
    const infoThumbImg = document.getElementById('info-thumbnail-img');
    const infoThumbPlaceholder = document.getElementById('info-thumbnail-placeholder');
    const infoTitle = document.getElementById('info-title');
    const infoDuration = document.getElementById('info-duration');
    const infoResolution = document.getElementById('info-resolution');
    const infoSize = document.getElementById('info-size');
    const infoFormat = document.getElementById('info-format');
    const videoFormatSelect = document.getElementById('video-format-select');
    const audioFormatSelect = document.getElementById('audio-format-select');
    const btnDownloadVideo = document.getElementById('btn-download-video');
    const btnDownloadAudio = document.getElementById('btn-download-audio');

    const directConnectionsCard = document.getElementById('direct-connections-card');
    const directConnectionsSummary = document.getElementById('direct-connections-summary');
    const directConnectionsGrid = document.getElementById('direct-connections-grid');

    const logBox = document.getElementById('log-box');
    const btnSaveTechLog = document.getElementById('btn-save-technical-log');
    const btnSaveLog = document.getElementById('btn-save-log');
    const btnClearAll = document.getElementById('btn-clear-all');

    const statusBadge = document.getElementById('status-badge');
    const depBadge = document.getElementById('dep-badge');
    const btnUpdate = document.getElementById('btn-update');

    const managerView = document.getElementById('manager-view');
    const managerBack = document.getElementById('manager-back');
    const managerTitle = document.getElementById('manager-title');
    const managerQueueCount = document.getElementById('manager-queue-count');
    const queuePanel = document.getElementById('queue-panel');
    const historyPanel = document.getElementById('history-panel');
    const playlistPanel = document.getElementById('playlist-panel');
    const queueList = document.getElementById('queue-list');
    const queueEmpty = document.getElementById('queue-empty');
    const historyList = document.getElementById('history-list');
    const historyEmpty = document.getElementById('history-empty');
    const playlistTitle = document.getElementById('playlist-title');
    const playlistStatus = document.getElementById('playlist-status');
    const playlistList = document.getElementById('playlist-list');
    const playlistEmpty = document.getElementById('playlist-empty');
    const playlistSelectedCount = document.getElementById('playlist-selected-count');
    const playlistAddQueue = document.getElementById('playlist-add-queue');
    const playlistDownloadNow = document.getElementById('playlist-download-now');
    const playlistFormat = document.getElementById('playlist-format');
    const playlistNumbering = document.getElementById('playlist-numbering');
    const playlistSelectAll = document.getElementById('playlist-select-all');
    const playlistSelectNone = document.getElementById('playlist-select-none');

    const mergeModal = document.getElementById('merge-modal');
    const mergeTitle = document.getElementById('merge-title');
    const mergeDescription = document.getElementById('merge-description');
    const mergeFeedback = document.getElementById('merge-feedback');
    const mergeFields = document.getElementById('merge-fields');
    const mergeVideoPath = document.getElementById('merge-video-path');
    const mergeAudioPath = document.getElementById('merge-audio-path');
    const mergeSubtitlePath = document.getElementById('merge-subtitle-path');
    const mergeOutputPath = document.getElementById('merge-output-path');
    const mergeAudioField = document.getElementById('merge-audio-field');
    const mergeAudioLabel = document.getElementById('merge-audio-label');
    const mergeSubtitleField = document.getElementById('merge-subtitle-field');
    const mergeModeField = document.getElementById('merge-mode-field');
    const mergeSubtitleMode = document.getElementById('merge-subtitle-mode');
    const mergeRunning = document.getElementById('merge-running');
    const mergeSubmit = document.getElementById('merge-submit');
    const mergeCancel = document.getElementById('merge-cancel');
    const mergeAbort = document.getElementById('merge-abort');
    const mergeDismiss = document.getElementById('merge-dismiss');
    const mergeWindowClose = document.getElementById('merge-window-close');

    const dependencyModal = document.getElementById('dependency-modal');
    const dependencyTitle = document.getElementById('dependency-title');
    const dependencyMessage = document.getElementById('dependency-message');
    const dependencyConfirm = document.getElementById('dependency-confirm');
    const dependencyCancel = document.getElementById('dependency-cancel');

    const dependencyProgress = document.getElementById('dependency-progress');
    const dependencyProgressTitle = document.getElementById('dependency-progress-title');
    const dependencyProgressMessage = document.getElementById('dependency-progress-message');
    const dependencyProgressPercent = document.getElementById('dependency-progress-percent');
    const dependencyProgressTrack = document.getElementById('dependency-progress-track');
    const dependencyProgressFill = document.getElementById('dependency-progress-fill');
    const dependencyProgressStall = document.getElementById('dependency-progress-stall');

    let isUserTyping = false;
    let typingTimer = null;
    let activeManagerView = 'downloader';
    let lastQueueStructureKey = '';
    let lastHistorySnapshot = '';
    let lastPlaylistSnapshot = '';
    let lastBackendView = null;
    let lastFocusSeq = null;
    let playlistEntries = [];
    let selectedPlaylistIndexes = new Set();
    let currentMergeMode = 'av';
    let currentMergeStatus = 'ready';
    let lastDependencyPromptId = null;
    let activeDependencyPrompt = null;
    let dependencyReturnFocus = null;

    // Toggle Referer
    useReferer.addEventListener('change', () => {
        refererInput.disabled = !useReferer.checked;
        sendFieldUpdates();
    });

    // Toggle Advanced Panel
    advancedToggle.addEventListener('click', () => {
        const isOpen = advancedPanel.classList.toggle('open');
        advancedToggle.textContent = isOpen ? 'Advanced request options ▾' : 'Advanced request options ▸';
        syncPreviewRectNow();
    });

    // Toggle Cookie File
    useCookieFile.addEventListener('change', () => {
        cookieFileInput.disabled = !useCookieFile.checked;
        browseCookieBtn.disabled = !useCookieFile.checked;
        sendFieldUpdates();
    });

    // Handle Browse Folder
    browseFolderBtn.addEventListener('click', async () => {
        if (window.pywebview && window.pywebview.api) {
            const path = await window.pywebview.api.browse_folder();
            if (path) {
                folderInput.value = path;
                sendFieldUpdates();
            }
        }
    });

    // Handle Browse Cookie File
    browseCookieBtn.addEventListener('click', async () => {
        if (window.pywebview && window.pywebview.api) {
            const path = await window.pywebview.api.browse_cookie_file();
            if (path) {
                cookieFileInput.value = path;
                sendFieldUpdates();
            }
        }
    });

    // Handle Browse Torrent File
    if (browseTorrentBtn) {
        browseTorrentBtn.addEventListener('click', async () => {
            if (window.pywebview && window.pywebview.api && window.pywebview.api.browse_torrent_file) {
                const path = await window.pywebview.api.browse_torrent_file();
                if (path) {
                    urlInput.value = path;
                    await sendFieldUpdates();
                    triggerAction('analyze');
                }
            }
        });
    }

    // Input change handlers
    function markUserTyping() {
        isUserTyping = true;
        clearTimeout(typingTimer);
        typingTimer = setTimeout(() => {
            isUserTyping = false;
            sendFieldUpdates();
        }, 300);
    }

    urlInput.addEventListener('input', markUserTyping);
    refererInput.addEventListener('input', markUserTyping);
    folderInput.addEventListener('input', markUserTyping);
    filenameInput.addEventListener('input', markUserTyping);
    customHeadersInput.addEventListener('input', markUserTyping);
    if (maxDlLimitInput) maxDlLimitInput.addEventListener('input', markUserTyping);
    if (maxUlLimitInput) maxUlLimitInput.addEventListener('input', markUserTyping);

    [useBrowserCookies, browserCookiesSelect, normalSubs, autoSubs, embedSubs, subLangSelect, videoFormatSelect, audioFormatSelect].forEach(elem => {
        if (!elem) return;
        elem.addEventListener('change', async () => {
            await sendFieldUpdates();
            if ((elem === normalSubs || elem === autoSubs) && window.pywebview && window.pywebview.api) {
                try {
                    const state = await window.pywebview.api.get_state();
                    if (state) applyState(state);
                } catch (e) {
                    console.debug('State refresh error:', e);
                }
            }
        });
    });

    languagePickerButton.addEventListener('click', () => {
        const opening = languagePickerMenu.hidden;
        languagePickerMenu.hidden = !opening;
        languagePickerButton.setAttribute('aria-expanded', String(opening));
    });
    languagePickerButton.addEventListener('keydown', event => {
        if (event.key === 'Escape') {
            languagePickerMenu.hidden = true;
            languagePickerButton.setAttribute('aria-expanded', 'false');
        }
    });
    document.addEventListener('click', event => {
        if (!languagePickerWrap.contains(event.target)) {
            languagePickerMenu.hidden = true;
            languagePickerButton.setAttribute('aria-expanded', 'false');
        }
    });

    async function sendFieldUpdates() {
        if (!window.pywebview || !window.pywebview.api) return;
        try {
            const rawVidFmt = videoFormatSelect ? videoFormatSelect.value : '';
            const rawAudFmt = audioFormatSelect ? audioFormatSelect.value : '';
            const isPlaceholderFormat = (val) => (
                !val
                || val === 'Select video format'
                || val === 'Select audio format'
                || val === 'Scanning stream qualities...'
                || val === 'Scanning audio tracks...'
            );
            const payload = {
                url: urlInput.value.trim(),
                use_referer: useReferer.checked,
                referer: refererInput.value.trim(),
                use_browser_cookies: useBrowserCookies.checked,
                browser_cookies: browserCookiesSelect.value || 'chrome',
                use_cookie_file: useCookieFile.checked,
                cookie_file: cookieFileInput.value.trim(),
                custom_headers: customHeadersInput.value.trim(),
                normal_subs: normalSubs.checked,
                auto_subs: autoSubs.checked,
                embed_subs: embedSubs.checked,
                selected_language: subLangSelect.value,
                folder: folderInput.value.trim(),
                filename: filenameInput.value.trim(),
                max_download_limit: maxDlLimitInput ? maxDlLimitInput.value.trim() : '',
                max_upload_limit: maxUlLimitInput ? maxUlLimitInput.value.trim() : ''
            };
            if (!isPlaceholderFormat(rawVidFmt)) {
                payload.selected_video_format = rawVidFmt;
            }
            if (!isPlaceholderFormat(rawAudFmt)) {
                payload.selected_audio_format = rawAudFmt;
            }
            await window.pywebview.api.set_fields(payload);
        } catch (e) {
            console.error('Failed to update fields', e);
        }
    }

    // Action button clicks
    async function triggerAction(actionName, data = {}) {
        if (!window.pywebview || !window.pywebview.api) return;
        try {
            await sendFieldUpdates();
            await window.pywebview.api.action(actionName, data);
            const state = await window.pywebview.api.get_state();
            if (state) {
                applyState(state);
            }
        } catch (e) {
            console.error('Action error', actionName, e);
        }
    }

    function openDependencyPrompt(prompt) {
        activeDependencyPrompt = prompt;
        dependencyReturnFocus = document.activeElement;

        const title = prompt.title || 'Confirmation required';
        const isMissingDependency = title === 'Missing dependency';
        const isOptionalDependency = title === 'Optional download engine';
        const isUpdate = title === 'Update Available';

        dependencyTitle.textContent = isMissingDependency ? 'A component is required' : title;
        dependencyMessage.textContent = prompt.message || '';
        dependencyConfirm.textContent = isUpdate ? 'Update now' : 'Download';
        dependencyCancel.textContent = isUpdate ? 'Later' : isOptionalDependency ? 'Skip' : 'Not now';
        dependencyModal.hidden = false;
        syncPreviewRectNow(true);
        window.requestAnimationFrame(() => dependencyConfirm.focus());
    }

    function respondToDependencyPrompt(accepted) {
        if (!activeDependencyPrompt) return;
        const promptId = activeDependencyPrompt.id;
        activeDependencyPrompt = null;
        dependencyModal.hidden = true;
        syncPreviewRectNow(true);
        triggerAction('dependency_response', { id: promptId, accepted });
        if (dependencyReturnFocus && dependencyReturnFocus.isConnected) {
            dependencyReturnFocus.focus();
        }
        dependencyReturnFocus = null;
    }

    btnAnalyze.addEventListener('click', () => triggerAction('analyze'));
    btnDownload.addEventListener('click', () => triggerAction('download'));
    btnPlaylist.addEventListener('click', () => {
        showManagerView('playlist');
        triggerAction('playlist');
    });
    btnSub.addEventListener('click', () => {
        const sourceUrl = urlInput.value.trim().toLowerCase();
        if (
            sourceUrl.includes('youtube.com') ||
            sourceUrl.includes('youtu.be') ||
            (subtitlesCard && !subtitlesCard.hidden)
        ) {
            triggerAction('download_subtitle');
            return;
        }
        showSubtitleInlineForm(true);
    });
    subtitleDirectClose.addEventListener('click', () => showSubtitleInlineForm(false));
    subtitleDirectDownload.addEventListener('click', () => {
        const subtitleUrl = subtitleDirectUrl.value.trim();
        if (!subtitleUrl) {
            subtitleDirectUrl.focus();
            return;
        }
        triggerAction('download_subtitle_direct', { url: subtitleUrl });
        showSubtitleInlineForm(false);
    });
    mergeActionToggle.addEventListener('click', () => {
        openMergeDialog(currentMergeMode || 'av');
    });
    btnMergeAv.addEventListener('click', () => {
        if (currentMergeStatus === 'running') return;
        setMergeModeUI('av');
        triggerAction('merge_av');
    });
    btnMergeAll.addEventListener('click', () => {
        if (currentMergeStatus === 'running') return;
        setMergeModeUI('all');
        triggerAction('merge_all');
    });
    dependencyConfirm.addEventListener('click', () => respondToDependencyPrompt(true));
    dependencyCancel.addEventListener('click', () => respondToDependencyPrompt(false));
    dependencyModal.addEventListener('click', event => {
        if (event.target.matches('[data-dependency-dismiss]')) {
            respondToDependencyPrompt(false);
        }
    });
    document.querySelectorAll('[data-merge-browse]').forEach(button => {
        button.addEventListener('click', () => browseMergeFile(button.dataset.mergeBrowse));
    });
    document.getElementById('merge-browse-output').addEventListener('click', browseMergeOutput);
    mergeSubmit.addEventListener('click', () => {
        triggerAction('merge_submit', {
            mode: currentMergeMode,
            video: mergeVideoPath.value.trim(),
            audio: mergeAudioPath.value.trim(),
            subtitle: mergeSubtitlePath.value.trim(),
            output: mergeOutputPath.value.trim(),
            subtitle_mode: mergeSubtitleMode.value
        });
    });
    mergeCancel.addEventListener('click', closeMergeDialog);
    mergeDismiss.addEventListener('click', closeMergeDialog);
    mergeWindowClose.addEventListener('click', closeMergeDialog);
    mergeAbort.addEventListener('click', () => triggerAction('cancel'));
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && !dependencyModal.hidden) {
            event.preventDefault();
            respondToDependencyPrompt(false);
            return;
        }
        if (event.key === 'Tab' && !dependencyModal.hidden) {
            const focused = document.activeElement;
            if (event.shiftKey && focused === dependencyCancel) {
                event.preventDefault();
                dependencyConfirm.focus();
            } else if (!event.shiftKey && focused === dependencyConfirm) {
                event.preventDefault();
                dependencyCancel.focus();
            }
            return;
        }
        if (event.key === 'Escape' && !mergeModal.hidden && currentMergeStatus !== 'running') {
            event.preventDefault();
            closeMergeDialog();
            return;
        }
    });
    btnQueue.addEventListener('click', () => {
        showManagerView('queue');
        triggerAction('queue');
    });
    btnHistory.addEventListener('click', () => {
        showManagerView('history');
        triggerAction('history');
    });
    btnPauseDownload.addEventListener('click', () => {
        triggerAction(btnPauseDownload.dataset.paused === 'true' ? 'resume_download' : 'pause_download');
    });
    managerBack.addEventListener('click', () => {
        showManagerView('downloader');
        triggerAction('home');
    });
    document.querySelectorAll('[data-manager-tab]').forEach(tab => {
        tab.addEventListener('click', () => {
            const target = tab.dataset.managerTab;
            showManagerView(target);
            triggerAction(target);
        });
    });
    document.getElementById('queue-start').addEventListener('click', () => triggerAction('queue_start'));
    document.getElementById('queue-pause').addEventListener('click', () => triggerAction('queue_pause'));
    document.getElementById('queue-clear').addEventListener('click', () => triggerAction('queue_clear'));
    playlistSelectAll.addEventListener('click', () => {
        selectedPlaylistIndexes = new Set(playlistEntries.map((_, index) => index));
        renderPlaylistItems();
    });
    playlistSelectNone.addEventListener('click', () => {
        selectedPlaylistIndexes.clear();
        renderPlaylistItems();
    });
    playlistAddQueue.addEventListener('click', () => enqueueSelectedPlaylist(false));
    playlistDownloadNow.addEventListener('click', () => enqueueSelectedPlaylist(true));

    function showManagerView(view) {
        const validView = ['queue', 'history', 'playlist'].includes(view) ? view : 'downloader';
        if (validView !== 'downloader' && isWebPreviewActive && !isStreamPaused) {
            pauseWebPreviewSynced();
            triggerAction('preview_pause');
        }
        activeManagerView = validView;
        document.body.classList.toggle('manager-open', validView !== 'downloader');
        if (managerView) managerView.dataset.view = validView;
        queuePanel.hidden = validView !== 'queue';
        historyPanel.hidden = validView !== 'history';
        playlistPanel.hidden = validView !== 'playlist';
        managerTitle.textContent = validView === 'history'
            ? 'Download History'
            : validView === 'playlist' ? 'Playlist' : 'Download Queue';
        document.querySelectorAll('[data-manager-tab]').forEach(tab => {
            tab.classList.toggle('active', tab.dataset.managerTab === validView);
        });
        syncPreviewRectNow(true);
    }

    function showSubtitleInlineForm(show) {
        subtitleInlinePanel.hidden = !show;
        if (show) subtitleDirectUrl.focus();
        syncPreviewRectNow();
    }

    function openMergeDialog(mode) {
        currentMergeMode = mode === 'all' ? 'all' : 'av';
        setMergeModeUI(currentMergeMode);
        mergeFeedback.hidden = true;
        mergeFeedback.textContent = '';
        mergeModal.hidden = false;
        syncPreviewRectNow(true);
        renderMergeState({ mode: currentMergeMode, status: 'ready', message: '' });
        mergeVideoPath.focus();
        triggerAction(currentMergeMode === 'all' ? 'merge_all' : 'merge_av');
    }

    function setMergeModeUI(mode) {
        currentMergeMode = mode === 'all' ? 'all' : 'av';
        mergeTitle.textContent = currentMergeMode === 'all'
            ? 'Merge Video, Audio & Subtitle'
            : 'Merge Video & Audio';
        mergeDescription.textContent = currentMergeMode === 'all'
            ? 'Combine video, optional audio, and a subtitle track.'
            : 'Combine separate video and audio files into one video.';
        mergeAudioField.hidden = false;
        mergeAudioLabel.textContent = currentMergeMode === 'all' ? 'Audio file (optional)' : 'Audio file';
        mergeSubtitleField.hidden = currentMergeMode !== 'all';
        mergeModeField.hidden = currentMergeMode !== 'all';
        if (btnMergeAv) {
            btnMergeAv.classList.toggle('active', currentMergeMode === 'av');
            btnMergeAv.setAttribute('aria-selected', String(currentMergeMode === 'av'));
        }
        if (btnMergeAll) {
            btnMergeAll.classList.toggle('active', currentMergeMode === 'all');
            btnMergeAll.setAttribute('aria-selected', String(currentMergeMode === 'all'));
        }
        mergeSubmit.textContent = currentMergeMode === 'all' ? 'Merge all' : 'Merge';
    }

    function closeMergeDialog() {
        if (currentMergeStatus === 'running') return;
        mergeModal.hidden = true;
        syncPreviewRectNow(true);
        triggerAction('merge_close');
    }

    async function browseMergeFile(kind) {
        if (!window.pywebview || !window.pywebview.api) return;
        try {
            const path = await window.pywebview.api.browse_merge_file(kind);
            if (!path) return;
            const input = kind === 'audio'
                ? mergeAudioPath
                : kind === 'subtitle' ? mergeSubtitlePath : mergeVideoPath;
            input.value = path;
        } catch (error) {
            showMergeFeedback(`Could not open the file picker: ${error.message || error}`, 'error');
        }
    }

    async function browseMergeOutput() {
        if (!window.pywebview || !window.pywebview.api) return;
        try {
            const path = await window.pywebview.api.browse_merge_output();
            if (path) mergeOutputPath.value = path;
        } catch (error) {
            showMergeFeedback(`Could not open the save dialog: ${error.message || error}`, 'error');
        }
    }

    function showMergeFeedback(message, kind) {
        mergeFeedback.textContent = message || '';
        mergeFeedback.dataset.kind = kind || 'info';
        mergeFeedback.hidden = !message;
    }

    function renderMergeState(state) {
        if (!state || typeof state !== 'object') return;
        if (state.mode && state.mode !== currentMergeMode) setMergeModeUI(state.mode);
        currentMergeStatus = state.status || 'ready';
        const running = currentMergeStatus === 'running';
        const finished = ['success', 'cancelled'].includes(currentMergeStatus);
        mergeFields.querySelectorAll('input, select, button').forEach(control => {
            control.disabled = running;
        });
        if (btnMergeAv) btnMergeAv.disabled = running;
        if (btnMergeAll) btnMergeAll.disabled = running;
        mergeRunning.hidden = !running;
        mergeSubmit.hidden = running || finished;
        mergeSubmit.textContent = currentMergeMode === 'all' ? 'Merge all' : 'Merge';
        mergeCancel.hidden = running || finished;
        mergeAbort.hidden = !running;
        mergeDismiss.hidden = !finished;
        mergeWindowClose.disabled = running;
        if (state.message) {
            const kind = currentMergeStatus === 'success' ? 'success'
                : currentMergeStatus === 'error' ? 'error'
                    : currentMergeStatus === 'cancelled' ? 'warning' : 'info';
            showMergeFeedback(state.message, kind);
        } else if (currentMergeStatus === 'ready' || running) {
            showMergeFeedback('', 'info');
        }
    }

    function renderDependencyProgress(progress) {
        if (!progress || !progress.active) {
            dependencyProgress.hidden = true;
            return;
        }
        dependencyProgress.hidden = false;
        dependencyProgressTitle.textContent = progress.title || 'Preparing download';
        dependencyProgressMessage.textContent = progress.message || 'Working...';
        const hasPercentage = Number.isFinite(progress.percentage);
        dependencyProgressPercent.textContent = hasPercentage ? `${progress.percentage}%` : '';
        dependencyProgressTrack.classList.toggle('indeterminate', !hasPercentage);
        if (hasPercentage) {
            dependencyProgressFill.style.width = `${Math.max(0, Math.min(100, progress.percentage))}%`;
        }
        dependencyProgressStall.hidden = !progress.stalled;
        dependencyProgressStall.textContent = progress.stalled
            ? `No update for ${progress.stale_seconds || 20}s. It may be waiting on the source or working through a slow step.`
            : '';
        dependencyProgress.classList.toggle('stalled', Boolean(progress.stalled));
    }

    function createActionButton(label, action, payload = {}, secondary = false) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = secondary ? 'btn btn-secondary' : 'btn';
        button.textContent = label;
        button.addEventListener('click', () => triggerAction(action, payload));
        return button;
    }

    function makeManagerRow(title, meta, status = '') {
        const row = document.createElement('article');
        row.className = 'manager-row';
        const main = document.createElement('div');
        main.className = 'manager-row-main';
        const titleNode = document.createElement('div');
        titleNode.className = 'manager-row-title';
        titleNode.textContent = title || 'Untitled download';
        const metaNode = document.createElement('div');
        metaNode.className = 'manager-row-meta';
        metaNode.setAttribute('data-queue-meta', '');
        metaNode.textContent = meta || '';
        main.append(titleNode, metaNode);
        row.append(main);
        let statusNode = null;
        if (status) {
            statusNode = document.createElement('span');
            statusNode.className = 'manager-row-status';
            statusNode.setAttribute('data-queue-status', '');
            statusNode.textContent = status;
            row.append(statusNode);
        }
        return { row, main, metaNode, statusNode };
    }

    function formatQueueItemMeta(item) {
        if (item.is_direct) {
            if (item.status === 'Downloading' || item.status === 'Paused') {
                return [
                    item.media_type,
                    item.quality,
                    item.size,
                    item.speed,
                    item.eta && item.eta !== '--:--' ? `ETA ${item.eta}` : '',
                    item.engine || ''
                ].filter(Boolean).join(' · ');
            }
            if (item.status === 'Finished') {
                return [item.media_type, item.quality, item.size, item.output_path].filter(Boolean).join(' · ');
            }
            if (item.error) {
                return [item.media_type, item.quality, item.error].filter(Boolean).join(' · ');
            }
        }
        return [item.media_type, item.quality].filter(Boolean).join(' · ');
    }

    function renderDirectConnections(connections) {
        if (!directConnectionsCard || !directConnectionsGrid) return;
        const list = Array.isArray(connections) ? connections : [];
        if (list.length <= 1) {
            const wasVisible = !directConnectionsCard.hidden;
            directConnectionsCard.hidden = true;
            directConnectionsGrid.replaceChildren();
            if (wasVisible && isStreamPlaying) syncPreviewRectNow();
            return;
        }
        const wasHidden = directConnectionsCard.hidden;
        directConnectionsCard.hidden = false;
        const activeCount = list.filter(c => ['downloading', 'connecting', 'retrying'].includes(c.status)).length;
        if (directConnectionsSummary) {
            directConnectionsSummary.textContent = `${activeCount} / ${list.length} active`;
        }
        if (directConnectionsGrid.childElementCount !== list.length) {
            directConnectionsGrid.replaceChildren();
            for (const c of list) {
                const cell = document.createElement('div');
                cell.className = 'direct-conn-cell';
                const top = document.createElement('div');
                top.className = 'direct-conn-top';
                const idSpan = document.createElement('span');
                idSpan.setAttribute('data-conn-id', '');
                idSpan.textContent = `#${c.id}`;
                const pctSpan = document.createElement('span');
                pctSpan.setAttribute('data-conn-pct', '');
                pctSpan.textContent = `${Math.round(Number(c.percent || 0))}%`;
                top.append(idSpan, pctSpan);
                const track = document.createElement('div');
                track.className = 'direct-conn-track';
                const fill = document.createElement('div');
                fill.className = 'direct-conn-fill' + (c.status === 'completed' ? ' done' : '');
                fill.setAttribute('data-conn-fill', '');
                fill.style.width = `${Math.max(0, Math.min(100, Number(c.percent || 0)))}%`;
                track.append(fill);
                cell.append(top, track);
                directConnectionsGrid.append(cell);
            }
        } else {
            Array.from(directConnectionsGrid.children).forEach((cell, idx) => {
                const c = list[idx];
                if (!c) return;
                const pct = Math.max(0, Math.min(100, Number(c.percent || 0)));
                const idSpan = cell.querySelector('[data-conn-id]');
                const pctSpan = cell.querySelector('[data-conn-pct]');
                const fill = cell.querySelector('[data-conn-fill]');
                if (idSpan) idSpan.textContent = `#${c.id}`;
                if (pctSpan) pctSpan.textContent = `${Math.round(pct)}%`;
                if (fill) {
                    fill.style.width = `${pct}%`;
                    fill.classList.toggle('done', c.status === 'completed');
                }
            });
        }
        if (wasHidden && isStreamPlaying) syncPreviewRectNow();
    }

    function renderQueue(items, state) {
        managerQueueCount.textContent = String(state.queue_count || 0);
        if (!Array.isArray(items)) return;
        const structureKey = items.map(item => [
            item.id,
            item.job_id || '',
            item.status || '',
            item.is_direct ? '1' : '0',
            item.output_path ? '1' : '0'
        ].join('|')).join(';;');

        if (structureKey !== lastQueueStructureKey) {
            lastQueueStructureKey = structureKey;
            queueList.replaceChildren();
            queueEmpty.classList.toggle('visible', items.length === 0);
            for (const item of items) {
                const details = formatQueueItemMeta(item);
                const statusLabel = item.is_direct && (item.status === 'Downloading' || item.status === 'Paused')
                    ? `${item.status} (${Math.round((Number(item.progress) || 0) * 100)}%)`
                    : item.status;
                const { row } = makeManagerRow(item.title, details, statusLabel);
                row.setAttribute('data-queue-row-id', String(item.id || ''));
                const actions = document.createElement('div');
                actions.className = 'manager-row-actions';

                if (item.is_direct && item.job_id) {
                    if (item.status === 'Downloading' || item.status === 'Paused') {
                        actions.append(createActionButton(
                            item.status === 'Paused' ? 'Resume' : 'Pause',
                            item.status === 'Paused' ? 'direct_resume' : 'direct_pause',
                            { job_id: item.job_id },
                            true
                        ));
                        actions.append(createActionButton(
                            'Cancel',
                            'direct_cancel',
                            { job_id: item.job_id },
                            true
                        ));
                    } else if (item.status === 'Finished') {
                        if (item.output_path) {
                            actions.append(createActionButton(
                                'Open file',
                                'direct_open_file',
                                { job_id: item.job_id, path: item.output_path }
                            ));
                            actions.append(createActionButton(
                                'Open folder',
                                'direct_open_folder',
                                { job_id: item.job_id, path: item.output_path },
                                true
                            ));
                        }
                        actions.append(createActionButton('Remove', 'remove_queue_item', { id: item.id }, true));
                    } else {
                        actions.append(createActionButton('Remove', 'remove_queue_item', { id: item.id }, true));
                    }
                } else {
                    if (item.status === 'Downloading' || item.status === 'Paused') {
                        actions.append(createActionButton(
                            item.status === 'Paused' ? 'Resume' : 'Pause',
                            item.status === 'Paused' ? 'resume_download' : 'pause_download',
                            {},
                            true
                        ));
                    } else if (item.status === 'Finished') {
                        if (item.output_path) {
                            actions.append(createActionButton(
                                'Open file',
                                'open_output_file',
                                { path: item.output_path }
                            ));
                            actions.append(createActionButton(
                                'Open folder',
                                'open_output_location',
                                { path: item.output_path },
                                true
                            ));
                        }
                        actions.append(createActionButton('Remove', 'remove_queue_item', { id: item.id }, true));
                    } else if (item.status === 'Pending' || item.status === 'Cancelled' || item.status === 'Failed to start' || item.status === 'Error') {
                        actions.append(createActionButton('Remove', 'remove_queue_item', { id: item.id }, true));
                    }
                }

                if (actions.childElementCount) row.append(actions);
                if (item.status === 'Downloading' || item.status === 'Paused') {
                    const progress = document.createElement('div');
                    progress.className = 'manager-row-progress';
                    const fill = document.createElement('span');
                    fill.setAttribute('data-queue-fill', '');
                    const rawProgress = item.is_direct ? Number(item.progress || 0) : Number(state.progress || 0);
                    fill.setAttribute('data-use-global-progress', item.is_direct ? 'false' : 'true');
                    fill.style.width = `${Math.max(0, Math.min(100, Math.round(rawProgress * 100)))}%`;
                    progress.append(fill);
                    row.classList.add('manager-row-with-progress');
                    row.append(progress);
                }
                queueList.append(row);
            }
            return;
        }

        queueEmpty.classList.toggle('visible', items.length === 0);
        const rowsById = new Map();
        queueList.querySelectorAll('[data-queue-row-id]').forEach(el => {
            rowsById.set(el.getAttribute('data-queue-row-id'), el);
        });
        for (const item of items) {
            const row = rowsById.get(String(item.id || ''));
            if (!row) continue;
            const metaEl = row.querySelector('[data-queue-meta]');
            if (metaEl) metaEl.textContent = formatQueueItemMeta(item);
            const statusEl = row.querySelector('[data-queue-status]');
            if (statusEl) {
                statusEl.textContent = item.is_direct && (item.status === 'Downloading' || item.status === 'Paused')
                    ? `${item.status} (${Math.round((Number(item.progress) || 0) * 100)}%)`
                    : item.status;
            }
            const fillEl = row.querySelector('[data-queue-fill]');
            if (fillEl) {
                const rawProgress = item.is_direct ? Number(item.progress || 0) : Number(state.progress || 0);
                fillEl.style.width = `${Math.max(0, Math.min(100, Math.round(rawProgress * 100)))}%`;
            }
        }
    }

    function formatBytes(value) {
        const bytes = Number(value) || 0;
        if (bytes < 1024) return `${bytes} B`;
        const units = ['KB', 'MB', 'GB', 'TB'];
        let size = bytes / 1024;
        let unit = units[0];
        for (let index = 0; size >= 1024 && index < units.length - 1; index++) {
            size /= 1024;
            unit = units[index + 1];
        }
        return `${size.toFixed(size >= 100 ? 0 : 1)} ${unit}`;
    }

    function renderHistory(items) {
        if (!Array.isArray(items)) return;
        const snapshot = JSON.stringify(items);
        if (snapshot === lastHistorySnapshot) return;
        lastHistorySnapshot = snapshot;
        historyList.replaceChildren();
        historyEmpty.classList.toggle('visible', items.length === 0);
        for (const item of items) {
            const completed = item.completed_at ? new Date(item.completed_at).toLocaleString() : '';
            const meta = [item.media_type, formatBytes(item.size), completed, item.path]
                .filter(Boolean).join(' · ');
            const { row } = makeManagerRow(item.title, meta, 'Completed');
            const actions = document.createElement('div');
            actions.className = 'manager-row-actions';
            actions.append(createActionButton('Open file', 'history_open_file', { id: item.id }));
            actions.append(createActionButton('Open folder', 'history_open_folder', { id: item.id }, true));
            actions.append(createActionButton('Remove', 'history_remove', { id: item.id }, true));
            row.append(actions);
            historyList.append(row);
        }
    }

    function renderPlaylistItems() {
        playlistList.replaceChildren();
        playlistEmpty.classList.toggle('visible', playlistEntries.length === 0);
        playlistEntries.forEach((entry, index) => {
            const row = document.createElement('label');
            row.className = 'manager-row playlist-row';
            const checkbox = document.createElement('input');
            checkbox.type = 'checkbox';
            checkbox.checked = selectedPlaylistIndexes.has(index);
            checkbox.addEventListener('change', () => {
                if (checkbox.checked) selectedPlaylistIndexes.add(index);
                else selectedPlaylistIndexes.delete(index);
                updatePlaylistSelectionSummary();
            });
            const { main } = makeManagerRow(`#${String(index + 1).padStart(2, '0')} · ${entry.title}`, entry.duration ? `Duration: ${entry.duration}` : 'Playlist item');
            row.append(checkbox, main);
            playlistList.append(row);
        });
        updatePlaylistSelectionSummary();
    }

    function updatePlaylistSelectionSummary() {
        const selectedCount = selectedPlaylistIndexes.size;
        playlistSelectedCount.textContent = `${selectedCount} selected of ${playlistEntries.length}`;
        playlistAddQueue.disabled = selectedCount === 0;
        playlistDownloadNow.disabled = selectedCount === 0;
    }

    function renderPlaylist(playlist) {
        if (!playlist || typeof playlist !== 'object') return;
        const snapshot = JSON.stringify(playlist);
        if (snapshot === lastPlaylistSnapshot) return;
        lastPlaylistSnapshot = snapshot;
        playlistTitle.textContent = playlist.title || 'Playlist';
        if (playlist.status === 'loading') {
            playlistStatus.textContent = 'Loading playlist items…';
        } else if (playlist.status === 'error') {
            playlistStatus.textContent = playlist.error || 'Could not load the playlist.';
        } else if (playlist.status === 'ready') {
            playlistEntries = Array.isArray(playlist.entries) ? playlist.entries : [];
            selectedPlaylistIndexes = new Set(playlistEntries.map((_, index) => index));
            playlistStatus.textContent = `${playlistEntries.length} items found`;
            renderPlaylistItems();
            return;
        } else {
            playlistStatus.textContent = 'Enter a playlist URL in the downloader and choose Playlist.';
        }
        playlistEntries = [];
        selectedPlaylistIndexes.clear();
        renderPlaylistItems();
    }

    function enqueueSelectedPlaylist(startNow) {
        const indexes = Array.from(selectedPlaylistIndexes).sort((a, b) => a - b);
        if (!indexes.length) return;
        showManagerView('queue');
        triggerAction('playlist_enqueue', {
            indexes,
            audio: playlistFormat.value === 'audio',
            numbering: playlistNumbering.checked,
            start_now: startNow
        });
    }
    btnCancel.addEventListener('click', () => triggerAction('cancel'));
    if (btnOpenFile) {
        btnOpenFile.addEventListener('click', () => triggerAction('open_output_file'));
    }
    if (btnOpenLocation) {
        btnOpenLocation.addEventListener('click', () => triggerAction('open_output_location'));
    }
    if (btnVerifyFile) {
        btnVerifyFile.addEventListener('click', () => triggerAction('verify_file'));
    }

    async function saveLog(kind) {
        if (!window.pywebview || !window.pywebview.api) return;
        try {
            const path = await window.pywebview.api.browse_save_file(kind);
            if (path) {
                const action = kind === 'technical' ? 'save_technical_log' : 'save_log';
                await triggerAction(action, { path });
            }
        } catch (error) {
            console.error('Could not save log', error);
        }
    }
    btnSaveTechLog.addEventListener('click', () => saveLog('technical'));
    btnSaveLog.addEventListener('click', () => saveLog('download'));
    btnClearAll.addEventListener('click', () => triggerAction('clear_all'));
    btnUpdate.addEventListener('click', () => triggerAction('update'));

    btnDownloadVideo.addEventListener('click', () => {
        triggerAction('download_video_format', { format: videoFormatSelect.value });
    });
    btnDownloadAudio.addEventListener('click', () => {
        triggerAction('download_audio_format', { format: audioFormatSelect.value });
    });

    const thumbContainer = document.getElementById('info-thumbnail-container');
    const previewCol = document.getElementById('info-preview-col');
    const btnPreviewPlay = document.getElementById('btn-preview-play');
    const btnPreviewPause = document.getElementById('btn-preview-pause');
    const btnPreviewMute = document.getElementById('btn-preview-mute');
    const btnPreviewClose = document.getElementById('btn-preview-close');
    const webPreviewStage = document.getElementById('web-preview-stage');
    const webPreviewVideo = document.getElementById('web-preview-video');
    const webPreviewAudio = document.getElementById('web-preview-audio');
    const webPreviewSeek = document.getElementById('web-preview-seek');
    const webPreviewTime = document.getElementById('web-preview-time');

    function getThumbnailRect() {
        if (!thumbContainer) return null;
        const rect = thumbContainer.getBoundingClientRect();
        const dpr = window.devicePixelRatio || 1;
        const hidden = Boolean(
            activeManagerView !== 'downloader' ||
            (infoCard && !infoCard.classList.contains('open')) ||
            (mergeModal && !mergeModal.hidden) ||
            (dependencyModal && !dependencyModal.hidden) ||
            rect.width <= 0 ||
            rect.height <= 0
        );
        return {
            x: Math.round(rect.left * dpr),
            y: Math.round(rect.top * dpr),
            width: Math.round(rect.width * dpr),
            height: Math.round(rect.height * dpr),
            hidden
        };
    }

    let isStreamPlaying = false;
    let isStreamPaused = false;
    let isPreviewAttached = false;
    let isPreviewStarting = false;
    let isWebPreviewActive = false;
    let webPreviewKind = '';
    let webPreviewGeneration = 0;
    let webPreviewVideoSrc = '';
    let webPreviewAudioSrc = '';
    let webPreviewSeeking = false;
    let webPreviewAudioBuffering = false;
    let webPreviewHls = null;
    let webPreviewFallbackTimer = null;
    let webPreviewFallbackTriggered = false;
    let webPreviewMediaRecoverCount = 0;
    let previewPendingUntil = 0;
    let syncInFlight = false;
    let pendingSyncRect = null;
    let lastSentRectKey = '';
    let previewRafId = null;

    function formatPreviewClock(seconds) {
        if (!Number.isFinite(seconds) || seconds < 0) return '0:00';
        const total = Math.floor(seconds);
        const h = Math.floor(total / 3600);
        const m = Math.floor((total % 3600) / 60);
        const s = total % 60;
        if (h > 0) {
            return `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
        }
        return `${m}:${String(s).padStart(2, '0')}`;
    }

    function updateWebPreviewHud() {
        if (!webPreviewVideo || !webPreviewSeek || !webPreviewTime) return;
        const dur = Number.isFinite(webPreviewVideo.duration) ? webPreviewVideo.duration : 0;
        const cur = Number.isFinite(webPreviewVideo.currentTime) ? webPreviewVideo.currentTime : 0;
        if (!webPreviewSeeking && dur > 0) {
            webPreviewSeek.value = String(Math.max(0, Math.min(1000, Math.round((cur / dur) * 1000))));
        }
        webPreviewTime.textContent = `${formatPreviewClock(cur)} / ${formatPreviewClock(dur)}`;
    }

    function playWebPreviewSynced() {
        if (!webPreviewVideo || !webPreviewVideoSrc) return;
        webPreviewVideo.play().catch(() => {});
        if (webPreviewAudio && webPreviewAudioSrc) {
            if (Number.isFinite(webPreviewVideo.currentTime)) {
                try {
                    if (Math.abs((webPreviewAudio.currentTime || 0) - webPreviewVideo.currentTime) > 0.15) {
                        webPreviewAudio.currentTime = webPreviewVideo.currentTime;
                    }
                } catch (_) {}
            }
            webPreviewAudio.play().catch(() => {});
        }
    }

    function pauseWebPreviewSynced() {
        if (webPreviewVideo) webPreviewVideo.pause();
        if (webPreviewAudio) webPreviewAudio.pause();
    }

    function seekWebPreviewTo(targetSeconds) {
        if (!webPreviewVideo || !Number.isFinite(webPreviewVideo.duration) || webPreviewVideo.duration <= 0) return;
        const clamped = Math.max(0, Math.min(webPreviewVideo.duration, targetSeconds));
        try {
            webPreviewVideo.currentTime = clamped;
        } catch (_) {}
        if (webPreviewAudio && webPreviewAudioSrc) {
            try {
                webPreviewAudio.currentTime = clamped;
            } catch (_) {}
        }
        updateWebPreviewHud();
    }

    function clearWebPreviewFallbackTimer() {
        if (webPreviewFallbackTimer !== null) {
            clearTimeout(webPreviewFallbackTimer);
            webPreviewFallbackTimer = null;
        }
    }

    function destroyWebPreviewHls() {
        clearWebPreviewFallbackTimer();
        if (webPreviewHls) {
            try {
                webPreviewHls.destroy();
            } catch (_) {}
            webPreviewHls = null;
        }
    }

    function stopWebPreviewLocal() {
        const hadMedia = Boolean(isWebPreviewActive || webPreviewVideoSrc || webPreviewAudioSrc || webPreviewHls);
        destroyWebPreviewHls();
        isWebPreviewActive = false;
        webPreviewKind = '';
        webPreviewVideoSrc = '';
        webPreviewAudioSrc = '';
        webPreviewSeeking = false;
        webPreviewAudioBuffering = false;
        if (webPreviewVideo) {
            webPreviewVideo.pause();
            if (webPreviewVideo.hasAttribute('src')) {
                webPreviewVideo.removeAttribute('src');
                webPreviewVideo.load();
            }
        }
        if (webPreviewAudio) {
            webPreviewAudio.pause();
            if (webPreviewAudio.hasAttribute('src')) {
                webPreviewAudio.removeAttribute('src');
                webPreviewAudio.load();
            }
        }
        if (webPreviewStage) {
            webPreviewStage.hidden = true;
            webPreviewStage.classList.remove('seeking');
        }
        if (webPreviewSeek) webPreviewSeek.value = '0';
        if (webPreviewTime) webPreviewTime.textContent = '0:00 / 0:00';
        if (hadMedia && btnPreviewMute) {
            btnPreviewMute.textContent = '🔇 Mute';
            btnPreviewMute.title = 'Mute / Unmute (M)';
        }
    }

    function triggerWebPreviewFallback(reason) {
        if (webPreviewFallbackTriggered || !isWebPreviewActive) return;
        if (webPreviewKind !== 'hls' && webPreviewKind !== 'direct') return;
        webPreviewFallbackTriggered = true;
        const rect = getThumbnailRect();
        stopWebPreviewLocal();
        previewPendingUntil = Date.now() + 4000;
        lastSentRectKey = '';
        ensurePreviewTrackingLoop();
        triggerAction('preview_fallback_native', { rect, reason: String(reason || 'unsupported format') });
    }

    function applyWebPreviewState(wp) {
        if (!wp || !wp.active || !wp.video_url) {
            stopWebPreviewLocal();
            return;
        }
        if (!webPreviewStage || !webPreviewVideo) return;
        const nextVideo = String(wp.video_url || '');
        const nextAudio = String(wp.audio_url || '');
        const nextKind = String(wp.kind || (nextAudio ? 'synced_av' : 'direct'));
        const nextGen = Number(wp.generation || 0);
        const isPausedState = Boolean(wp.paused);
        const isMutedState = Boolean(wp.muted);
        const isNewSession = (
            !isWebPreviewActive ||
            nextGen !== webPreviewGeneration ||
            nextKind !== webPreviewKind ||
            nextVideo !== webPreviewVideoSrc ||
            nextAudio !== webPreviewAudioSrc
        );

        isWebPreviewActive = true;
        previewPendingUntil = 0;
        webPreviewStage.hidden = false;

        if (isNewSession) {
            destroyWebPreviewHls();
            webPreviewGeneration = nextGen;
            webPreviewKind = nextKind;
            webPreviewVideoSrc = nextVideo;
            webPreviewAudioSrc = nextAudio;
            webPreviewSeeking = false;
            webPreviewAudioBuffering = false;
            webPreviewFallbackTriggered = false;
            webPreviewMediaRecoverCount = 0;

            if (webPreviewSeek) webPreviewSeek.value = '0';
            if (webPreviewTime) webPreviewTime.textContent = '0:00 / 0:00';

            if (nextKind === 'hls') {
                if (webPreviewAudio) {
                    webPreviewAudio.pause();
                    if (webPreviewAudio.hasAttribute('src')) {
                        webPreviewAudio.removeAttribute('src');
                        webPreviewAudio.load();
                    }
                }
                webPreviewVideo.pause();
                if (webPreviewVideo.hasAttribute('src')) {
                    webPreviewVideo.removeAttribute('src');
                    webPreviewVideo.load();
                }
                webPreviewVideo.muted = isMutedState;

                if (typeof window.Hls === 'function' && window.Hls.isSupported()) {
                    const hls = new window.Hls({
                        enableWorker: false,
                        lowLatencyMode: false,
                        startLevel: -1,
                        capLevelToPlayerSize: true,
                        maxBufferLength: 15,
                        maxMaxBufferLength: 30,
                        fragLoadingTimeOut: 12000,
                        manifestLoadingTimeOut: 12000,
                    });
                    webPreviewHls = hls;
                    hls.on(window.Hls.Events.MANIFEST_PARSED, () => {
                        if (webPreviewHls === hls && !isStreamPaused) {
                            webPreviewVideo.play().catch(() => {});
                        }
                    });
                    hls.on(window.Hls.Events.ERROR, (_ev, data) => {
                        if (webPreviewHls !== hls || !data || !data.fatal) return;
                        if (data.type === window.Hls.ErrorTypes.MEDIA_ERROR && webPreviewMediaRecoverCount < 1) {
                            webPreviewMediaRecoverCount += 1;
                            try {
                                hls.recoverMediaError();
                                return;
                            } catch (_) {}
                        }
                        triggerWebPreviewFallback(data.details || data.type || 'hls fatal');
                    });
                    hls.loadSource(nextVideo);
                    hls.attachMedia(webPreviewVideo);
                } else if (webPreviewVideo.canPlayType('application/vnd.apple.mpegurl')) {
                    webPreviewVideo.src = nextVideo;
                    webPreviewVideo.load();
                    if (!isPausedState) webPreviewVideo.play().catch(() => {});
                } else {
                    triggerWebPreviewFallback('hls unsupported');
                    return;
                }

                const capturedGen = nextGen;
                webPreviewFallbackTimer = setTimeout(() => {
                    if (
                        isWebPreviewActive &&
                        webPreviewGeneration === capturedGen &&
                        webPreviewVideo.readyState < 2 &&
                        webPreviewVideo.videoWidth === 0
                    ) {
                        triggerWebPreviewFallback('hls decode timeout');
                    }
                }, 10000);
            } else {
                webPreviewVideo.src = nextVideo;
                if (webPreviewAudio) {
                    if (nextAudio) {
                        webPreviewVideo.muted = true;
                        webPreviewAudio.src = nextAudio;
                        webPreviewAudio.muted = isMutedState;
                        webPreviewAudio.load();
                    } else {
                        webPreviewAudio.pause();
                        if (webPreviewAudio.hasAttribute('src')) {
                            webPreviewAudio.removeAttribute('src');
                            webPreviewAudio.load();
                        }
                        webPreviewVideo.muted = isMutedState;
                    }
                } else {
                    webPreviewVideo.muted = isMutedState;
                }
                webPreviewVideo.load();
                if (!isPausedState) {
                    playWebPreviewSynced();
                }
                if (nextKind === 'direct') {
                    const capturedGen = nextGen;
                    webPreviewFallbackTimer = setTimeout(() => {
                        if (
                            isWebPreviewActive &&
                            webPreviewGeneration === capturedGen &&
                            webPreviewVideo.readyState < 2 &&
                            webPreviewVideo.videoWidth === 0
                        ) {
                            triggerWebPreviewFallback('direct decode timeout');
                        }
                    }, 10000);
                }
            }
        } else {
            if (webPreviewAudio && webPreviewAudioSrc) {
                webPreviewVideo.muted = true;
                webPreviewAudio.muted = isMutedState;
            } else {
                webPreviewVideo.muted = isMutedState;
            }
            if (isPausedState && !webPreviewVideo.paused) {
                pauseWebPreviewSynced();
            } else if (!isPausedState && webPreviewVideo.paused && !webPreviewSeeking && !webPreviewAudioBuffering && !webPreviewVideo.ended) {
                playWebPreviewSynced();
            }
        }

        if (btnPreviewMute) {
            btnPreviewMute.textContent = isMutedState ? '🔊 Unmute' : '🔇 Mute';
            btnPreviewMute.title = isMutedState ? 'Unmute (M)' : 'Mute (M)';
        }
    }

    if (webPreviewStage) {
        webPreviewStage.addEventListener('click', (e) => {
            e.stopPropagation();
        });
    }
    if (webPreviewVideo) {
        webPreviewVideo.addEventListener('play', () => {
            if (webPreviewAudio && webPreviewAudioSrc && !webPreviewSeeking && !webPreviewAudioBuffering) {
                try {
                    if (Math.abs((webPreviewAudio.currentTime || 0) - webPreviewVideo.currentTime) > 0.15) {
                        webPreviewAudio.currentTime = webPreviewVideo.currentTime;
                    }
                } catch (_) {}
                webPreviewAudio.play().catch(() => {});
            }
        });
        webPreviewVideo.addEventListener('pause', () => {
            if (webPreviewAudio) webPreviewAudio.pause();
        });
        webPreviewVideo.addEventListener('waiting', () => {
            if (webPreviewAudio) webPreviewAudio.pause();
        });
        webPreviewVideo.addEventListener('loadeddata', () => {
            clearWebPreviewFallbackTimer();
        });
        webPreviewVideo.addEventListener('playing', () => {
            clearWebPreviewFallbackTimer();
            if (webPreviewAudio && webPreviewAudioSrc && !webPreviewVideo.paused && !webPreviewAudioBuffering) {
                try {
                    if (Math.abs((webPreviewAudio.currentTime || 0) - webPreviewVideo.currentTime) > 0.15) {
                        webPreviewAudio.currentTime = webPreviewVideo.currentTime;
                    }
                } catch (_) {}
                webPreviewAudio.play().catch(() => {});
            }
        });
        webPreviewVideo.addEventListener('error', () => {
            if (isWebPreviewActive && (webPreviewKind === 'direct' || (webPreviewKind === 'hls' && !webPreviewHls))) {
                const code = webPreviewVideo.error ? webPreviewVideo.error.code : 'unknown';
                triggerWebPreviewFallback(`html5 media error ${code}`);
            }
        });
        webPreviewVideo.addEventListener('seeked', () => {
            if (webPreviewAudio && webPreviewAudioSrc && !webPreviewSeeking) {
                try {
                    webPreviewAudio.currentTime = webPreviewVideo.currentTime;
                } catch (_) {}
                if (!webPreviewVideo.paused && !webPreviewAudioBuffering) {
                    webPreviewAudio.play().catch(() => {});
                }
            }
        });
        webPreviewVideo.addEventListener('loadedmetadata', updateWebPreviewHud);
        webPreviewVideo.addEventListener('timeupdate', () => {
            updateWebPreviewHud();
            if (
                webPreviewAudio &&
                webPreviewAudioSrc &&
                !webPreviewVideo.paused &&
                !webPreviewSeeking &&
                !webPreviewAudioBuffering
            ) {
                if (webPreviewAudio.paused && webPreviewAudio.readyState >= 2) {
                    try {
                        if (Math.abs((webPreviewAudio.currentTime || 0) - webPreviewVideo.currentTime) > 0.15) {
                            webPreviewAudio.currentTime = webPreviewVideo.currentTime;
                        }
                    } catch (_) {}
                    webPreviewAudio.play().catch(() => {});
                } else if (!webPreviewAudio.paused && Number.isFinite(webPreviewAudio.currentTime)) {
                    const drift = Math.abs(webPreviewAudio.currentTime - webPreviewVideo.currentTime);
                    if (drift > 0.25) {
                        try {
                            webPreviewAudio.currentTime = webPreviewVideo.currentTime;
                        } catch (_) {}
                    }
                }
            }
        });
        webPreviewVideo.addEventListener('ended', () => {
            if (webPreviewAudio) webPreviewAudio.pause();
        });
    }
    if (webPreviewAudio) {
        webPreviewAudio.addEventListener('waiting', () => {
            if (isWebPreviewActive && !isStreamPaused && webPreviewVideo && !webPreviewVideo.paused) {
                webPreviewAudioBuffering = true;
                webPreviewVideo.pause();
            }
        });
        const resumeAfterAudioReady = () => {
            if (webPreviewAudioBuffering) {
                webPreviewAudioBuffering = false;
                if (isWebPreviewActive && !isStreamPaused && !webPreviewSeeking) {
                    playWebPreviewSynced();
                }
                return;
            }
            if (
                isWebPreviewActive &&
                !isStreamPaused &&
                !webPreviewSeeking &&
                webPreviewVideo &&
                !webPreviewVideo.paused &&
                webPreviewVideo.readyState >= 2 &&
                webPreviewAudio.paused
            ) {
                try {
                    if (Math.abs((webPreviewAudio.currentTime || 0) - webPreviewVideo.currentTime) > 0.15) {
                        webPreviewAudio.currentTime = webPreviewVideo.currentTime;
                    }
                } catch (_) {}
                webPreviewAudio.play().catch(() => {});
            }
        };
        webPreviewAudio.addEventListener('canplay', resumeAfterAudioReady);
        webPreviewAudio.addEventListener('seeked', resumeAfterAudioReady);
        webPreviewAudio.addEventListener('playing', resumeAfterAudioReady);
    }
    if (webPreviewSeek) {
        webPreviewSeek.addEventListener('click', (e) => e.stopPropagation());
        webPreviewSeek.addEventListener('mousedown', (e) => e.stopPropagation());
        webPreviewSeek.addEventListener('input', (e) => {
            e.stopPropagation();
            webPreviewSeeking = true;
            if (webPreviewStage) webPreviewStage.classList.add('seeking');
            const dur = Number.isFinite(webPreviewVideo?.duration) ? webPreviewVideo.duration : 0;
            if (dur > 0 && webPreviewTime) {
                const target = (Number(webPreviewSeek.value) / 1000) * dur;
                webPreviewTime.textContent = `${formatPreviewClock(target)} / ${formatPreviewClock(dur)}`;
            }
        });
        webPreviewSeek.addEventListener('change', (e) => {
            e.stopPropagation();
            const dur = Number.isFinite(webPreviewVideo?.duration) ? webPreviewVideo.duration : 0;
            if (dur > 0) {
                seekWebPreviewTo((Number(webPreviewSeek.value) / 1000) * dur);
            }
            webPreviewSeeking = false;
            if (webPreviewStage) webPreviewStage.classList.remove('seeking');
            if (isWebPreviewActive && !isStreamPaused) {
                playWebPreviewSynced();
            }
        });
    }

    function isPreviewTrackingNeeded() {
        if (isWebPreviewActive) return false;
        return (
            isStreamPlaying ||
            isPreviewAttached ||
            isPreviewStarting ||
            Date.now() < previewPendingUntil
        );
    }

    async function flushPreviewRectSync() {
        if (syncInFlight || !pendingSyncRect) return;
        if (!window.pywebview || !window.pywebview.api) return;
        const rectToSend = pendingSyncRect;
        pendingSyncRect = null;
        const rectKey = `${rectToSend.x},${rectToSend.y},${rectToSend.width},${rectToSend.height},${rectToSend.hidden ? 1 : 0}`;
        if (rectKey === lastSentRectKey) {
            if (pendingSyncRect) flushPreviewRectSync();
            return;
        }
        lastSentRectKey = rectKey;
        syncInFlight = true;
        try {
            if (typeof window.pywebview.api.sync_preview_rect === 'function') {
                await window.pywebview.api.sync_preview_rect(rectToSend);
            } else {
                await window.pywebview.api.action('sync_preview_rect', { rect: rectToSend });
            }
        } catch (err) {
            console.debug('Preview rect sync error:', err);
        } finally {
            syncInFlight = false;
            if (pendingSyncRect) {
                flushPreviewRectSync();
            }
        }
    }

    function syncPreviewRectNow(force = false) {
        if (!isPreviewTrackingNeeded()) return;
        const r = getThumbnailRect();
        if (!r) return;
        if (force === true) {
            lastSentRectKey = '';
        }
        pendingSyncRect = r;
        flushPreviewRectSync();
    }

    function ensurePreviewTrackingLoop() {
        if (!isPreviewTrackingNeeded()) {
            if (previewRafId !== null) {
                cancelAnimationFrame(previewRafId);
                previewRafId = null;
            }
            return;
        }
        if (previewRafId !== null) return;
        const step = () => {
            if (!isPreviewTrackingNeeded()) {
                previewRafId = null;
                return;
            }
            syncPreviewRectNow(false);
            previewRafId = requestAnimationFrame(step);
        };
        previewRafId = requestAnimationFrame(step);
    }

    function startLivePreview() {
        const r = getThumbnailRect();
        if (!isStreamPlaying) {
            previewPendingUntil = Date.now() + 3000;
            lastSentRectKey = '';
            ensurePreviewTrackingLoop();
        }
        triggerAction('toggle_live_preview', { rect: r });
    }

    if (btnPreviewPlay) {
        btnPreviewPlay.addEventListener('click', (e) => {
            e.stopPropagation();
            startLivePreview();
        });
    }
    if (btnPreviewPause) {
        btnPreviewPause.addEventListener('click', (e) => {
            e.stopPropagation();
            triggerAction('preview_pause');
        });
    }
    if (btnPreviewMute) {
        btnPreviewMute.addEventListener('click', (e) => {
            e.stopPropagation();
            triggerAction('preview_mute');
        });
    }
    if (btnPreviewClose) {
        btnPreviewClose.addEventListener('click', (e) => {
            e.stopPropagation();
            previewPendingUntil = 0;
            if (isWebPreviewActive) {
                stopWebPreviewLocal();
            }
            triggerAction('close_preview');
        });
    }
    if (thumbContainer) {
        thumbContainer.addEventListener('click', () => {
            if (!isStreamPlaying) {
                startLivePreview();
            }
        });
    }

    window.addEventListener('resize', () => syncPreviewRectNow(true));
    window.addEventListener('scroll', () => syncPreviewRectNow(false), { capture: true, passive: true });
    if (window.ResizeObserver && thumbContainer) {
        new ResizeObserver(() => syncPreviewRectNow(false)).observe(thumbContainer);
    }

    // Keyboard shortcuts: Space (pause/resume or play), M (mute/unmute), Escape (close preview)
    document.addEventListener('keydown', (e) => {
        const tag = (e.target.tagName || '').toLowerCase();
        if (tag === 'input' || tag === 'select' || tag === 'textarea') {
            return;
        }

        if (e.code === 'Space' || e.key === ' ') {
            e.preventDefault();
            if (isStreamPlaying) {
                triggerAction('preview_pause');
            } else {
                startLivePreview();
            }
        } else if (e.key === 'm' || e.key === 'M' || e.code === 'KeyM') {
            if (isStreamPlaying) {
                e.preventDefault();
                triggerAction('preview_mute');
            }
        } else if (e.key === 'Escape' || e.code === 'Escape') {
            if (isStreamPlaying) {
                e.preventDefault();
                if (isWebPreviewActive) {
                    stopWebPreviewLocal();
                }
                triggerAction('close_preview');
            }
        } else if (isWebPreviewActive && (e.key === 'ArrowRight' || e.code === 'ArrowRight')) {
            e.preventDefault();
            seekWebPreviewTo((webPreviewVideo?.currentTime || 0) + 5);
        } else if (isWebPreviewActive && (e.key === 'ArrowLeft' || e.code === 'ArrowLeft')) {
            e.preventDefault();
            seekWebPreviewTo((webPreviewVideo?.currentTime || 0) - 5);
        }
    });

    // Poll State from Python
    async function pollState() {
        if (!window.pywebview || !window.pywebview.api) {
            setTimeout(pollState, 300);
            return;
        }

        try {
            const state = await window.pywebview.api.get_state();
            if (state) {
                applyState(state);
            }
        } catch (err) {
            console.debug('Polling error:', err);
        } finally {
            setTimeout(pollState, 350);
        }
    }

    let lastLogContent = '';

    function applyState(state) {
        if (state.focus_seq !== undefined) {
            const seq = Number(state.focus_seq || 0);
            if (lastFocusSeq === null) {
                lastFocusSeq = seq;
            } else if (seq > lastFocusSeq) {
                lastFocusSeq = seq;
                if (window.pywebview && window.pywebview.api && typeof window.pywebview.api.focus_window === 'function') {
                    try {
                        Promise.resolve(window.pywebview.api.focus_window()).catch(() => {});
                    } catch (_) {}
                }
            }
        }

        if (state.dependency_prompt && state.dependency_prompt.id !== lastDependencyPromptId) {
            const prompt = state.dependency_prompt;
            lastDependencyPromptId = prompt.id;
            openDependencyPrompt(prompt);
        }

        // Sync URL and text inputs only if user is not currently typing in them
        if (!isUserTyping) {
            if (state.url !== undefined && document.activeElement !== urlInput) {
                urlInput.value = state.url;
            }
            if (state.referer !== undefined && document.activeElement !== refererInput) {
                refererInput.value = state.referer;
            }
            if (state.folder !== undefined && document.activeElement !== folderInput) {
                folderInput.value = state.folder;
            }
            if (state.filename !== undefined && document.activeElement !== filenameInput) {
                filenameInput.value = state.filename;
            }
            if (maxDlLimitInput && state.max_download_limit !== undefined && document.activeElement !== maxDlLimitInput) {
                maxDlLimitInput.value = state.max_download_limit;
            }
            if (maxUlLimitInput && state.max_upload_limit !== undefined && document.activeElement !== maxUlLimitInput) {
                maxUlLimitInput.value = state.max_upload_limit;
            }
            if (state.use_referer !== undefined && document.activeElement !== useReferer) {
                useReferer.checked = Boolean(state.use_referer);
                refererInput.disabled = !useReferer.checked;
            }
            if (state.use_browser_cookies !== undefined && document.activeElement !== useBrowserCookies) {
                useBrowserCookies.checked = Boolean(state.use_browser_cookies);
            }
            if (state.browser_cookies !== undefined && document.activeElement !== browserCookiesSelect) {
                const bcVal = String(state.browser_cookies || 'chrome').toLowerCase();
                browserCookiesSelect.value = bcVal;
                if (browserCookiesSelect.selectedIndex === -1 && browserCookiesSelect.options.length > 0) {
                    browserCookiesSelect.selectedIndex = 0;
                }
            }
            if (state.use_cookie_file !== undefined && document.activeElement !== useCookieFile) {
                useCookieFile.checked = Boolean(state.use_cookie_file);
                cookieFileInput.disabled = !useCookieFile.checked;
                browseCookieBtn.disabled = !useCookieFile.checked;
            }
            if (state.cookie_file !== undefined && document.activeElement !== cookieFileInput) {
                cookieFileInput.value = state.cookie_file;
            }
            if (state.custom_headers !== undefined && document.activeElement !== customHeadersInput) {
                customHeadersInput.value = state.custom_headers;
            }
            if (state.normal_subs !== undefined && document.activeElement !== normalSubs) {
                normalSubs.checked = Boolean(state.normal_subs);
            }
            if (state.auto_subs !== undefined && document.activeElement !== autoSubs) {
                autoSubs.checked = Boolean(state.auto_subs);
            }
            if (state.embed_subs !== undefined && document.activeElement !== embedSubs) {
                embedSubs.checked = Boolean(state.embed_subs);
            }
        }

        // Stats
        if (state.speed) statSpeed.textContent = state.speed.replace(/^Speed:\s*/i, '');
        if (state.size) statSize.textContent = state.size.replace(/^Size:\s*/i, '');
        if (state.eta) statEta.textContent = state.eta.replace(/^ETA:\s*/i, '');
        if (statP2p) {
            const p2pText = String(state.p2p_stats || '').trim();
            statP2p.textContent = p2pText;
            statP2p.hidden = !p2pText;
        }
        if (state.avg_speed) statAvg.textContent = state.avg_speed.replace(/^Overall avg:\s*/i, '');
        if (state.total_time) statTime.textContent = state.total_time.replace(/^(?:Total time:\s*|Elapsed:\s*)+/i, '');

        // Progress
        if (typeof state.progress === 'number') {
            const pct = Math.max(0, Math.min(100, Math.round(state.progress * 100)));
            progressFill.style.width = pct + '%';
        }

        // Action button states
        if (state.cancel_enabled !== undefined) btnCancel.disabled = !state.cancel_enabled;
        if (state.analyze_enabled !== undefined) btnAnalyze.disabled = !state.analyze_enabled;
        if (state.download_enabled !== undefined) btnDownload.disabled = !state.download_enabled;
        if (state.pause_enabled !== undefined) btnPauseDownload.disabled = !state.pause_enabled;
        if (state.download_paused !== undefined) {
            btnPauseDownload.dataset.paused = String(Boolean(state.download_paused));
            btnPauseDownload.textContent = state.download_paused ? 'Resume' : 'Pause';
        }

        // Subtitles card contextual visibility
        if (subtitlesCard && state.subtitles_visible !== undefined) {
            const wasSubHidden = subtitlesCard.hidden;
            subtitlesCard.hidden = !state.subtitles_visible;
            if (wasSubHidden !== subtitlesCard.hidden && isStreamPlaying) {
                syncPreviewRectNow();
            }
        }

        // Verify File and Open File / Open File Location buttons
        if (verifyFileContainer && btnVerifyFile) {
            const showVerify = Boolean(state.verify_file_visible);
            const showOpenLocation = Boolean(state.open_location_visible);
            const showOpenFile = Boolean(state.open_file_visible);
            if (showVerify || showOpenLocation || showOpenFile) {
                verifyFileContainer.classList.add('visible');
                btnVerifyFile.hidden = !showVerify;
                if (showVerify) {
                    if (state.verify_file_text) {
                        btnVerifyFile.textContent = state.verify_file_text;
                    }
                    if (state.verify_file_enabled !== undefined) {
                        btnVerifyFile.disabled = !state.verify_file_enabled;
                    }
                }
                if (btnOpenLocation) {
                    btnOpenLocation.hidden = !showOpenLocation;
                }
                if (btnOpenFile) {
                    btnOpenFile.hidden = !showOpenFile;
                }
            } else {
                verifyFileContainer.classList.remove('visible');
                btnVerifyFile.hidden = false;
                if (btnOpenLocation) btnOpenLocation.hidden = true;
                if (btnOpenFile) btnOpenFile.hidden = true;
            }
        }

        if (state.queue_count !== undefined) {
            btnQueue.textContent = `Download Queue (${state.queue_count})`;
        }
        renderDirectConnections(state.direct_connections);
        renderQueue(state.queue_items, state);
        renderHistory(state.history_items);
        renderPlaylist(state.playlist);
        if (!mergeModal.hidden) renderMergeState(state.merge_state);
        renderDependencyProgress(state.dependency_progress);
        if (state.active_view && state.active_view !== lastBackendView) {
            lastBackendView = state.active_view;
            showManagerView(state.active_view);
        }
        document.querySelectorAll('.manager-row-progress span[data-use-global-progress="true"]').forEach(fill => {
            const pct = Math.max(0, Math.min(100, Math.round((state.progress || 0) * 100)));
            fill.style.width = `${pct}%`;
        });

        // Status bar
        if (state.status) {
            statusBadge.textContent = state.status;
            if (state.status_color) {
                statusBadge.style.color = state.status_color;
            }
        }

        if (state.update_label) {
            depBadge.textContent = state.update_label;
            const lowLabel = String(state.update_label).toLowerCase();
            const isErr = lowLabel.includes('failed') || lowLabel.includes('unavailable') || lowLabel.includes('missing') || lowLabel.includes('error');
            depBadge.classList.toggle('dep-badge-error', isErr);
        }

        // Info card
        if (state.info_visible) {
            infoCard.classList.add('open');
            if (state.info_title) infoTitle.textContent = state.info_title;
            if (state.info_duration) infoDuration.textContent = state.info_duration;
            if (state.info_resolution) infoResolution.textContent = state.info_resolution;
            if (state.info_size) infoSize.textContent = state.info_size;
            if (state.info_format) infoFormat.textContent = state.info_format;

            if (state.thumbnail) {
                if (infoThumbImg && infoThumbImg.src !== state.thumbnail) {
                    infoThumbImg.src = state.thumbnail;
                }
                if (infoThumbImg) infoThumbImg.classList.add('visible');
                if (infoThumbPlaceholder) infoThumbPlaceholder.style.display = 'none';
            } else {
                if (infoThumbImg) {
                    infoThumbImg.classList.remove('visible');
                    infoThumbImg.src = '';
                }
                if (infoThumbPlaceholder) {
                    infoThumbPlaceholder.textContent = state.thumbnail_text || 'No Preview Available';
                    infoThumbPlaceholder.style.display = 'block';
                }
            }

            if (Array.isArray(state.video_formats)) {
                syncDropdown(videoFormatSelect, state.video_formats, state.selected_video_format);
            }
            if (Array.isArray(state.audio_formats)) {
                syncDropdown(audioFormatSelect, state.audio_formats, state.selected_audio_format);
            }

            if (state.video_formats_enabled !== undefined) {
                videoFormatSelect.disabled = !state.video_formats_enabled;
            }
            if (state.audio_formats_enabled !== undefined) {
                audioFormatSelect.disabled = !state.audio_formats_enabled;
            }
            if (state.download_video_enabled !== undefined) {
                btnDownloadVideo.disabled = !state.download_video_enabled;
            }
            if (state.download_audio_enabled !== undefined) {
                btnDownloadAudio.disabled = !state.download_audio_enabled;
            }

            const wasPlayingOrAttached = isStreamPlaying || isPreviewAttached;
            applyWebPreviewState(state.web_preview);
            isStreamPlaying = Boolean(state.preview_active);
            isPreviewAttached = Boolean(state.preview_attached);
            isPreviewStarting = Boolean(state.preview_starting);
            isStreamPaused = Boolean(state.preview_paused);
            if (isStreamPlaying || isPreviewAttached || isPreviewStarting) {
                previewPendingUntil = 0;
            }
            if (thumbContainer) {
                thumbContainer.classList.toggle('playing', isStreamPlaying);
            }
            if (previewCol) {
                previewCol.classList.toggle('playing', isStreamPlaying);
            }
            if (btnPreviewPause) {
                btnPreviewPause.textContent = isStreamPaused ? '▶ Resume' : '⏸ Pause';
                btnPreviewPause.title = isStreamPaused ? 'Resume (Space)' : 'Pause (Space)';
            }
            ensurePreviewTrackingLoop();
            if (!isWebPreviewActive) {
                if ((isStreamPlaying || isPreviewAttached) && !wasPlayingOrAttached) {
                    syncPreviewRectNow(true);
                } else {
                    syncPreviewRectNow(false);
                }
            }
        } else {
            infoCard.classList.remove('open');
            stopWebPreviewLocal();
            if (infoThumbImg) {
                infoThumbImg.classList.remove('visible');
                infoThumbImg.src = '';
            }
            if (infoThumbPlaceholder) {
                infoThumbPlaceholder.textContent = state.thumbnail_text || 'No Preview Available';
                infoThumbPlaceholder.style.display = 'block';
            }
            isStreamPlaying = false;
            isPreviewAttached = false;
            isPreviewStarting = false;
            previewPendingUntil = 0;
            isStreamPaused = false;
            lastSentRectKey = '';
            ensurePreviewTrackingLoop();
            if (thumbContainer) {
                thumbContainer.classList.remove('playing');
            }
            if (previewCol) {
                previewCol.classList.remove('playing');
            }
        }

        // Subtitle languages dropdown
        if (Array.isArray(state.language_options) && state.language_options.length > 0) {
            syncDropdown(subLangSelect, state.language_options, state.selected_language);
        }

        // Logs
        if (state.logs !== undefined && state.logs !== lastLogContent) {
            lastLogContent = state.logs;
            logBox.textContent = state.logs;
            logBox.scrollTop = logBox.scrollHeight;
        }
    }

    function syncDropdown(selectElem, items, selectedValue) {
        const currentVals = Array.from(selectElem.options).map(o => o.value);
        const newVals = items.map(i => typeof i === 'object' ? i.value : i);
        const optionsChanged = JSON.stringify(currentVals) !== JSON.stringify(newVals);
        if (optionsChanged) {
            selectElem.innerHTML = '';
            items.forEach(item => {
                const opt = document.createElement('option');
                if (typeof item === 'object') {
                    opt.value = item.value;
                    opt.textContent = item.label || item.value;
                } else {
                    opt.value = item;
                    opt.textContent = item;
                }
                selectElem.appendChild(opt);
            });
        }
        const targetValue = (selectedValue && newVals.includes(selectedValue))
            ? selectedValue
            : (newVals.includes(selectElem.value) ? selectElem.value : (newVals[0] || ''));
        if (targetValue && selectElem.value !== targetValue && (optionsChanged || document.activeElement !== selectElem || selectElem.selectedIndex === -1)) {
            selectElem.value = targetValue;
        }
        if (selectElem.selectedIndex === -1 && selectElem.options.length > 0) {
            selectElem.selectedIndex = 0;
        }
        if (selectElem === subLangSelect) syncLanguagePicker();
    }

    function syncLanguagePicker() {
        const selectedOption = subLangSelect.options[subLangSelect.selectedIndex];
        languagePickerLabel.textContent = selectedOption?.textContent || 'Choose subtitle type';
        const snapshot = JSON.stringify(Array.from(subLangSelect.options).map(option => [option.value, option.textContent]));
        if (languagePickerMenu.dataset.snapshot === snapshot) {
            languagePickerMenu.querySelectorAll('.language-option').forEach(button => {
                button.setAttribute('aria-selected', String(button.dataset.value === subLangSelect.value));
            });
            return;
        }
        languagePickerMenu.dataset.snapshot = snapshot;
        languagePickerMenu.replaceChildren();
        Array.from(subLangSelect.options).forEach(option => {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'language-option';
            button.setAttribute('role', 'option');
            button.setAttribute('aria-selected', String(option.value === subLangSelect.value));
            button.dataset.value = option.value;
            button.textContent = option.textContent;
            button.addEventListener('click', () => {
                subLangSelect.value = option.value;
                subLangSelect.dispatchEvent(new Event('change', { bubbles: true }));
                languagePickerMenu.hidden = true;
                languagePickerButton.setAttribute('aria-expanded', 'false');
            });
            languagePickerMenu.append(button);
        });
    }

    // Start polling once pywebview is ready
    window.addEventListener('pywebviewready', () => {
        pollState();
    });

    // Fallback polling if event fired before listener
    setTimeout(pollState, 500);
});
