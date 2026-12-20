# Third-Party Notices and Legal Disclaimer

This project's own source code is licensed under the [MIT License](LICENSE) — Copyright (c) 2026 `mohammedjaferalshouha`.

This repository is an independent project and is **not** affiliated with, endorsed by, or sponsored by any of the third-party projects or vendors listed below. All trademarks, product names, and copyrights belong to their respective owners.

---

## 1. External Executables (Not Bundled — Downloaded Separately on Demand)

These standalone executables are **excluded from Git and from `VideoDownloader.exe`**. When you confirm the in-app prompt, the application downloads them directly from their official upstream releases into the project folder (source mode) or `%LOCALAPPDATA%\VideoDownloader` (frozen mode).

| Component | Upstream Source | License | Notes |
| --- | --- | --- | --- |
| `yt-dlp` (`yt-dlp.exe`) | https://github.com/yt-dlp/yt-dlp | **The Unlicense** (public domain dedication) | Downloaded from `yt-dlp/yt-dlp` latest releases (`YT_DLP_URL` in `engine_modules/shared.py`). Note: official standalone binaries may bundle third-party libraries under their own licenses. |
| `FFmpeg` (`ffmpeg.exe`, `ffplay.exe`, `ffprobe.exe`) | https://github.com/BtbN/FFmpeg-Builds / https://ffmpeg.org/ | **GPLv3** (for the `win64-gpl` build fetched by default) | Downloaded from `BtbN/FFmpeg-Builds` (`ffmpeg-master-latest-win64-gpl.zip`). Core FFmpeg is LGPLv2.1+, while this `gpl` build enables GPL-licensed components and is distributed separately from this repository under GPLv3 terms. |
| `aria2` (`aria2c.exe`, optional) | https://github.com/aria2/aria2 | **GPLv2 or later** (`GPL-2.0-or-later`) | Optional download engine downloaded from `aria2/aria2` latest releases when approved by the user. |

---

## 2. Vendored Frontend Library (Included in Repository)

| Component | File Path | Upstream Source | License |
| --- | --- | --- | --- |
| `hls.js` (`v1.5.18`) | `ui/vendor/hls.min.js` | https://github.com/video-dev/hls.js | **Apache License 2.0** |

Attribution notice for `hls.js`:

```text
Copyright (c) 2017 Dailymotion (http://www.dailymotion.com)
Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
```

---

## 3. Python Runtime & Packaging Dependencies

Direct dependencies listed in `requirements.txt` and `requirements-build.txt` (along with key transitive packages bundled inside `VideoDownloader.exe`):

| Package | Version (Checked) | Upstream Source | License |
| --- | --- | --- | --- |
| `pywebview` | `6.2.1` | https://github.com/r0x0r/pywebview | **BSD-3-Clause** (Copyright (c) 2014-2017, Roman Sirokov) |
| `requests` | `2.34.2` | https://github.com/psf/requests | **Apache-2.0** |
| `psutil` | `7.2.2` | https://github.com/giampaolo/psutil | **BSD-3-Clause** |
| `Pillow` | `13.0.0` | https://github.com/python-pillow/Pillow | **MIT-CMU** |
| `pythonnet` | `3.2.1` | https://github.com/pythonnet/pythonnet | **MIT** |
| `clr_loader` | `0.3.1` | https://github.com/pythonnet/clr-loader | **MIT** |
| `bottle` | `0.13.4` | http://bottlepy.org/ | **MIT** |
| `proxy_tools` | `0.1.0` | https://github.com/jtushman/proxy_tools | **MIT** |
| `certifi` | `2026.11.20` | https://github.com/certifi/python-certifi | **MPL-2.0** |
| `charset-normalizer` | `3.5.3` | https://github.com/jawah/charset_normalizer | **MIT** |
| `idna` | `3.20` | https://github.com/kjd/idna | **BSD-3-Clause** |
| `urllib3` | `2.8.0` | https://github.com/urllib3/urllib3 | **MIT** |
| `cffi` | `2.1.1` | https://github.com/python-cffi/cffi | **MIT-0** |
| `pycparser` | `3.12` | https://github.com/eliben/pycparser | **BSD-3-Clause** |
| `CPython` | `3.14.10` (embedded/CI) | https://www.python.org/ | **PSF-2.0** |
| `PyInstaller` *(build tool)* | `>=6.10` | https://github.com/pyinstaller/pyinstaller | **GPL-2.0-or-later with bootloader exception** (allows distributing bundled apps under any license) |
| `pyinstaller-hooks-contrib` *(build tool)* | `>=2024.8` | https://github.com/pyinstaller/pyinstaller-hooks-contrib | **Apache-2.0 OR GPL-2.0-or-later** |

---

## 4. Platform Runtime Component (Not Bundled)

| Component | Vendor | License |
| --- | --- | --- |
| Microsoft Edge WebView2 Runtime | Microsoft Corporation | Proprietary — subject to the **Microsoft Edge WebView2 Runtime Software License Terms** (not bundled in this repository or in `VideoDownloader.exe`). |

---

## 5. Legal Disclaimer & Responsible Use

- This software is provided **"as is"**, without warranty of any kind, under the terms of the [MIT License](LICENSE).
- You are solely responsible for ensuring that your use of this application and its companion browser extension complies with applicable copyright laws, local regulations, and the terms of service of any website or service you access.
- Do not use this tool to download or redistribute copyrighted content without permission from the rights holder.
- The **Stream Capture** feature in `Browser-Media-Extractor2` intentionally refuses to capture DRM-protected media (`video.mediaKeys`) and does not include DRM circumvention.
