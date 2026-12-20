<div align="center">

# Video Downloader & Browser Media Extractor

**Windows desktop media downloader (`pywebview` + local authenticated bridge) paired with the companion Manifest V3 Chromium extension (`Browser-Media-Extractor2` v2.9).**

**برنامج تحميل وسائط لسطح المكتب على ويندوز مقترن بإضافة المتصفح المرافقة لالتقاط الروابط والترجمات والتدفقات وإرسالها مباشرة إلى البرنامج.**

[![CI](https://github.com/mohammedjaferalshouha/video-downloader/actions/workflows/ci.yml/badge.svg)](https://github.com/mohammedjaferalshouha/video-downloader/actions/workflows/ci.yml)
[![Release](https://github.com/mohammedjaferalshouha/video-downloader/actions/workflows/release.yml/badge.svg)](https://github.com/mohammedjaferalshouha/video-downloader/actions/workflows/release.yml)
[![Latest Release](https://img.shields.io/github/v/release/mohammedjaferalshouha/video-downloader)](https://github.com/mohammedjaferalshouha/video-downloader/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Platform: Windows 64-bit](https://img.shields.io/badge/Platform-Windows%2064--bit-0078D6)

[English](#english) • [العربية](#العربية)

</div>

> **Important / مهم:** The desktop application (`VideoDownloader.exe`) and the browser extension (`Browser-Media-Extractor2`) are **two separate components** that work together. Chrome, Edge, and Brave do not allow a desktop `.exe` to silently install an unpacked browser extension, so **you must install `Browser-Media-Extractor2` separately** from the release ZIP or the repository folder.
>
> **البرنامج التنفيذي وإضافة المتصفح مكوّنان منفصلان يعملان معاً.** المتصفحات لا تسمح للملف التنفيذي بتثبيت الإضافة تلقائياً، لذلك **يجب تثبيت إضافة المتصفح يدوياً** بعد تنزيل البرنامج.

---

## English

### Table of Contents

- [Architecture Overview](#architecture-overview)
- [Part 1 — Desktop Application](#part-1--desktop-application)
- [Part 2 — Companion Browser Extension (`Browser-Media-Extractor2` v2.9)](#part-2--companion-browser-extension-browser-media-extractor2-v29)
  - [What the Extension Does](#what-the-extension-does)
  - [What It Detects vs. What It Filters Out](#what-it-detects-vs-what-it-filters-out)
  - [What the Extension Outputs and Sends](#what-the-extension-outputs-and-sends)
  - [Popup Interface & Floating Video Overlay](#popup-interface--floating-video-overlay)
  - [Permissions & Privacy Boundaries](#permissions--privacy-boundaries)
- [Complete Installation Guide](#complete-installation-guide)
  - [Step 1 — Install the Desktop App](#step-1--install-the-desktop-app)
  - [Step 2 — Install the Browser Extension (Required for Browser Capture)](#step-2--install-the-browser-extension-required-for-browser-capture)
  - [Step 3 — Verify Connection](#step-3--verify-connection)
- [Updating Both Components](#updating-both-components)
- [Building from Source & Running Tests](#building-from-source--running-tests)
- [Data Paths & Project Structure](#data-paths--project-structure)
- [Troubleshooting](#troubleshooting)
- [Code Signing, Security & License](#code-signing-security--license)

---

### Architecture Overview

```text
Chromium Browser (Chrome / Edge / Brave)
  └─ Browser-Media-Extractor2 (v2.9, Manifest V3)
       ├─ manifest_observer.js   (passive MAIN-world HLS/DASH reader)
       ├─ background.js          (network capture, filtering, session store, auto-intercept)
       ├─ content.js / overlay.js (draggable video bubble, capsule tabs, stream capture, DL modal)
       └─ popup.html / popup.js  (toolbar UI, SRT export, diagnostics, toggles)
              │
              │  Authenticated HTTP on 127.0.0.1:8765–8775
              │  Headers: X-Browser-Media-Extractor: 1 + X-Bridge-Token: <per-process token>
              ▼
Windows Desktop App (VideoDownloader.exe or Start Video Downloader.bat)
  ├─ run_gui.py                  (pywebview / EdgeChromium WebView2 UI host)
  └─ main.py / app_controller.py (headless backend engine + bridge_server.py)
       ├─ engine_modules/        (analysis, downloader, queue/history, preview, recovery, merge)
       ├─ download_runtime/      (range transfers, aria2c integration, recovery, tuning)
       └─ On-demand external tools: yt-dlp.exe, ffmpeg.exe, ffplay.exe, ffprobe.exe, aria2c.exe
```

---

### Part 1 — Desktop Application

The desktop app runs a modern `pywebview` (EdgeChromium WebView2) interface connected to a dedicated headless backend process over a local authenticated bridge.

#### Supported Sources & Protocols

- **Streaming manifests:** HLS (`.m3u8` master and variant playlists) and DASH (`.mpd`).
- **Direct media & files:** HTTP/HTTPS video, audio, and general file downloads with range-based multi-connection acceleration.
- **Playlists:** Fetches playlist entries and lets you select items, choose **Video · Best quality** or **Audio only**, optionally **Number titles**, and either **Add to Queue** or **Start Downloading**.
- **Subtitles:** Detects normal and AI-generated subtitle tracks, filters by language, supports embedding into video, and includes a direct `.srt` / `.vtt` URL download panel.
- **BitTorrent & Magnet links:** Supports pasting Magnet links or picking a local `.torrent` file (uses optional `aria2c.exe` when installed, with P2P stats shown in the status bar).

#### Core Desktop Features & Controls

- **Request Context & Authentication:** Optional `Referer`, **Use Browser Cookies** (`chrome`, `firefox`, `edge`, `opera`, `brave`, `vivaldi`, `chromium`), **Use Cookie File** (`.txt`), and **Extra Headers** (`Header1: Value1 | Header2: Value2`).
- **Adaptive Download Engine:** Range-based direct transfers, adaptive connection scaling, **Parallel Connections Live Breakdown** panel, pause/resume (`Pause` / `Resume`), cancel, and recovery logic for fragmented streams.
- **Speed Controls & Telemetry:** Real-time **Speed**, **Size**, **ETA**, **Overall avg**, **Total time**, P2P stats (for torrents/magnets), plus live **DL Limit** and **UL Limit** fields (empty or `0` for unlimited; supports units such as `500K`, `5M`, `100K`, `1M`).
- **Format Selection & Live Preview:** Displays video thumbnail, title, duration, resolution, approximate size, and format. Separate **Video Formats** and **Audio Formats** selectors with individual **Download Video** / **Download Audio** buttons. Embedded live preview player supports seek, play/pause (`Space`), mute (`M`), and close (`Esc`).
- **Queue & History Manager:** Dedicated manager view with **Queue** (`Start / Resume`, `Pause Queue`, `Clear Waiting`) and persistent **History** of completed downloads.
- **Built-in Media Merge Tool (`Merge files`):** Cancellable modal supporting:
  - **Video + audio** merge into one output file.
  - **Video + audio + subtitles** with **Soft subtitle** (selectable in player) or **Hard burn** (burned into the picture).
- **Post-Download Actions & Verification:** **Open File**, **Open File Location**, and **Verify File** (`ffprobe` / `ffmpeg`).
- **Logs & Redacted Diagnostics:** Live download log with **Save Log**, **Save Technical Log** (redacts URLs' query strings, long opaque signatures, cookies, authorization headers, and tokens), and **Clear All**.
- **Dependency & Update Management:** Prompts for explicit user confirmation before downloading external tools (`yt-dlp.exe`, `ffmpeg.exe`, `ffplay.exe`, `ffprobe.exe`, optional `aria2c.exe`). Includes an **Update** button to check and update standalone `yt-dlp.exe`.

---

### Part 2 — Companion Browser Extension (`Browser-Media-Extractor2` v2.9)

#### What the Extension Does

The extension runs alongside the desktop app inside Chrome, Edge, Brave, or other Chromium browsers (Manifest V3). It passively detects media streams, direct files, playlists, and subtitles on the page you are browsing, preserves the request context (`Referer`, headers, cookies on demand), and sends your chosen item directly to the desktop app or its queue — or saves converted subtitles and non-DRM live recordings locally.

It consists of four cooperating scripts:

| File | Role |
| --- | --- |
| `manifest_observer.js` | Runs passively at `document_start` in the page's `MAIN` world (all frames) to read HLS (`#EXTM3U`) and DASH (`<MPD`) manifests already fetched by the player without altering requests, headers, or responses. |
| `background.js` | Manifest V3 service worker capturing network media via `webRequest` and `webNavigation`, filtering noise/segments, managing session storage, intercepting downloads when enabled, and probing the desktop bridge (`127.0.0.1:8765–8775`). |
| `content.js` & `overlay.js` | Renders a closed Shadow DOM draggable floating video bubble, expandable category capsule, subtitle language filter/converter, non-DRM live stream capture (`MediaRecorder`), and in-page **Direct Download Manager** modal. |
| `popup.html` & `popup.js` | Toolbar popup showing categorized links for the active tab, bridge connection check, diagnostic log export/clear, and toggles for **Floating Video Overlay** and **Auto-Intercept Downloads**. |

#### What It Detects vs. What It Filters Out

- **Detects & classifies:**
  - **Master Playlists** (HLS `#EXT-X-STREAM-INF` / `#EXT-X-I-FRAME-STREAM-INF` and DASH `<MPD>`), extracting variant resolutions (`2160p`, `1440p`, `1080p`, `720p`, `480p`, `360p`, etc.) and separating **Video + Audio**, **Video Only**, and **Audio Only** tracks.
  - **Direct Video & Audio files** (e.g., `mp4`, `mkv`, `webm`, `mov`, `avi`, `m4v`, `flv`, `mp3`, `m4a`, `aac`, `flac`, `ogg`, `opus`, `wav`, etc.).
  - **Subtitles** (`srt`, `vtt`, `webvtt`, `ass`, `ssa`, `ttml`, `dfxp`, `smi`, `lrc`), including `#EXT-X-MEDIA:TYPE=SUBTITLES` tracks and disguised manifest/subtitle extensions (such as `.m3u8.png` or `.vtt.jpg`).
  - **Active subtitle track** detection marked as `(detected)` in the UI.
  - **General downloadable files** when **Auto-Intercept Downloads** is enabled (installers, archives, documents, disk images, `.torrent`, etc.).
- **Automatically filters out noise:**
  - Individual media segments (`.ts`, `.m4s`, `.m4f`, `.cmfa`, `.cmfv`, `.m2ts`, `init`/`chunk` fragments, byte-range requests, disguised segments).
  - Thumbnail, storyboard, sprite, and seek-preview `.vtt` / `.m3u8` files.
  - Known analytics, ad-banner, and telemetry domains/endpoints.
  - Non-media wiki HTML pages.

#### What the Extension Outputs and Sends

| Output Type | Destination | Exact Details |
| --- | --- | --- |
| **Authenticated Media Context JSON (`contextVersion: 2`)** | Desktop app bridge (`POST http://127.0.0.1:<port>/capture` or `/queue`) | Sends `kind` (`media`, `page`, or `playlist`), `media` (`url`, `referer`, `headers`, `contentType`, `mediaType`, `quality`, `source`), and `page` (`url`, `metadata`). |
| **Direct Download Handoff** | Desktop app bridge (via in-page **Direct Download Manager** modal) | Sends the intercepted download URL, `referer`, file name, save folder, duplicate check, and transfer mode info (`Multi-Connection Supported`, `Single Stream`, or `P2P BitTorrent / Magnet`). |
| **Converted Subtitle File (`.srt`)** | Browser Downloads folder | Popup converts WebVTT, ASS/SSA, and TTML/XML subtitles into `.srt` locally. Supports one-click **Save as SRT** and inline **Rename & Save as SRT** (forced `.srt` extension). |
| **Recorded Live Stream (`.webm`)** | Browser Downloads folder | In the **Stream Capture** tab, records non-DRM active `<video>` players (live, Blob/MSE, or WebRTC) using `captureStream()` / `MediaRecorder` (`video/webm;codecs=vp9,opus`, fallback `video/webm`) and saves `captured_stream_<timestamp>.webm`. Displays a **DRM Security Alert** and refuses capture when DRM (`video.mediaKeys`) is detected. |
| **Copied Links** | System clipboard | One-click copy for any detected media, subtitle, or referer URL. |
| **Redacted Diagnostic Log (`.txt`)** | Browser Downloads folder | Exported via **Save extension log** as `browser-media-extractor-log-<timestamp>.txt`. URLs are replaced with `<url-redacted>` and cookies/authorization/tokens/keys are redacted. |

#### Popup Interface & Floating Video Overlay

- **Toolbar Popup (`popup.html`):**
  - **Check app connection** (scans `127.0.0.1:8765–8775` in parallel).
  - **Save extension log** and **Clear extension log**.
  - **Floating Video Overlay** toggle (`enableVideoOverlay`).
  - **Auto-Intercept Downloads** toggle (`enableDownloadIntercept`).
  - Six collapsible sections: **Page URL**, **M3U8**, **MPD**, **Direct Media**, **Subtitles**, and **Referer** (each initially shows up to 8 items with **Show more / Show less**).
  - Action buttons per item: **Send to Video Downloader**, **Send Page to Video Downloader**, **Send Playlist to Video Downloader**, **Add to Download Queue**, **Save as SRT**, **Rename & Save as SRT**.
- **Floating Video Overlay (`overlay.js`):**
  - Appears over `<video>` elements as a draggable bubble with a live count badge and hide button (isolated in a closed Shadow DOM so site CSS cannot break it).
  - Up to seven tabs: **Playlist**, **M3U8**, **MPD**, **Direct Media**, **Stream Capture**, **Subtitles**, and **Referer**.
  - **Subtitles** tab groups tracks by language with filter chips (40+ recognized languages plus automatic language detection from subtitle text when unlabeled).
  - **Direct Download Manager** in-page modal (when **Auto-Intercept Downloads** is ON and the desktop app is running): cancels the browser download, shows file extension, size, and connection mode badge, lets you edit the file name, pick a save folder, checks for duplicate files, and starts the download inside the desktop app.

#### Permissions & Privacy Boundaries

| Permission | Why It Is Required |
| --- | --- |
| `webRequest` | Observes media requests and response headers (`Content-Type`, `Content-Disposition`) to detect streams, subtitles, and direct files. |
| `webNavigation` | Tracks page/frame navigations per tab to keep captured media scoped accurately. |
| `activeTab` & `scripting` | Injects page inspection and opens the in-page **Direct Download Manager** modal on the active tab when a download is intercepted. |
| `downloads` | Cancels/replaces intercepted downloads (when enabled) and saves exported `.srt` files and redacted diagnostic logs. |
| `cookies` | Reads cookies on demand for authenticated media requests; kept in runtime/session memory and never written to diagnostic logs. |
| `clipboardWrite` | Copies selected media/referer links when you click copy. |
| `storage` | Stores captured URLs strictly in `chrome.storage.session` (10-minute TTL; cleared on restart, reload, disable, or update). `chrome.storage.local` stores only toggle states and redacted diagnostics (max 200 entries). |
| `<all_urls>` | Needed to detect media automatically across arbitrary sites and embedded frames. |
| `http://127.0.0.1/*` | Communicates exclusively with the local desktop bridge on ports `8765`–`8775`. |

See [SECURITY.md](SECURITY.md) and [Browser-Media-Extractor2/SECURITY.md](Browser-Media-Extractor2/SECURITY.md) for full security boundaries.

---

### Complete Installation Guide

#### Step 1 — Install the Desktop App

##### Option A — Portable Executable (Recommended)

1. Open the [Releases](https://github.com/mohammedjaferalshouha/video-downloader/releases/latest) page.
2. Download all three assets:
   - `VideoDownloader.exe`
   - `Browser-Media-Extractor2-v2.9.zip`
   - `SHA256SUMS.txt`
3. Verify file integrity in PowerShell:

   ```powershell
   Get-FileHash .\VideoDownloader.exe -Algorithm SHA256
   Get-FileHash .\Browser-Media-Extractor2-v2.9.zip -Algorithm SHA256
   ```

   Compare the hashes against `SHA256SUMS.txt`.
4. Run `VideoDownloader.exe` (requires **Microsoft Edge WebView2 Runtime**, pre-installed on Windows 11 and modern Windows 10).
   - Python and all UI libraries are bundled inside `VideoDownloader.exe`.
   - On first run, the app asks for confirmation before downloading external media tools (`yt-dlp.exe`, `ffmpeg.exe`, `ffplay.exe`, `ffprobe.exe`, and optional `aria2c.exe`) into `%LOCALAPPDATA%\VideoDownloader`.

##### Option B — Run from Source

1. Clone this repository:

   ```powershell
   git clone https://github.com/mohammedjaferalshouha/video-downloader.git
   cd video-downloader
   ```

2. Double-click **`Start Video Downloader.bat`** (or run `Start Video Downloader Setup.ps1`).
   - Automatically prepares a local Python environment (`.venv` or portable `.python-runtime-3.14`) and installs `requirements.txt`.
   - External tools are downloaded on demand inside the project folder after your confirmation.

#### Step 2 — Install the Browser Extension (Required for Browser Capture)

1. Extract `Browser-Media-Extractor2-v2.9.zip` to a **permanent folder** on your PC (for example, `C:\Tools\Browser-Media-Extractor2`).
   - Do **not** delete or move this folder after loading it — Chromium reads unpacked extensions directly from that folder.
   - *(If you cloned the repository, you can point directly to the `Browser-Media-Extractor2` folder inside it.)*
2. Open your browser's extensions page:
   - **Google Chrome:** `chrome://extensions/`
   - **Microsoft Edge:** `edge://extensions/`
   - **Brave:** `brave://extensions/`
   - **Other Chromium browsers:** open the Extensions page from the menu.
3. Turn **Developer mode** ON.
4. Click **Load unpacked**.
5. Select the `Browser-Media-Extractor2` folder (the one that directly contains `manifest.json` — not the outer ZIP archive).
6. *(Recommended)* Pin **Browser Media Extractor** to the browser toolbar for quick access to the popup, toggles, and connection check.

#### Step 3 — Verify Connection

1. Make sure **Video Downloader** (`VideoDownloader.exe` or source launch) is open and running.
2. Click the **Browser Media Extractor** icon in your browser toolbar.
3. Click **Check app connection**.
4. You should see: `App connection is ready on port 8765` (or another port in `8765`–`8775`).

---

### Updating Both Components

- **Desktop app (`VideoDownloader.exe`):** Download the newer `VideoDownloader.exe` from Releases and replace the old one. Your settings, history, and downloaded external tools remain intact in `%LOCALAPPDATA%\VideoDownloader`. Use the in-app **Update** button anytime to update `yt-dlp.exe`.
- **Browser extension (`Browser-Media-Extractor2`):** Download and extract the newer ZIP over your existing `Browser-Media-Extractor2` folder, then go to `chrome://extensions/` (or `edge://extensions/`) and click the **Reload** icon on **Browser Media Extractor**.

---

### Building from Source & Running Tests

Build the portable executable, extension ZIP, and `SHA256SUMS.txt` locally:

```powershell
.\build.ps1
```

This installs `requirements.txt` and `requirements-build.txt`, builds `dist\VideoDownloader.exe` using `VideoDownloader.spec`, packages `dist\Browser-Media-Extractor2-v2.9.zip`, and writes `dist\SHA256SUMS.txt`.

Run the automated test suite:

```powershell
python -m unittest discover -s tests -v
```

---

### Data Paths & Project Structure

| Mode | Writable Settings, History, Logs & External Tools Directory |
| --- | --- |
| Source (`Start Video Downloader.bat`) | Project root directory |
| Frozen (`VideoDownloader.exe`) | `%LOCALAPPDATA%\VideoDownloader` |

| Path | Description |
| --- | --- |
| `app_paths.py` | Shared path resolution for source and frozen (`PyInstaller`) runs |
| `run_gui.py` | `pywebview` desktop UI host (`--backend`, `--version`, `--smoke-test`) |
| `main.py` / `app_controller.py` | Headless backend entrypoint and lifecycle coordinator |
| `download_engine.py` | Core engine orchestrator composed from domain mixins |
| `engine_modules/` | Analysis, downloader, bridge/queue, dependencies, preview, recovery, merge |
| `download_runtime/` | HTTP range downloader, `aria2c` helpers, recovery, and tuning utilities |
| `bridge_server.py` | Local authenticated HTTP bridge (`127.0.0.1:8765–8775`) |
| `ui/` | Desktop UI assets (`index.html`, `app.js`, `style.css`, `vendor/`) |
| `Browser-Media-Extractor2/` | Companion Manifest V3 Chromium extension (`v2.9`) |
| `THIRD_PARTY_NOTICES.md` | Third-party licenses, attributions, and legal disclaimer |
| `VideoDownloader.spec` / `version_info.txt` / `build.ps1` | Reproducible Windows executable build configuration |
| `.github/workflows/` | Automated CI tests and tagged Windows release builds |
| `tests/` | Automated unit and integration test suite |

---

### Troubleshooting

- **"App connection failed" in the extension popup:** Confirm the desktop app is open. Check **Save extension log** in the popup and **Save Technical Log** in the desktop app if a local firewall or security tool blocks `127.0.0.1` ports `8765`–`8775`.
- **Browser downloads are not intercepted:** Make sure the desktop app is running **and** the **Auto-Intercept Downloads** toggle is enabled in the extension popup. (If the desktop app is closed, downloads fall back to the browser normally.)
- **Floating bubble does not appear on a video:** Ensure **Floating Video Overlay** is toggled ON in the popup, and reload the page after loading or updating the extension.
- **Stream Capture shows a DRM alert:** DRM-protected streams (`video.mediaKeys`) are intentionally not captured or bypassed.
- **Missing `ffmpeg` / `yt-dlp` / `aria2c` warnings:** Approve the in-app confirmation dialog on startup, or verify your internet connection. External tools are saved in `%LOCALAPPDATA%\VideoDownloader` (frozen mode) or the project folder (source mode).
- **Windows SmartScreen prompt on first launch:** Releases are currently unsigned. Verify the file hash against `SHA256SUMS.txt` before running.
- **Extension stops working after moving/deleting folder:** Reload the unpacked extension from its permanent folder on disk.

---

### Code Signing, Security, Legal & License

- **Code signing:** Releases are currently **not digitally signed**. Always verify downloads against `SHA256SUMS.txt`.
- **Security policy:** [SECURITY.md](SECURITY.md) and [Browser-Media-Extractor2/SECURITY.md](Browser-Media-Extractor2/SECURITY.md).
- **Third-party licenses & legal notices:** See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for attributions and licenses of external tools downloaded separately on demand (`yt-dlp` — Unlicense, `FFmpeg` `BtbN` `win64-gpl` build — GPLv3, optional `aria2` — GPLv2+), vendored `hls.js v1.5.18` (Apache-2.0), Python dependencies (`pywebview`, `requests`, `psutil`, `Pillow`, `PyInstaller`, etc.), and `Microsoft Edge WebView2 Runtime`.
- **Independence & disclaimer:** This project is independent and not affiliated with any of the third-party projects listed above. Users are solely responsible for complying with copyright laws and the terms of service of the sites they access. DRM-protected streams are intentionally not captured or bypassed.
- **License:** [MIT License](LICENSE) — Copyright (c) 2026 `mohammedjaferalshouha`.

---

## العربية

<div dir="rtl">

### تنبيه مهم قبل البدء

هذا المشروع يتكوّن من **جزأين منفصلين يعملان معاً**:

1. **برنامج سطح المكتب لويندوز** (ملف تنفيذي محمول أو تشغيل من الشفرة المصدرية).
2. **إضافة المتصفح المرافقة** (تُثبّت يدوياً في متصفح كروم أو إيدج أو بريف أو أي متصفح مبني على كروميوم).

لا تسمح المتصفحات لأي ملف تنفيذي بتثبيت الإضافة تلقائياً، لذلك **يجب تثبيت إضافة المتصفح بشكل منفصل** حتى تعمل ميزات التقاط الروابط والترجمات واللوحة العائمة واعتراض التحميلات.

---

### أولاً: شرح برنامج سطح المكتب بالتفصيل

برنامج سطح مكتب لويندوز يعمل بواجهة رسومية حديثة متصلة بمحرك خلفي مستقل عبر جسر اتصال محلي موثّق برمز عشوائي لكل جلسة.

#### البروتوكولات والروابط المدعومة

- **البث المتقطع وقوائم التشغيل الشبكية:** دعم كامل لملفات البث متعدد الجودات.
- **الروابط المباشرة:** تحميل ملفات الفيديو والصوت والملفات العامة بتقسيم متعدد الاتصالات وتسريع ديناميكي.
- **قوائم التشغيل:** جلب عناصر القائمة، مع اختيار الفيديو بأعلى جودة أو الصوت فقط، وإمكانية ترقيم العناوين، وتحديد الكل أو إلغاء التحديد، وإضافة العناصر إلى قائمة الانتظار أو بدء التحميل فوراً.
- **الترجمات:** كشف الترجمات العادية والترجمات التلقائية بالذكاء الاصطناعي، والتصفية حسب اللغة، وخيار دمج الترجمة داخل الفيديو، ولوحة مخصصة لتحميل رابط ترجمة مباشر.
- **التورنت وروابط المغناطيس:** دعم لصق روابط المغناطيس أو اختيار ملف تورنت محلي مع عرض إحصائيات المشاركة عند توفر أداة التحميل الاختيارية.

#### المزايا والأزرار الرئيسية في البرنامج

- **خيارات الطلب المتقدمة:** تفعيل رابط الإحالة، واستخدام ملفات تعريف الارتباط من المتصفح (كروم، فايرفوكس، إيدج، أوبرا، بريف، فيفالدي، كروميوم)، أو اختيار ملف نصي لملفات تعريف الارتباط، وإضافة ترويسات مخصّصة.
- **المحرك التكيّفي والسرعة:** تقسيم التحميل على عدة اتصالات متوازية مع عرض تفصيلي حي للاتصالات النشطة، وأزرار الإيقاف المؤقت والاستئناف والإلغاء، وحد أقصى منفصل لسرعة التحميل وسرعة الرفع، ومؤشرات السرعة والحجم والوقت المتبقي والمتوسط العام والزمن الكلي.
- **تحليل الجودات والمعاينة الحية:** عرض الصورة المصغّرة والعنوان والمدة والدقة والحجم التقريبي والصيغة، وقائمتان منفصلتان لصيغ الفيديو وصيغ الصوت مع زري تحميل منفصلين، ومشغّل معاينة مدمج يدعم التقديم والتأخير والإيقاف المؤقت وكتم الصوت والإغلاق باختصارات لوحة المفاتيح.
- **إدارة قائمة الانتظار والسجل:** واجهة مستقلة لقائمة الانتظار (تشغيل أو استئناف، إيقاف مؤقت، مسح العناصر المنتظرة) وسجل محفوظ للتحميلات المكتملة.
- **أداة دمج الوسائط المدمجة:** نافذة مستقلة قابلة للإلغاء تتيح دمج الفيديو مع الصوت، أو دمج الفيديو مع الصوت والترجمة بنمطين: ترجمة قابلة للتبديل داخل المشغّل، أو حرق الترجمة داخل صورة الفيديو.
- **ما بعد التحميل والتحقق:** أزرار فتح الملف، وفتح موقع الملف، والتحقق من سلامة الملف بعد التحميل.
- **السجلات التشخيصية الآمنة:** حفظ سجل التحميل وحفظ السجل التقني مع إخفاء المعاملات السرية والتواقيع الطويلة وملفات تعريف الارتباط وترويسات التفويض والرموز تلقائياً.
- **إدارة التبعيات والتحديث:** لا يحمّل البرنامج الأدوات الخارجية إلا بعد موافقتك الصريحة عبر نافذة تأكيد، ويوفر زر تحديث لفحص وتحديث أداة الاستخراج المستقلة.

---

### ثانياً: شرح إضافة المتصفح المرافقة بالتفصيل

إضافة متصفح مرافقة متوافقة مع المعيار الحديث للإضافات، تعمل مع برنامج سطح المكتب وتلتقط الروابط وسياق الطلب الفعلي من الصفحة التي تتصفحها.

#### مكوّنات الإضافة وما تفعله

- **مراقب القوائم السلبي:** يعمل منذ بداية تحميل الصفحة داخل الإطارات كافة لقراءة قوائم البث التي جلبها المشغّل فعلياً دون تعديل الطلبات أو الترويسات أو الاستجابات، واستخراج الدقات المتاحة وفصل مسارات الفيديو فقط والصوت فقط والفيديو مع الصوت ومسارات الترجمة.
- **خدمة الخلفية:** تلتقط طلبات الوسائط من الشبكة وتصفي الضجيج والمقاطع الفردية وتدير ذاكرة الجلسة المؤقتة، وتتواصل مع جسر البرنامج المحلي عبر المنافذ المحلية الموثّقة، وتعترض تحميلات المتصفح عند تفعيل الخيار.
- **الفقاعة العائمة والكبسولة التفاعلية داخل الصفحة:** تظهر فوق مشغّلات الفيديو ويمكن سحبها لأي مكان وإخفاؤها، وهي معزولة بالكامل حتى لا تتعارض مع تصميم المواقع.
- **النافذة المنبثقة في شريط المتصفح:** تعرض الأقسام المكتشفة للتبويب الحالي مع زر فحص الاتصال بالبرنامج، وتصدير السجل ومسحه، ومفتاحي تشغيل وإيقاف اللوحة العائمة واعتراض التحميلات التلقائي.

#### ما تكتشفه الإضافة وما تستبعده تلقائياً

- **تكتشف وتصنّف:**
  - قوائم البث الرئيسية مع إبرازها وتحديد الدقات المتاحة وفصل المسارات.
  - ملفات الفيديو والصوت المباشرة بجميع الصيغ الشائعة.
  - ملفات الترجمة بجميع الصيغ الشائعة بما فيها الروابط المموّهة، مع تمييز مسار الترجمة النشط حالياً في المشغّل.
  - الملفات العامة القابلة للتنزيل (المثبّتات، الأرشيفات، المستندات، صور الأقراص، ملفات التورنت) عند تفعيل الاعتراض التلقائي.
- **تستبعد تلقائياً:**
  - مقاطع البث الفردية وأجزاء التهيئة وطلبات النطاقات الجزئية.
  - ملفات الصور المصغّرة لشريط التقديم والمعاينات الزمنية.
  - نطاقات التحليلات والتتبع وإعلانات الفيديو غير المرغوبة.
  - صفحات الويكي النصية غير الوسائطية.

#### مخرجات الإضافة (ماذا تُخرج وترسل؟)

1. **إرسال سياق الوسيط الموثّق إلى البرنامج:** ترسل الإضافة بيانات متكاملة إلى البرنامج تشمل الرابط، ورابط الإحالة، والترويسات الفعلية، ونوع المحتوى، وجودة المسار، ونوع العنصر (وسيط، أو صفحة، أو قائمة تشغيل)، مع إمكانية الإرسال المباشر أو الإضافة إلى قائمة الانتظار.
2. **اعتراض التحميلات المباشرة داخل الصفحة:** عند تفعيل الاعتراض التلقائي ووجود البرنامج قيد التشغيل، تلغي الإضافة تحميل المتصفح الافتراضي وتفتح نافذة مدير التحميل المباشر داخل الصفحة لعرض الصيغة والحجم ونوع النقل (متعدد الاتصالات، أو تدفق مفرد، أو تورنت ومغناطيس)، مع تعديل اسم الملف، واختيار مجلد الحفظ، وفحص التكرار، وبدء التحميل داخل البرنامج.
3. **حفظ وتحويل الترجمات محلياً:** تحوّل ملفات الترجمة الشائعة داخل المتصفح وتحفظها مباشرة بصيغة قياسية مع زر الحفظ المباشر وزر إعادة التسمية قبل الحفظ.
4. **تسجيل البث المباشر وغير المحمي:** يتيح تبويب التقاط البث داخل الكبسولة العائمة تسجيل الفيديو النشط في الصفحة (البث المباشر أو تدفقات الذاكرة أو الاتصال الفوري) وحفظه كملف فيديو محلي مع عداد زمني وعدّاد حجم، بينما يظهر تنبيه أمني واضح ويرفض التسجيل إذا كان المشغّل محمياً بإدارة الحقوق الرقمية.
5. **نسخ الروابط:** نسخ سريع لأي رابط وسيط أو ترجمة أو إحالة إلى الحافظة.
6. **سجل تشخيصي منقّح:** تصدير ملف نصي تشخيصي من النافذة المنبثقة بعد إخفاء جميع الروابط وملفات تعريف الارتباط وترويسات التفويض والرموز والمفاتيح.

#### الأقسام والتبويبات داخل الإضافة

- **في النافذة المنبثقة:** رابط الصفحة، وقوائم البث الرئيسية والفرعية، والوسائط المباشرة، والترجمات، ورابط الإحالة، مع إخفاء الفائض عن 8 روابط وإتاحة زر إظهار المزيد وإخفائه.
- **في الكبسولة العائمة فوق الفيديو:** قائمة التشغيل، وقوائم البث المتعدد، والوسائط المباشرة، والتقاط البث، والترجمات (مع تجميع حسب اللغة وأزرار تصفية لأكثر من 40 لغة وكشف تلقائي للغة من نص الترجمة)، ورابط الإحالة.

#### الصلاحيات والخصوصية

- تُخزَّن روابط الوسائط وسياق الطلبات في ذاكرة الجلسة المؤقتة فقط (لمدة 10 دقائق، وتُمسح تلقائياً عند إغلاق المتصفح أو تعطيل الإضافة أو إعادة تحميلها أو تحديثها).
- لا يُحفظ محلياً بشكل دائم إلا حالتا التبديل والسجلات التشخيصية المنقّحة (بحد أقصى 200 سجل).
- تُقرأ ملفات تعريف الارتباط عند الطلب فقط ولا تُكتب إطلاقاً في السجلات.
- الاتصال بالبرنامج محصور حصراً على العنوان المحلي والمنافذ المخصّصة مع رمز جلسة عشوائي وترويسة تعريف خاصة بالإضافة.

---

### ثالثاً: دليل التثبيت الكامل خطوة بخطوة

#### الخطوة 1: تثبيت برنامج سطح المكتب

##### الطريقة الأولى: الملف التنفيذي المحمول (مُوصى به)

1. افتح صفحة الإصدارات في المستودع وحمّل الملفات الثلاثة المرفقة:

```text
VideoDownloader.exe
Browser-Media-Extractor2-v2.9.zip
SHA256SUMS.txt
```

2. تحقّق من سلامة الملفات قبل التشغيل بمقارنة بصمتها الرقمية مع ملف البصمات الرقمية:

```powershell
Get-FileHash .\VideoDownloader.exe -Algorithm SHA256
Get-FileHash .\Browser-Media-Extractor2-v2.9.zip -Algorithm SHA256
```

3. شغّل الملف التنفيذي مباشرة (يتطلب وجود مشغّل ويب فيو من مايكروسوفت، وهو مثبّت مسبقاً في ويندوز 11 والإصدارات الحديثة من ويندوز 10):
   - بيئة بايثون ومكتبات الواجهة مدمجة داخل الملف التنفيذي.
   - في أول تشغيل يعرض البرنامج نافذة تأكيد قبل تحميل الأدوات الخارجية التالية عند الحاجة:

```text
yt-dlp.exe
ffmpeg.exe
ffplay.exe
ffprobe.exe
aria2c.exe (optional)
```

   - تُحفظ الإعدادات وسجل التحميلات والسجلات التقنية والأدوات الخارجية في المجلد التالي، وتبقى محفوظة عند التحديث لإصدارات أحدث:

```text
%LOCALAPPDATA%\VideoDownloader
```

##### الطريقة الثانية: التشغيل من الشفرة المصدرية

1. انسخ المستودع إلى جهازك:

```powershell
git clone https://github.com/mohammedjaferalshouha/video-downloader.git
cd video-downloader
```

2. شغّل ملف الإقلاع التالي ليقوم بتجهيز بيئة بايثون المحلية وتثبيت المتطلبات ثم فتح البرنامج تلقائياً:

```text
Start Video Downloader.bat
```

3. تُحمَّل الأدوات الخارجية عند الحاجة داخل مجلد المشروع نفسه بعد موافقتك داخل الواجهة.

#### الخطوة 2: تثبيت إضافة المتصفح (مطلوب للتكامل مع المتصفح)

1. فك ضغط حزمة الإضافة التالية إلى مجلد دائم على جهازك (لا تحذف المجلد أو تنقله بعد التثبيت لأن المتصفح يقرأ الإضافة منه مباشرة)، أو استخدم مجلد الإضافة الموجود داخل المستودع بعد نسخه:

```text
Browser-Media-Extractor2-v2.9.zip
```

2. افتح صفحة الإضافات في متصفحك باستخدام الرابط المناسب:

| المتصفح | الرابط |
| --- | --- |
| جوجل كروم | `chrome://extensions/` |
| مايكروسوفت إيدج | `edge://extensions/` |
| بريف | `brave://extensions/` |

3. فعّل وضع المطوّر من أعلى الصفحة:

```text
Developer mode
```

4. اضغط على زر تحميل إضافة غير مضغوطة:

```text
Load unpacked
```

5. اختر مجلد الإضافة الداخلي الذي يحتوي مباشرة على ملف تعريف الإضافة وليس الملف المضغوط:

```text
Browser-Media-Extractor2\manifest.json
```

6. يُنصح بتثبيت أيقونة الإضافة في شريط المتصفح لسهولة الوصول السريع إليها.

#### الخطوة 3: التحقق من الربط بين الإضافة والبرنامج

1. تأكد من أن برنامج سطح المكتب مفتوح ويعمل.
2. اضغط على أيقونة إضافة المتصفح من شريط الأدوات.
3. اضغط على زر فحص الاتصال بالبرنامج:

```text
Check app connection
```

4. عند النجاح تظهر رسالة جاهزية الاتصال على أحد المنافذ المحلية المخصّصة من 8765 إلى 8775:

```text
http://127.0.0.1:8765
```

#### مقارنة سريعة بين وضعي التشغيل

| الوضع | طريقة التشغيل | مكان الإعدادات والأدوات الخارجية |
| --- | --- | --- |
| الملف التنفيذي | `VideoDownloader.exe` | `%LOCALAPPDATA%\VideoDownloader` |
| الشفرة المصدرية | `Start Video Downloader.bat` | مجلد المشروع نفسه |

#### أزرار البرنامج الأساسية (مرجع سريع)

| الزر في الواجهة | الوظيفة |
| --- | --- |
| `Analyze` | تحليل الرابط وعرض المعلومات والجودات والمعاينة |
| `Download` | بدء تحميل الوسيط أو الملف المباشر |
| `Playlist` | جلب عناصر قائمة التشغيل وتحديد المطلوب منها |
| `Download Subtitle` | تحميل الترجمة أو فتح لوحة رابط الترجمة المباشر |
| `Merge files` | فتح أداة دمج الفيديو والصوت والترجمة |
| `Download Queue` | فتح قائمة الانتظار والسجل |
| `Pause` / `Resume` / `Cancel` | الإيقاف المؤقت والاستئناف والإلغاء |
| `Verify File` | التحقق من سلامة الملف بعد التحميل |
| `Update` | فحص وتحديث أداة الاستخراج المستقلة |

---

### التحديث وحل المشكلات الشائعة

- **تحديث البرنامج:** استبدل الملف التنفيذي القديم بالجديد من صفحة الإصدارات؛ تبقى الإعدادات والسجل والأدوات الخارجية كما هي داخل مجلد بيانات المستخدم المحلي.
- **تحديث الإضافة:** فك ضغط الإصدار الجديد فوق مجلد الإضافة نفسه، ثم اضغط زر إعادة التحميل في صفحة الإضافات بالمتصفح.
- **فشل اتصال الإضافة بالبرنامج:** تأكد أن البرنامج مفتوح، وافحص السجلات المنقّحة في الإضافة والبرنامج إذا كان جدار الحماية يمنع الاتصال المحلي.
- **عدم اعتراض التحميلات:** تأكد من تشغيل البرنامج وتفعيل مفتاح الاعتراض التلقائي داخل الإضافة (عند إغلاق البرنامج تستمر التحميلات عبر المتصفح بشكل طبيعي).
- **عدم ظهور الفقاعة العائمة:** تأكد من تفعيل خيار اللوحة العائمة ثم أعد تحميل الصفحة.
- **ظهور تنبيه الحماية الرقمية في التقاط البث:** البث المحمي بإدارة الحقوق الرقمية لا يُلتقط ولا يُتجاوز عمداً.
- **تحذير الحماية في ويندوز عند التشغيل الأول:** الإصدارات غير موقّعة رقمياً حالياً؛ تحقّق من البصمة الرقمية المرفقة قبل التشغيل.

---

### التوقيع الرقمي وإشعارات الأطراف الثالثة والترخيص

- **التوقيع الرقمي:** الإصدارات غير موقّعة بشهادة رقمية حالياً، ويُرفق ملف البصمات الرقمية مع كل إصدار للتحقق من السلامة.
- **الأطراف الثالثة والأدوات الخارجية:** يتعامل البرنامج مع أدوات ومكتبات خارجية مستقلة (بما فيها أدوات التحميل والاستخراج والمعالجة المحمّلة بشكل منفصل عند الطلب، ومكتبة تشغيل البث المدمجة، ومكتبات بايثون، ومكوّن تشغيل واجهة الويب من مايكروسوفت). جميع الرخص الرسمية والإشعارات والحقوق موثّقة بالتفصيل في ملف إشعارات الأطراف الثالثة:

[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)

- **الاستقلالية وإخلاء المسؤولية:** هذا المشروع مستقل وغير تابع لأي من المشاريع أو الشركات الخارجية المذكورة فيه. تقع على عاتق المستخدم وحده مسؤولية الالتزام بقوانين حقوق النشر وشروط الاستخدام لأي موقع أو خدمة يتعامل معها، ولا يقوم البرنامج أو الإضافة بتجاوز أنظمة الحماية الرقمية.
- **رخصة المشروع:** المشروع منشور تحت الرخصة المفتوحة التالية:

</div>

```text
MIT License — Copyright (c) 2026 mohammedjaferalshouha
```
