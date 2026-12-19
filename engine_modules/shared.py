"""Shared imports and constants for DownloadEngine modules."""

import threading
import subprocess
import os
import json
import re
import time
import queue
try:
    import requests
except ImportError:
    requests = None
import ctypes
from ctypes import wintypes
from datetime import datetime, timedelta
try:
    from PIL import Image
except ImportError:
    Image = None
import io
import shutil
import sys
import platform
import signal
import zipfile
import hashlib
import math
import secrets
import tempfile
import glob
import logging
import traceback
import warnings
from collections import deque
from urllib.parse import urlparse, parse_qs, urljoin, quote, unquote
try:
    import psutil
except ImportError:
    psutil = None
from adaptive_download import (
    AdaptiveConnectionStore,
    CONNECTION_CONFIRMATION_SECONDS,
    CONNECTION_PROBE_MINIMUM_SECONDS,
    DEFAULT_CONNECTIONS,
    DOWNLOAD_PHASE_STARTING,
    DOWNLOAD_PHASE_POSTPROCESSING,
    MAX_FRAGMENT_TUNING_TRIALS,
    MEDIA_FRAGMENTED,
    NATIVE_TRANSPORT,
    RATE_CONFIRMATION_SECONDS,
    SEQUENTIAL_TRANSPORT,
    allocate_parallel_stream_connections,
    classify_download_phase,
    consume_matching_stable_rate,
    extract_download_speed_mib,
    extract_failed_fragment_number,
    extract_retry_after_seconds,
    extract_skipped_fragment_number,
    fragment_recovery_delay,
    has_positive_download_activity,
    is_active_rate_probe,
    is_completed_download_output,
    is_probe_blocking_warning,
    is_range_not_satisfiable_output,
    is_rate_limit_output,
    is_true_download_completion,
    is_unavailable_fragment_output,
    next_connection_step,
    next_connection_trial_rate_limit,
    next_rate_limit_step,
    per_connection_rate_limit,
    rate_probe_window_ready,
    rate_probe_minimum_seconds,
    should_start_rate_probe,
    should_restart_fragment_stall,
    throughput_gain_is_confirmed,
    throughput_measurement,
)
from app_paths import get_app_dir
from config_manager import load_configuration, save_configuration
from app_state import AppState
from bridge_server import start_browser_media_bridge, stop_browser_media_bridge
from headless_ui import RuntimeWindow, StateValue, install_runtime_controls
from logging_setup import (
    TECHNICAL_LOGGER,
    TECHNICAL_LOG_DIRECTORY,
    TECHNICAL_LOG_PATH,
    record_unhandled_exception,
    record_unhandled_thread_exception,
    record_runtime_warning,
    redact_technical_text,
    SafeTechnicalFormatter,
    setup_technical_logger,
)
from runtime_utils import (
    RecoveryPromotion,
    crop_and_resize_image,
    download_file,
    get_platform_flags,
    get_recovery_process_flags,
    mark_owned_recovery_process_group,
    safe_path_for_ffmpeg,
    verify_sha256,
)
from startup_metrics import mark as mark_startup
from download_runtime import (
    DirectRangeCancelled,
    DirectRangeError,
    DirectRangeRateLimited,
    FragmentRetryTracker,
    download_file_single_stream,
    probe_direct_download_metadata,
    RECOVERY_RATE_LIMIT,
    RECOVERY_UNAVAILABLE_FRAGMENT,
    RecoveryMediaExpectation,
    RecoveryOutputTracker,
    build_ffmpeg_reconnect_args,
    build_fragment_safety_args,
    build_recovery_stream_selection_args,
    build_ytdlp_aria2_args,
    choose_richer_recovery_expectation,
    choose_fragment_failure_kind,
    download_file_with_ranges,
    extract_recovery_media_expectation,
    extract_transfer_identity,
    extract_media_duration_seconds,
    find_aria2_member,
    finish_recovery_output_reader,
    lock_probe_state,
    probe_direct_file_ranges as probe_direct_ranges,
    recovery_process_timeout_seconds,
    reset_probe_state_for_transfer,
    select_windows_release_asset,
    should_use_aria2_for_url,
    with_fragment_duration_tolerance,
    validate_completed_media_probe_data,
    validate_native_media_probe_data,
    validate_recovery_decode_output,
    validate_recovery_probe_data,
)
from download_runtime.aria2 import (
    TorrentProgressSnapshot,
    build_aria2_torrent_command,
    extract_magnet_display_name,
    inspect_torrent_source,
    is_magnet_url,
    is_torrent_file_source,
    is_torrent_source,
    normalize_aria2_speed_limit,
    parse_aria2_show_files_output,
    parse_aria2_torrent_output,
    parse_speed_limit_bytes_per_sec,
)
from media_context import MediaContext, MediaContextError

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# -------------------- الإعدادات الأساسية --------------------
# ألوان مأخوذة مباشرة من مناطق الظلال والسحب المضيئة في الصورة المرجعية.
UI_NIGHT = "#0C0B16"
UI_MIDNIGHT = "#10111F"
UI_DEEP_NAVY = "#192240"
UI_NAVY = "#22364F"
UI_STORM_BLUE = "#385474"
UI_CLOUD_BLUE = "#6D8BA7"
UI_MIST_BLUE = "#8BB0CC"
UI_ICE_BLUE = "#CEDFF3"
UI_TEXT = UI_ICE_BLUE
UI_TEXT_MUTED = UI_MIST_BLUE
UI_SURFACE = UI_DEEP_NAVY
UI_BUTTON = UI_NAVY
UI_BUTTON_HOVER = UI_STORM_BLUE
# Status colors use familiar meanings while staying readable on the dark blue UI.
STATUS_READY_COLOR = "#8FCFA8"
STATUS_ANALYSIS_COLOR = "#8BBFE8"
STATUS_DOWNLOAD_COLOR = "#8BBFE8"
STATUS_UPDATE_COLOR = "#F2C66D"
STATUS_WARNING_COLOR = "#F0C078"
STATUS_ERROR_COLOR = "#F08A8A"
STATUS_SUCCESS_COLOR = "#8FCFA8"
STATUS_SURFACE = UI_DEEP_NAVY
STATUS_SURFACES = {
    "ready": STATUS_SURFACE,
    "analysis": UI_NAVY,
    "download": UI_NAVY,
    "update": "#3A3427",
    "warning": "#3A3427",
    "error": "#3A292E",
    "success": "#24382F",
}
# -------------------- التشخيص التقني الآمن --------------------
APP_DIRECTORY = get_app_dir()
DOWNLOAD_HISTORY_PATH = os.path.join(APP_DIRECTORY, "download_history.json")
DIRECT_FILE_CONNECTIONS = 16
DIRECT_FILE_MINIMUM_RANGE_SIZE = 8 * 1024 * 1024
FRAGMENT_RETRY_ATTEMPTS = 10
FRAGMENT_CLEANUP_RETRY_DELAYS_SECONDS = (0.1, 0.25, 0.5, 1.0)
FRAGMENT_SOCKET_TIMEOUT_SECONDS = 60
FRAGMENT_STALL_GRACE_SECONDS = 15
FRAGMENT_STALL_SECONDS = (
    FRAGMENT_SOCKET_TIMEOUT_SECONDS + FRAGMENT_STALL_GRACE_SECONDS
)
FRAGMENT_STALL_RESTARTS = 1
SKIPPED_FRAGMENT_RETRY_ALLOWED = 1
RECOVERY_SOURCE_PROBE_TIMEOUT_SECONDS = 90
LOG_HISTORY_MAX_ENTRIES = 10000
LOG_QUEUE_MAX_ENTRIES = 2000
LOG_WIDGET_MAX_LINES = 2000








TECHNICAL_LOGGER = setup_technical_logger()








if hasattr(threading, "excepthook"):
    threading.excepthook = record_unhandled_thread_exception

# -------------------- ثوابت التبعيات --------------------
YT_DLP_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
FFMPEG_ZIP_URL = "https://github.com/BtbN/FFmpeg-Builds/releases/latest/download/ffmpeg-master-latest-win64-gpl.zip"
GITHUB_API_LATEST = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
ARIA2_GITHUB_API_LATEST = "https://api.github.com/repos/aria2/aria2/releases/latest"

LANGUAGE_NAMES = {
    "aa": "Afar", "ab": "Abkhazian", "ae": "Avestan", "af": "Afrikaans", "ak": "Akan",
    "am": "Amharic", "an": "Aragonese", "ar": "Arabic", "as": "Assamese", "av": "Avaric",
    "ay": "Aymara", "az": "Azerbaijani", "ba": "Bashkir", "be": "Belarusian", "bg": "Bulgarian",
    "bh": "Bihari", "bi": "Bislama", "bm": "Bambara", "bn": "Bengali", "bo": "Tibetan",
    "br": "Breton", "bs": "Bosnian", "ca": "Catalan", "ce": "Chechen", "ch": "Chamorro",
    "co": "Corsican", "cr": "Cree", "cs": "Czech", "cu": "Church Slavonic", "cv": "Chuvash",
    "cy": "Welsh", "da": "Danish", "de": "German", "dv": "Divehi", "dz": "Dzongkha",
    "ee": "Ewe", "el": "Greek", "en": "English", "eo": "Esperanto", "es": "Spanish",
    "et": "Estonian", "eu": "Basque", "fa": "Persian", "ff": "Fulah", "fi": "Finnish",
    "fj": "Fijian", "fo": "Faroese", "fr": "French", "fy": "Western Frisian", "ga": "Irish",
    "gd": "Scottish Gaelic", "gl": "Galician", "gn": "Guarani", "gu": "Gujarati", "gv": "Manx",
    "ha": "Hausa", "he": "Hebrew", "hi": "Hindi", "ho": "Hiri Motu", "hr": "Croatian",
    "ht": "Haitian Creole", "hu": "Hungarian", "hy": "Armenian", "hz": "Herero", "ia": "Interlingua",
    "id": "Indonesian", "ie": "Interlingue", "ig": "Igbo", "ii": "Sichuan Yi", "ik": "Inupiaq",
    "io": "Ido", "is": "Icelandic", "it": "Italian", "iu": "Inuktitut", "ja": "Japanese",
    "jv": "Javanese", "ka": "Georgian", "kg": "Kongo", "ki": "Kikuyu", "kj": "Kuanyama",
    "kk": "Kazakh", "kl": "Kalaallisut", "km": "Khmer", "kn": "Kannada", "ko": "Korean",
    "kr": "Kanuri", "ks": "Kashmiri", "ku": "Kurdish", "kv": "Komi", "kw": "Cornish",
    "ky": "Kyrgyz", "la": "Latin", "lb": "Luxembourgish", "lg": "Ganda", "li": "Limburgish",
    "ln": "Lingala", "lo": "Lao", "lt": "Lithuanian", "lu": "Luba-Katanga", "lv": "Latvian",
    "mg": "Malagasy", "mh": "Marshallese", "mi": "Māori", "mk": "Macedonian", "ml": "Malayalam",
    "mn": "Mongolian", "mr": "Marathi", "ms": "Malay", "mt": "Maltese", "my": "Burmese",
    "na": "Nauru", "nb": "Norwegian Bokmål", "nd": "North Ndebele", "ne": "Nepali", "ng": "Ndonga",
    "nl": "Dutch", "nn": "Norwegian Nynorsk", "no": "Norwegian", "nr": "South Ndebele", "nv": "Navajo",
    "ny": "Chichewa", "oc": "Occitan", "oj": "Ojibwa", "om": "Oromo", "or": "Odia",
    "os": "Ossetian", "pa": "Punjabi", "pi": "Pali", "pl": "Polish", "ps": "Pashto",
    "pt": "Portuguese", "qu": "Quechua", "rm": "Romansh", "rn": "Rundi", "ro": "Romanian",
    "ru": "Russian", "rw": "Kinyarwanda", "sa": "Sanskrit", "sc": "Sardinian", "sd": "Sindhi",
    "se": "Northern Sami", "sg": "Sango", "si": "Sinhala", "sk": "Slovak", "sl": "Slovenian",
    "sm": "Samoan", "sn": "Shona", "so": "Somali", "sq": "Albanian", "sr": "Serbian",
    "ss": "Swati", "st": "Southern Sotho", "su": "Sundanese", "sv": "Swedish", "sw": "Swahili",
    "ta": "Tamil", "te": "Telugu", "tg": "Tajik", "th": "Thai", "ti": "Tigrinya",
    "tk": "Turkmen", "tl": "Tagalog", "tn": "Tswana", "to": "Tonga", "tr": "Turkish",
    "ts": "Tsonga", "tt": "Tatar", "tw": "Twi", "ty": "Tahitian", "ug": "Uyghur",
    "uk": "Ukrainian", "ur": "Urdu", "uz": "Uzbek", "ve": "Venda", "vi": "Vietnamese",
    "vo": "Volapük", "wa": "Walloon", "wo": "Wolof", "xh": "Xhosa", "yi": "Yiddish",
    "yo": "Yoruba", "za": "Zhuang", "zh": "Chinese", "zu": "Zulu",
}

