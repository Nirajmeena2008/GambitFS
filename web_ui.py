#!/usr/bin/env python3
"""
GambitFS Local Web UI Server

Zero-extra-dependency localhost HTTP server (Python stdlib only) that wraps
main.py directly to provide an interactive browser interface for encoding any
file into Chess.com-compatible legal PGN games, decoding PGNs or BND2/BINDAT/
BINIMG containers back bit-for-bit, previewing safe restored media inline, and
stepping through every encoded chess game move-by-move.

Usage:
    python web_ui.py
    python web_ui.py --port 8765
    python web_ui.py --port 9000 --no-browser
"""

from __future__ import annotations

import argparse
import base64
import binascii
import contextlib
import http.server
import io
import json
import mimetypes
import re
import secrets
import shutil
import socketserver
import sys
import tempfile
import threading
import urllib.parse
import webbrowser
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Ensure sibling main.py is importable regardless of current working directory.
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import chess
import chess.pgn
import main as gambit


APP_VERSION = "2.0.0"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765

WEB_DIR = (BASE_DIR / "web").resolve()
ASSETS_DIR = (BASE_DIR / "assets").resolve()

MAX_JSON_BODY_BYTES = 100 * 1024 * 1024  # 100 MB request body limit
MAX_JOBS = 20
MAX_GAME_SUMMARIES = 500
MAX_PREVIEW_GAMES = 3
MAX_TEXT_PREVIEW_CHARS = 8000

JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")

ALLOWED_FILE_TYPES = {
    "auto", "image", "video", "audio", "document", "presentation",
    "spreadsheet", "ebook", "archive", "code", "text", "data",
    "font", "model3d", "executable", "email", "raw",
    "color", "gray", "binary",
}

SUPPORTED_CATEGORIES = sorted(gambit.CATEGORY_TO_FILETYPE.keys())

SAFE_IMAGE_EXTS: Dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".jfif": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".avif": "image/avif",
    ".ico": "image/x-icon",
}

SAFE_AUDIO_EXTS: Dict[str, str] = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/ogg",
    ".m4a": "audio/mp4",
    ".m4b": "audio/mp4",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".weba": "audio/webm",
}

SAFE_VIDEO_EXTS: Dict[str, str] = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".ogv": "video/ogg",
}

# Never serve these inline as active content (always force attachment download).
FORBIDDEN_INLINE_EXTS = {
    ".svg", ".svgz", ".html", ".htm", ".xhtml", ".mhtml", ".xml", ".xsl",
    ".js", ".mjs", ".cjs", ".swf", ".pdf",
}

SAFE_TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".rst", ".csv", ".tsv", ".json", ".jsonl",
    ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".log", ".sql",
    ".srt", ".vtt", ".sub", ".lrc", ".tex", ".bib", ".py", ".c", ".h",
    ".cpp", ".hpp", ".cs", ".go", ".rs", ".java", ".kt", ".rb", ".php",
    ".sh", ".bash", ".ps1", ".bat", ".cmd", ".css", ".scss", ".less",
    ".ts", ".tsx", ".jsx", ".vue", ".svelte", ".graphql", ".gql", ".proto",
    ".ics", ".vcf", ".pem", ".eml",
}

STATIC_CONTENT_TYPES: Dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
    ".txt": "text/plain; charset=utf-8",
}

# Ensure common types exist on Windows registries with sparse MIME tables.
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("image/avif", ".avif")
mimetypes.add_type("audio/flac", ".flac")
mimetypes.add_type("audio/ogg", ".opus")
mimetypes.add_type("video/webm", ".webm")
mimetypes.add_type("application/x-chess-pgn", ".pgn")


# ═══════════════════════════════════════════════════════════════
# In-Memory Bounded Job Store
# ═══════════════════════════════════════════════════════════════

class JobStore:
    """Thread-safe bounded LRU/FIFO in-memory store for encode/decode/inspect jobs."""

    def __init__(self, max_jobs: int = MAX_JOBS) -> None:
        self._max_jobs = max_jobs
        self._lock = threading.Lock()
        self._jobs: OrderedDict[str, Dict[str, Any]] = OrderedDict()

    def put(self, data: Dict[str, Any]) -> str:
        job_id = secrets.token_urlsafe(18)
        with self._lock:
            self._jobs[job_id] = data
            self._jobs.move_to_end(job_id)
            while len(self._jobs) > self._max_jobs:
                self._jobs.popitem(last=False)
        return job_id

    def get(self, job_id: str) -> Optional[Dict[str, Any]]:
        if not JOB_ID_RE.match(job_id):
            return None
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None:
                self._jobs.move_to_end(job_id)
            return job


JOBS = JobStore(MAX_JOBS)


# ═══════════════════════════════════════════════════════════════
# Validation, Formatting & Safety Helpers
# ═══════════════════════════════════════════════════════════════

class APIError(Exception):
    """Expected client/server error with an HTTP status code and clean message."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def _decode_base64_payload(raw_b64: Any) -> bytes:
    if not isinstance(raw_b64, str):
        raise APIError(400, "content_base64 must be a string.")
    s = raw_b64.strip()
    if s.startswith("data:") and "," in s:
        s = s.split(",", 1)[1].strip()
    if not s:
        return b""
    # Strip whitespace inserted by line-wrapped base64 encoders.
    s = "".join(s.split())
    try:
        return base64.b64decode(s, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise APIError(400, f"Invalid base64 payload: {exc}") from exc


def _parse_bool(value: Any, default: bool, name: str) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    raise APIError(400, f"{name} must be a boolean.")


def _parse_int(value: Any, default: int, name: str, minimum: int, maximum: int) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        elif isinstance(value, str) and value.strip().lstrip("-").isdigit():
            value = int(value.strip())
        else:
            raise APIError(400, f"{name} must be an integer.")
    if value < minimum or value > maximum:
        raise APIError(400, f"{name} must be between {minimum} and {maximum}.")
    return value


def _build_san_preview(headers: Dict[str, str], moves: List[chess.Move], max_plies: int = 10) -> str:
    """Format the opening plies of a game as concise SAN text."""
    if not moves:
        return ""
    board = _board_from_headers(headers)
    parts: List[str] = []
    shown = moves[:max_plies]
    for move in shown:
        try:
            san = board.san(move)
        except Exception:
            break
        if board.turn == chess.WHITE:
            parts.append(f"{board.fullmove_number}. {san}")
        else:
            if not parts:
                parts.append(f"{board.fullmove_number}... {san}")
            else:
                parts.append(san)
        board.push(move)
    suffix = " ..." if len(moves) > max_plies else ""
    return " ".join(parts) + suffix


def _board_from_headers(headers: Dict[str, str]) -> chess.Board:
    fen = headers.get("FEN")
    if fen:
        try:
            return chess.Board(fen)
        except ValueError:
            pass
    return chess.Board()


def _export_game_text(headers: Dict[str, str], moves: List[chess.Move]) -> str:
    game = chess.pgn.Game()
    for k, v in headers.items():
        game.headers[k] = str(v)
    node = game
    for move in moves:
        node = node.add_variation(move)
    exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=False)
    return game.accept(exporter)


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _parse_pgn_tolerant(pgn_text: str) -> Tuple[List[Tuple[Dict[str, str], List[chess.Move]]], List[str]]:
    """
    Parse multi-game PGN text without aborting on partial/malformed trailing games.
    Returns (entries, warnings).
    """
    entries: List[Tuple[Dict[str, str], List[chess.Move]]] = []
    warnings: List[str] = []
    pgn_io = io.StringIO(_normalize_newlines(pgn_text))
    game_index = 0

    while True:
        try:
            game = chess.pgn.read_game(pgn_io)
        except Exception as exc:
            warnings.append(f"Parser stopped after game {game_index}: {exc}")
            break
        if game is None:
            break
        game_index += 1
        if game.errors:
            warnings.append(f"Game #{game_index} has {len(game.errors)} PGN warning(s).")
        moves = list(game.mainline_moves())
        if moves:
            entries.append((dict(game.headers), moves))
        elif game.headers:
            warnings.append(f"Game #{game_index} contains headers but no legal moves.")

    return entries, warnings


def _build_game_summaries(
    entries: List[Tuple[Dict[str, str], List[chess.Move]]],
    limit: int = MAX_GAME_SUMMARIES,
) -> List[Dict[str, Any]]:
    summaries: List[Dict[str, Any]] = []
    for idx, (headers, moves) in enumerate(entries[:limit], start=1):
        summaries.append({
            "index": idx,
            "round": headers.get("Round", str(idx)),
            "moves_count": len(moves),
            "result": headers.get("Result", "*"),
            "san_preview": _build_san_preview(headers, moves),
            "fens_and_moves_available": True,
        })
    return summaries


def _serialize_game(
    headers: Dict[str, str],
    moves: List[chess.Move],
    game_num: int,
    total_games: int,
) -> Dict[str, Any]:
    board = _board_from_headers(headers)
    initial_fen = board.fen()
    serialized_moves: List[Dict[str, Any]] = []

    for ply, move in enumerate(moves, start=1):
        color = "w" if board.turn == chess.WHITE else "b"
        piece_obj = board.piece_at(move.from_square)
        piece = piece_obj.symbol().upper() if piece_obj else None

        captured_obj = board.piece_at(move.to_square)
        if captured_obj is None and board.is_en_passant(move):
            captured = "P"
        else:
            captured = captured_obj.symbol().upper() if captured_obj else None

        san = board.san(move)
        uci = move.uci()
        from_sq = chess.square_name(move.from_square)
        to_sq = chess.square_name(move.to_square)
        board.push(move)

        serialized_moves.append({
            "ply": ply,
            "san": san,
            "uci": uci,
            "from": from_sq,
            "to": to_sq,
            "color": color,
            "piece": piece,
            "captured": captured,
            "fen": board.fen(),
        })

    result = headers.get("Result") or (board.result() if board.is_game_over() else "*")
    return {
        "ok": True,
        "game_num": game_num,
        "total_games": total_games,
        "headers": headers,
        "result": result,
        "initial_fen": initial_fen,
        "moves": serialized_moves,
    }


def _looks_like_active_markup(data: bytes) -> bool:
    """Guard against spoofed extensions hiding SVG or HTML markup."""
    head = data[:512].lstrip().lower()
    if head.startswith((b"<svg", b"<!doctype html", b"<html", b"<script", b"<iframe")):
        return True
    if head.startswith(b"<?xml") and b"<svg" in data[:1024].lower():
        return True
    return False


def _determine_preview(
    data: bytes,
    ext: str,
    category: str,
) -> Tuple[str, str, bool, str]:
    """
    Determine safe inline browser preview metadata.
    Returns (preview_kind, preview_mime, can_preview, preview_text).
    Active markup (SVG/HTML/XML/JS) is never allowed inline.
    """
    ext_low = ext.lower()
    if ext_low in FORBIDDEN_INLINE_EXTS:
        return ("none", "", False, "")

    if ext_low in SAFE_IMAGE_EXTS:
        if _looks_like_active_markup(data):
            return ("none", "", False, "")
        return ("image", SAFE_IMAGE_EXTS[ext_low], True, "")

    if ext_low in SAFE_AUDIO_EXTS:
        return ("audio", SAFE_AUDIO_EXTS[ext_low], True, "")

    if ext_low in SAFE_VIDEO_EXTS:
        return ("video", SAFE_VIDEO_EXTS[ext_low], True, "")

    is_text_like = (
        ext_low in SAFE_TEXT_EXTS
        or (category in ("text", "code", "email") and ext_low not in FORBIDDEN_INLINE_EXTS)
    )
    if is_text_like and not _looks_like_active_markup(data):
        sample = data[:16384]
        if b"\x00" not in sample:
            text_preview = data.decode("utf-8", errors="replace")[:MAX_TEXT_PREVIEW_CHARS]
            return ("text", "text/plain; charset=utf-8", True, text_preview)

    return ("none", "", False, "")


def _content_disposition(disposition: str, filename: str) -> str:
    safe = gambit.sanitize_filename(filename, fallback="download.bin")
    ascii_fallback = safe.encode("ascii", errors="replace").decode("ascii").replace('"', "_")
    ascii_fallback = ascii_fallback.replace("\r", "_").replace("\n", "_")
    utf8_quoted = urllib.parse.quote(safe, safe="")
    return f'{disposition}; filename="{ascii_fallback}"; filename*=UTF-8\'\'{utf8_quoted}'


def _guess_download_mime(filename: str, is_pgn: bool = False) -> str:
    if is_pgn:
        return "application/x-chess-pgn; charset=utf-8"
    ext = Path(filename).suffix.lower()
    if ext in FORBIDDEN_INLINE_EXTS:
        return "application/octet-stream"
    if ext in SAFE_IMAGE_EXTS:
        return SAFE_IMAGE_EXTS[ext]
    if ext in SAFE_AUDIO_EXTS:
        return SAFE_AUDIO_EXTS[ext]
    if ext in SAFE_VIDEO_EXTS:
        return SAFE_VIDEO_EXTS[ext]
    if ext in SAFE_TEXT_EXTS:
        return "text/plain; charset=utf-8"
    guessed, _ = mimetypes.guess_type(filename)
    if guessed and guessed not in ("text/html", "image/svg+xml", "application/xhtml+xml"):
        return guessed
    return "application/octet-stream"


def _resolve_safe_static_path(request_path: str) -> Optional[Path]:
    """
    Strictly resolve static file paths under WEB_DIR or ASSETS_DIR.
    Returns None on traversal attempts, invalid characters, or missing files.
    """
    if "\x00" in request_path or "\\" in request_path:
        return None
    unquoted = urllib.parse.unquote(request_path)
    if "\x00" in unquoted or "\\" in unquoted:
        return None

    if unquoted == "/":
        candidate = WEB_DIR / "index.html"
        root = WEB_DIR
    elif unquoted.startswith("/assets/"):
        rel = unquoted[len("/assets/"):]
        if not rel or rel.startswith("/"):
            return None
        candidate = ASSETS_DIR / rel
        root = ASSETS_DIR
    else:
        rel = unquoted.lstrip("/")
        if not rel:
            return None
        candidate = WEB_DIR / rel
        root = WEB_DIR

    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError):
        return None

    if not resolved.is_file():
        return None
    return resolved


# ═══════════════════════════════════════════════════════════════
# Core API Handlers
# ═══════════════════════════════════════════════════════════════

def handle_health() -> Dict[str, Any]:
    return {
        "ok": True,
        "version": APP_VERSION,
        "fec_available": bool(gambit.REED_SOLOMON_AVAILABLE),
        "default_max_moves": gambit.DEFAULT_MAX_MOVES,
        "default_fec_symbols": gambit.DEFAULT_FEC_SYMBOLS,
        "supported_categories": SUPPORTED_CATEGORIES,
        "ffmpeg_available": bool(shutil.which("ffprobe") or shutil.which("ffmpeg")),
    }


def handle_encode(payload: Dict[str, Any]) -> Dict[str, Any]:
    raw_filename = payload.get("filename")
    if not isinstance(raw_filename, str) or not raw_filename.strip():
        raise APIError(400, "filename is required.")
    if "content_base64" not in payload:
        raise APIError(400, "content_base64 is required.")

    safe_name = gambit.sanitize_filename(raw_filename, fallback="input.bin")
    file_bytes = _decode_base64_payload(payload.get("content_base64"))

    max_moves = _parse_int(
        payload.get("max_moves"), gambit.DEFAULT_MAX_MOVES, "max_moves", 30, 2000
    )
    use_fec = _parse_bool(
        payload.get("use_fec"), bool(gambit.REED_SOLOMON_AVAILABLE), "use_fec"
    )
    fec_symbols = _parse_int(
        payload.get("fec_symbols"), gambit.DEFAULT_FEC_SYMBOLS, "fec_symbols", 2, 200
    )
    if fec_symbols % 2 != 0:
        raise APIError(400, "fec_symbols must be an even integer between 2 and 200.")
    if use_fec and not gambit.REED_SOLOMON_AVAILABLE:
        raise APIError(400, "Reed-Solomon FEC is unavailable (install reedsolo).")

    compress = _parse_bool(payload.get("compress"), True, "compress")
    requested_type = payload.get("file_type", "auto")
    if requested_type is None:
        requested_type = "auto"
    if not isinstance(requested_type, str) or requested_type not in ALLOWED_FILE_TYPES:
        raise APIError(400, f"Unsupported file_type: {requested_type}")

    stem = Path(safe_name).stem or "encoded"
    pgn_filename = gambit.sanitize_filename(f"{stem}.pgn", fallback="encoded.pgn")

    # Validate chunk capacity up front for clear 400 error messages.
    try:
        gambit._compute_max_chunk_size(max_moves, use_fec=use_fec, fec_nsym=fec_symbols)
    except ValueError as exc:
        raise APIError(400, str(exc).replace("--max-moves", "max_moves")) from exc

    with tempfile.TemporaryDirectory(prefix="gambitfs_enc_") as tmp:
        tmp_dir = Path(tmp)
        input_path = tmp_dir / safe_name
        input_path.write_bytes(file_bytes)
        bin_path = tmp_dir / "container.bin"
        pgn_path = tmp_dir / pgn_filename

        category, format_label = gambit.detect_media_category(input_path)
        _w, _h, media_summary = gambit.probe_media_info(input_path, category)
        resolved_type = gambit._resolve_file_type_for_encode(input_path, requested_type)

        capture = io.StringIO()
        try:
            with contextlib.redirect_stdout(capture):
                bin_info = gambit.file_to_binary(
                    input_path,
                    bin_path,
                    file_type=resolved_type,
                    invert=False,
                    compress=compress,
                )
                chess_info = gambit.binary_to_chess(
                    bin_path,
                    pgn_path,
                    max_moves=max_moves,
                    use_fec=use_fec,
                    fec_symbols=fec_symbols,
                    split_games=0,
                    interactive_confirm=False,
                )
        except (ValueError, RuntimeError) as exc:
            raise APIError(400, str(exc)) from exc

        actual_pgn_path = Path(chess_info["output"])
        pgn_text = _normalize_newlines(actual_pgn_path.read_text(encoding="utf-8", errors="replace"))
        pgn_bytes = pgn_text.encode("utf-8")

    entries = gambit.parse_pgn_games_with_headers(pgn_text)
    game_summaries = _build_game_summaries(entries, limit=MAX_GAME_SUMMARIES)
    preview_texts = [
        _export_game_text(headers, moves)
        for headers, moves in entries[:MAX_PREVIEW_GAMES]
    ]
    pgn_preview = "\n\n".join(preview_texts)

    job_id = JOBS.put({
        "kind": "encode",
        "download_bytes": pgn_bytes,
        "download_filename": pgn_filename,
        "download_mime": "application/x-chess-pgn; charset=utf-8",
        "entries": entries,
        "can_preview": False,
        "preview_mime": "",
    })

    return {
        "ok": True,
        "job_id": job_id,
        "original_name": safe_name,
        "size_bytes": len(file_bytes),
        "category": category,
        "format_label": format_label,
        "media_summary": media_summary,
        "container_size": bin_info["binary_size"],
        "stored_size": bin_info["stored_size"],
        "compressed": bool(bin_info["compressed"]),
        "sha256": bin_info["sha256"],
        "games": chess_info["games"],
        "plies": chess_info["plies"],
        "bits": chess_info["bits"],
        "pgn_size": len(pgn_bytes),
        "pgn_filename": pgn_filename,
        "max_moves": max_moves,
        "fec_used": use_fec,
        "fec_symbols": fec_symbols if use_fec else 0,
        "non_zero_nonces": chess_info["non_zero_nonces"],
        "pgn_preview": pgn_preview,
        "game_summaries": game_summaries,
    }


def _reconstruct_container(container_bytes: bytes, fallback_stem: str) -> Tuple[bytes, str, str, dict, str]:
    """
    Parse and decode a BND2/BINDAT/BINIMG container into output bytes and metadata.
    Returns (restored_bytes, restored_name, restored_ext, container_info, warning).
    """
    info = gambit.parse_container_bytes(container_bytes)
    ft = info["file_type"]
    ext = info["ext"]
    if not ext:
        ext = ".png" if ft in (
            gambit.FileType.IMAGE_COLOR,
            gambit.FileType.IMAGE_RGBA,
            gambit.FileType.IMAGE_GRAY,
            gambit.FileType.IMAGE_BINARY,
        ) else ".bin"

    data, _w, _h, resolved_ft, _inv = gambit.decode_container_payload(info)
    warning = ""

    if resolved_ft in gambit.EXACT_FILE_TYPES:
        restored_bytes = bytes(data)
    else:
        with tempfile.TemporaryDirectory(prefix="gambitfs_img_") as tmp:
            out_path = Path(tmp) / f"restored{ext}"
            capture = io.StringIO()
            with contextlib.redirect_stdout(capture):
                gambit.binary_to_file(data, out_path, resolved_ft)
            restored_bytes = out_path.read_bytes()

    orig_name = info.get("filename") or ""
    if orig_name:
        restored_name = gambit.sanitize_filename(orig_name, fallback=f"{fallback_stem}{ext}")
        if ext and not Path(restored_name).suffix:
            restored_name = gambit.sanitize_filename(f"{restored_name}{ext}", fallback=f"restored{ext}")
        elif resolved_ft not in gambit.EXACT_FILE_TYPES and Path(restored_name).suffix.lower() != ext.lower():
            restored_name = gambit.sanitize_filename(f"{Path(restored_name).stem}{ext}", fallback=f"restored{ext}")
    else:
        restored_name = gambit.sanitize_filename(f"{fallback_stem}{ext}", fallback=f"restored{ext}")

    restored_ext = gambit.sanitize_extension(Path(restored_name).suffix) or ext
    if info["format"] == "BND2" and not info["sha256_ok"]:
        warning = "SHA-256 verification failed: recovered payload does not match container checksum."
    elif info["format"] != "BND2":
        warning = "Legacy container format detected (no embedded SHA-256 checksum)."

    return restored_bytes, restored_name, restored_ext, info, warning


def handle_decode(payload: Dict[str, Any]) -> Dict[str, Any]:
    fec_symbols = _parse_int(
        payload.get("fec_symbols"), gambit.DEFAULT_FEC_SYMBOLS, "fec_symbols", 2, 200
    )
    if fec_symbols % 2 != 0:
        raise APIError(400, "fec_symbols must be an even integer between 2 and 200.")

    raw_filename = payload.get("filename")
    safe_input_name = gambit.sanitize_filename(
        raw_filename if isinstance(raw_filename, str) and raw_filename.strip() else "input.pgn",
        fallback="input.pgn",
    )
    fallback_stem = Path(safe_input_name).stem or "restored"

    has_b64 = payload.get("content_base64") is not None
    has_pgn_text = payload.get("pgn_text") is not None
    if not has_b64 and not has_pgn_text:
        raise APIError(400, "Provide either content_base64 or pgn_text.")

    input_bytes: Optional[bytes] = None
    pgn_text: Optional[str] = None
    is_direct_container = False

    if has_b64:
        input_bytes = _decode_base64_payload(payload.get("content_base64"))
        head = input_bytes[:6]
        if head.startswith(gambit.MAGIC_BND2) or head in (gambit.MAGIC_BINDAT_V1, gambit.MAGIC_BINIMG_V1):
            is_direct_container = True
        else:
            pgn_text = input_bytes.decode("utf-8", errors="replace")
    else:
        raw_text = payload.get("pgn_text")
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise APIError(400, "pgn_text must be a non-empty string.")
        pgn_text = raw_text

    warnings: List[str] = []
    entries: List[Tuple[Dict[str, str], List[chess.Move]]] = []
    stats: Dict[str, Any] = {
        "format": "container_direct",
        "total_games": 0,
        "ok_games": 0,
        "error_games": 0,
        "corrected_bytes": 0,
        "missing_indices": [],
        "fec_used": False,
    }

    if is_direct_container and input_bytes is not None:
        container_bytes = input_bytes
    else:
        assert pgn_text is not None
        pgn_text = _normalize_newlines(pgn_text)
        entries = gambit.parse_pgn_games_with_headers(pgn_text)
        if not entries:
            raise APIError(400, "No valid chess games found in the provided PGN.")

        with tempfile.TemporaryDirectory(prefix="gambitfs_dec_") as tmp:
            pgn_path = Path(tmp) / "input.pgn"
            # Write raw LF UTF-8 bytes so Windows never doubles CRLF into CRCRLF.
            pgn_path.write_bytes(pgn_text.encode("utf-8"))
            capture = io.StringIO()
            try:
                with contextlib.redirect_stdout(capture):
                    container_bytes, stats = gambit.chess_to_binary(
                        pgn_path,
                        binary_output=None,
                        use_fec=False,
                        fec_symbols=fec_symbols,
                    )
            except (ValueError, RuntimeError) as exc:
                raise APIError(400, str(exc)) from exc

        if stats.get("error_games", 0) > 0:
            warnings.append(f"{stats['error_games']} game(s) failed CRC/FEC integrity checks.")
        missing = stats.get("missing_indices") or []
        if missing:
            warnings.append(f"{len(missing)} game(s) missing from sequence.")
        if stats.get("format") == "v2_standard" or stats.get("format") == "v2_fec":
            if stats.get("saw_last") is False:
                warnings.append("Final end-of-stream game was not found; output may be incomplete.")
        if stats.get("format") == "v1_legacy":
            warnings.append("Legacy v1 PGN format detected.")

    # Attempt container unpack; fall back cleanly to raw bytes if header is absent/corrupt.
    restored_bytes = container_bytes
    restored_name = gambit.sanitize_filename(f"{fallback_stem}.bin", fallback="restored.bin")
    restored_ext = ".bin"
    sha256_hex = gambit.sha256_bytes(container_bytes).hex()
    sha256_ok = False
    container_format = stats.get("format", "raw")

    has_magic = (
        container_bytes.startswith(gambit.MAGIC_BND2)
        or container_bytes[:6] in (gambit.MAGIC_BINDAT_V1, gambit.MAGIC_BINIMG_V1)
    )
    if has_magic:
        try:
            (
                restored_bytes,
                restored_name,
                restored_ext,
                info,
                container_warning,
            ) = _reconstruct_container(container_bytes, fallback_stem)
            sha256_hex = info["sha256"].hex()
            sha256_ok = bool(info["sha256_ok"])
            if is_direct_container:
                container_format = info["format"]
            if container_warning:
                warnings.append(container_warning)
        except Exception as exc:
            warnings.append(f"Container unpack incomplete, returning raw recovered bytes: {exc}")
    else:
        warnings.append("No BND2/BINDAT/BINIMG container header found; returning raw recovered bytes.")

    with tempfile.TemporaryDirectory(prefix="gambitfs_probe_") as tmp:
        probe_path = Path(tmp) / restored_name
        probe_path.write_bytes(restored_bytes)
        category, format_label = gambit.detect_media_category(probe_path)
        _w, _h, media_summary = gambit.probe_media_info(probe_path, category)

    preview_kind, preview_mime, can_preview, preview_text = _determine_preview(
        restored_bytes, restored_ext, category
    )
    download_mime = _guess_download_mime(restored_name, is_pgn=False)
    game_summaries = _build_game_summaries(entries, limit=MAX_GAME_SUMMARIES)

    job_id = JOBS.put({
        "kind": "decode",
        "download_bytes": restored_bytes,
        "download_filename": restored_name,
        "download_mime": download_mime,
        "entries": entries,
        "can_preview": can_preview,
        "preview_mime": preview_mime,
        "preview_bytes": restored_bytes,
    })

    return {
        "ok": True,
        "job_id": job_id,
        "format": container_format,
        "total_games": int(stats.get("total_games", 0)),
        "ok_games": int(stats.get("ok_games", 0)),
        "error_games": int(stats.get("error_games", 0)),
        "corrected_bytes": int(stats.get("corrected_bytes", 0)),
        "missing_indices": list(stats.get("missing_indices", [])),
        "fec_used": bool(stats.get("fec_used", False)),
        "restored_name": restored_name,
        "restored_ext": restored_ext,
        "restored_size": len(restored_bytes),
        "category": category,
        "format_label": format_label,
        "media_summary": media_summary,
        "sha256": sha256_hex,
        "sha256_ok": sha256_ok,
        "preview_kind": preview_kind,
        "preview_text": preview_text,
        "can_preview": can_preview,
        "warning": " ".join(warnings),
        "games": len(entries),
        "game_summaries": game_summaries,
    }


def handle_inspect_pgn(payload: Dict[str, Any]) -> Dict[str, Any]:
    pgn_text = payload.get("pgn_text")
    if not isinstance(pgn_text, str):
        raise APIError(400, "pgn_text must be a string.")
    if not pgn_text.strip():
        return {
            "ok": True,
            "job_id": None,
            "total_games": 0,
            "total_plies": 0,
            "fec_detected": False,
            "fec_symbols": 0,
            "game_summaries": [],
            "warnings": ["PGN text is empty."],
        }

    entries, warnings = _parse_pgn_tolerant(pgn_text)
    total_plies = sum(len(moves) for _h, moves in entries)
    fec_symbols = 0
    for headers, _moves in entries[:5]:
        tag = headers.get("FECSymbols")
        if tag and tag.isdigit():
            fec_symbols = int(tag)
            break

    game_summaries = _build_game_summaries(entries, limit=MAX_GAME_SUMMARIES)
    job_id: Optional[str] = None
    if entries:
        job_id = JOBS.put({
            "kind": "inspect",
            "download_bytes": _normalize_newlines(pgn_text).encode("utf-8"),
            "download_filename": "inspected.pgn",
            "download_mime": "application/x-chess-pgn; charset=utf-8",
            "entries": entries,
            "can_preview": False,
            "preview_mime": "",
        })

    return {
        "ok": True,
        "job_id": job_id,
        "total_games": len(entries),
        "total_plies": total_plies,
        "fec_detected": fec_symbols > 0,
        "fec_symbols": fec_symbols,
        "game_summaries": game_summaries,
        "warnings": warnings,
    }


# ═══════════════════════════════════════════════════════════════
# HTTP Request Handler & Server
# ═══════════════════════════════════════════════════════════════

class GambitRequestHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = f"GambitFS/{APP_VERSION}"
    sys_version = ""

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Keep console output quiet and readable.
        pass

    def _set_common_security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")

    def _send_bytes(
        self,
        status: int,
        content_type: str,
        body: bytes,
        extra_headers: Optional[Dict[str, str]] = None,
        head_only: bool = False,
    ) -> None:
        try:
            self.send_response(status)
            self._set_common_security_headers()
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            if not head_only and body:
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _send_json(self, status: int, data: Dict[str, Any], head_only: bool = False) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, "application/json; charset=utf-8", raw, head_only=head_only)

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json(status, {"ok": False, "error": message})

    def _read_json_body(self) -> Dict[str, Any]:
        cl_header = self.headers.get("Content-Length")
        if cl_header is None:
            raise APIError(400, "Missing Content-Length header.")
        try:
            length = int(cl_header)
        except ValueError as exc:
            raise APIError(400, "Invalid Content-Length header.") from exc
        if length < 0:
            raise APIError(400, "Invalid Content-Length header.")
        if length > MAX_JSON_BODY_BYTES:
            raise APIError(
                413,
                f"Request body exceeds maximum size of {MAX_JSON_BODY_BYTES // (1024 * 1024)} MB.",
            )
        raw = self.rfile.read(length) if length > 0 else b""
        if len(raw) != length:
            raise APIError(400, "Incomplete request body.")
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise APIError(400, f"Invalid JSON body: {exc}") from exc
        if not isinstance(parsed, dict):
            raise APIError(400, "JSON body must be an object.")
        return parsed

    def _serve_static(self, req_path: str, head_only: bool = False) -> None:
        resolved = _resolve_safe_static_path(req_path)
        if resolved is None:
            self._send_error_json(404, "Not found.")
            return
        ext = resolved.suffix.lower()
        content_type = STATIC_CONTENT_TYPES.get(ext, "application/octet-stream")
        try:
            data = resolved.read_bytes()
        except OSError:
            self._send_error_json(404, "Not found.")
            return
        extra: Dict[str, str] = {}
        if ext == ".svg":
            extra["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
        self._send_bytes(200, content_type, data, extra_headers=extra, head_only=head_only)

    def _serve_download(self, job_id: str, head_only: bool = False) -> None:
        job = JOBS.get(job_id)
        if job is None:
            self._send_error_json(404, "Job not found or expired.")
            return
        data: bytes = job["download_bytes"]
        filename: str = job["download_filename"]
        mime: str = job["download_mime"]
        headers = {
            "Content-Disposition": _content_disposition("attachment", filename),
        }
        self._send_bytes(200, mime, data, extra_headers=headers, head_only=head_only)

    def _serve_preview(self, job_id: str, head_only: bool = False) -> None:
        job = JOBS.get(job_id)
        if job is None:
            self._send_error_json(404, "Job not found or expired.")
            return
        if job.get("kind") != "decode":
            self._send_error_json(400, "Preview is only available for decoded files.")
            return
        if not job.get("can_preview"):
            self._send_error_json(403, "Inline preview is disabled for this file type. Download it instead.")
            return

        data: bytes = job["preview_bytes"]
        mime: str = job["preview_mime"]
        total = len(data)
        base_headers = {
            "Content-Disposition": "inline",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Accept-Ranges": "bytes",
        }

        range_header = self.headers.get("Range")
        if range_header and range_header.startswith("bytes=") and total > 0:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
            if not match:
                self._send_bytes(
                    416,
                    "text/plain; charset=utf-8",
                    b"",
                    extra_headers={"Content-Range": f"bytes */{total}"},
                    head_only=head_only,
                )
                return
            start_str, end_str = match.groups()
            if start_str == "" and end_str == "":
                self._send_bytes(
                    416,
                    "text/plain; charset=utf-8",
                    b"",
                    extra_headers={"Content-Range": f"bytes */{total}"},
                    head_only=head_only,
                )
                return
            if start_str == "":
                suffix_len = int(end_str)
                start = max(0, total - suffix_len)
                end = total - 1
            else:
                start = int(start_str)
                end = int(end_str) if end_str != "" else total - 1
            if start >= total or end < start:
                self._send_bytes(
                    416,
                    "text/plain; charset=utf-8",
                    b"",
                    extra_headers={"Content-Range": f"bytes */{total}"},
                    head_only=head_only,
                )
                return
            end = min(end, total - 1)
            chunk = data[start:end + 1]
            base_headers["Content-Range"] = f"bytes {start}-{end}/{total}"
            self._send_bytes(206, mime, chunk, extra_headers=base_headers, head_only=head_only)
            return

        self._send_bytes(200, mime, data, extra_headers=base_headers, head_only=head_only)

    def _serve_game(self, job_id: str, game_num_str: str, head_only: bool = False) -> None:
        job = JOBS.get(job_id)
        if job is None:
            self._send_error_json(404, "Job not found or expired.")
            return
        if not game_num_str.isdigit():
            self._send_error_json(400, "game_num must be a positive 1-indexed integer.")
            return
        game_num = int(game_num_str)
        entries: List[Tuple[Dict[str, str], List[chess.Move]]] = job.get("entries") or []
        total_games = len(entries)
        if total_games == 0:
            self._send_error_json(404, "No PGN games are available for this job.")
            return
        if game_num < 1 or game_num > total_games:
            self._send_error_json(404, f"Game {game_num} out of range (1..{total_games}).")
            return
        headers, moves = entries[game_num - 1]
        data = _serialize_game(headers, moves, game_num, total_games)
        self._send_json(200, data, head_only=head_only)

    def _dispatch_get(self, head_only: bool = False) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        req_path = parsed.path

        if req_path == "/api/health":
            self._send_json(200, handle_health(), head_only=head_only)
            return

        if req_path.startswith("/api/download/"):
            job_id = req_path[len("/api/download/"):]
            self._serve_download(job_id, head_only=head_only)
            return

        if req_path.startswith("/api/preview/"):
            job_id = req_path[len("/api/preview/"):]
            self._serve_preview(job_id, head_only=head_only)
            return

        if req_path.startswith("/api/game/"):
            rest = req_path[len("/api/game/"):]
            parts = rest.split("/")
            if len(parts) != 2 or not parts[0] or not parts[1]:
                self._send_error_json(400, "Expected /api/game/<job_id>/<game_num>.")
                return
            self._serve_game(parts[0], parts[1], head_only=head_only)
            return

        if req_path.startswith("/api/"):
            self._send_error_json(404, "API endpoint not found.")
            return

        self._serve_static(req_path, head_only=head_only)

    def do_HEAD(self) -> None:  # noqa: N802
        try:
            self._dispatch_get(head_only=True)
        except APIError as exc:
            self._send_error_json(exc.status, exc.message)
        except Exception as exc:
            print(f"[GambitFS Web UI] HEAD error: {exc}", file=sys.stderr)
            self._send_error_json(500, "Internal server error.")

    def do_GET(self) -> None:  # noqa: N802
        try:
            self._dispatch_get(head_only=False)
        except APIError as exc:
            self._send_error_json(exc.status, exc.message)
        except Exception as exc:
            print(f"[GambitFS Web UI] GET error: {exc}", file=sys.stderr)
            self._send_error_json(500, "Internal server error.")

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlsplit(self.path)
        req_path = parsed.path
        try:
            if req_path == "/api/encode":
                body = self._read_json_body()
                result = handle_encode(body)
                self._send_json(200, result)
                return

            if req_path == "/api/decode":
                body = self._read_json_body()
                result = handle_decode(body)
                self._send_json(200, result)
                return

            if req_path == "/api/inspect-pgn":
                body = self._read_json_body()
                result = handle_inspect_pgn(body)
                self._send_json(200, result)
                return

            if req_path.startswith("/api/"):
                self._send_error_json(404, "API endpoint not found.")
                return

            self._send_error_json(405, "Method not allowed.")
        except APIError as exc:
            self._send_error_json(exc.status, exc.message)
        except Exception as exc:
            print(f"[GambitFS Web UI] POST {req_path} error: {exc}", file=sys.stderr)
            self._send_error_json(500, "Internal server error.")


class GambitHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def create_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> GambitHTTPServer:
    """Create a localhost-only threaded GambitFS HTTP server."""
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("Refusing to bind outside localhost for security.")
    return GambitHTTPServer((host, port), GambitRequestHandler)


def main() -> None:
    gambit.configure_console_encoding()

    parser = argparse.ArgumentParser(
        description="GambitFS local Web UI server (binds 127.0.0.1 only)."
    )
    parser.add_argument(
        "--port", type=int, default=DEFAULT_PORT,
        help=f"Localhost port to bind (default: {DEFAULT_PORT})",
    )
    parser.add_argument(
        "--no-browser", action="store_true",
        help="Do not automatically open the browser on startup",
    )
    args = parser.parse_args()

    if not (0 <= args.port <= 65535):
        print("Error: --port must be between 0 and 65535.", file=sys.stderr)
        sys.exit(1)

    try:
        server = create_server(DEFAULT_HOST, args.port)
    except OSError as exc:
        print(f"Error starting server on {DEFAULT_HOST}:{args.port}: {exc}", file=sys.stderr)
        sys.exit(1)

    bound_host, bound_port = server.server_address[:2]
    url = f"http://{bound_host}:{bound_port}/"
    print(f"GambitFS Web UI v{APP_VERSION} running at {url}")
    print(
        f"  FEC (Reed-Solomon): {'available' if gambit.REED_SOLOMON_AVAILABLE else 'unavailable'} | "
        f"Default max plies: {gambit.DEFAULT_MAX_MOVES} | Local-only (127.0.0.1)"
    )
    print("  Press Ctrl+C to stop.")

    if not args.no_browser:
        threading.Timer(0.35, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down GambitFS Web UI server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
