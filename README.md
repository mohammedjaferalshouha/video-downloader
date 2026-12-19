<div align="center">

# Video Downloader & Browser Media Extractor

**Windows desktop media downloader (`pywebview` + local bridge) paired with a Manifest V3 Chromium browser extension.**

**برنامج تحميل وسائط لسطح المكتب على ويندوز مقترن بإضافة متصفح لالتقاط الروابط وإرسالها مباشرة.**

[![CI](https://github.com/mohammedjaferalshouha/video-downloader/actions/workflows/ci.yml/badge.svg)](https://github.com/mohammedjaferalshouha/video-downloader/actions/workflows/ci.yml)
[![Release](https://github.com/mohammedjaferalshouha/video-downloader/actions/workflows/release.yml/badge.svg)](https://github.com/mohammedjaferalshouha/video-downloader/actions/workflows/release.yml)
[![Latest Release](https://img.shields.io/github/v/release/mohammedjaferalshouha/video-downloader)](https://github.com/mohammedjaferalshouha/video-downloader/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Platform: Windows 64-bit](https://img.shields.io/badge/Platform-Windows%2064--bit-0078D6)

[English](#english) • [العربية](#العربية)

</div>

---

## English

### Overview

Video Downloader is a modular Windows desktop downloader built with Python (`pywebview` / EdgeChromium WebView2) and a local authenticated HTTP bridge paired with the **Browser Media Extractor** Manifest V3 extension (`v2.9`).

### Key Features

- **Multi-Protocol Analysis & Downloads:** HLS (`M3U8`), DASH (`MPD`), direct HTTP/HTTPS files, playlists, subtitles, and BitTorrent / Magnet links (`aria2c`).
- **Adaptive Download Engine:** Range-based direct downloads, adaptive connection scaling, pause/resume, speed limits (download/upload), queue management, and download history.
- **Media Tools & Verification:** Built-in merge modal for combining separate video, audio, and subtitle tracks (`ffmpeg`), stream preview (`ffplay`), and output verification (`ffprobe` / `ffmpeg`).
- **Browser Extension (`Browser-Media-Extractor2`):**
  - Passive Master Playlist detection at `document_start` in the page's main world plus URL and local inspection.
  - Hover floating overlay capsule and toolbar popup with one-click **Send to Video Downloader** and **Add to Download Queue**.
  - Multi-language subtitle detection and `.srt` conversion (`.vtt`, `.ass`, `.ssa`, `.ttml`, HLS subtitle playlists).
  - Authenticated handoff over `127.0.0.1` (`8765`–`8775`) preserving request headers and `Referer`.
- **Redacted Diagnostics:** Technical logs redact query strings, long opaque signatures, cookies, authorization headers, and bridge tokens.

### Download & Installation (Windows)

#### Option 1 — Portable Executable (Recommended)

1. Download **`VideoDownloader.exe`**, **`Browser-Media-Extractor2-v2.9.zip`**, and **`SHA256SUMS.txt`** from the [Releases](https://github.com/mohammedjaferalshouha/video-downloader/releases/latest) page.
2. Verify integrity in PowerShell:

   ```powershell
   Get-FileHash .\VideoDownloader.exe -Algorithm SHA256
   ```

   Compare the output against `SHA256SUMS.txt`.
3. Run `VideoDownloader.exe` (requires **Microsoft Edge WebView2 Runtime**, pre-installed on Windows 11 and modern Windows 10).
   - Python runtime and UI libraries are bundled inside the executable.
   - External tools (`yt-dlp.exe`, `ffmpeg.exe`, `ffplay.exe`, `ffprobe.exe`, and optional `aria2c.exe`) are **not** bundled; the app prompts before downloading them into `%LOCALAPPDATA%\VideoDownloader` and keeps user config, history, and logs there across upgrades.

#### Option 2 — Run from Source

1. Clone this repository:

   ```powershell
   git clone https://github.com/mohammedjaferalshouha/video-downloader.git
   cd video-downloader
   ```

2. Run **`Start Video Downloader.bat`** (or `Start Video Downloader Setup.ps1`).
   - Automatically prepares a local Python environment (`.venv` or portable `.python-runtime-3.14`) and installs packages from `requirements.txt`.
   - External tools are downloaded on demand into the project folder when you confirm inside the app.

#### Browser Extension Setup (Chrome / Edge / Chromium)

1. Extract `Browser-Media-Extractor2-v2.9.zip` (or use the `Browser-Media-Extractor2/` folder from a cloned repo).
2. Open `chrome://extensions/` (or `edge://extensions/`).
3. Enable **Developer mode**.
4. Click **Load unpacked** and select the `Browser-Media-Extractor2` folder.

### Building the Executable Locally

```powershell
.\build.ps1
```

This installs runtime and build dependencies (`requirements.txt` and `requirements-build.txt`), builds `dist\VideoDownloader.exe` via `VideoDownloader.spec` (PyInstaller), packages the browser extension archive, and generates `dist\SHA256SUMS.txt`.

### Running Tests

```powershell
python -m unittest discover -s tests -v
```

### Project Structure

| Path | Description |
| --- | --- |
| `app_paths.py` | Shared path resolution for source and frozen (`PyInstaller`) runs |
| `run_gui.py` | `pywebview` desktop UI host (`--backend`, `--version`, `--smoke-test`) |
| `main.py` / `app_controller.py` | Headless backend entrypoint and lifecycle coordinator |
| `download_engine.py` | Core engine orchestrator composed from domain mixins |
| `engine_modules/` | Analysis, downloader, bridge/queue, dependencies, preview, recovery, merge |
| `download_runtime/` | HTTP range downloader, `aria2c` helpers, recovery, and tuning utilities |
| `bridge_server.py` | Local authenticated HTTP bridge (`127.0.0.1:8765–8775`) |
| `ui/` | Desktop interface assets (`index.html`, `app.js`, `style.css`, `vendor/`) |
| `Browser-Media-Extractor2/` | Manifest V3 Chromium browser extension (`v2.9`) |
| `VideoDownloader.spec` / `build.ps1` | Reproducible Windows executable build configuration |
| `.github/workflows/` | Automated CI tests and tagged Windows release builds |
| `tests/` | Automated unit and integration test suite |

### Data Paths & Code Signing

| Mode | Writable Data & External Tools Directory |
| --- | --- |
| Source (`Start Video Downloader.bat`) | Project root directory |
| Frozen (`VideoDownloader.exe`) | `%LOCALAPPDATA%\VideoDownloader` |

Releases are currently **not code-signed**. Always verify downloaded artifacts against `SHA256SUMS.txt`.

### Security & License

- Security boundaries: [SECURITY.md](SECURITY.md) and [Browser-Media-Extractor2/SECURITY.md](Browser-Media-Extractor2/SECURITY.md).
- License: [MIT License](LICENSE) — Copyright (c) 2026 `mohammedjaferalshouha`.

---

## العربية

<div dir="rtl">

### نظرة عامة

برنامج سطح مكتب لويندوز لتحميل الوسائط مبني بلغة بايثون مع واجهة حديثة وجسر اتصال محلي موثّق، مقترن بإضافة متصفح لالتقاط روابط الوسائط والترجمات وإرسالها مباشرة إلى البرنامج.

### الميزات الرئيسية

- **تحليل وتحميل متعدد البروتوكولات:** دعم البث المتقطع، والملفات المباشرة، وقوائم التشغيل، والترجمات، وروابط التورنت والمغناطيس.
- **محرك تحميل تكيّفي:** تحميل مباشر متعدد الاتصالات، وإيقاف مؤقت واستئناف، وتحديد سرعة التحميل والرفع، وقائمة انتظار، وسجل تحميلات.
- **أدوات الوسائط والتحقق:** نافذة مدمجة لدمج الفيديو والصوت والترجمة، ومعاينة البث، والتحقق من سلامة الملفات بعد التحميل.
- **إضافة المتصفح:** كشف تلقائي لقوائم البث الرئيسية، ولوحة عائمة فوق الفيديو، ونافذة منبثقة لإرسال الرابط أو إضافته إلى قائمة الانتظار بنقرة واحدة، ودعم الترجمات متعددة اللغات وتحويلها إلى صيغة قياسية.
- **حماية السجلات التقنية:** إخفاء المعاملات السرية والتواقيع الطويلة وملفات تعريف الارتباط وترويسات التفويض والرموز في السجلات التشخيصية.

### التنزيل والتشغيل (ويندوز 64 بت)

#### الخيار الأول: الملف التنفيذي المحمول (مُوصى به)

1. نزّل الملف التنفيذي وحزمة إضافة المتصفح وملف البصمات الرقمية من صفحة الإصدارات.
2. تحقّق من سلامة الملف التنفيذي بمقارنة بصمته مع ملف البصمات الرقمية المرفق في الإصدار.
3. شغّل الملف التنفيذي مباشرة (يتطلب وجود مشغّل ويب فيو من مايكروسوفت، وهو مثبّت مسبقاً في ويندوز 11 والإصدارات الحديثة من ويندوز 10).
   - بيئة بايثون ومكتبات الواجهة مدمجة داخل الملف التنفيذي.
   - الأدوات الخارجية تُحمَّل عند الطلب بعد موافقتك فقط داخل مجلد بيانات التطبيق الخاص بالمستخدم، وتُحفظ الإعدادات والسجل والأدوات عند التحديث إلى إصدارات جديدة.

#### الخيار الثاني: التشغيل من الشفرة المصدرية

1. انسخ المستودع إلى جهازك.
2. شغّل ملف الإقلاع المرفق ليقوم بإعداد بيئة بايثون المحلية وتثبيت المتطلبات ثم فتح البرنامج.
3. تُحمَّل الأدوات الخارجية عند الحاجة داخل مجلد المشروع بعد موافقتك داخل الواجهة.

#### تثبيت إضافة المتصفح

1. فك ضغط حزمة الإضافة المرفقة في صفحة الإصدارات (أو استخدم مجلد الإضافة من المستودع).
2. افتح صفحة الإضافات في متصفحك.
3. فعّل وضع المطوّر.
4. اضغط على تحميل إضافة غير مضغوطة واختر مجلد الإضافة.

### البناء المحلي وتشغيل الاختبارات

يتوفر سكربت بناء جاهز ينشئ الملف التنفيذي، ويضغط حزمة إضافة المتصفح، ويولّد ملف البصمات الرقمية، كما يتوفر مسار أتمتة متكامل لاختبار المستودع وبناء الإصدارات تلقائياً عند نشر أي وسم إصدار جديد.

### التوقيع الرقمي والترخيص

الإصدارات غير موقّعة بشهادة رقمية حالياً، لذا يُعتمد ملف البصمات الرقمية للتحقق من السلامة. المشروع منشور تحت رخصة البرمجيات المفتوحة القياسية:

</div>

```text
MIT License — Copyright (c) 2026 mohammedjaferalshouha
```
