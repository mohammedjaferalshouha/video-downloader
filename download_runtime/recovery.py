"""Pure recovery policies for finite fragmented media."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
import math
import re
from typing import Any, TextIO


RECOVERY_DEMUX_ERROR = "demux_error"
RECOVERY_RATE_LIMIT = "rate_limit"
RECOVERY_SKIPPED_SEGMENT = "skipped_segment"
RECOVERY_UNAVAILABLE_FRAGMENT = "unavailable_fragment"

FATAL_RECOVERY_FAILURES = frozenset(
    {
        RECOVERY_DEMUX_ERROR,
    }
)

RECOVERY_DURATION_TOLERANCE_SECONDS = 0.25
RECOVERY_RECONNECT_TOTAL_DELAY_SECONDS = 600

_SKIPPED_SEGMENT_PATTERNS = (
    re.compile(
        r"\bsegment\s+\d+(?:\s+of\s+playlist\s+\d+)?\s+"
        r"failed\s+too\s+many\s+times\s*,?\s*skipping\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bskipping\s+(?:segment|fragment)\s+\d+\b",
        re.IGNORECASE,
    ),
)

_RATE_LIMIT_PATTERNS = (
    re.compile(r"\bhttp(?:/\d(?:\.\d)?|\s+error)?\s+429\b", re.IGNORECASE),
    re.compile(r"\bserver\s+returned\s+429\b", re.IGNORECASE),
    re.compile(r"\btoo\s+many\s+requests\b", re.IGNORECASE),
)

_AUDIO_SAMPLES_PER_PACKET = {
    "aac": 1024,
    "ac3": 1536,
}


def is_recovery_rate_limit_output(line: str) -> bool:
    """Recognize real HTTP 429 output without matching unrelated fragment numbers."""
    text = str(line or "")
    return any(pattern.search(text) for pattern in _RATE_LIMIT_PATTERNS)


def classify_recovery_output(line: str) -> str:
    """Classify recovery output without treating benign timestamp resets as fatal."""
    text = str(line or "")
    lowered = text.lower()
    if any(pattern.search(text) for pattern in _SKIPPED_SEGMENT_PATTERNS):
        return RECOVERY_SKIPPED_SEGMENT
    if "error during demuxing" in lowered:
        return RECOVERY_DEMUX_ERROR
    if is_recovery_rate_limit_output(text):
        return RECOVERY_RATE_LIMIT
    return ""


def build_recovery_stream_selection_args() -> tuple[str, ...]:
    """Keep automatic best-stream selection while excluding subtitle and data tracks."""
    return (
        "-sn",
        "-dn",
    )


def build_ffmpeg_reconnect_args() -> tuple[str, ...]:
    """Bound reconnects while honoring a server-provided Retry-After delay."""
    return (
        "-reconnect",
        "1",
        "-reconnect_streamed",
        "1",
        "-reconnect_on_network_error",
        "1",
        "-reconnect_on_http_error",
        "429,5xx",
        "-respect_retry_after",
        "1",
        "-reconnect_max_retries",
        "6",
        "-reconnect_delay_max",
        "300",
        "-reconnect_delay_total_max",
        str(RECOVERY_RECONNECT_TOTAL_DELAY_SECONDS),
    )


def recovery_process_timeout_seconds(expected_duration_seconds: object) -> float:
    """Allow bounded reconnect waits in addition to the finite media duration."""
    expected_duration = _positive_finite_float(expected_duration_seconds)
    return min(
        6 * 60 * 60,
        max(
            RECOVERY_RECONNECT_TOTAL_DELAY_SECONDS + 120,
            expected_duration * 3 + 120,
        ),
    )


def build_fragment_safety_args(is_hls: bool) -> tuple[str, ...]:
    """Reject incomplete fragmented output and remux HLS MPEG-TS streams to MP4."""
    if is_hls:
        return (
            "--hls-use-mpegts",
            "--remux-video",
            "mp4",
            "--abort-on-unavailable-fragments",
        )
    return ("--abort-on-unavailable-fragments",)


def choose_fragment_failure_kind(
    rate_limited: bool,
    unavailable_fragment: bool,
) -> str:
    """Keep server backoff ahead of missing-fragment recovery."""
    if rate_limited:
        return RECOVERY_RATE_LIMIT
    if unavailable_fragment:
        return RECOVERY_UNAVAILABLE_FRAGMENT
    return ""


@dataclass
class FragmentRetryTracker:
    """Keep retry budgets independent for each missing fragment number."""

    _attempts: dict[str, int] = field(default_factory=dict)

    @staticmethod
    def _key(fragment_number: int | None) -> str:
        if fragment_number is None:
            return "unknown"
        try:
            return str(int(fragment_number))
        except (TypeError, ValueError):
            return "unknown"

    def current_attempt(self, fragment_number: int | None) -> int:
        return max(0, int(self._attempts.get(self._key(fragment_number), 0)))

    def record_retry(self, fragment_number: int | None) -> int:
        key = self._key(fragment_number)
        next_attempt = self.current_attempt(fragment_number) + 1
        self._attempts[key] = next_attempt
        return next_attempt


@dataclass(frozen=True, slots=True)
class RecoveryMediaExpectation:
    """Source facts required to prove that a recovered file is complete."""

    duration_seconds: float
    video_frame_rate: float
    requires_audio: bool
    audio_codec: str = ""
    audio_sample_rate: int = 0
    audio_samples_per_packet: int = 0
    duration_tolerance_seconds: float = RECOVERY_DURATION_TOLERANCE_SECONDS


def with_fragment_duration_tolerance(
    expectation: RecoveryMediaExpectation | None,
    total_fragments: object,
) -> RecoveryMediaExpectation | None:
    """Derive bounded HLS duration tolerance from the average fragment duration."""

    if not isinstance(expectation, RecoveryMediaExpectation):
        return expectation
    fragment_count = _positive_int(total_fragments)
    expected_duration = _positive_finite_float(expectation.duration_seconds)
    if not fragment_count or not expected_duration:
        return expectation
    average_fragment_duration = expected_duration / fragment_count
    tolerance = min(
        10.0,
        max(
            RECOVERY_DURATION_TOLERANCE_SECONDS,
            average_fragment_duration,
        ),
    )
    return replace(expectation, duration_tolerance_seconds=tolerance)


def choose_richer_recovery_expectation(
    existing: object,
    candidate: object,
) -> RecoveryMediaExpectation | None:
    """Prefer positive audio evidence and never downgrade it to video-only."""
    existing_expectation = (
        existing if isinstance(existing, RecoveryMediaExpectation) else None
    )
    candidate_expectation = (
        candidate if isinstance(candidate, RecoveryMediaExpectation) else None
    )
    if candidate_expectation is None:
        return existing_expectation
    if existing_expectation is None:
        return candidate_expectation
    if (
        candidate_expectation.requires_audio
        and not existing_expectation.requires_audio
    ):
        return candidate_expectation
    return existing_expectation


@dataclass(frozen=True, slots=True)
class RecoveryOutputEvent:
    """Independent fatal and rate-limit signals found in one output line."""

    fatal_kind: str = ""
    rate_limited: bool = False
    retry_after_seconds: int = 0


@dataclass(slots=True)
class RecoveryOutputTracker:
    """Accumulate recovery failures without losing combined output signals."""

    fatal_kinds: set[str] = field(default_factory=set)
    rate_limit_lines: int = 0
    retry_after_seconds: int = 0

    def observe(self, line: str) -> RecoveryOutputEvent:
        failure_kind = classify_recovery_output(line)
        fatal_kind = (
            failure_kind if failure_kind in FATAL_RECOVERY_FAILURES else ""
        )
        rate_limited = is_recovery_rate_limit_output(line)
        retry_after_match = re.search(
            r"\bretry-after\s*:\s*(\d+)\b",
            str(line or ""),
            re.IGNORECASE,
        )
        retry_after_seconds = (
            int(retry_after_match.group(1)) if retry_after_match else 0
        )
        if fatal_kind:
            self.fatal_kinds.add(fatal_kind)
        if rate_limited:
            self.rate_limit_lines += 1
        self.retry_after_seconds = max(
            self.retry_after_seconds,
            retry_after_seconds,
        )
        return RecoveryOutputEvent(
            fatal_kind=fatal_kind,
            rate_limited=rate_limited,
            retry_after_seconds=retry_after_seconds,
        )

    @property
    def has_fatal_error(self) -> bool:
        return bool(self.fatal_kinds)

    @property
    def rate_limited(self) -> bool:
        return self.rate_limit_lines > 0


def finish_recovery_output_reader(
    done_event: Any,
    reader_thread: Any,
    output_stream: TextIO | None,
    timeout_seconds: float = 1.0,
) -> bool:
    """Return true only when output ended before a forced pipe closure."""
    completed_naturally = bool(done_event.wait(timeout_seconds))
    if completed_naturally:
        return True
    try:
        if output_stream is not None:
            output_stream.close()
    except (OSError, ValueError):
        pass
    reader_thread.join(timeout_seconds)
    return False


def _positive_finite_float(value: Any) -> float:
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(number) or number <= 0:
        return 0.0
    return number


def _positive_int(value: Any) -> int:
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(number) or number <= 0:
        return 0
    return int(number)


def _frame_rate(value: Any) -> float:
    text = str(value or "").strip()
    if not text or text in {"0", "0/0", "N/A"}:
        return 0.0
    if "/" in text:
        numerator, denominator = text.split("/", 1)
        denominator_value = _positive_finite_float(denominator)
        if not denominator_value:
            return 0.0
        return _positive_finite_float(numerator) / denominator_value
    return _positive_finite_float(text)


def _normalized_audio_codec(value: Any) -> str:
    codec = str(value or "").strip().lower()
    if codec in {"mp4a.40.2", "mp4a.40.5", "mp4a.40.29"}:
        return "aac"
    if codec in {"ac-3", "ac3"}:
        return "ac3"
    if codec in {"ec-3", "eac3"}:
        return "eac3"
    if codec.startswith("mp3"):
        return "mp3"
    return codec


def _audio_samples_per_packet(stream: Mapping[str, Any]) -> int:
    observed_samples = _positive_int(stream.get("samples_per_packet"))
    if observed_samples:
        return observed_samples
    codec = _normalized_audio_codec(stream.get("codec_name"))
    if codec == "aac":
        raw_codec = str(stream.get("codec_name") or "").strip().lower()
        profile = str(stream.get("profile") or "").strip().lower()
        if (
            raw_codec.endswith((".40.5", ".40.29"))
            or "he-aac" in profile
            or profile.startswith("he")
        ):
            return 2048
    return _AUDIO_SAMPLES_PER_PACKET.get(codec, 0)


def _observed_audio_samples_per_packet(
    source_data: Mapping[str, Any],
    audio_stream: Mapping[str, Any],
    sample_rate: int,
) -> int | None:
    """Return fixed packet geometry when a bounded source packet sample proves it."""
    packets = source_data.get("packets")
    if not isinstance(packets, list):
        return None
    stream_index = audio_stream.get("index")
    if stream_index is None:
        return 0
    observed_samples = []
    for packet in packets:
        if not isinstance(packet, Mapping):
            continue
        if str(packet.get("stream_index")) != str(stream_index):
            continue
        duration_time = _positive_finite_float(packet.get("duration_time"))
        if not duration_time:
            continue
        sample_count = duration_time * sample_rate
        rounded_sample_count = round(sample_count)
        if (
            rounded_sample_count <= 0
            or abs(sample_count - rounded_sample_count) > 1
        ):
            return 0
        observed_samples.append(rounded_sample_count)
    if len(observed_samples) < 3 or len(set(observed_samples)) != 1:
        return 0
    return observed_samples[0]


def _source_streams(source_data: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    streams = source_data.get("streams")
    if isinstance(streams, list):
        return [stream for stream in streams if isinstance(stream, Mapping)]

    formats = source_data.get("formats")
    if not isinstance(formats, list):
        return []
    normalized = []
    for item in formats:
        if not isinstance(item, Mapping):
            continue
        video_codec = str(item.get("vcodec") or "").lower()
        audio_codec = str(item.get("acodec") or "").lower()
        if video_codec and video_codec != "none":
            normalized.append(
                {
                    "codec_type": "video",
                    "codec_name": video_codec,
                    "width": item.get("width"),
                    "height": item.get("height"),
                    "bit_rate": item.get("vbr") or item.get("tbr"),
                    "avg_frame_rate": item.get("fps"),
                    "r_frame_rate": item.get("fps"),
                }
            )
        if audio_codec and audio_codec != "none":
            normalized.append(
                {
                    "codec_type": "audio",
                    "codec_name": audio_codec,
                    "sample_rate": item.get("asr"),
                    "bit_rate": item.get("abr") or item.get("tbr"),
                    "channels": item.get("audio_channels"),
                    "profile": item.get("format_note"),
                }
            )
    return normalized


def extract_recovery_media_expectation(
    source_data: object,
    fallback_duration_seconds: object = 0,
) -> RecoveryMediaExpectation | None:
    """Extract URL-bound source facts needed for strict recovery validation."""
    if not isinstance(source_data, Mapping):
        return None
    duration = extract_media_duration_seconds(
        source_data,
        source_data.get("duration") or fallback_duration_seconds,
    )
    streams = _source_streams(source_data)
    video_streams = [
        stream for stream in streams if stream.get("codec_type") == "video"
    ]
    if not duration or not video_streams:
        return None
    video = max(
        video_streams,
        key=lambda stream: _positive_int(stream.get("width"))
        * _positive_int(stream.get("height")),
    )
    frame_rate = _frame_rate(video.get("avg_frame_rate"))
    if not frame_rate:
        frame_rate = _frame_rate(video.get("r_frame_rate"))
    if not frame_rate:
        return None

    audio_streams = [
        stream for stream in streams if stream.get("codec_type") == "audio"
    ]
    if not audio_streams:
        if source_data.get("has_audio") is False:
            return RecoveryMediaExpectation(duration, frame_rate, False)
        return None
    audio = max(
        audio_streams,
        key=lambda stream: _positive_int(stream.get("channels")),
    )
    audio_codec = _normalized_audio_codec(audio.get("codec_name"))
    if audio_codec == "eac3":
        # E-AC-3 can vary the number of audio blocks per sync frame.
        return None
    sample_rate = _positive_int(audio.get("sample_rate"))
    observed_samples_per_packet = _observed_audio_samples_per_packet(
        source_data,
        audio,
        sample_rate,
    )
    if observed_samples_per_packet is None:
        samples_per_packet = _audio_samples_per_packet(audio)
    else:
        samples_per_packet = observed_samples_per_packet
    if not samples_per_packet or not sample_rate:
        return None
    return RecoveryMediaExpectation(
        duration,
        frame_rate,
        True,
        audio_codec,
        sample_rate,
        samples_per_packet,
    )


def extract_media_duration_seconds(
    probe_data: object,
    fallback_duration_seconds: object = 0,
) -> float:
    """Return the longest finite duration from all trusted source facts."""
    duration_candidates = [
        _positive_finite_float(fallback_duration_seconds)
    ]
    if isinstance(probe_data, Mapping):
        format_data = probe_data.get("format")
        if isinstance(format_data, Mapping):
            duration = _positive_finite_float(format_data.get("duration"))
            if duration:
                duration_candidates.append(duration)

        streams = probe_data.get("streams")
        if isinstance(streams, list):
            duration_candidates.extend(
                _positive_finite_float(stream.get("duration"))
                for stream in streams
                if isinstance(stream, Mapping)
            )

    return max(duration_candidates, default=0.0)


def validate_native_media_probe_data(
    data: object,
    file_size_bytes: object,
) -> tuple[bool, str]:
    """Require a non-empty finite container with a readable video stream."""
    if not isinstance(data, Mapping):
        return False, "native media probe data is invalid"
    try:
        file_size = int(file_size_bytes)
    except (TypeError, ValueError):
        file_size = 0
    if file_size <= 0:
        return False, "native media file is empty"

    format_data = data.get("format")
    streams = data.get("streams")
    if not isinstance(format_data, Mapping) or not isinstance(streams, list):
        return False, "native media container metadata is incomplete"
    try:
        declared_size = int(format_data.get("size") or 0)
    except (TypeError, ValueError):
        declared_size = 0
    if declared_size <= 0 or declared_size != file_size:
        return False, "native media container size does not match the output file"
    duration = _positive_finite_float(format_data.get("duration"))
    if not duration:
        return False, "native media duration is missing or invalid"
    video_streams = [
        stream
        for stream in streams
        if isinstance(stream, Mapping) and stream.get("codec_type") == "video"
    ]
    if not video_streams:
        return False, "native media video stream is missing"
    if not all(str(stream.get("codec_name") or "").strip() for stream in video_streams):
        return False, "native media video codec is missing"
    return True, "native media structure is valid"


def validate_completed_media_probe_data(
    data: object,
    file_size_bytes: object,
) -> tuple[bool, str]:
    """Accept a finite non-empty container with readable audio or video."""
    if not isinstance(data, Mapping):
        return False, "completed media probe data is invalid"
    try:
        file_size = int(file_size_bytes)
    except (TypeError, ValueError):
        file_size = 0
    if file_size <= 0:
        return False, "completed media file is empty"

    format_data = data.get("format")
    streams = data.get("streams")
    if not isinstance(format_data, Mapping) or not isinstance(streams, list):
        return False, "completed media container metadata is incomplete"
    try:
        declared_size = int(format_data.get("size") or 0)
    except (TypeError, ValueError):
        declared_size = 0
    if declared_size <= 0 or declared_size != file_size:
        return False, "completed media container size does not match the file"
    if not _positive_finite_float(format_data.get("duration")):
        return False, "completed media duration is missing or invalid"

    media_streams = [
        stream
        for stream in streams
        if isinstance(stream, Mapping)
        and stream.get("codec_type") in {"video", "audio"}
    ]
    if not media_streams:
        return False, "completed file has no audio or video stream"
    if not all(str(stream.get("codec_name") or "").strip() for stream in media_streams):
        return False, "completed media codec is missing"
    return True, "completed media structure is valid"


def validate_recovery_probe_data(
    probe_data: object,
    expectation: RecoveryMediaExpectation | None,
) -> tuple[bool, str]:
    """Require one complete stream pair whose packet counts match the source."""
    if not isinstance(expectation, RecoveryMediaExpectation):
        return False, "source media expectations are missing or invalid"
    expected_duration = _positive_finite_float(expectation.duration_seconds)
    video_frame_rate = _positive_finite_float(
        expectation.video_frame_rate
    )
    if (
        not expected_duration
        or not video_frame_rate
        or not isinstance(expectation.requires_audio, bool)
    ):
        return False, "source media expectations are missing or invalid"
    if not isinstance(probe_data, Mapping):
        return False, "recovery probe data is invalid"

    streams = probe_data.get("streams")
    if not isinstance(streams, list):
        return False, "recovery file has no media streams"
    video_streams = [
        stream
        for stream in streams
        if isinstance(stream, Mapping) and stream.get("codec_type") == "video"
    ]
    audio_streams = [
        stream
        for stream in streams
        if isinstance(stream, Mapping) and stream.get("codec_type") == "audio"
    ]
    if len(video_streams) != 1:
        return False, "recovery file must contain exactly one video stream"
    expected_audio_streams = 1 if expectation.requires_audio else 0
    if len(audio_streams) != expected_audio_streams:
        return False, (
            "recovery file audio streams do not match the source"
        )
    output_video_frame_rate = _frame_rate(
        video_streams[0].get("avg_frame_rate")
    )
    if not output_video_frame_rate:
        output_video_frame_rate = _frame_rate(
            video_streams[0].get("r_frame_rate")
        )
    frame_rate_tolerance = max(0.01, video_frame_rate * 0.001)
    if (
        not output_video_frame_rate
        or abs(output_video_frame_rate - video_frame_rate)
        > frame_rate_tolerance
    ):
        return False, "recovery video frame rate does not match the source"

    tolerance = max(
        RECOVERY_DURATION_TOLERANCE_SECONDS,
        _positive_finite_float(expectation.duration_tolerance_seconds),
    )
    format_data = probe_data.get("format")
    actual_duration = (
        _positive_finite_float(format_data.get("duration"))
        if isinstance(format_data, Mapping)
        else 0.0
    )
    if not actual_duration:
        return False, "recovery duration is missing or invalid"
    if abs(actual_duration - expected_duration) > tolerance:
        return False, (
            "recovery duration does not match the source duration "
            f"(expected={expected_duration:.3f}s, actual={actual_duration:.3f}s, "
            f"tolerance={tolerance:.3f}s)"
        )

    for stream in [*video_streams, *audio_streams]:
        stream_duration = _positive_finite_float(stream.get("duration"))
        if not stream_duration:
            return False, "recovery stream duration is missing or invalid"
        if abs(stream_duration - expected_duration) > tolerance:
            return False, (
                "recovery stream duration does not match the source duration "
                f"(expected={expected_duration:.3f}s, actual={stream_duration:.3f}s, "
                f"tolerance={tolerance:.3f}s)"
            )

    video_packets = _positive_int(video_streams[0].get("nb_read_packets"))
    expected_video_packets = expected_duration * video_frame_rate
    minimum_video_packets = max(
        1,
        math.ceil(expected_video_packets - 1e-9),
    )
    if video_packets < minimum_video_packets:
        return False, "recovery video packet count is incomplete"

    if expectation.requires_audio:
        audio_stream = audio_streams[0]
        output_audio_codec = _normalized_audio_codec(
            audio_stream.get("codec_name")
        )
        if output_audio_codec != expectation.audio_codec:
            return False, "recovery audio codec does not match the source"
        samples_per_packet = _positive_int(
            expectation.audio_samples_per_packet
        )
        audio_sample_rate = _positive_int(expectation.audio_sample_rate)
        if not samples_per_packet or not audio_sample_rate:
            return False, "source audio packet expectations are unsupported"
        output_audio_sample_rate = _positive_int(
            audio_stream.get("sample_rate")
        )
        if output_audio_sample_rate != audio_sample_rate:
            return False, "recovery audio sample rate does not match the source"
        output_samples_per_packet = _audio_samples_per_packet(audio_stream)
        if (
            samples_per_packet in {1024, 1536, 2048}
            and output_samples_per_packet != samples_per_packet
        ):
            return False, "recovery audio profile does not match the source"
        audio_packets = _positive_int(audio_stream.get("nb_read_packets"))
        packets_per_second = audio_sample_rate / samples_per_packet
        minimum_audio_packets = max(
            1,
            math.ceil(expected_duration * packets_per_second - 1e-9),
        )
        if audio_packets < minimum_audio_packets:
            return False, "recovery audio packet count is incomplete"

    return True, "validated"


def validate_recovery_decode_output(
    progress_output: object,
    diagnostic_output: object,
    expectation: RecoveryMediaExpectation | None,
) -> tuple[bool, str]:
    """Validate fully decoded frame/sample totals reported by FFmpeg."""
    if not isinstance(expectation, RecoveryMediaExpectation):
        return False, "source media expectations are missing or invalid"
    expected_duration = _positive_finite_float(expectation.duration_seconds)
    video_frame_rate = _positive_finite_float(
        expectation.video_frame_rate
    )
    if not expected_duration or not video_frame_rate:
        return False, "source media expectations are missing or invalid"

    progress_text = str(progress_output or "")
    diagnostic_text = str(diagnostic_output or "")
    if re.search(r"(?m)^progress=end\s*$", progress_text) is None:
        return False, "recovery decode did not reach the end"

    frame_matches = re.findall(r"(?m)^frame=(\d+)\s*$", progress_text)
    if not frame_matches:
        return False, "recovery decoded video frame count is missing"
    decoded_video_frames = int(frame_matches[-1])
    minimum_video_frames = max(
        1,
        math.ceil(expected_duration * video_frame_rate - 1e-9),
    )
    if decoded_video_frames < minimum_video_frames:
        return False, "recovery decoded video frame count is incomplete"

    for field_name in ("dup_frames", "drop_frames"):
        matches = re.findall(
            rf"(?m)^{field_name}=(\d+)\s*$",
            progress_text,
        )
        if not matches or int(matches[-1]) != 0:
            return False, "recovery decode changed the video timeline"

    out_time_matches = re.findall(
        r"(?m)^out_time_us=(\d+)\s*$",
        progress_text,
    )
    if not out_time_matches:
        return False, "recovery decoded duration is missing"
    decoded_duration = int(out_time_matches[-1]) / 1_000_000
    tolerance = max(
        RECOVERY_DURATION_TOLERANCE_SECONDS,
        _positive_finite_float(expectation.duration_tolerance_seconds),
    )
    if abs(decoded_duration - expected_duration) > tolerance:
        return False, (
            "recovery decoded duration does not match the source "
            f"(expected={expected_duration:.3f}s, actual={decoded_duration:.3f}s, "
            f"tolerance={tolerance:.3f}s)"
        )

    if expectation.requires_audio:
        sample_rate = _positive_int(expectation.audio_sample_rate)
        if not sample_rate:
            return False, "source audio sample expectations are unsupported"
        sample_matches = re.findall(
            r"\bNumber of samples:\s*(\d+(?:\.\d+)?)\b",
            diagnostic_text,
            re.IGNORECASE,
        )
        if not sample_matches:
            return False, "recovery decoded audio sample count is missing"
        decoded_audio_samples = _positive_finite_float(sample_matches[-1])
        minimum_audio_samples = max(
            1,
            math.ceil(expected_duration * sample_rate - 1e-9),
        )
        if decoded_audio_samples < minimum_audio_samples:
            return False, "recovery decoded audio sample count is incomplete"

    return True, "validated"
