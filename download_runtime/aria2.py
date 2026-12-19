"""Small, testable aria2 integration helpers.

The desktop application keeps aria2 optional.  When the executable is present,
yt-dlp can delegate direct HTTP/HTTPS files to it while fragmented streams stay
on yt-dlp's native downloader.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
import re
import subprocess
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse


ARIA2_DEFAULT_CONNECTIONS = 8
ARIA2_MAX_CONNECTIONS = 16
ARIA2_MIN_SPLIT_SIZE = "1M"
YOUTUBE_NATIVE_HOSTS = (
    "youtube.com",
    "youtube-nocookie.com",
    "youtu.be",
    "googlevideo.com",
)
PUBLIC_BITTORRENT_TRACKERS = (
    "udp://tracker.opentrackr.org:1337/announce",
    "udp://open.stealth.si:80/announce",
    "udp://tracker.torrent.eu.org:451/announce",
    "udp://tracker.bittor.pw:1337/announce",
    "udp://public.popcorn-tracker.org:6969/announce",
    "udp://tracker.dler.org:6969/announce",
    "udp://exodus.desync.com:6969/announce",
    "udp://open.demonii.com:1337/announce",
    "http://tracker.opentrackr.org:1337/announce",
    "https://tracker.tamersunion.org:443/announce",
)


@dataclass(frozen=True)
class TorrentProgressSnapshot:
    percent: float
    downloaded_str: str
    total_str: str
    download_speed: str
    upload_speed: str
    eta: str
    peers: int
    seeders: int
    is_metadata_phase: bool = False


def clamp_aria2_connections(value: int) -> int:
    """Keep the per-server connection count inside aria2's practical range."""

    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = ARIA2_DEFAULT_CONNECTIONS
    return max(1, min(parsed, ARIA2_MAX_CONNECTIONS))


def build_ytdlp_aria2_args(
    executable: str,
    connections: int = ARIA2_DEFAULT_CONNECTIONS,
    max_download_limit: Any = "0",
) -> list[str]:
    """Build yt-dlp arguments for direct files without affecting HLS/DASH."""

    raw_path = str(executable or "").strip()
    if not raw_path:
        return []
    path = os.path.abspath(raw_path)
    count = clamp_aria2_connections(connections)
    dl_limit = normalize_aria2_speed_limit(max_download_limit)
    downloader_args = (
        f"aria2c:-x {count} -s {count} -k {ARIA2_MIN_SPLIT_SIZE} "
        "--continue=true --max-tries=5 --retry-wait=2 "
        "--file-allocation=none --summary-interval=1"
    )
    if dl_limit != "0":
        downloader_args += (
            f" --max-overall-download-limit={dl_limit}"
            f" --max-download-limit={dl_limit}"
        )
    return [
        "--downloader",
        path,
        "--downloader",
        "dash,m3u8:native",
        "--downloader-args",
        downloader_args,
    ]


def should_use_aria2_for_url(url: str) -> bool:
    """Keep YouTube-family downloads on yt-dlp's faster native transport."""

    host = (urlparse(str(url or "")).hostname or "").lower().rstrip(".")
    if not host:
        return True
    return not any(
        host == native_host or host.endswith(f".{native_host}")
        for native_host in YOUTUBE_NATIVE_HOSTS
    )


def select_windows_release_asset(release: dict[str, Any]) -> dict[str, Any] | None:
    """Select the official 64-bit Windows archive from a GitHub release."""

    assets = release.get("assets", []) if isinstance(release, dict) else []
    candidates = []
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name", "")).lower()
        url = str(asset.get("browser_download_url", ""))
        if not url or not name.endswith(".zip"):
            continue
        if "win-64bit" in name and "aria2" in name:
            candidates.append(asset)
    if not candidates:
        return None
    return sorted(candidates, key=lambda item: str(item.get("name", "")))[0]


def find_aria2_member(member_names: list[str]) -> str | None:
    """Return a safe archive member ending with aria2c.exe."""

    for member in member_names:
        normalized = str(member).replace("\\", "/")
        parts = [part for part in normalized.split("/") if part]
        if not parts or any(part in {".", ".."} for part in parts):
            continue
        if parts[-1].lower() == "aria2c.exe":
            return member
    return None


def is_magnet_url(value: Any) -> bool:
    """Return True if value is a BitTorrent magnet URI."""

    text = str(value or "").strip()
    if not text.lower().startswith("magnet:?"):
        return False
    return "xt=urn:bt" in text.lower()


def is_torrent_file_source(value: Any) -> bool:
    """Return True if value is a local .torrent path or remote .torrent URL."""

    text = str(value or "").strip()
    if not text or is_magnet_url(text):
        return False
    parsed = urlparse(text)
    if parsed.scheme.lower() in ("http", "https"):
        return parsed.path.lower().endswith(".torrent")
    return text.lower().endswith(".torrent")


def is_torrent_source(value: Any) -> bool:
    """Return True if value is either a magnet link or a .torrent source."""

    return is_magnet_url(value) or is_torrent_file_source(value)


def extract_magnet_display_name(value: Any) -> str:
    """Extract a readable display name from a magnet URI or .torrent path."""

    text = str(value or "").strip()
    if is_magnet_url(text):
        query = text.split("?", 1)[1] if "?" in text else ""
        params = parse_qs(query)
        dn_list = params.get("dn") or params.get("DN")
        if dn_list and dn_list[0].strip():
            return unquote(dn_list[0].strip())
        xt_list = params.get("xt") or params.get("XT")
        if xt_list and xt_list[0].strip():
            infohash = xt_list[0].strip().split(":")[-1]
            if infohash:
                return f"Magnet-{infohash[:12]}"
        return "Magnet-Download"
    parsed = urlparse(text)
    if parsed.scheme.lower() in ("http", "https"):
        base = os.path.basename(unquote(parsed.path))
    else:
        base = os.path.basename(text)
    if base.lower().endswith(".torrent"):
        base = base[:-8]
    return base.strip() or "Torrent-Download"


def normalize_aria2_speed_limit(value: Any) -> str:
    """Normalize user speed limit input into an aria2 speed string ('0', '500K', '2M')."""

    text = str(value if value is not None else "").strip().upper()
    if not text or text in {"0", "0B", "0K", "0M", "0G", "UNLIMITED", "NONE", "OFF", "FULL"}:
        return "0"
    match = re.fullmatch(
        r"(\d+(?:\.\d+)?)\s*(?:([KMG])(?:IB|B)?|(B))?(?:\s*(?:/S|PS))?",
        text,
    )
    if not match:
        return "0"
    amount = float(match.group(1))
    if amount <= 0:
        return "0"
    if match.group(3) == "B":
        amount /= 1024.0
        unit = "K"
    else:
        unit = match.group(2) or "K"
    if unit == "G":
        amount *= 1024
        unit = "M"
    if unit == "M":
        if amount < 1:
            return f"{max(1, int(round(amount * 1024)))}K"
        if amount.is_integer():
            return f"{int(amount)}M"
        return f"{int(round(amount * 1024))}K"
    return f"{max(1, int(round(amount)))}K"


def parse_speed_limit_bytes_per_sec(value: Any) -> int:
    """Convert user speed limit input into exact bytes/sec (0 = unlimited)."""

    normalized = normalize_aria2_speed_limit(value)
    if normalized == "0":
        return 0
    if normalized.endswith("M"):
        return int(normalized[:-1]) * 1024 * 1024
    if normalized.endswith("K"):
        return int(normalized[:-1]) * 1024
    return 0


def build_aria2_torrent_command(
    executable: str,
    source: str,
    output_dir: str,
    max_download_limit: Any = "0",
    max_upload_limit: Any = "0",
    seed_time: str = "0",
    extra_trackers: tuple[str, ...] = PUBLIC_BITTORRENT_TRACKERS,
) -> list[str]:
    """Build full-speed P2P BitTorrent/Magnet command for aria2c."""

    exe_path = os.path.abspath(str(executable or "aria2c").strip())
    target_dir = os.path.abspath(str(output_dir or ".").strip())
    dl_limit = normalize_aria2_speed_limit(max_download_limit)
    ul_limit = normalize_aria2_speed_limit(max_upload_limit)
    command = [
        exe_path,
        f"--dir={target_dir}",
        "--continue=true",
        "--file-allocation=none",
        "--follow-torrent=true",
        "--enable-dht=true",
        "--bt-enable-lpd=true",
        "--enable-peer-exchange=true",
        "--bt-max-peers=0",
        "--bt-request-peer-speed-limit=10M",
        "--bt-tracker-connect-timeout=10",
        "--bt-tracker-timeout=15",
        f"--seed-time={seed_time}",
        f"--max-overall-download-limit={dl_limit}",
        f"--max-download-limit={dl_limit}",
        f"--max-overall-upload-limit={ul_limit}",
        f"--max-upload-limit={ul_limit}",
        "--summary-interval=1",
        "--console-log-level=notice",
        "--human-readable=true",
    ]
    if extra_trackers:
        command.append(f"--bt-tracker={','.join(extra_trackers)}")
    command.append(str(source).strip())
    return command


def parse_aria2_show_files_output(output: str, fallback_title: str = "Torrent") -> dict[str, Any]:
    """Parse output of `aria2c --show-files=true <file.torrent>`."""

    text = str(output or "")
    name_match = re.search(r"^Name:\s*(.+)$", text, flags=re.MULTILINE)
    total_match = re.search(r"^Total Length:\s*([^\r\n]+)$", text, flags=re.MULTILINE)
    files: list[dict[str, str]] = []
    total_size_bytes = 0
    for match in re.finditer(
        r"^\s*(\d+)\|\s*([^\r\n]+)\r?\n\s*\|\s*([^\r\n]+)",
        text,
        flags=re.MULTILINE,
    ):
        idx, path_str, size_str = match.group(1), match.group(2).strip(), match.group(3).strip()
        if path_str.lower() == "path":
            continue
        bytes_match = re.search(r"\(([\d,]+)\)", size_str)
        if bytes_match:
            try:
                total_size_bytes += int(bytes_match.group(1).replace(",", ""))
            except ValueError:
                pass
        files.append(
            {
                "index": idx,
                "path": path_str,
                "size": size_str,
            }
        )
    title = (name_match.group(1).strip() if name_match else "") or fallback_title
    if not name_match and files:
        first_path = files[0]["path"].replace("\\", "/").lstrip("./")
        first_part = first_path.split("/")[0].strip()
        if first_part:
            title = first_part
    total_size_str = total_match.group(1).strip() if total_match else "--"
    return {
        "kind": "torrent",
        "title": title,
        "name": title,
        "total_size_str": total_size_str,
        "total_size_bytes": total_size_bytes,
        "file_count": len(files),
        "files": files,
    }


def inspect_torrent_source(
    executable: str,
    source: str,
    timeout: int = 15,
) -> dict[str, Any]:
    """Inspect a magnet link or .torrent file and return structured metadata."""

    raw_source = str(source or "").strip()
    fallback_title = extract_magnet_display_name(raw_source)
    if is_magnet_url(raw_source):
        return {
            "kind": "magnet",
            "title": fallback_title,
            "total_size_str": "Magnet P2P (Resolved on start)",
            "file_count": 0,
            "files": [],
        }
    if os.path.isfile(raw_source) and executable and os.path.isfile(executable):
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        try:
            proc = subprocess.run(
                [executable, "--show-files=true", raw_source],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                creationflags=creationflags,
            )
            if proc.returncode == 0 and proc.stdout:
                return parse_aria2_show_files_output(proc.stdout, fallback_title=fallback_title)
        except Exception:
            pass
    return {
        "kind": "torrent",
        "title": fallback_title,
        "total_size_str": "Torrent Package",
        "file_count": 0,
        "files": [],
    }


def parse_aria2_torrent_output(line: str) -> TorrentProgressSnapshot | None:
    """Parse real-time aria2 BitTorrent/Magnet status lines including real Seeders (SD) and Peers (CN)."""

    text = str(line or "").strip()
    if "[#" not in text or "]" not in text:
        return None
    bracket_match = re.search(r"\[#\w+\s+([^\]]+)\]", text)
    if not bracket_match:
        return None
    body = bracket_match.group(1).strip()
    is_meta = "METADATA" in body.upper()
    ratio_match = re.search(
        r"([\d.]+(?:B|KiB|MiB|GiB|KB|MB|GB))/([\d.]+(?:B|KiB|MiB|GiB|KB|MB|GB))\((\d+(?:\.\d+)?)%\)",
        body,
        flags=re.IGNORECASE,
    )
    if ratio_match:
        downloaded_str = ratio_match.group(1)
        total_str = ratio_match.group(2)
        percent = float(ratio_match.group(3))
        if total_str.upper() == "0B":
            is_meta = True
    else:
        pct_match = re.search(r"\((\d+(?:\.\d+)?)%\)", body)
        percent = float(pct_match.group(1)) if pct_match else 0.0
        downloaded_str = "0B"
        total_str = "--"

    cn_match = re.search(r"\bCN:(\d+)", body, flags=re.IGNORECASE)
    sd_match = re.search(r"\bSD:(\d+)", body, flags=re.IGNORECASE)
    dl_match = re.search(r"\bDL:([\d.]+(?:B|KiB|MiB|GiB|KB|MB|GB))", body, flags=re.IGNORECASE)
    ul_match = re.search(r"\bUL:([\d.]+(?:B|KiB|MiB|GiB|KB|MB|GB))", body, flags=re.IGNORECASE)
    eta_match = re.search(r"\bETA:([0-9a-zA-Z:]+)", body)

    peers = int(cn_match.group(1)) if cn_match else 0
    seeders = int(sd_match.group(1)) if sd_match else 0
    dl_speed = f"{dl_match.group(1)}/s" if dl_match else "0B/s"
    ul_speed = f"{ul_match.group(1)}/s" if ul_match else "0B/s"
    eta = eta_match.group(1) if eta_match else "--"

    return TorrentProgressSnapshot(
        percent=max(0.0, min(100.0, percent)),
        downloaded_str=downloaded_str,
        total_str=total_str,
        download_speed=dl_speed,
        upload_speed=ul_speed,
        eta=eta,
        peers=peers,
        seeders=seeders,
        is_metadata_phase=is_meta,
    )

