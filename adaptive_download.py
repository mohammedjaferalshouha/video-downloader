"""سياسة ضبط تلقائي لاتصالات وسرعة تنزيل الوسائط.

لا تشغّل هذه الوحدة عمليات تنزيل. وظيفتها بناء الخطط، توزيع الميزانية
المشتركة بين الفيديو والصوت، والاحتفاظ بنتيجة مؤقتة أثناء التنزيل الحالي.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse


CONNECTION_STEPS = (1, 2, 4, 6, 8, 12, 16, 24, 32, 40)
# الخوادم المفتوحة هي الحالة العامة؛ نبدأ من ميزانية عملية تكشف سعة الخط
# بسرعة، ثم نتراجع مباشرة إلى مسار مقيد عند ظهور 429. هذا يمنع معاقبة
# جميع الروابط بسبب خبرة مضيف واحد يفرض حداً صارماً على الطلبات.
DEFAULT_CONNECTIONS = 8
DEFAULT_DIRECT_CONNECTIONS = 16
DEFAULT_MAX_CONNECTIONS = 16
ABSOLUTE_MAX_CONNECTIONS = CONNECTION_STEPS[-1]
MAX_CONNECTIONS = ABSOLUTE_MAX_CONNECTIONS
PROFILE_KEY = "adaptive_host_profiles"
PROFILE_TTL = timedelta(days=30)
PROFILE_REPROBE_AFTER = timedelta(days=1)
PROFILE_VERSION = 2
RATE_LIMIT_COOLDOWN_STEPS_SECONDS = (20, 30, 45)
NATIVE_TRANSPORT = "native"
SEQUENTIAL_TRANSPORT = "ffmpeg"
RATE_LIMIT_STEPS_MIB = (2, 3, 4, 6, 8, 12, 16, 24, 32)
DEFAULT_RATE_LIMIT_MIB = RATE_LIMIT_STEPS_MIB[0]
RATE_PROBE_MINIMUM_SECONDS = 15
CONNECTION_PROBE_MINIMUM_SECONDS = 15
HIGH_RATE_PROBE_MINIMUM_SECONDS = 8
RATE_CONFIRMATION_SECONDS = 30
CONNECTION_CONFIRMATION_SECONDS = 30
RATE_PROBE_MINIMUM_FRAGMENTS = 6
MAX_FRAGMENT_TUNING_TRIALS = 24
MEDIA_FRAGMENTED = "fragmented"
MEDIA_FINITE_FRAGMENTED = "finite_fragmented"
MEDIA_DIRECT = "direct"
DOWNLOAD_PHASE_STARTING = 'starting'
DOWNLOAD_PHASE_DOWNLOADING = 'downloading'
DOWNLOAD_PHASE_POSTPROCESSING = 'postprocessing'
DOWNLOAD_PHASE_COMPLETED = 'completed'
DOWNLOAD_PHASE_FAILED = 'failed'

POSTPROCESSING_OUTPUT_MARKERS = (
    '[fixup',
    '[merger]',
    '[ffmpeg]',
    '[videoremuxer]',
    '[extractaudio]',
    '[metadata]',
    '[embedsubtitle]',
    '[embedthumbnail]',
    '[modifychapters]',
    'merging formats into',
    'fixing malformed',
    'fixing mpeg-ts',
    'deleting original file',
)

BENIGN_LIVE_HLS_WARNING = (
    'warning: live hls streams are not supported by the native downloader.'
)


def is_true_download_completion(text: str) -> bool:
    normalized = str(text or '').strip()
    match = re.search(
        r'\[download\]\s+100(?:\.0+)?%\s+of\s+(.+)$',
        normalized,
        re.IGNORECASE,
    )
    if not match:
        return False
    tail = match.group(1).strip()
    if tail.startswith('~') or re.search(r'\bfrag\s+\d+/\d+\b', tail, re.IGNORECASE):
        return False
    return re.match(
        r'\d+(?:\.\d+)?\s*(?:B|KiB|MiB|GiB|KB|MB|GB)\b',
        tail,
        re.IGNORECASE,
    ) is not None


def is_benign_live_hls_warning(text: str) -> bool:
    return BENIGN_LIVE_HLS_WARNING in str(text or '').casefold()


def is_probe_blocking_warning(text: str) -> bool:
    normalized = str(text or '').casefold()
    if is_rate_limit_output(text):
        return True
    remaining = normalized.replace(BENIGN_LIVE_HLS_WARNING, '', 1)
    return (
        'warning:' in remaining
        or 'got error:' in remaining
        or 'error:' in remaining
    )


def classify_download_phase(
    line: str,
    current_phase: str = DOWNLOAD_PHASE_STARTING,
) -> str:
    normalized = str(line or '').strip().lower()
    if current_phase == DOWNLOAD_PHASE_POSTPROCESSING:
        return current_phase
    if is_true_download_completion(line):
        return DOWNLOAD_PHASE_POSTPROCESSING
    if any(marker in normalized for marker in POSTPROCESSING_OUTPUT_MARKERS):
        return DOWNLOAD_PHASE_POSTPROCESSING
    if '[download]' in normalized:
        return DOWNLOAD_PHASE_DOWNLOADING
    return current_phase


def should_restart_fragment_stall(
    phase: str,
    progress_seen: bool,
    rate_limited: bool,
    unavailable_fragment: bool,
    idle_seconds: float,
    stall_seconds: float,
    restart_attempt: int,
    max_restarts: int,
) -> bool:
    return (
        phase == DOWNLOAD_PHASE_DOWNLOADING
        and progress_seen
        and not rate_limited
        and not unavailable_fragment
        and float(idle_seconds) >= float(stall_seconds)
        and int(restart_attempt) < int(max_restarts)
    )


def rate_limit_cooldown_seconds(
    consecutive_rate_limits: int,
    retry_after_seconds: int | None = None,
) -> int:
    consecutive = max(1, int(consecutive_rate_limits or 1))
    local = RATE_LIMIT_COOLDOWN_STEPS_SECONDS[
        min(consecutive - 1, len(RATE_LIMIT_COOLDOWN_STEPS_SECONDS) - 1)
    ]
    server = max(0, int(retry_after_seconds or 0))
    return max(local, server)


def extract_retry_after_seconds(text: str) -> int:
    match = re.search(r'\bretry-after\s*:\s*(\d+)\b', str(text or ''), re.IGNORECASE)
    return int(match.group(1)) if match else 0


def extract_download_speed_mib(text: str) -> float | None:
    match = re.search(
        r'([\d.]+)\s*(B|KiB|MiB|GiB|KB|MB|GB)/s',
        str(text or ''),
        re.IGNORECASE,
    )
    if not match:
        return None
    value = float(match.group(1))
    unit = match.group(2).lower()
    factors = {
        'b': 1 / (1024 * 1024),
        'kib': 1 / 1024,
        'mib': 1,
        'gib': 1024,
        'kb': 1000 / (1024 * 1024),
        'mb': 1_000_000 / (1024 * 1024),
        'gb': 1_000_000_000 / (1024 * 1024),
    }
    return value * factors[unit]


def has_positive_download_activity(text: str) -> bool:
    speed_mib = extract_download_speed_mib(text)
    return speed_mib is not None and speed_mib > 0


def rate_probe_window_ready(
    elapsed_seconds: float,
    fragment_delta: int,
    speed_sample_count: int,
    had_blocking_warning: bool,
    minimum_seconds: float = RATE_PROBE_MINIMUM_SECONDS,
) -> bool:
    return (
        float(elapsed_seconds) >= float(minimum_seconds)
        and int(fragment_delta) >= RATE_PROBE_MINIMUM_FRAGMENTS
        and int(speed_sample_count) >= 3
        and not had_blocking_warning
    )


def rate_probe_minimum_seconds(rate_limit_mib: float) -> int:
    """Use shorter eight-second probes only after the 32 MiB/s level."""

    return (
        HIGH_RATE_PROBE_MINIMUM_SECONDS
        if float(rate_limit_mib or 0) > 32
        else RATE_PROBE_MINIMUM_SECONDS
    )


def should_start_rate_probe(
    elapsed_seconds: float,
    fragment_delta: int,
    speed_sample_count: int,
    had_warning: bool,
    candidate_rate_mib: int,
    failed_rates,
    probe_consumed: bool = False,
) -> bool:
    return (
        rate_probe_window_ready(
            elapsed_seconds,
            fragment_delta,
            speed_sample_count,
            had_warning,
        )
        and not bool(probe_consumed)
        and int(candidate_rate_mib) not in set(failed_rates or ())
    )


def throughput_measurement(speed_samples) -> tuple[float, float]:
    """Return a robust throughput center and its observed absolute variation."""

    values = [
        float(value)
        for value in (speed_samples or ())
        if float(value) > 0
    ]
    if not values:
        return 0.0, 0.0
    center = float(statistics.median(values))
    variation = float(
        statistics.median(abs(value - center) for value in values)
    )
    return center, variation


def throughput_gain_is_confirmed(
    baseline_mib: float,
    baseline_variation_mib: float,
    candidate_mib: float,
    candidate_variation_mib: float,
) -> bool:
    """Accept any measured gain that is larger than the samples' own noise."""

    baseline = max(0.0, float(baseline_mib or 0))
    candidate = max(0.0, float(candidate_mib or 0))
    observed_noise = max(
        0.0,
        float(baseline_variation_mib or 0),
        float(candidate_variation_mib or 0),
    )
    return baseline > 0 and candidate > baseline + observed_noise


def is_active_rate_probe(
    rate_limit_mib: int,
    candidate_rate_mib: int,
) -> bool:
    rate = max(0, int(rate_limit_mib or 0))
    candidate = max(0, int(candidate_rate_mib or 0))
    return candidate > 0 and rate == candidate


def consume_matching_stable_rate(
    stable_rate_history,
    stable_rate_mib: int,
) -> tuple[int, ...]:
    history = tuple(max(2, int(rate)) for rate in (stable_rate_history or ()))
    stable_rate = max(0, int(stable_rate_mib or 0))
    if history and history[-1] == stable_rate:
        return history[:-1]
    return history


FRAGMENT_RECOVERY_DELAYS_SECONDS = (2, 5, 10)


def fragment_recovery_delay(attempt_index: int) -> int | None:
    index = max(0, int(attempt_index or 0))
    if index >= len(FRAGMENT_RECOVERY_DELAYS_SECONDS):
        return None
    return FRAGMENT_RECOVERY_DELAYS_SECONDS[index]


def clamp_max_connections(value: int) -> int:
    """حصر الحد الذي اختاره المستخدم ضمن المجال الآمن المدعوم."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = DEFAULT_MAX_CONNECTIONS
    return max(1, min(parsed, ABSOLUTE_MAX_CONNECTIONS))


def connection_steps(max_connections: int = DEFAULT_MAX_CONNECTIONS) -> tuple[int, ...]:
    """إرجاع خطوات الزيادة حتى حد المستخدم، مع تضمين الحد إن كان غير قياسي."""
    limit = clamp_max_connections(max_connections)
    steps = [step for step in CONNECTION_STEPS if step <= limit]
    if limit not in steps:
        steps.append(limit)
    return tuple(sorted(set(steps)))


def host_key(url: str) -> str:
    """إنشاء مفتاح ثابت للمضيف دون حفظ الرابط أو استعلامه."""
    return (urlparse(url).hostname or "").lower()


def profile_key(url: str, media_kind: str = MEDIA_FRAGMENTED) -> str:
    """فصل خبرة المضيف حسب نوع النقل كي لا تنتقل سياسة إلى نوع آخر."""
    host = host_key(url)
    kind = str(media_kind or MEDIA_FRAGMENTED).strip().lower()
    return f"{host}|{kind}" if host else ""


def lower_connection_step(
    current: int,
    max_connections: int = DEFAULT_MAX_CONNECTIONS,
) -> int:
    """إرجاع خطوة محافظة قريبة عند التراجع العادي."""
    current = max(1, int(current or DEFAULT_CONNECTIONS))
    lower = [step for step in connection_steps(max_connections) if step < current]
    return max(lower) if lower else 1


def multiplicative_connection_fallback(
    current: int,
    max_connections: int = DEFAULT_MAX_CONNECTIONS,
) -> int:
    """الرجوع إلى قرابة نصف الميزانية بعد الحظر بدل تكرار خطوات كثيرة."""
    current = max(1, int(current or DEFAULT_CONNECTIONS))
    target = max(1, current // 2)
    eligible = [step for step in connection_steps(max_connections) if step <= target]
    return max(eligible) if eligible else 1


def next_connection_step(
    current: int,
    max_connections: int | None = DEFAULT_MAX_CONNECTIONS,
) -> int:
    """إرجاع الخطوة الأعلى التالية، مع نمو تدريجي بلا سقف أثناء المعايرة."""
    current = max(1, int(current or DEFAULT_CONNECTIONS))
    steps = (
        connection_steps(max_connections)
        if max_connections is not None
        else CONNECTION_STEPS
    )
    for step in steps:
        if step > current:
            return step
    if max_connections is not None:
        return clamp_max_connections(max_connections)
    return current + max(8, current // 4)


def per_connection_rate_limit(total_rate_mib: int, connections: int) -> float:
    """تقسيم سقف إجمالي ثابت على العمال عند اختبار عدد الاتصالات."""

    total = max(0.1, float(total_rate_mib or 0.1))
    workers = max(1, int(connections or 1))
    return max(0.01, total / workers)


def next_connection_trial_rate_limit(
    total_rate_limit_mib: int,
    stable_rate_mib: int,
    candidate_connections: int,
) -> float:
    """Preserve the discovered total rate while increasing connection trials."""

    discovered_total = int(total_rate_limit_mib or stable_rate_mib or 0)
    return per_connection_rate_limit(discovered_total, candidate_connections)


def lower_rate_limit_step(current: int) -> int:
    """خفض سقف السرعة بنحو النصف عند ثبوت حد الطلبات."""
    current = max(RATE_LIMIT_STEPS_MIB[0], int(current or DEFAULT_RATE_LIMIT_MIB))
    target = max(RATE_LIMIT_STEPS_MIB[0], current // 2)
    eligible = [step for step in RATE_LIMIT_STEPS_MIB if step <= target]
    return max(eligible) if eligible else RATE_LIMIT_STEPS_MIB[0]


def next_rate_limit_step(current: int) -> int:
    """رفع السقف بالدرجات المعروفة، ثم بثمانية ميبيبايت في كل مرة."""
    current = max(0, int(current or 0))
    for step in RATE_LIMIT_STEPS_MIB:
        if step > current:
            return step
    return current + 8


def parallel_video_weight(
    video_eta_seconds: float,
    audio_eta_seconds: float,
    default: float = 0.80,
) -> float:
    """توجيه الميزانية نحو المسار المتوقع أن يتأخر مع حدود تمنع التجويع."""
    video_eta = max(0.0, float(video_eta_seconds or 0))
    audio_eta = max(0.0, float(audio_eta_seconds or 0))
    if video_eta <= 0 or audio_eta <= 0:
        return max(0.55, min(float(default), 0.95))
    measured = video_eta / (video_eta + audio_eta)
    return max(0.55, min(measured, 0.95))


def allocate_parallel_stream_connections(
    total: int,
    video_weight: float = 0.80,
) -> tuple[int, int]:
    """تقسيم ميزانية واحدة بين المسارين مع إعطاء الأبطأ حصة أكبر."""
    total = max(2, min(int(total), ABSOLUTE_MAX_CONNECTIONS))
    weight = max(0.05, min(float(video_weight), 0.95))
    video = max(1, round(total * weight))
    audio = max(1, total - video)
    if video + audio > total:
        video = max(1, total - audio)
    return video, audio


def is_rate_limit_output(text: str) -> bool:
    """التعرف على رسائل رفض كثرة الطلبات من أدوات التنزيل المختلفة."""
    normalized = str(text or "").casefold()
    return (
        bool(re.search(r"\bhttp(?:\s+error)?\s+429\b", normalized))
        or "too many requests" in normalized
        or "server returned 429" in normalized
    )


def is_range_not_satisfiable_output(text: str) -> bool:
    """التعرف على رفض استكمال جزء جزئي بنطاق لم يعد صالحاً."""
    normalized = str(text or "").casefold()
    return (
        bool(re.search(r"\bhttp(?:\s+error)?\s+416\b", normalized))
        or "range not satisfiable" in normalized
    )


def extract_failed_fragment_number(text: str) -> int | None:
    """استخراج رقم الجزء من سطر فشل أو إعادة محاولة."""
    match = re.search(r"fragment\s+(\d+)", str(text or ""), re.IGNORECASE)
    return int(match.group(1)) if match else None


def is_live_hls_native_warning(text: str) -> bool:
    """التعرف على تحذير عدم ملاءمة المنزّل الأصلي للبث المباشر."""
    return (
        "live hls streams are not supported by the native downloader"
        in str(text or "").casefold()
    )


def is_unavailable_fragment_output(text: str) -> bool:
    """التعرف على فشل جزء مؤقت أو تجاوزه أثناء تنزيل بث مقسم."""
    normalized = str(text or "").casefold()
    return (
        "did not get any data blocks" in normalized
        or bool(re.search(r"\bfragment(?:\s+\d+)?\s+not\s+found\b", normalized))
        or "unable to download fragment" in normalized
        or bool(re.search(r"\bskipping\s+fragment\s+\d+\b", normalized))
        or ("fragment" in normalized and "giving up after" in normalized)
    )


def extract_skipped_fragment_number(text: str) -> int | None:
    """استخراج رقم الجزء الذي تجاوزه المنزّل، إن وجد."""
    match = re.search(r"skipping\s+fragment\s+(\d+)", str(text or ""), re.IGNORECASE)
    return int(match.group(1)) if match else None


def is_completed_download_output(text: str) -> bool:
    """تمييز سطر الاكتمال النهائي عن نسب التقدير المؤقتة."""
    return bool(
        re.search(
            r"\[download\]\s+100(?:\.0+)?%\s+of\s+(?!~).+\s+in\s+",
            str(text or ""),
            re.IGNORECASE,
        )
    )


@dataclass(frozen=True)
class ConnectionPlan:
    host: str
    connections: int
    source: str
    cooldown_seconds: int = 0
    transport: str = NATIVE_TRANSPORT
    rate_limit_mib: float = 0
    media_kind: str = MEDIA_FRAGMENTED
    probe_allowed: bool = False


class AdaptiveConnectionStore:
    """يحفظ نتائج الضبط مؤقتاً داخل عملية التنزيل الحالية فقط."""

    def __init__(self, config: dict[str, Any], max_connections: int | None = None):
        self.config = config
        self.max_connections = clamp_max_connections(
            max_connections
            if max_connections is not None
            else config.get("max_connections", DEFAULT_MAX_CONNECTIONS)
        )
        config["max_connections"] = self.max_connections
        config.pop(PROFILE_KEY, None)
        self.profiles: dict[str, dict[str, Any]] = {}

    def reset_runtime_profiles(self) -> None:
        """منع انتقال نتيجة مضيف من تنزيل مكتمل إلى تنزيل جديد."""

        self.profiles.clear()

    def set_max_connections(self, value: int) -> int:
        self.max_connections = clamp_max_connections(value)
        self.config["max_connections"] = self.max_connections
        return self.max_connections

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _updated_at(profile: dict[str, Any]) -> datetime | None:
        try:
            updated = datetime.fromisoformat(str(profile.get("updated_at", "")))
            return updated if updated.tzinfo else updated.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            return None

    def _profile_is_fresh(self, profile: dict[str, Any]) -> bool:
        updated = self._updated_at(profile)
        return bool(updated and self._now() - updated <= PROFILE_TTL)

    def _profile_needs_probe(self, profile: dict[str, Any]) -> bool:
        updated = self._updated_at(profile)
        return bool(updated and self._now() - updated >= PROFILE_REPROBE_AFTER)

    def _profile_for(self, url: str, media_kind: str) -> dict[str, Any]:
        profile = self.profiles.get(profile_key(url, media_kind))
        if isinstance(profile, dict):
            return profile
        # الملفات القديمة كانت تحفظ خبرة البث المقسم تحت اسم المضيف وحده.
        # لا نعيد استخدام هذه الخبرة للملف المباشر أو للبث المحدود ذي مقياس
        # السرعة، لأن آلية الضبط مختلفة وقد تمنع معايرة النوع الجديد كلياً.
        if media_kind == MEDIA_FRAGMENTED:
            legacy = self.profiles.get(host_key(url))
            return legacy if isinstance(legacy, dict) else {}
        if media_kind == MEDIA_FINITE_FRAGMENTED:
            legacy = self.profiles.get(host_key(url))
            if (
                isinstance(legacy, dict)
                and legacy.get("last_result") == "rate_limited"
                and int(legacy.get("recommended_connections", DEFAULT_CONNECTIONS) or 1) <= 4
            ):
                # هذا سجل حظر حقيقي من النسخة القديمة، وليس سقف سرعة ناتجاً
                # عن المعايرة البطيئة الجديدة. نحوله في الذاكرة إلى خطة مقيدة.
                migrated = dict(legacy)
                migrated["rate_limit_mib"] = DEFAULT_RATE_LIMIT_MIB
                migrated["restricted"] = True
                return migrated
        return {}

    def initial_plan(
        self,
        url: str,
        media_kind: str = MEDIA_FRAGMENTED,
    ) -> ConnectionPlan:
        host = host_key(url)
        profile = self._profile_for(url, media_kind)
        if host and self._profile_is_fresh(profile):
            current_profile = int(profile.get("profile_version", 0) or 0) >= PROFILE_VERSION
            recommended = max(
                1,
                min(
                    int(profile.get("recommended_connections", DEFAULT_CONNECTIONS) or 1),
                    self.max_connections,
                ),
            )
            transport = str(profile.get("transport", NATIVE_TRANSPORT))
            restricted = bool(profile.get("restricted", False))
            rate_limit_mib = (
                max(0.0, float(profile.get("rate_limit_mib", 0) or 0))
                if restricted
                else 0
            )
            if not current_profile and media_kind == MEDIA_DIRECT:
                recommended = max(
                    recommended,
                    min(DEFAULT_DIRECT_CONNECTIONS, self.max_connections),
                )
            if transport == SEQUENTIAL_TRANSPORT:
                recommended = 1
            if rate_limit_mib > 0:
                # احترم آخر عدد اتصالات حفظه المتحكم؛ سقف السرعة يطبق على كل
                # عامل تنزيل، ولذلك لا يجوز رفع اتصال واحد محفوظ إلى اتصالين.
                recommended = max(1, min(recommended, self.max_connections))
                transport = NATIVE_TRANSPORT
            saved_probe_allowed = profile.get("probe_allowed")
            if restricted and profile.get("last_result") == "rate_limited":
                if saved_probe_allowed is None:
                    probe_allowed = recommended == 1 and rate_limit_mib > 0
                else:
                    probe_allowed = bool(saved_probe_allowed)
            else:
                probe_allowed = (
                    not current_profile
                    or self._profile_needs_probe(profile)
                )
            return ConnectionPlan(
                host=host,
                connections=recommended,
                source="known-profile",
                transport=transport,
                rate_limit_mib=rate_limit_mib,
                media_kind=media_kind,
                probe_allowed=probe_allowed,
            )

        default_connections = (
            min(DEFAULT_DIRECT_CONNECTIONS, self.max_connections)
            if media_kind == MEDIA_DIRECT
            else min(DEFAULT_CONNECTIONS, self.max_connections)
        )
        return ConnectionPlan(
            host=host,
            connections=max(1, default_connections),
            source="new-profile",
            media_kind=media_kind,
            probe_allowed=True,
        )

    def initial_finite_hls_plan(self, url: str) -> ConnectionPlan:
        """اختيار خطة للبث المسجل دون فرض اتصال واحد على الخوادم المفتوحة."""
        host = host_key(url)
        profile = self._profile_for(url, MEDIA_FINITE_FRAGMENTED)
        if host and self._profile_is_fresh(profile):
            current_profile = int(profile.get("profile_version", 0) or 0) >= PROFILE_VERSION
            legacy_rate = max(0.0, float(profile.get("rate_limit_mib", 0) or 0))
            restricted = bool(profile.get("restricted", False)) or (
                not current_profile
                and 0 < legacy_rate <= 4
            )
            saved_rate = (
                legacy_rate
                if restricted
                else 0
            )
            saved_connections = max(
                1,
                min(
                    int(profile.get("recommended_connections", DEFAULT_CONNECTIONS) or 1),
                    self.max_connections,
                ),
            )
            if saved_rate > 0:
                saved_connections = 1
            elif not current_profile:
                saved_connections = max(
                    saved_connections,
                    min(DEFAULT_CONNECTIONS, self.max_connections),
                )
            return ConnectionPlan(
                host=host,
                connections=saved_connections,
                source="known-profile",
                transport=NATIVE_TRANSPORT,
                rate_limit_mib=saved_rate,
                media_kind=MEDIA_FINITE_FRAGMENTED,
                probe_allowed=(
                    False
                    if restricted
                    else (
                        not current_profile
                        or self._profile_needs_probe(profile)
                    )
                ),
            )
        return ConnectionPlan(
            host=host,
            connections=min(DEFAULT_CONNECTIONS, self.max_connections),
            source="new-profile",
            transport=NATIVE_TRANSPORT,
            rate_limit_mib=0,
            media_kind=MEDIA_FINITE_FRAGMENTED,
            probe_allowed=True,
        )

    def next_probe_plan(
        self,
        url: str,
        connections: int,
        transport: str = NATIVE_TRANSPORT,
        rate_limit_mib: float = 0,
        media_kind: str = MEDIA_FRAGMENTED,
    ) -> ConnectionPlan:
        # سقف السرعة مسار حماية لا يُستخدم إلا بعد ثبوت أن المضيف مقيد.
        # البث المسجل المفتوح يرفع اتصالات الأجزاء مثل بقية البثوص.
        if rate_limit_mib > 0:
            next_rate = next_rate_limit_step(rate_limit_mib)
            return ConnectionPlan(
                host=host_key(url),
                connections=1,
                source="automatic-probe",
                transport=NATIVE_TRANSPORT,
                rate_limit_mib=next_rate,
                media_kind=media_kind,
                probe_allowed=next_rate > int(rate_limit_mib or 0),
            )
        next_connections = next_connection_step(connections, self.max_connections)
        return ConnectionPlan(
            host=host_key(url),
            connections=next_connections,
            source="automatic-probe",
            transport=transport,
            rate_limit_mib=0,
            media_kind=media_kind,
            probe_allowed=next_connections > int(connections or 1),
        )

    def record_success(
        self,
        url: str,
        connections: int,
        transport: str = NATIVE_TRANSPORT,
        rate_limit_mib: float = 0,
        media_kind: str = MEDIA_FRAGMENTED,
        throughput_mib: float = 0,
        video_connections: int = 0,
        audio_connections: int = 0,
    ) -> None:
        key = profile_key(url, media_kind)
        if not key:
            return
        transport = SEQUENTIAL_TRANSPORT if transport == SEQUENTIAL_TRANSPORT else NATIVE_TRANSPORT
        rate_limit_mib = max(0.0, float(rate_limit_mib or 0))
        safe_connections = (
            1
            if transport == SEQUENTIAL_TRANSPORT
            else (
                max(1, int(connections))
                if media_kind == MEDIA_FRAGMENTED
                else max(1, min(int(connections), self.max_connections))
            )
        )
        self.profiles[key] = {
            "profile_version": PROFILE_VERSION,
            "recommended_connections": safe_connections,
            "last_successful_connections": safe_connections,
            "last_result": "success",
            "consecutive_rate_limits": 0,
            "transport": transport,
            "rate_limit_mib": rate_limit_mib,
            "restricted": rate_limit_mib > 0,
            "throughput_mib": max(0.0, float(throughput_mib or 0)),
            "video_connections": max(0, int(video_connections or 0)),
            "audio_connections": max(0, int(audio_connections or 0)),
            "probe_allowed": False,
            "updated_at": self._now().isoformat(),
        }

    def record_rate_limit(
        self,
        url: str,
        connections: int,
        transport: str = NATIVE_TRANSPORT,
        rate_limit_mib: float = 0,
        allow_sequential: bool = True,
        media_kind: str = MEDIA_FRAGMENTED,
        fallback_connections: int | None = None,
        fallback_rate_limit_mib: float | None = None,
        cooldown_seconds: int | None = None,
        retry_after_seconds: int | None = None,
        probe_allowed: bool = False,
    ) -> ConnectionPlan:
        key = profile_key(url, media_kind)
        current = (
            max(1, int(connections))
            if media_kind == MEDIA_FRAGMENTED
            else max(1, min(int(connections), self.max_connections))
        )
        current_rate = max(0.0, float(rate_limit_mib or 0))
        previous = self._profile_for(url, media_kind)
        consecutive = int(previous.get("consecutive_rate_limits", 0) or 0) + 1
        next_transport = transport
        reduced = current
        next_rate = current_rate

        if fallback_connections is not None or fallback_rate_limit_mib is not None:
            requested_fallback = int(fallback_connections or current)
            reduced = (
                max(1, requested_fallback)
                if media_kind == MEDIA_FRAGMENTED
                else max(1, min(requested_fallback, self.max_connections))
            )
            next_rate = max(
                0.0,
                float(
                    current_rate
                    if fallback_rate_limit_mib is None
                    else fallback_rate_limit_mib
                ),
            )
            next_transport = NATIVE_TRANSPORT
        elif transport == SEQUENTIAL_TRANSPORT:
            reduced, next_rate = 1, 0
        elif current_rate > RATE_LIMIT_STEPS_MIB[0]:
            reduced, next_rate = 1, lower_rate_limit_step(current_rate)
        elif media_kind == MEDIA_FINITE_FRAGMENTED and current > 1:
            # أول 429 في بث مسجل يعني أن الخادم حساس لمعدل الأجزاء. القفز
            # مباشرة إلى اتصال واحد مضبوط يوفر سلسلة 16→8→4→2 البطيئة.
            reduced, next_rate = 1, DEFAULT_RATE_LIMIT_MIB
        elif current > 1:
            reduced = multiplicative_connection_fallback(current, self.max_connections)
            if reduced <= 1:
                next_rate = DEFAULT_RATE_LIMIT_MIB
        elif current_rate <= 0:
            reduced, next_rate = 1, DEFAULT_RATE_LIMIT_MIB
        elif allow_sequential:
            reduced, next_rate = 1, 0
            next_transport = SEQUENTIAL_TRANSPORT

        cooldown = (
            max(0, int(cooldown_seconds))
            if cooldown_seconds is not None
            else rate_limit_cooldown_seconds(consecutive, retry_after_seconds)
        )
        if key:
            self.profiles[key] = {
                "profile_version": PROFILE_VERSION,
                "recommended_connections": reduced,
                "last_successful_connections": previous.get("last_successful_connections"),
                "last_result": "rate_limited",
                "consecutive_rate_limits": consecutive,
                "transport": next_transport,
                "rate_limit_mib": next_rate,
                "restricted": True,
                "throughput_mib": previous.get("throughput_mib", 0),
                "probe_allowed": bool(probe_allowed),
                "updated_at": self._now().isoformat(),
            }
        return ConnectionPlan(
            host=host_key(url),
            connections=reduced,
            source="rate-limit-fallback",
            cooldown_seconds=cooldown,
            transport=next_transport,
            rate_limit_mib=next_rate,
            media_kind=media_kind,
            probe_allowed=bool(probe_allowed),
        )
