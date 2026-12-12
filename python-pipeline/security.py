# -*- coding: utf-8 -*-
"""
Live Sub Translator 資安防護模組 (Security Controls)

提供集中式的輸入驗證、SSRF 防護、路徑穿越防護、金鑰遮罩、
Prompt Injection 清洗、YouTube 網址白名單檢查與 Windows 檔案權限鎖定。
"""

import ipaddress
import os
import re
import socket
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Iterable, Optional
from urllib.parse import urlparse

OFFICIAL_WHISPER_MODELS = frozenset({
    "tiny", "tiny.en",
    "base", "base.en",
    "small", "small.en",
    "medium", "medium.en",
    "large-v1", "large-v2", "large-v3", "large-v3-turbo", "turbo",
    "distil-large-v2", "distil-large-v3", "distil-medium.en", "distil-small.en",
})

ALLOWED_YOUTUBE_HOSTS = frozenset({
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
})

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_HF_REPO_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_SECRET_PATTERNS = (
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"github_pat_[0-9A-Za-z_]{20,}"),
    re.compile(r"gh[pousr]_[0-9A-Za-z]{20,}"),
    re.compile(r"gsk_[0-9A-Za-z]{16,}"),
    re.compile(r"sk-or-v1-[0-9A-Za-z]{16,}"),
    re.compile(r"sk-[0-9A-Za-z_\-]{16,}"),
    re.compile(r"AQ\.[0-9A-Za-z_\-\.]{16,}"),
    re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9_\-\.]{12,}"),
    re.compile(r"(?i)(x-goog-api-key['\"]?\s*[:=]\s*['\"]?)[A-Za-z0-9_\-\.]{12,}"),
)


def redact_secrets(msg: str, extra_secrets: Iterable[str] = ()) -> str:
    """遮罩錯誤訊息或日誌中的 API Key 與常見憑證格式，避免外洩至終端機或檔案。"""
    out = str(msg or "")
    for sec in extra_secrets:
        if sec and len(sec) >= 4:
            out = out.replace(sec, "***")
    for pat in _SECRET_PATTERNS:
        if pat.groups >= 1:
            out = pat.sub(r"\1***", out)
        else:
            out = pat.sub("***", out)
    return out


def _is_loopback_host(host: str) -> bool:
    h = (host or "").strip().lower().strip("[]")
    if h in ("localhost", "127.0.0.1", "::1"):
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def _is_blocked_remote_ip(ip_obj) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_ollama_url(url: str, allow_remote: bool = False) -> str:
    """驗證 Ollama 服務位址，預設僅允許本機 Loopback（防止 SSRF 與明文外傳語音內容）。"""
    cleaned = (url or "").strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"不安全的 Ollama 協定: {parsed.scheme!r}（僅允許 http/https）")
    if not parsed.hostname:
        raise ValueError("無效的 Ollama URL：缺少主機名稱")
    if parsed.username or parsed.password:
        raise ValueError("基於安全原則，URL 不可內嵌帳密憑證")

    host = parsed.hostname
    if _is_loopback_host(host):
        return cleaned.rstrip("/")

    if not allow_remote:
        raise ValueError(
            f"已阻擋非本機 Ollama 位址 ({host})，避免音訊逐字稿外流；"
            "若確定需連線遠端 HTTPS 主機，請明確加上 --allow-remote-ollama。"
        )
    if parsed.scheme != "https":
        raise ValueError("連線遠端 Ollama 主機時必須使用 HTTPS 加密傳輸")
    try:
        ip_obj = ipaddress.ip_address(host.strip("[]"))
        if ip_obj.is_link_local or ip_obj.is_unspecified or ip_obj.is_multicast:
            raise ValueError(f"已阻擋不允許的位址範圍: {host}")
    except ValueError as ex:
        if "已阻擋" in str(ex):
            raise
    return cleaned.rstrip("/")


def validate_https_api_url(url: str, resolve_dns: bool = False) -> str:
    """驗證雲端 AI API 端點：強制 HTTPS，阻擋明文傳輸與內網／Metadata SSRF。"""
    cleaned = (url or "").strip()
    parsed = urlparse(cleaned)
    if parsed.scheme != "https":
        raise ValueError(f"線上 AI 端點必須使用 HTTPS（拒絕 {parsed.scheme!r}，避免 API Key 明文外洩）")
    if not parsed.hostname:
        raise ValueError("無效的線上 AI 端點：缺少主機名稱")
    if parsed.username or parsed.password:
        raise ValueError("API 端點不可內嵌帳密憑證")

    host = parsed.hostname.strip("[]").lower()
    if host in ("localhost", "metadata.google.internal", "metadata"):
        raise ValueError(f"已阻擋連線至本機或雲端 Metadata 主機: {host}")

    try:
        ip_obj = ipaddress.ip_address(host)
        if _is_blocked_remote_ip(ip_obj):
            raise ValueError(f"已阻擋連線至私網／本機／保留 IP: {host}")
    except ValueError as ex:
        if "已阻擋" in str(ex):
            raise
        if resolve_dns:
            try:
                infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
                for info in infos:
                    resolved_ip = ipaddress.ip_address(info[4][0])
                    if _is_blocked_remote_ip(resolved_ip):
                        raise ValueError(f"網域 {host} 解析至非公開位址 ({resolved_ip})，已阻擋")
            except socket.gaierror:
                pass
    return cleaned


def validate_workspace_path(
    target: Path,
    project_root: Path,
    allowed_subdir: Optional[str] = None,
    required_suffix: Optional[str] = None,
) -> Path:
    """防止路徑穿越 (Path Traversal)：確保目標路徑嚴格位於專案（或指定子目錄）內。"""
    root_resolved = project_root.resolve()
    base = (root_resolved / allowed_subdir).resolve() if allowed_subdir else root_resolved
    cand = target if target.is_absolute() else (root_resolved / target)
    resolved = cand.resolve()

    try:
        resolved.relative_to(base)
    except ValueError:
        raise ValueError(f"安全阻擋：路徑超出允許範圍 ({base}): {resolved}") from None

    if required_suffix and resolved.suffix.lower() != required_suffix.lower():
        raise ValueError(f"安全阻擋：檔案副檔名必須為 {required_suffix}，拒絕 {resolved.name}")
    return resolved


def validate_asr_model(model_arg: str, project_root: Path) -> str:
    """驗證 Whisper 模型參數：僅允許官方模型名稱或專案 models/ 內的合法 CTranslate2 目錄。"""
    val = (model_arg or "").strip()
    if not val:
        raise ValueError("未指定 Whisper 模型名稱")
    if val in OFFICIAL_WHISPER_MODELS:
        return val
    # 檢查是否為專案 models/ 內的本機模型目錄
    resolved = validate_workspace_path(Path(val), project_root, allowed_subdir="models")
    if not resolved.is_dir() or not (resolved / "model.bin").is_file():
        raise ValueError(f"本機 Whisper 模型目錄無效或缺少 model.bin: {resolved}")
    return str(resolved)


def validate_youtube_url(url: str) -> tuple:
    """嚴格驗證 YouTube 網址白名單，回傳 (video_id, normalized_https_url)。"""
    cleaned = (url or "").strip()
    parsed = urlparse(cleaned)
    if parsed.scheme != "https":
        raise ValueError("僅接受 https:// 開頭的官方 YouTube 網址")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_YOUTUBE_HOSTS:
        raise ValueError(f"安全阻擋：非官方 YouTube 網域 ({host})")

    vid = ""
    if host == "youtu.be":
        vid = parsed.path.lstrip("/").split("/")[0]
    else:
        path_parts = [p for p in parsed.path.split("/") if p]
        if path_parts and path_parts[0] in ("shorts", "live", "embed") and len(path_parts) >= 2:
            vid = path_parts[1]
        else:
            for pair in parsed.query.split("&"):
                if pair.startswith("v="):
                    vid = pair[2:]
                    break

    if not _VIDEO_ID_RE.match(vid):
        raise ValueError(f"無效的 YouTube 影片 ID: {vid!r}")
    return vid, f"https://www.youtube.com/watch?v={vid}"


def validate_hf_model_id(model_id: str, project_root: Path) -> str:
    """驗證 HuggingFace 模型名稱格式或本機專案內目錄。"""
    val = (model_id or "").strip()
    if _HF_REPO_RE.match(val):
        return val
    resolved = validate_workspace_path(Path(val), project_root, allowed_subdir="models")
    if not resolved.is_dir():
        raise ValueError(f"無效的基底模型目錄: {resolved}")
    return str(resolved)


def sanitize_subject(subject: str, max_len: int = 60) -> str:
    """清洗直播主／主題輸入，移除控制字元、換行與注入標籤。"""
    s = _CTRL_CHARS_RE.sub("", str(subject or ""))
    s = re.sub(r"[\r\n\t<>`\"\\]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:max_len]


def sanitize_untrusted_text(text: str, max_len: int = 3500) -> str:
    """清洗外部網頁搜尋資料，中和潛在 Prompt Injection 邊界標籤。"""
    s = _CTRL_CHARS_RE.sub("", str(text or ""))
    s = s.replace("<untrusted_web_data>", "").replace("</untrusted_web_data>", "")
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    return s[:max_len]


def restrict_file_acl_windows(path: Path) -> bool:
    """在 Windows 上將敏感檔案（設定檔／稽核紀錄）權限鎖定為僅目前使用者與 SYSTEM 可存取。"""
    if os.name != "nt" or not path.exists():
        return False
    user = os.environ.get("USERNAME", "").strip()
    domain = os.environ.get("USERDOMAIN", "").strip()
    if not user:
        return False
    principal = f"{domain}\\{user}" if domain else user
    try:
        res = subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", f"{principal}:(F)", "SYSTEM:(F)"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        return res.returncode == 0
    except Exception:
        return False


def write_security_audit(log_dir: Path, event: str, detail: str = "") -> None:
    """寫入輕量資安稽核事件（絕不記錄明文金鑰或逐字稿內容）。"""
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        audit_path = log_dir / "security_audit.log"
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        safe_detail = redact_secrets(detail).replace("\r", " ").replace("\n", " ")[:300]
        line = f"[{stamp}] [{event}] {safe_detail}\n"
        is_new = not audit_path.exists()
        with audit_path.open("a", encoding="utf-8") as f:
            f.write(line)
        if is_new:
            restrict_file_acl_windows(audit_path)
    except Exception:
        pass
