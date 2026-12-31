#!/usr/bin/env python3
"""
Universal Data <-> Chess Game (PGN) Converter

Losslessly encodes ANY file (images, videos, audio, text, PDFs, ZIPs, binaries)
into Chess.com-compatible legal chess games (PGN), and reconstructs the exact
original file bit-for-bit (preserving full color, alpha, audio tracks, and metadata).

Default ("auto") mode wraps the exact original file bytes in a BND2 container
with optional zlib compression, original filename/extension, and SHA-256 verification.
Explicit pixel modes (--type color / gray / binary) are also supported for images.

Chess Packet Protocol (v2):
- Each game is a 100% self-contained, strictly legal standard chess game.
- Byte 0 is a nonce (0..255) so if a move sequence would end early via checkmate,
  stalemate, draw, or exceed max_moves, the encoder tries another legal branch
  rather than truncating data or dropping trailing bits.
- Trailing bits on the final move are zero-padded and cleanly discarded on decode.
- Games are indexed inside the move stream (uint24) and protected by CRC32, so they
  reassemble accurately even if PGN headers are stripped or games are reordered.
- Optional --fec adds Reed-Solomon Forward Error Correction per game.
- Legacy v1 PGNs and BINDAT v1 / BINIMG v1 binary containers remain readable.

Usage:
    # Interactive menu (prompts Encode / Decode)
    python main.py

    # Encode any file (auto-preserves full color, video, audio, text, extension)
    python main.py encode photo.webp -o photo.pgn
    python main.py encode clip.mp4 -o clip.pgn
    python main.py encode song.mp3 --fec -o song.pgn
    python main.py encode notes.txt -o notes.pgn

    # Split into single-game PGN files for easy copy/paste import on Chess.com
    python main.py encode photo.webp --split-games 1 -o photo.pgn

    # Decode PGN (or folder of PGNs, or .bin container) back to original file
    python main.py decode photo.pgn -o restored.webp
    python main.py decode photo_parts/
    python main.py decode photo.bin
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import wave
import xml.etree.ElementTree as ET
import zipfile
import zlib
from datetime import datetime
from enum import IntEnum
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

import chess
import chess.pgn

try:
    import cv2
    import numpy as np
    IMAGE_LIBS_AVAILABLE = True
except ImportError:
    cv2 = None  # type: ignore
    np = None  # type: ignore
    IMAGE_LIBS_AVAILABLE = False

try:
    from PIL import Image as PILImage
    PIL_AVAILABLE = True
except ImportError:
    PILImage = None  # type: ignore
    PIL_AVAILABLE = False

try:
    import mutagen
    MUTAGEN_AVAILABLE = True
except ImportError:
    mutagen = None  # type: ignore
    MUTAGEN_AVAILABLE = False

try:
    from reedsolo import RSCodec
    REED_SOLOMON_AVAILABLE = True
except ImportError:
    RSCodec = None  # type: ignore
    REED_SOLOMON_AVAILABLE = False


# ═══════════════════════════════════════════════════════════════
# Constants & Configuration
# ═══════════════════════════════════════════════════════════════

class FileType(IntEnum):
    RAW = 0                 # Any raw binary file
    IMAGE_COLOR = 1         # Uncompressed 24-bit RGB pixels (restores as PNG)
    IMAGE_GRAY = 2          # Uncompressed 8-bit grayscale pixels (restores as PNG)
    IMAGE_BINARY = 3        # 1-bit Otsu-thresholded pixels (restores as PNG)
    IMAGE_EXACT = 4         # Exact original image bytes (preserves color/alpha/ICC/EXIF)
    VIDEO_EXACT = 5         # Exact original video bytes (preserves full color + audio)
    AUDIO_EXACT = 6         # Exact original audio bytes (preserves channels/codec/tags)
    TEXT_EXACT = 7          # Exact original text bytes (preserves encoding/line endings)
    IMAGE_RGBA = 8          # Uncompressed 32-bit RGBA pixels (restores as PNG)
    DOCUMENT_EXACT = 9      # PDF, DOCX, DOCM, DOC, ODT, RTF, PAGES, XPS, etc.
    PRESENTATION_EXACT = 10 # PPTX, PPTM, PPT, PPSX, ODP, KEY, etc.
    SPREADSHEET_EXACT = 11  # XLSX, XLSM, XLSB, XLS, ODS, CSV, TSV, NUMBERS, etc.
    EBOOK_EXACT = 12        # EPUB, MOBI, AZW3, FB2, CBZ, CBR, DJVU
    ARCHIVE_EXACT = 13      # ZIP, 7Z, RAR, TAR, GZ, BZ2, XZ, ZST, APK, JAR, WHL, ISO, folders
    CODE_EXACT = 14         # Source code, JSON, XML, YAML, HTML, CSS, SQL, scripts
    DATA_EXACT = 15         # SQLite, Parquet, NumPy, HDF5, Pickle, WASM, ONNX, etc.
    FONT_EXACT = 16         # TTF, OTF, WOFF, WOFF2, TTC, EOT
    MODEL3D_EXACT = 17      # STL, OBJ, PLY, GLB, GLTF, FBX, DAE, BLEND, DXF, STEP, USDZ
    EXECUTABLE_EXACT = 18   # EXE, DLL, ELF, SO, DYLIB, CLASS, PYC (stored as bytes only)
    EMAIL_EXACT = 19        # EML, MSG, MBOX, ICS, VCF, PEM, CRT, CER, DER, PFX


EXACT_FILE_TYPES = (
    FileType.RAW,
    FileType.IMAGE_EXACT,
    FileType.VIDEO_EXACT,
    FileType.AUDIO_EXACT,
    FileType.TEXT_EXACT,
    FileType.DOCUMENT_EXACT,
    FileType.PRESENTATION_EXACT,
    FileType.SPREADSHEET_EXACT,
    FileType.EBOOK_EXACT,
    FileType.ARCHIVE_EXACT,
    FileType.CODE_EXACT,
    FileType.DATA_EXACT,
    FileType.FONT_EXACT,
    FileType.MODEL3D_EXACT,
    FileType.EXECUTABLE_EXACT,
    FileType.EMAIL_EXACT,
)

TYPE_NAMES: Dict[int, str] = {
    FileType.RAW: "raw",
    FileType.IMAGE_COLOR: "color-rgb",
    FileType.IMAGE_GRAY: "grayscale",
    FileType.IMAGE_BINARY: "binary",
    FileType.IMAGE_EXACT: "image (exact lossless)",
    FileType.VIDEO_EXACT: "video (exact lossless)",
    FileType.AUDIO_EXACT: "audio (exact lossless)",
    FileType.TEXT_EXACT: "text (exact lossless)",
    FileType.IMAGE_RGBA: "color-rgba",
    FileType.DOCUMENT_EXACT: "document (exact lossless)",
    FileType.PRESENTATION_EXACT: "presentation (exact lossless)",
    FileType.SPREADSHEET_EXACT: "spreadsheet (exact lossless)",
    FileType.EBOOK_EXACT: "ebook (exact lossless)",
    FileType.ARCHIVE_EXACT: "archive (exact lossless)",
    FileType.CODE_EXACT: "code/markup (exact lossless)",
    FileType.DATA_EXACT: "data/database (exact lossless)",
    FileType.FONT_EXACT: "font (exact lossless)",
    FileType.MODEL3D_EXACT: "3D/CAD model (exact lossless)",
    FileType.EXECUTABLE_EXACT: "executable/binary (exact lossless, never executed)",
    FileType.EMAIL_EXACT: "email/contact/cert (exact lossless)",
}

IMAGE_EXTS = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff",
    ".avif", ".heic", ".heif", ".ico", ".svg", ".jfif", ".ppm", ".pgm", ".pbm",
    ".psd", ".exr", ".hdr", ".tga", ".jxl", ".eps", ".ai", ".dng", ".cr2", ".nef", ".arw",
}
VIDEO_EXTS = {
    ".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".wmv", ".flv",
    ".mpg", ".mpeg", ".ts", ".m2ts", ".3gp", ".3g2", ".ogv", ".vob", ".asf", ".rmvb",
}
AUDIO_EXTS = {
    ".mp3", ".wav", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".m4b", ".aac",
    ".wma", ".aiff", ".aif", ".alac", ".amr", ".mid", ".midi", ".ac3", ".dts", ".wv", ".ape", ".caf", ".au",
}
DOCUMENT_EXTS = {
    ".pdf", ".docx", ".docm", ".dotx", ".dotm", ".doc", ".dot",
    ".odt", ".ott", ".rtf", ".pages", ".wpd", ".xps", ".oxps", ".odg",
}
PRESENTATION_EXTS = {
    ".pptx", ".pptm", ".potx", ".potm", ".ppsx", ".ppsm",
    ".ppt", ".pot", ".pps", ".odp", ".otp", ".key",
}
SPREADSHEET_EXTS = {
    ".xlsx", ".xlsm", ".xltx", ".xltm", ".xlsb", ".xls", ".xlt",
    ".ods", ".ots", ".numbers", ".csv", ".tsv",
}
EBOOK_EXTS = {
    ".epub", ".mobi", ".azw", ".azw3", ".fb2", ".cbz", ".cbr", ".djvu",
}
ARCHIVE_EXTS = {
    ".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".bz2", ".tbz2",
    ".xz", ".txz", ".zst", ".tzst", ".iso", ".cab", ".apk", ".ipa",
    ".jar", ".war", ".ear", ".whl", ".deb", ".rpm", ".dmg", ".msi",
}
CODE_EXTS = {
    ".json", ".jsonl", ".json5", ".xml", ".yaml", ".yml", ".toml",
    ".html", ".htm", ".xhtml", ".css", ".scss", ".sass", ".less",
    ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".vue", ".svelte",
    ".py", ".pyw", ".pyi", ".java", ".kt", ".kts", ".scala", ".groovy",
    ".c", ".h", ".cpp", ".hpp", ".cc", ".cxx", ".cs", ".fs", ".go", ".rs",
    ".rb", ".php", ".swift", ".dart", ".zig", ".r", ".lua", ".pl", ".pm",
    ".sh", ".bash", ".zsh", ".fish", ".ps1", ".psm1", ".bat", ".cmd",
    ".sql", ".graphql", ".gql", ".proto", ".dockerfile", ".makefile",
}
DATA_EXTS = {
    ".sqlite", ".sqlite3", ".db", ".mdb", ".accdb",
    ".parquet", ".feather", ".arrow", ".avro", ".orc",
    ".npy", ".npz", ".h5", ".hdf5", ".pkl", ".pickle", ".mat", ".rdata", ".rds",
    ".bson", ".cbor", ".msgpack", ".wasm", ".onnx", ".pt", ".pth", ".safetensors",
}
FONT_EXTS = {".ttf", ".otf", ".woff", ".woff2", ".ttc", ".eot"}
MODEL3D_EXTS = {
    ".stl", ".obj", ".ply", ".glb", ".gltf", ".fbx", ".dae", ".3ds",
    ".blend", ".dxf", ".step", ".stp", ".iges", ".igs", ".usd", ".usda", ".usdc", ".usdz",
}
EXECUTABLE_EXTS = {".exe", ".dll", ".sys", ".com", ".elf", ".so", ".dylib", ".class", ".pyc", ".pyo"}
EMAIL_EXTS = {".eml", ".msg", ".mbox", ".ics", ".vcf", ".pem", ".crt", ".cer", ".der", ".p12", ".pfx"}
TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".rst", ".ini", ".cfg", ".conf",
    ".log", ".srt", ".vtt", ".sub", ".ass", ".ssa", ".lrc", ".tex", ".bib", ".env",
}

CATEGORY_TO_FILETYPE: Dict[str, int] = {
    "image": FileType.IMAGE_EXACT,
    "video": FileType.VIDEO_EXACT,
    "audio": FileType.AUDIO_EXACT,
    "document": FileType.DOCUMENT_EXACT,
    "presentation": FileType.PRESENTATION_EXACT,
    "spreadsheet": FileType.SPREADSHEET_EXACT,
    "ebook": FileType.EBOOK_EXACT,
    "archive": FileType.ARCHIVE_EXACT,
    "code": FileType.CODE_EXACT,
    "data": FileType.DATA_EXACT,
    "font": FileType.FONT_EXACT,
    "model3d": FileType.MODEL3D_EXACT,
    "executable": FileType.EXECUTABLE_EXACT,
    "email": FileType.EMAIL_EXACT,
    "text": FileType.TEXT_EXACT,
    "raw": FileType.RAW,
}

# Container headers
MAGIC_BND2 = b"BND2"
MAGIC_BINDAT_V1 = b"BINDAT"
MAGIC_BINIMG_V1 = b"BINIMG"

BND2_VERSION = 2
BND2_FIXED_FMT = "<4sBBBBIIQQ32sHB"  # 67 bytes before filename & ext
BND2_FIXED_SIZE = struct.calcsize(BND2_FIXED_FMT)
BND2_FLAG_COMPRESSED = 0x01
BND2_FLAG_INVERTED = 0x02

V1_HEADER_FMT = "<6sBBBIIB9x"  # 27 bytes
V1_HEADER_SIZE = struct.calcsize(V1_HEADER_FMT)
LEGACY_HEADER_FMT = "<6sBIIB6x"  # 22 bytes
LEGACY_HEADER_SIZE = struct.calcsize(LEGACY_HEADER_FMT)

# Chess packet framing (v2)
# Packet inner layout:
#   [nonce:1B][flags_ver:1B][game_idx:3B BE][chunk_len:1B][data:N B][crc32:4B BE]
PKT_MAGIC_NIBBLE = 0xC0
PKT_FLAG_FEC = 0x01
PKT_FLAG_LAST = 0x02
PKT_HEADER_SIZE = 6     # nonce(1) + flags_ver(1) + game_idx(3) + chunk_len(1)
PKT_CRC_SIZE = 4        # crc32(4)
PKT_OVERHEAD = PKT_HEADER_SIZE + PKT_CRC_SIZE  # 10 bytes

DEFAULT_MAX_MOVES = 200      # 200 plies = 100 full moves per game (Chess.com friendly)
DEFAULT_FEC_SYMBOLS = 16     # Reed-Solomon parity bytes (corrects up to 8 byte errors/game)
LARGE_GAME_WARN_THRESHOLD = 1000
RS_MAX_CODEWORD = 255        # GF(2^8) single-block RS limit


# ═══════════════════════════════════════════════════════════════
# Console & Path Helpers
# ═══════════════════════════════════════════════════════════════

def configure_console_encoding() -> None:
    """Ensure UTF-8 console output on Windows without crashing cp1252 terminals."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def clean_input_path(raw: str) -> Path:
    """Clean drag-and-drop paths from PowerShell/CMD (strips quotes and leading '& ')."""
    s = raw.strip()
    if s.startswith("& "):
        s = s[2:].strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        s = s[1:-1].strip()
    return Path(s)


def sanitize_filename(name: str, fallback: str = "restored") -> str:
    """Strip any directory traversal or invalid Windows filename characters."""
    base = name.replace("\\", "/").split("/")[-1]
    base = base.replace("\x00", "")
    base = re.sub(r'[<>:"/\\|?*]', "_", base).strip(" .")
    if not base or base in (".", ".."):
        return fallback
    return base


def sanitize_extension(ext: str) -> str:
    """Allow only safe short extensions like '.webp', '.mp4', '.txt'."""
    ext = ext.strip().lower()
    if not ext:
        return ""
    if not ext.startswith("."):
        ext = "." + ext
    if re.fullmatch(r"\.[a-z0-9_-]{1,15}", ext):
        return ext
    return ""


def get_unique_path(path: Path) -> Path:
    """Return a non-colliding path by appending _1, _2, ... if needed."""
    if not path.exists():
        return path
    stem, suffix, parent = path.stem, path.suffix, path.parent
    counter = 1
    while True:
        candidate = parent / f"{stem}_{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def format_size(num_bytes: int) -> str:
    """Human-readable byte size."""
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024.0 or unit == "GB":
            return f"{int(val)} B" if unit == "B" else f"{val:.2f} {unit}"
        val /= 1024.0
    return f"{num_bytes} B"


def sha256_bytes(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def _imread_unicode(path: Path, flags: int = 1) -> Optional["np.ndarray"]:
    """Load an image via OpenCV safely even for Unicode / non-ASCII Windows paths."""
    if not IMAGE_LIBS_AVAILABLE:
        raise RuntimeError("OpenCV/NumPy not installed. Run: pip install opencv-python numpy")
    buf = np.fromfile(str(path), dtype=np.uint8)
    if buf.size == 0:
        return None
    return cv2.imdecode(buf, flags)


def _imwrite_unicode(path: Path, img: "np.ndarray") -> None:
    """Save an image via OpenCV safely even for Unicode / non-ASCII Windows paths."""
    if not IMAGE_LIBS_AVAILABLE:
        raise RuntimeError("OpenCV/NumPy not installed. Run: pip install opencv-python numpy")
    ext = path.suffix.lower() or ".png"
    ok, encoded = cv2.imencode(ext, img)
    if not ok:
        raise RuntimeError(f"OpenCV failed to encode image as {ext}")
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded.tofile(str(path))


# ═══════════════════════════════════════════════════════════════
# Bit Stream Utilities (Lossless Padding)
# ═══════════════════════════════════════════════════════════════

class BitWriter:
    """Accumulate bits MSB-first and return exact complete bytes without extra zero bytes."""

    def __init__(self) -> None:
        self.buffer = bytearray()
        self.bit_pos = 0
        self.total_bits = 0

    def write_bits(self, value: int, num_bits: int) -> None:
        for i in range(num_bits - 1, -1, -1):
            bit = (value >> i) & 1
            if self.bit_pos == 0:
                self.buffer.append(0)
            if bit:
                self.buffer[-1] |= (1 << (7 - self.bit_pos))
            self.bit_pos = (self.bit_pos + 1) & 7
            self.total_bits += 1

    def get_bytes(self) -> bytes:
        """Return only complete bytes (drops 0..6 trailing pad bits from the final move)."""
        full_bytes = self.total_bits // 8
        return bytes(self.buffer[:full_bytes])


class BitReader:
    """Read bits MSB-first, zero-padding the final partial read so no bit is ever dropped."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.total_bits = len(data) * 8
        self.bit_offset = 0

    def remaining_bits(self) -> int:
        return self.total_bits - self.bit_offset

    def empty(self) -> bool:
        return self.bit_offset >= self.total_bits

    def read_bits_padded(self, num_bits: int) -> Tuple[int, int]:
        """
        Read up to num_bits MSB-first. If fewer than num_bits remain, pad the
        trailing low bits with 0s. Returns (value, real_bits_consumed).
        """
        if num_bits <= 0 or self.empty():
            return 0, 0
        value = 0
        consumed = 0
        for _ in range(num_bits):
            value <<= 1
            if self.bit_offset < self.total_bits:
                byte_idx = self.bit_offset >> 3
                bit_in_byte = self.bit_offset & 7
                bit = (self.data[byte_idx] >> (7 - bit_in_byte)) & 1
                value |= bit
                self.bit_offset += 1
                consumed += 1
        return value, consumed


# ═══════════════════════════════════════════════════════════════
# Forward Error Correction (Reed-Solomon)
# ═══════════════════════════════════════════════════════════════

class FECCodec:
    """Systematic Reed-Solomon codec over GF(2^8)."""

    def __init__(self, nsym: int = DEFAULT_FEC_SYMBOLS) -> None:
        if not REED_SOLOMON_AVAILABLE:
            raise RuntimeError("reedsolo is not installed. Run: pip install reedsolo")
        if nsym < 2 or nsym % 2 != 0 or nsym > 200:
            raise ValueError(f"fec_symbols must be an even integer in 2..200 (got {nsym})")
        self.nsym = nsym
        self.rs = RSCodec(nsym)

    def encode(self, data: bytes) -> bytes:
        if len(data) + self.nsym > RS_MAX_CODEWORD:
            raise ValueError(
                f"RS block too large ({len(data)} + {self.nsym} > {RS_MAX_CODEWORD} bytes)"
            )
        return bytes(self.rs.encode(data))

    def decode(self, data: bytes) -> Tuple[bytes, int]:
        """Decode and correct errors. Returns (decoded_bytes, num_bytes_corrected)."""
        decoded, _, errata = self.rs.decode(data)
        return bytes(decoded), len(errata)


# ═══════════════════════════════════════════════════════════════
# Media & Format Detection + Deep Metadata Probing
# ═══════════════════════════════════════════════════════════════

def _read_ooxml_core_props(zf: zipfile.ZipFile) -> Dict[str, str]:
    """Read title/creator safely from docProps/core.xml (capped at 64 KB)."""
    props: Dict[str, str] = {}
    name_map = {n.lower(): n for n in zf.namelist()}
    core_name = name_map.get("docprops/core.xml")
    if not core_name:
        return props
    try:
        raw = zf.read(core_name)[:65536]
        root = ET.fromstring(raw)
        for elem in root.iter():
            tag = elem.tag.split("}")[-1].lower()
            text = (elem.text or "").strip()
            if tag in ("title", "creator", "subject") and text:
                props[tag] = text[:80]
    except Exception:
        pass
    return props


def _inspect_zip_format(path: Path) -> Tuple[str, str]:
    """Inspect ZIP-based container (DOCX, PPTX, XLSX, ODT, ODP, ODS, EPUB, APK, JAR, WHL, ZIP)."""
    ext = path.suffix.lower()
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
            lower_set = {n.lower() for n in names}

            if "word/document.xml" in lower_set:
                label = ext.lstrip(".").upper() if ext in (".docm", ".dotx", ".dotm") else "DOCX"
                return ("document", label)
            if "ppt/presentation.xml" in lower_set:
                label = ext.lstrip(".").upper() if ext in (".pptm", ".potx", ".potm", ".ppsx", ".ppsm") else "PPTX"
                return ("presentation", label)
            if "xl/workbook.xml" in lower_set:
                label = ext.lstrip(".").upper() if ext in (".xlsm", ".xltx", ".xltm", ".xlsb") else "XLSX"
                return ("spreadsheet", label)
            if "mimetype" in lower_set:
                try:
                    mime_name = next(n for n in names if n.lower() == "mimetype")
                    mime = zf.read(mime_name)[:128].decode("ascii", errors="ignore").strip().lower()
                except Exception:
                    mime = ""
                if mime == "application/epub+zip":
                    return ("ebook", "EPUB")
                if "opendocument.text" in mime:
                    return ("document", "ODT")
                if "opendocument.presentation" in mime:
                    return ("presentation", "ODP")
                if "opendocument.spreadsheet" in mime:
                    return ("spreadsheet", "ODS")
                if "opendocument.graphics" in mime:
                    return ("document", "ODG")
            if "androidmanifest.xml" in lower_set:
                return ("archive", "APK")
            if "meta-inf/manifest.mf" in lower_set:
                return ("archive", "JAR" if ext != ".war" and ext != ".ear" else ext.lstrip(".").upper())
            if any(n.lower().endswith(".dist-info/metadata") for n in names):
                return ("archive", "WHL")
            if ext == ".cbz":
                return ("ebook", "CBZ")
            if ext in DOCUMENT_EXTS:
                return ("document", ext.lstrip(".").upper())
            if ext in PRESENTATION_EXTS:
                return ("presentation", ext.lstrip(".").upper())
            if ext in SPREADSHEET_EXTS:
                return ("spreadsheet", ext.lstrip(".").upper())
            if ext in EBOOK_EXTS:
                return ("ebook", ext.lstrip(".").upper())
            return ("archive", "ZIP")
    except Exception:
        if ext in DOCUMENT_EXTS:
            return ("document", ext.lstrip(".").upper())
        if ext in PRESENTATION_EXTS:
            return ("presentation", ext.lstrip(".").upper())
        if ext in SPREADSHEET_EXTS:
            return ("spreadsheet", ext.lstrip(".").upper())
        if ext in EBOOK_EXTS:
            return ("ebook", ext.lstrip(".").upper())
        return ("archive", "ZIP")


def _read_ole2_entry_names(path: Path, max_sectors: int = 64) -> List[str]:
    """Read UTF-16LE directory entry names from a legacy OLE2/CFB file (.doc/.ppt/.xls/.msg/.msi)."""
    names: List[str] = []
    try:
        file_size = path.stat().st_size
        if file_size < 512:
            return names
        with open(path, "rb") as f:
            hdr = f.read(512)
            if hdr[:8] != b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1":
                return names
            sector_shift = struct.unpack_from("<H", hdr, 30)[0]
            if sector_shift not in (9, 12):
                return names
            sector_size = 1 << sector_shift
            first_dir_sec = struct.unpack_from("<I", hdr, 48)[0]
            difat = list(struct.unpack_from("<109I", hdr, 76))
            fat: List[int] = []
            for sec in difat:
                if sec >= 0xFFFFFFFC:
                    break
                pos = (sec + 1) * sector_size
                if pos + sector_size > file_size:
                    break
                f.seek(pos)
                fat_bytes = f.read(sector_size)
                fat.extend(struct.unpack(f"<{sector_size // 4}I", fat_bytes))
                if len(fat) > 65536:
                    break

            sec = first_dir_sec
            visited = set()
            while sec < 0xFFFFFFFC and sec not in visited and len(visited) < max_sectors:
                visited.add(sec)
                pos = (sec + 1) * sector_size
                if pos + sector_size > file_size:
                    break
                f.seek(pos)
                sec_data = f.read(sector_size)
                for off in range(0, len(sec_data), 128):
                    entry = sec_data[off:off + 128]
                    if len(entry) < 128:
                        break
                    name_len = struct.unpack_from("<H", entry, 64)[0]
                    if 2 <= name_len <= 64:
                        raw_name = entry[:name_len - 2]
                        decoded = raw_name.decode("utf-16le", errors="ignore").strip("\x00")
                        if decoded:
                            names.append(decoded)
                if sec < len(fat):
                    sec = fat[sec]
                else:
                    break
    except Exception:
        pass
    return names


def _inspect_ole2_format(path: Path) -> Tuple[str, str]:
    """Identify legacy OLE2 binary Microsoft Office files (.doc/.ppt/.xls/.msg/.msi)."""
    entries = _read_ole2_entry_names(path)
    entry_set = set(entries)
    ext = path.suffix.lower()

    if "PowerPoint Document" in entry_set:
        return ("presentation", "PPT")
    if "WordDocument" in entry_set:
        return ("document", "DOC")
    if "Workbook" in entry_set or "Book" in entry_set:
        return ("spreadsheet", "XLS")
    if any(e.startswith("__substg1.0_") for e in entries):
        return ("email", "MSG")
    if ext == ".msi":
        return ("archive", "MSI")
    if ext in (".ppt", ".pot", ".pps"):
        return ("presentation", ext.lstrip(".").upper())
    if ext in (".doc", ".dot"):
        return ("document", ext.lstrip(".").upper())
    if ext in (".xls", ".xlt"):
        return ("spreadsheet", ext.lstrip(".").upper())
    if ext == ".msg":
        return ("email", "MSG")
    return ("raw", "OLE2")


def _probe_pdf_info(path: Path) -> str:
    """Inspect PDF version, approximate page count, encryption flag, and title."""
    try:
        file_size = path.stat().st_size
        read_limit = min(file_size, 4 * 1024 * 1024)
        with open(path, "rb") as f:
            data = f.read(read_limit)
        if not data.startswith(b"%PDF"):
            return "PDF document"
        ver_m = re.match(rb"%PDF-(\d+\.\d+)", data)
        version = ver_m.group(1).decode("ascii") if ver_m else "?"
        parts = [f"PDF v{version}"]

        if re.search(rb"/Encrypt\s+\d+\s+\d+\s+R|/Encrypt\s*<<", data):
            parts.append("encrypted/password-protected")
        else:
            page_count = len(re.findall(rb"/Type\s*/Page(?!s)\b", data))
            has_objstm = b"/ObjStm" in data
            if page_count > 0:
                prefix = "~" if (has_objstm or file_size > read_limit) else ""
                parts.append(f"{prefix}{page_count} page(s)")
            elif has_objstm:
                parts.append("compressed object streams")

        title_m = re.search(rb"/Title\s*\(([^)\\]{1,80})\)", data)
        if title_m:
            title = title_m.group(1).decode("latin-1", errors="ignore").strip()
            if title and all(32 <= ord(c) < 127 for c in title):
                parts.append(f'Title="{title}"')
        return ", ".join(parts)
    except Exception:
        return "PDF document"


def detect_file_signature(path: Path) -> Optional[Tuple[str, str]]:
    """Detect binary format signatures across images, video, audio, docs, archives, fonts, 3D, DB, etc."""
    try:
        with open(path, "rb") as f:
            header = f.read(512)
    except OSError:
        return None
    if not header:
        return None

    ext = path.suffix.lower()

    # RIFF family (distinguish WEBP vs WAV vs AVI!)
    if len(header) >= 12 and header[:4] == b"RIFF":
        riff_type = header[8:12]
        if riff_type == b"WEBP":
            return ("image", "WEBP")
        if riff_type == b"WAVE":
            return ("audio", "WAV")
        if riff_type == b"AVI ":
            return ("video", "AVI")
        return ("raw", "RIFF")

    # Documents / Presentations / Spreadsheets / eBooks / Archives
    if header.startswith(b"%PDF"):
        return ("document", "PDF")
    if header.startswith(b"PK\x03\x04") or header.startswith(b"PK\x05\x06"):
        return _inspect_zip_format(path)
    if header.startswith(b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"):
        return _inspect_ole2_format(path)
    if header.startswith(b"{\\rtf"):
        return ("document", "RTF")
    if header.startswith(b"AT&TFORM"):
        return ("ebook", "DJVU")
    if header.startswith(b"7z\xBC\xAF\x27\x1C"):
        return ("archive", "7Z")
    if header.startswith(b"Rar!\x1A\x07"):
        return ("ebook", "CBR") if ext == ".cbr" else ("archive", "RAR")
    if header.startswith(b"\x1F\x8B"):
        return ("archive", "TAR.GZ" if path.name.lower().endswith((".tar.gz", ".tgz")) else "GZIP")
    if header.startswith(b"BZh"):
        return ("archive", "BZIP2")
    if header.startswith(b"\xFD7zXZ\x00"):
        return ("archive", "XZ")
    if header.startswith(b"\x28\xB5\x2F\xFD"):
        return ("archive", "ZSTD")
    if len(header) >= 262 and header[257:262] == b"ustar":
        return ("archive", "TAR")

    # Images
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return ("image", "PNG")
    if header.startswith(b"\xff\xd8\xff"):
        return ("image", "JPEG")
    if header.startswith((b"GIF87a", b"GIF89a")):
        return ("image", "GIF")
    if header.startswith(b"BM"):
        return ("image", "BMP")
    if header.startswith((b"II\x2a\x00", b"MM\x00\x2a")):
        return ("image", "TIFF")
    if header.startswith(b"8BPS"):
        return ("image", "PSD")
    if header.startswith(b"\x00\x00\x01\x00") and ext == ".ico":
        return ("image", "ICO")
    if header.startswith(b"\x76\x2F\x31\x01"):
        return ("image", "EXR")
    if header.startswith(b"#?RADIANCE"):
        return ("image", "HDR")
    if header.startswith((b"\xFF\x0A", b"\x00\x00\x00\x0CJXL ")):
        return ("image", "JXL")

    # ISO-BMFF (MP4 / MOV / M4A / AVIF / HEIC)
    if len(header) >= 12 and header[4:8] == b"ftyp":
        brand = header[8:12]
        if brand in (b"avif", b"avis", b"heic", b"heix", b"hevc", b"mif1", b"msf1"):
            return ("image", brand.decode("ascii", errors="ignore").upper())
        if brand in (b"M4A ", b"M4B ", b"M4P "):
            return ("audio", "M4A")
        if brand == b"qt  ":
            return ("video", "MOV")
        return ("video", "MP4")

    # Video
    if header.startswith(b"\x1a\x45\xdf\xa3"):
        return ("video", "WEBM" if ext == ".webm" else "MKV/WEBM")
    if header.startswith(b"FLV\x01"):
        return ("video", "FLV")
    if header.startswith(b"\x30\x26\xB2\x75\x8E\x66\xCF\x11"):
        return ("audio" if ext == ".wma" else "video", "WMA" if ext == ".wma" else "WMV/ASF")

    # Audio
    if header.startswith(b"fLaC"):
        return ("audio", "FLAC")
    if header.startswith(b"OggS"):
        if ext == ".ogv":
            return ("video", "OGV")
        return ("audio", "OPUS" if b"OpusHead" in header[:64] else "OGG")
    if header.startswith(b"ID3") or (len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0):
        return ("audio", "MP3")
    if header.startswith(b"MThd"):
        return ("audio", "MIDI")
    if header.startswith(b"FORM") and len(header) >= 12 and header[8:12] in (b"AIFF", b"AIFC"):
        return ("audio", "AIFF")
    if header.startswith(b"#!AMR"):
        return ("audio", "AMR")

    # Databases & Structured Binary Data
    if header.startswith(b"SQLite format 3\x00"):
        return ("data", "SQLITE")
    if header.startswith(b"PAR1"):
        return ("data", "PARQUET")
    if header.startswith(b"\x89HDF\r\n\x1A\n"):
        return ("data", "HDF5")
    if header.startswith(b"\x93NUMPY"):
        return ("data", "NPY")
    if header.startswith(b"\x00asm"):
        return ("data", "WASM")

    # Fonts
    if header.startswith(b"wOF2"):
        return ("font", "WOFF2")
    if header.startswith(b"wOFF"):
        return ("font", "WOFF")
    if header.startswith(b"OTTO"):
        return ("font", "OTF")
    if header.startswith(b"ttcf"):
        return ("font", "TTC")
    if header.startswith((b"\x00\x01\x00\x00", b"true")) and ext == ".ttf":
        return ("font", "TTF")

    # 3D Models
    if header.startswith(b"glTF"):
        return ("model3d", "GLB")
    if header.startswith(b"BLENDER"):
        return ("model3d", "BLEND")

    # Executables / Bytecode (stored as opaque bytes only, never executed)
    if header.startswith(b"\x7FELF"):
        return ("executable", "ELF")
    if header.startswith(b"MZ") and ext in (".exe", ".dll", ".sys", ".com", ".scr"):
        return ("executable", ext.lstrip(".").upper())
    if header.startswith(b"\xCA\xFE\xBA\xBE") and ext == ".class":
        return ("executable", "JAVA CLASS")

    # Text-based structured formats
    head_l = header.lstrip()[:128]
    head_low = head_l.lower()
    if head_low.startswith(b"<svg") or (head_low.startswith(b"<?xml") and b"<svg" in header[:400].lower()):
        return ("image", "SVG")
    if head_l.startswith(b"BEGIN:VCALENDAR"):
        return ("email", "ICS")
    if head_l.startswith(b"BEGIN:VCARD"):
        return ("email", "VCF")
    if head_l.startswith(b"-----BEGIN "):
        return ("email", "PEM")
    if head_low.startswith(b"solid ") and ext == ".stl":
        return ("model3d", "STL")
    return None


def looks_like_text(path: Path, sample_bytes: int = 8192) -> bool:
    """Heuristic check for UTF-8 / ASCII text files without binary null bytes."""
    try:
        with open(path, "rb") as f:
            sample = f.read(sample_bytes)
    except OSError:
        return False
    if not sample:
        return path.suffix.lower() in (TEXT_EXTS | CODE_EXTS)
    if b"\x00" in sample:
        return False
    try:
        sample.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def detect_media_category(path: Path) -> Tuple[str, str]:
    """Classify input file into a rich media/document/data category and format label."""
    if path.is_dir():
        return ("archive", "FOLDER->ZIP")

    sig = detect_file_signature(path)
    if sig is not None:
        return sig

    ext = path.suffix.lower()
    ext_groups = [
        (DOCUMENT_EXTS, "document"),
        (PRESENTATION_EXTS, "presentation"),
        (SPREADSHEET_EXTS, "spreadsheet"),
        (EBOOK_EXTS, "ebook"),
        (IMAGE_EXTS, "image"),
        (VIDEO_EXTS, "video"),
        (AUDIO_EXTS, "audio"),
        (ARCHIVE_EXTS, "archive"),
        (CODE_EXTS, "code"),
        (DATA_EXTS, "data"),
        (FONT_EXTS, "font"),
        (MODEL3D_EXTS, "model3d"),
        (EXECUTABLE_EXTS, "executable"),
        (EMAIL_EXTS, "email"),
        (TEXT_EXTS, "text"),
    ]
    for ext_set, cat in ext_groups:
        if ext in ext_set:
            return (cat, ext.lstrip(".").upper() or cat.upper())
    if looks_like_text(path):
        return ("text", "UTF-8 TEXT")
    return ("raw", ext.lstrip(".").upper() or "BIN")


def has_container_header(path: Path) -> bool:
    """Return True if path begins with BND2, BINDAT v1, or BINIMG v1 magic."""
    try:
        with open(path, "rb") as f:
            head = f.read(6)
    except OSError:
        return False
    return head.startswith(MAGIC_BND2) or head in (MAGIC_BINDAT_V1, MAGIC_BINIMG_V1)


def _ffprobe_info(path: Path) -> Optional[dict]:
    """Run ffprobe safely (if installed) to inspect video/audio stream metadata."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    try:
        proc = subprocess.run(
            [
                ffprobe, "-v", "quiet",
                "-print_format", "json",
                "-show_format", "-show_streams",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout:
            return None
        return json.loads(proc.stdout)
    except Exception:
        return None


def probe_media_info(path: Path, category: str) -> Tuple[int, int, str]:
    """
    Return (width, height, human_summary) for images, video, audio, PDF, DOCX, PPT/PPTX,
    XLSX/XLS, eBooks, archives, SQLite DBs, fonts, 3D models, code, text, email/certs, etc.
    Never fails if optional tools are unavailable.
    """
    ext = path.suffix.lower()

    if path.is_dir():
        files = [p for p in path.rglob("*") if p.is_file()]
        total = sum(p.stat().st_size for p in files)
        return 0, 0, f"folder with {len(files)} file(s), {format_size(total)} (packed as lossless ZIP)"

    if category == "image":
        if ext == ".svg":
            return 0, 0, "SVG vector image (exact XML/color preserved)"
        if IMAGE_LIBS_AVAILABLE and ext not in (".psd", ".ico", ".exr", ".hdr", ".dng", ".cr2", ".nef", ".arw", ".ai", ".eps"):
            img = _imread_unicode(path, cv2.IMREAD_UNCHANGED)
            if img is not None:
                h, w = img.shape[:2]
                if img.ndim == 2:
                    return w, h, f"{w}x{h}, grayscale (1ch)"
                ch = img.shape[2]
                desc = {3: "color RGB (3ch)", 4: "color RGBA with alpha (4ch)"}.get(ch, f"{ch}ch")
                return w, h, f"{w}x{h}, {desc}"
        if PIL_AVAILABLE:
            try:
                with PILImage.open(path) as im:
                    w, h = im.size
                    extra = []
                    if getattr(im, "is_animated", False):
                        extra.append(f"{getattr(im, 'n_frames', '?')} frames")
                    if im.info.get("icc_profile"):
                        extra.append("ICC color profile")
                    suffix = (", " + ", ".join(extra)) if extra else ""
                    return w, h, f"{w}x{h}, mode={im.mode}{suffix}"
            except Exception:
                pass
        return 0, 0, "image (exact bytes preserved)"

    if category == "video":
        info = _ffprobe_info(path)
        if info:
            streams = info.get("streams", [])
            fmt = info.get("format", {})
            v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
            a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
            parts: List[str] = []
            w, h = 0, 0
            if v_stream:
                w = int(v_stream.get("width") or 0)
                h = int(v_stream.get("height") or 0)
                pix_fmt = v_stream.get("pix_fmt", "")
                codec = v_stream.get("codec_name", "")
                fps_raw = v_stream.get("avg_frame_rate") or v_stream.get("r_frame_rate") or ""
                fps_str = ""
                if "/" in fps_raw:
                    num, den = fps_raw.split("/", 1)
                    try:
                        if float(den) > 0:
                            fps_str = f"{float(num) / float(den):.2f} fps"
                    except ValueError:
                        pass
                v_desc = f"{w}x{h}" if w and h else "video"
                if codec:
                    v_desc += f", {codec}"
                if pix_fmt:
                    color_note = "gray" if pix_fmt.startswith("gray") else "color"
                    v_desc += f", {pix_fmt} ({color_note})"
                if fps_str:
                    v_desc += f", {fps_str}"
                parts.append(v_desc)
            if a_stream:
                acodec = a_stream.get("codec_name", "audio")
                sr = a_stream.get("sample_rate", "?")
                ch = a_stream.get("channels", "?")
                parts.append(f"audio: {acodec} {sr}Hz {ch}ch")
            else:
                parts.append("no audio stream")
            dur = fmt.get("duration")
            if dur:
                try:
                    parts.append(f"{float(dur):.2f}s")
                except ValueError:
                    pass
            return w, h, ", ".join(parts)
        return 0, 0, "video (exact bytes preserved; add ffprobe for stream details)"

    if category == "audio":
        info = _ffprobe_info(path)
        if info:
            streams = info.get("streams", [])
            fmt = info.get("format", {})
            a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
            parts = []
            if a_stream:
                codec = a_stream.get("codec_name", "audio")
                sr = a_stream.get("sample_rate", "?")
                ch = a_stream.get("channels")
                ch_label = {1: "mono", 2: "stereo"}.get(ch, f"{ch}ch" if ch else "?")
                parts.append(f"{codec}, {sr} Hz, {ch_label}")
            dur = fmt.get("duration")
            if dur:
                try:
                    parts.append(f"{float(dur):.2f}s")
                except ValueError:
                    pass
            br = fmt.get("bit_rate")
            if br:
                try:
                    parts.append(f"{int(br) // 1000} kbps")
                except ValueError:
                    pass
            if parts:
                return 0, 0, ", ".join(parts)
        if MUTAGEN_AVAILABLE:
            try:
                mf = mutagen.File(str(path))
                if mf is not None and mf.info is not None:
                    mi = mf.info
                    parts = []
                    sr = getattr(mi, "sample_rate", None)
                    ch = getattr(mi, "channels", None)
                    length = getattr(mi, "length", None)
                    if sr:
                        parts.append(f"{sr} Hz")
                    if ch:
                        parts.append({1: "mono", 2: "stereo"}.get(ch, f"{ch}ch"))
                    if length:
                        parts.append(f"{length:.2f}s")
                    if parts:
                        return 0, 0, ", ".join(parts)
            except Exception:
                pass
        if ext == ".wav":
            try:
                with wave.open(str(path), "rb") as wf:
                    ch = wf.getnchannels()
                    ch_label = {1: "mono", 2: "stereo"}.get(ch, f"{ch}ch")
                    sr = wf.getframerate()
                    dur = wf.getnframes() / float(sr) if sr else 0.0
                    return 0, 0, f"PCM WAV, {sr} Hz, {ch_label}, {wf.getsampwidth() * 8}-bit, {dur:.2f}s"
            except Exception:
                pass
        return 0, 0, "audio file (exact bytes preserved)"

    if category == "document":
        try:
            with open(path, "rb") as f:
                head = f.read(8)
        except OSError:
            return 0, 0, "document"
        if head.startswith(b"%PDF"):
            return 0, 0, _probe_pdf_info(path)
        if head.startswith(b"{\\rtf"):
            return 0, 0, "RTF rich text document"
        if head.startswith(b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"):
            return 0, 0, "legacy Word/OLE2 binary document (exact bytes preserved)"
        if zipfile.is_zipfile(path):
            try:
                with zipfile.ZipFile(path, "r") as zf:
                    lower_names = [n.lower() for n in zf.namelist()]
                    parts = []
                    if "word/document.xml" in lower_names:
                        parts.append("Word OOXML document")
                        media = [n for n in lower_names if n.startswith("word/media/")]
                        if media:
                            parts.append(f"{len(media)} embedded media file(s)")
                    elif any(n.endswith("content.xml") for n in lower_names):
                        parts.append("OpenDocument text")
                    props = _read_ooxml_core_props(zf)
                    if "title" in props:
                        parts.append(f'Title="{props["title"]}"')
                    if "creator" in props:
                        parts.append(f'Author="{props["creator"]}"')
                    if parts:
                        return 0, 0, ", ".join(parts)
            except Exception:
                pass
        return 0, 0, "document (exact bytes preserved)"

    if category == "presentation":
        try:
            with open(path, "rb") as f:
                head = f.read(8)
        except OSError:
            return 0, 0, "presentation"
        if head.startswith(b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"):
            return 0, 0, "legacy PowerPoint 97-2003 (OLE2 binary, exact bytes preserved)"
        if zipfile.is_zipfile(path):
            try:
                with zipfile.ZipFile(path, "r") as zf:
                    lower_names = [n.lower() for n in zf.namelist()]
                    parts = []
                    if "ppt/presentation.xml" in lower_names:
                        slides = [n for n in lower_names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
                        parts.append(f"PowerPoint OOXML, {len(slides)} slide(s)")
                        media = [n for n in lower_names if n.startswith("ppt/media/")]
                        if media:
                            parts.append(f"{len(media)} embedded media file(s)")
                    elif any(n.endswith("content.xml") for n in lower_names):
                        parts.append("OpenDocument presentation")
                    props = _read_ooxml_core_props(zf)
                    if "title" in props:
                        parts.append(f'Title="{props["title"]}"')
                    if parts:
                        return 0, 0, ", ".join(parts)
            except Exception:
                pass
        return 0, 0, "presentation (exact bytes preserved)"

    if category == "spreadsheet":
        if ext in (".csv", ".tsv"):
            try:
                text = path.read_bytes().decode("utf-8", errors="replace")
                lines = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
                return 0, 0, f"{ext.lstrip('.').upper()} table, {lines} row(s)"
            except OSError:
                return 0, 0, "tabular data"
        try:
            with open(path, "rb") as f:
                head = f.read(8)
        except OSError:
            return 0, 0, "spreadsheet"
        if head.startswith(b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"):
            return 0, 0, "legacy Excel 97-2003 (OLE2 binary, exact bytes preserved)"
        if zipfile.is_zipfile(path):
            try:
                with zipfile.ZipFile(path, "r") as zf:
                    lower_names = [n.lower() for n in zf.namelist()]
                    if "xl/workbook.xml" in lower_names:
                        sheets = [n for n in lower_names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)]
                        props = _read_ooxml_core_props(zf)
                        msg = f"Excel OOXML, {len(sheets)} sheet(s)"
                        if "title" in props:
                            msg += f', Title="{props["title"]}"'
                        return 0, 0, msg
            except Exception:
                pass
        return 0, 0, "spreadsheet (exact bytes preserved)"

    if category == "ebook":
        if zipfile.is_zipfile(path):
            try:
                with zipfile.ZipFile(path, "r") as zf:
                    names = zf.namelist()
                    chapters = [n for n in names if n.lower().endswith((".xhtml", ".html", ".htm"))]
                    if chapters:
                        return 0, 0, f"EPUB/CBZ archive, {len(chapters)} HTML/XHTML chapter(s), {len(names)} item(s)"
                    return 0, 0, f"eBook archive, {len(names)} item(s)"
            except Exception:
                pass
        return 0, 0, "eBook (exact bytes preserved)"

    if category == "archive":
        if zipfile.is_zipfile(path):
            try:
                with zipfile.ZipFile(path, "r") as zf:
                    infos = zf.infolist()
                    total_uncomp = sum(i.file_size for i in infos)
                    return 0, 0, f"ZIP container, {len(infos)} item(s), {format_size(total_uncomp)} uncompressed"
            except Exception:
                pass
        if ext in (".tar", ".tgz", ".gz", ".bz2", ".xz") and (".tar" in path.name.lower() or ext in (".tar", ".tgz")):
            try:
                with tarfile.open(path, "r:*") as tf:
                    members = tf.getmembers()
                    return 0, 0, f"TAR archive, {len(members)} item(s)"
            except Exception:
                pass
        return 0, 0, "archive (exact bytes preserved)"

    if category == "data":
        try:
            with open(path, "rb") as f:
                hdr = f.read(32)
            if hdr.startswith(b"SQLite format 3\x00") and len(hdr) >= 18:
                page_sz = struct.unpack_from(">H", hdr, 16)[0]
                page_sz = 65536 if page_sz == 1 else page_sz
                return 0, 0, f"SQLite 3 database (page size {page_sz} B)"
        except Exception:
            pass
        return 0, 0, "structured data/database (exact bytes preserved)"

    if category in ("text", "code", "email"):
        try:
            text = path.read_bytes().decode("utf-8", errors="replace")
            line_count = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
            return 0, 0, f"{category}, {line_count} line(s)"
        except OSError:
            return 0, 0, category

    if category == "font":
        return 0, 0, "font file (exact glyphs/tables preserved)"
    if category == "model3d":
        return 0, 0, "3D/CAD model (exact geometry/materials preserved)"
    if category == "executable":
        return 0, 0, "executable/library (stored as raw bytes only, never executed)"

    return 0, 0, "binary file"


# ═══════════════════════════════════════════════════════════════
# Container Layer: File <-> Binary (.bin)
# ═══════════════════════════════════════════════════════════════

def pack_bnd2_container(
    file_type: int,
    raw_payload: bytes,
    filename: str = "",
    ext: str = "",
    width: int = 0,
    height: int = 0,
    inverted: bool = False,
    compress: bool = True,
) -> bytes:
    """Pack raw bytes into a BND2 container with SHA-256 and optional zlib compression."""
    digest = sha256_bytes(raw_payload)
    raw_size = len(raw_payload)

    flags = 0
    if inverted:
        flags |= BND2_FLAG_INVERTED

    stored_payload = raw_payload
    if compress and raw_size > 0:
        compressed = zlib.compress(raw_payload, level=6)
        if len(compressed) < raw_size:
            stored_payload = compressed
            flags |= BND2_FLAG_COMPRESSED

    safe_name = sanitize_filename(filename, fallback="").encode("utf-8")[:65535]
    safe_ext = sanitize_extension(ext).encode("utf-8")[:255]

    header = struct.pack(
        BND2_FIXED_FMT,
        MAGIC_BND2,
        BND2_VERSION,
        int(file_type),
        flags,
        0,
        int(width),
        int(height),
        raw_size,
        len(stored_payload),
        digest,
        len(safe_name),
        len(safe_ext),
    )
    return header + safe_name + safe_ext + stored_payload


def parse_container_bytes(blob: bytes) -> dict:
    """
    Parse a BND2, BINDAT v1, or BINIMG v1 container from bytes.
    Returns dict with keys:
      format, version, file_type, width, height, inverted, compressed,
      raw_payload, raw_size, stored_size, sha256, sha256_ok, filename, ext
    """
    if len(blob) >= BND2_FIXED_SIZE and blob[:4] == MAGIC_BND2:
        (
            _magic, version, file_type, flags, _reserved,
            width, height, raw_size, stored_size,
            expected_sha256, name_len, ext_len,
        ) = struct.unpack(BND2_FIXED_FMT, blob[:BND2_FIXED_SIZE])

        if version != BND2_VERSION:
            raise ValueError(f"Unsupported BND2 version: {version}")

        meta_end = BND2_FIXED_SIZE + name_len + ext_len
        if len(blob) < meta_end:
            raise ValueError("BND2 container truncated inside metadata header")

        filename = blob[BND2_FIXED_SIZE:BND2_FIXED_SIZE + name_len].decode("utf-8", errors="replace")
        ext = blob[BND2_FIXED_SIZE + name_len:meta_end].decode("utf-8", errors="replace")
        payload_end = meta_end + stored_size
        if len(blob) < payload_end:
            raise ValueError(
                f"BND2 payload truncated: got {len(blob) - meta_end} bytes, expected {stored_size}"
            )

        stored_payload = blob[meta_end:payload_end]
        compressed = bool(flags & BND2_FLAG_COMPRESSED)
        inverted = bool(flags & BND2_FLAG_INVERTED)

        if compressed:
            raw_payload = zlib.decompress(stored_payload)
        else:
            raw_payload = stored_payload

        if len(raw_payload) != raw_size:
            raise ValueError(
                f"BND2 decompressed size mismatch: got {len(raw_payload)}, expected {raw_size}"
            )

        actual_sha = sha256_bytes(raw_payload)
        sha_ok = (actual_sha == expected_sha256)
        return {
            "format": "BND2",
            "version": version,
            "file_type": file_type,
            "width": width,
            "height": height,
            "inverted": inverted,
            "compressed": compressed,
            "raw_payload": raw_payload,
            "raw_size": raw_size,
            "stored_size": stored_size,
            "sha256": expected_sha256,
            "sha256_ok": sha_ok,
            "filename": sanitize_filename(filename, fallback="restored"),
            "ext": sanitize_extension(ext),
        }

    # BINDAT v1 / BINIMG v1 (27-byte header)
    if len(blob) >= V1_HEADER_SIZE and blob[:6] in (MAGIC_BINDAT_V1, MAGIC_BINIMG_V1):
        _magic, version, file_type, _reserved, width, height, inverted = struct.unpack(
            V1_HEADER_FMT, blob[:V1_HEADER_SIZE]
        )
        raw_payload = blob[V1_HEADER_SIZE:]
        return {
            "format": "BINDAT_V1",
            "version": version,
            "file_type": file_type,
            "width": width,
            "height": height,
            "inverted": bool(inverted),
            "compressed": False,
            "raw_payload": raw_payload,
            "raw_size": len(raw_payload),
            "stored_size": len(raw_payload),
            "sha256": sha256_bytes(raw_payload),
            "sha256_ok": True,
            "filename": "",
            "ext": "",
        }

    # Legacy BINIMG (22-byte header)
    if len(blob) >= LEGACY_HEADER_SIZE and blob[:6] == MAGIC_BINIMG_V1:
        _magic, version, width, height, inverted = struct.unpack(
            LEGACY_HEADER_FMT, blob[:LEGACY_HEADER_SIZE]
        )
        raw_payload = blob[LEGACY_HEADER_SIZE:]
        return {
            "format": "BINIMG_LEGACY",
            "version": version,
            "file_type": FileType.IMAGE_BINARY,
            "width": width,
            "height": height,
            "inverted": bool(inverted),
            "compressed": False,
            "raw_payload": raw_payload,
            "raw_size": len(raw_payload),
            "stored_size": len(raw_payload),
            "sha256": sha256_bytes(raw_payload),
            "sha256_ok": True,
            "filename": "",
            "ext": ".png",
        }

    raise ValueError("Unrecognized binary format (missing BND2 / BINDAT / BINIMG header)")


def file_to_binary(
    input_path: Path,
    binary_output: Path,
    file_type: int = FileType.RAW,
    invert: bool = False,
    compress: bool = True,
) -> dict:
    """Convert any file into a BND2 .bin container and return summary info."""
    category, label = detect_media_category(input_path)
    orig_name = input_path.name
    orig_ext = input_path.suffix.lower()

    if input_path.is_dir():
        width, height, summary = probe_media_info(input_path, category)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for item in sorted(input_path.rglob("*")):
                if item.is_file():
                    arcname = item.relative_to(input_path).as_posix()
                    zf.write(item, arcname=arcname)
        raw_payload = buf.getvalue()
        orig_name = f"{input_path.name}.zip"
        orig_ext = ".zip"
        file_type = FileType.ARCHIVE_EXACT
        invert_flag = False
        print(f"  Detected: {label} ({summary})")
        print(f"  Mode: {TYPE_NAMES[file_type]} — entire folder packed losslessly as ZIP")

    elif file_type in EXACT_FILE_TYPES:
        raw_payload = input_path.read_bytes()
        width, height, summary = probe_media_info(input_path, category)
        invert_flag = False
        print(f"  Detected: {label} ({summary})")
        print(f"  Mode: {TYPE_NAMES[file_type]} — original bytes preserved 100%")

    elif file_type in (FileType.IMAGE_COLOR, FileType.IMAGE_RGBA):
        img = _imread_unicode(input_path, cv2.IMREAD_UNCHANGED)
        if img is None:
            raise ValueError(f"Could not decode image: {input_path}")
        height, width = img.shape[:2]
        if img.ndim == 2:
            # Promote grayscale to 3-ch RGB only when user explicitly asks for color pixels
            rgb = cv2.cvtColor(img, cv2.COLOR_GRAY2RGB)
            raw_payload = rgb.tobytes()
            file_type = FileType.IMAGE_COLOR
        elif img.shape[2] == 4:
            rgba = cv2.cvtColor(img, cv2.COLOR_BGRA2RGBA)
            raw_payload = rgba.tobytes()
            file_type = FileType.IMAGE_RGBA
            print(f"  Image: {width}x{height}, Color RGBA (32bpp with alpha preserved)")
        else:
            rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            raw_payload = rgb.tobytes()
            file_type = FileType.IMAGE_COLOR
            print(f"  Image: {width}x{height}, Color RGB (24bpp)")
        orig_ext = ".png"
        invert_flag = False

    elif file_type == FileType.IMAGE_GRAY:
        img = _imread_unicode(input_path, cv2.IMREAD_GRAYSCALE)
        if img is None:
            raise ValueError(f"Could not decode image: {input_path}")
        height, width = img.shape[:2]
        raw_payload = img.tobytes()
        orig_ext = ".png"
        invert_flag = False
        print(f"  Image: {width}x{height}, Grayscale (8bpp)")

    elif file_type == FileType.IMAGE_BINARY:
        img = _imread_unicode(input_path, cv2.IMREAD_GRAYSCALE)
        if img is None:
            raise ValueError(f"Could not decode image: {input_path}")
        height, width = img.shape[:2]
        otsu_thresh, binary = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        binary_01 = (binary // 255).astype(np.uint8)
        if invert:
            binary_01 = 1 - binary_01
        raw_payload = np.packbits(binary_01.flatten(), bitorder="big").tobytes()
        orig_ext = ".png"
        invert_flag = bool(invert)
        white_px = int(np.count_nonzero(binary_01))
        total_px = width * height
        print(
            f"  Image: {width}x{height}, Binary (1bpp, Otsu={otsu_thresh:.0f}, "
            f"white={100.0 * white_px / total_px:.1f}%, inverted={invert_flag})"
        )
    else:
        raise ValueError(f"Unknown file_type: {file_type}")

    container = pack_bnd2_container(
        file_type=file_type,
        raw_payload=raw_payload,
        filename=orig_name,
        ext=orig_ext,
        width=width,
        height=height,
        inverted=invert_flag,
        compress=compress,
    )
    binary_output.parent.mkdir(parents=True, exist_ok=True)
    binary_output.write_bytes(container)

    parsed = parse_container_bytes(container)
    comp_note = (
        f"compressed {format_size(parsed['raw_size'])} -> {format_size(parsed['stored_size'])} "
        f"({100.0 * parsed['stored_size'] / max(1, parsed['raw_size']):.1f}%)"
        if parsed["compressed"]
        else "uncompressed (already compact or disabled)"
    )
    print(f"  Binary: {binary_output} ({format_size(len(container))}, {comp_note})")
    print(f"  SHA-256: {parsed['sha256'].hex()[:16]}...")
    return {
        "binary_size": len(container),
        "raw_size": parsed["raw_size"],
        "stored_size": parsed["stored_size"],
        "compressed": parsed["compressed"],
        "sha256": parsed["sha256"].hex(),
        "file_type": file_type,
    }


def read_binary_packed(
    binary_path: Path,
    width: Optional[int] = None,
    height: Optional[int] = None,
    invert: Optional[bool] = None,
) -> Tuple[Union[bytes, "np.ndarray"], int, int, int, bool]:
    """
    Backward-compatible helper that reads a BND2 / BINDAT v1 / BINIMG v1 .bin file.
    Returns (data, width, height, file_type, inverted).
    """
    info = parse_container_bytes(binary_path.read_bytes())
    data, w, h, ft, inv = decode_container_payload(info, width=width, height=height, invert=invert)
    return data, w, h, ft, inv


def decode_container_payload(
    info: dict,
    width: Optional[int] = None,
    height: Optional[int] = None,
    invert: Optional[bool] = None,
) -> Tuple[Union[bytes, "np.ndarray"], int, int, int, bool]:
    """Convert parsed container dict into raw bytes or a NumPy image array."""
    ft = info["file_type"]
    w = width if width is not None else info["width"]
    h = height if height is not None else info["height"]
    inv = bool(invert) if invert is not None else bool(info["inverted"])
    payload: bytes = info["raw_payload"]

    if ft in EXACT_FILE_TYPES:
        return payload, w, h, ft, False

    if not IMAGE_LIBS_AVAILABLE:
        raise RuntimeError("OpenCV/NumPy required to decode raw pixel image modes")

    if ft == FileType.IMAGE_BINARY:
        expected_bits = w * h
        expected_bytes = (expected_bits + 7) // 8
        if len(payload) < expected_bytes:
            raise ValueError(f"Binary image data too small: {len(payload)} < {expected_bytes} bytes")
        arr = np.frombuffer(payload[:expected_bytes], dtype=np.uint8)
        bits = np.unpackbits(arr, bitorder="big")[:expected_bits].reshape(h, w)
        if inv:
            bits = 1 - bits
        return bits, w, h, ft, inv

    if ft == FileType.IMAGE_GRAY:
        expected_bytes = w * h
        if len(payload) < expected_bytes:
            raise ValueError(f"Grayscale data too small: {len(payload)} < {expected_bytes} bytes")
        img = np.frombuffer(payload[:expected_bytes], dtype=np.uint8).reshape(h, w)
        return img, w, h, ft, False

    if ft == FileType.IMAGE_COLOR:
        expected_bytes = w * h * 3
        if len(payload) < expected_bytes:
            raise ValueError(f"RGB color data too small: {len(payload)} < {expected_bytes} bytes")
        img = np.frombuffer(payload[:expected_bytes], dtype=np.uint8).reshape(h, w, 3)
        return img, w, h, ft, False

    if ft == FileType.IMAGE_RGBA:
        expected_bytes = w * h * 4
        if len(payload) < expected_bytes:
            raise ValueError(f"RGBA color data too small: {len(payload)} < {expected_bytes} bytes")
        img = np.frombuffer(payload[:expected_bytes], dtype=np.uint8).reshape(h, w, 4)
        return img, w, h, ft, False

    raise ValueError(f"Unknown file type in container: {ft}")


def binary_to_file(data: Union[bytes, "np.ndarray"], output_path: Path, file_type: int) -> None:
    """Write decoded bytes or image array to output_path."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if file_type in EXACT_FILE_TYPES:
        raw = data.tobytes() if (IMAGE_LIBS_AVAILABLE and isinstance(data, np.ndarray)) else bytes(data)
        output_path.write_bytes(raw)
        print(f"  File saved: {output_path} ({format_size(len(raw))})")
    elif file_type == FileType.IMAGE_BINARY:
        img = (data * 255).astype(np.uint8)
        _imwrite_unicode(output_path, img)
        print(f"  Binary image saved: {output_path} ({img.shape[1]}x{img.shape[0]})")
    elif file_type == FileType.IMAGE_GRAY:
        img = data.astype(np.uint8)
        _imwrite_unicode(output_path, img)
        print(f"  Grayscale image saved: {output_path} ({img.shape[1]}x{img.shape[0]})")
    elif file_type == FileType.IMAGE_COLOR:
        img = cv2.cvtColor(data.astype(np.uint8), cv2.COLOR_RGB2BGR)
        _imwrite_unicode(output_path, img)
        print(f"  Color RGB image saved: {output_path} ({img.shape[1]}x{img.shape[0]})")
    elif file_type == FileType.IMAGE_RGBA:
        img = cv2.cvtColor(data.astype(np.uint8), cv2.COLOR_RGBA2BGRA)
        _imwrite_unicode(output_path, img)
        print(f"  Color RGBA image saved: {output_path} ({img.shape[1]}x{img.shape[0]})")
    else:
        raise ValueError(f"Unknown file type: {file_type}")


def unpack_container_to_file(
    container_bytes: bytes,
    base_output_stem: Path,
    explicit_output: Optional[Path] = None,
    invert_override: Optional[bool] = None,
) -> Path:
    """Decode a BND2 / BINDAT v1 / BINIMG v1 container and save the restored file."""
    info = parse_container_bytes(container_bytes)
    ft = info["file_type"]
    ext = info["ext"]
    if not ext:
        ext = ".png" if ft in (
            FileType.IMAGE_COLOR, FileType.IMAGE_RGBA,
            FileType.IMAGE_GRAY, FileType.IMAGE_BINARY,
        ) else ".bin"

    if explicit_output is not None:
        out_path = explicit_output
        # If explicit output has no suffix and container knows the exact extension, append it.
        if not out_path.suffix and ext:
            out_path = out_path.with_suffix(ext)
        out_path = get_unique_path(out_path)
    else:
        out_path = get_unique_path(base_output_stem.with_suffix(ext))

    data, w, h, resolved_ft, inv = decode_container_payload(info, invert=invert_override)
    print(f"  Container: {info['format']}, type={TYPE_NAMES.get(resolved_ft, resolved_ft)}")
    if info["filename"]:
        print(f"  Original filename: {info['filename']}")
    if w and h:
        print(f"  Dimensions: {w}x{h}" + (f", inverted={inv}" if resolved_ft == FileType.IMAGE_BINARY else ""))

    binary_to_file(data, out_path, resolved_ft)

    if info["format"] == "BND2":
        if info["sha256_ok"]:
            print(f"  Integrity: SHA-256 VERIFIED ({info['sha256'].hex()[:16]}...) — exact bit-for-bit match!")
        else:
            print(f"  WARNING: SHA-256 mismatch! Expected {info['sha256'].hex()[:16]}...")
    else:
        print("  Note: Legacy container format (no embedded SHA-256 checksum).")

    if resolved_ft in EXACT_FILE_TYPES and resolved_ft != FileType.RAW:
        cat, _ = detect_media_category(out_path)
        _, _, summary = probe_media_info(out_path, cat)
        print(f"  Restored media: {summary}")

    return out_path


# ═══════════════════════════════════════════════════════════════
# Chess Move Encoding / Decoding (Deterministic, Zero Bit Loss)
# ═══════════════════════════════════════════════════════════════

def get_sorted_legal_moves(board: chess.Board) -> List[chess.Move]:
    """Deterministic legal move ordering: sorted lexicographically by UCI string."""
    return sorted(board.legal_moves, key=lambda m: m.uci())


def _encode_packet_once(packet: bytes, max_moves: int) -> Tuple[Optional[List[chess.Move]], int, str]:
    """
    Encode packet bytes completely into a single legal chess game.
    Returns (moves, bits_consumed, pgn_result) on success, or (None, 0, reason)
    if the game ends early or exceeds max_moves before all bits are encoded.
    """
    board = chess.Board()
    reader = BitReader(packet)
    moves: List[chess.Move] = []
    bits_consumed = 0

    while not reader.empty():
        if len(moves) >= max_moves:
            return None, 0, "max_moves"
        if board.is_game_over():
            return None, 0, "game_over"

        legal = get_sorted_legal_moves(board)
        num_moves = len(legal)
        if num_moves == 0:
            return None, 0, "no_moves"
        if num_moves == 1:
            board.push(legal[0])
            moves.append(legal[0])
            continue

        bpm = int(math.log2(num_moves))
        # Zero-pad the final partial read instead of dropping trailing bits.
        idx, consumed = reader.read_bits_padded(bpm)
        move = legal[idx]
        board.push(move)
        moves.append(move)
        bits_consumed += consumed

    result = board.result() if board.is_game_over() else "*"
    return moves, bits_consumed, result


def encode_data_to_moves(data: bytes, max_moves: int = DEFAULT_MAX_MOVES) -> Tuple[List[chess.Move], int]:
    """
    Public lossless helper: encodes bytes into a single chess game move list.
    (Note: for chunk framing & game-over avoidance, prefer build_and_encode_packet.)
    """
    moves, bits, _ = _encode_packet_once(data, max_moves)
    if moves is None:
        raise ValueError(
            f"Data ({len(data)} bytes) did not fit within {max_moves} plies without game ending"
        )
    return moves, bits


def decode_moves_to_data(moves: List[chess.Move]) -> bytes:
    """Decode exact complete bytes from a legal move sequence (zero trailing pad leakage)."""
    board = chess.Board()
    writer = BitWriter()

    for move in moves:
        if board.is_game_over():
            break
        legal = get_sorted_legal_moves(board)
        num_moves = len(legal)
        if num_moves < 2:
            board.push(move)
            continue
        bpm = int(math.log2(num_moves))
        idx = legal.index(move)
        writer.write_bits(idx, bpm)
        board.push(move)

    return writer.get_bytes()


def _pack_inner_packet(
    nonce: int,
    game_idx: int,
    chunk: bytes,
    use_fec: bool,
    is_last: bool,
) -> bytes:
    """Build v2 inner packet: [nonce:1][flags:1][game_idx:3][chunk_len:1][chunk][crc32:4]."""
    if not (0 <= nonce <= 255):
        raise ValueError(f"nonce out of range: {nonce}")
    if not (0 <= game_idx <= 0xFFFFFF):
        raise ValueError(f"game_idx out of 24-bit range: {game_idx}")
    if not (0 <= len(chunk) <= 255):
        raise ValueError(f"chunk length out of range: {len(chunk)}")

    flags = PKT_MAGIC_NIBBLE
    if use_fec:
        flags |= PKT_FLAG_FEC
    if is_last:
        flags |= PKT_FLAG_LAST

    body = struct.pack(">BB", nonce, flags) + game_idx.to_bytes(3, "big") + struct.pack(">B", len(chunk)) + chunk
    crc = zlib.crc32(body) & 0xFFFFFFFF
    return body + struct.pack(">I", crc)


def _unpack_inner_packet(raw: bytes) -> Optional[Tuple[int, int, bool, bool, bytes]]:
    """
    Validate and parse a v2 inner packet.
    Returns (nonce, game_idx, has_fec, is_last, chunk_bytes) or None if invalid.
    """
    if len(raw) < PKT_OVERHEAD:
        return None
    _nonce, flags = raw[0], raw[1]
    if (flags & 0xF0) != PKT_MAGIC_NIBBLE:
        return None
    chunk_len = raw[5]
    expected_len = PKT_HEADER_SIZE + chunk_len + PKT_CRC_SIZE
    if len(raw) < expected_len:
        return None

    body = raw[:PKT_HEADER_SIZE + chunk_len]
    expected_crc = struct.unpack(">I", raw[PKT_HEADER_SIZE + chunk_len:expected_len])[0]
    actual_crc = zlib.crc32(body) & 0xFFFFFFFF
    if actual_crc != expected_crc:
        return None

    game_idx = int.from_bytes(raw[2:5], "big")
    has_fec = bool(flags & PKT_FLAG_FEC)
    is_last = bool(flags & PKT_FLAG_LAST)
    chunk = raw[PKT_HEADER_SIZE:PKT_HEADER_SIZE + chunk_len]
    return _nonce, game_idx, has_fec, is_last, chunk


def _compute_max_chunk_size(max_moves: int, use_fec: bool, fec_nsym: int) -> int:
    """Compute a safe per-game chunk size (bytes) scaled to max_moves (plies)."""
    if max_moves < 30:
        raise ValueError(f"--max-moves must be at least 30 plies (got {max_moves})")
    # Empirical capacity with floor(log2(legal_moves)) is ~4.1-4.4 bits/ply (~0.51 B/ply).
    # Target ~0.44 B/ply so >90% of games succeed on nonce=0 without hitting max_moves.
    target_packet = max(24, int(max_moves * 0.44))
    overhead = PKT_OVERHEAD + (fec_nsym if use_fec else 0)
    if use_fec:
        target_packet = min(target_packet, RS_MAX_CODEWORD)
        max_chunk = min(255, target_packet) - overhead
    else:
        max_chunk = min(255, target_packet - overhead)
    if max_chunk < 1:
        raise ValueError(
            f"--max-moves {max_moves} is too small for overhead ({overhead} bytes). "
            f"Increase --max-moves (e.g. >= {int((overhead + 16) / 0.44)})."
        )
    return max_chunk


def _encode_chunk_with_nonce(
    game_idx: int,
    data_slice: bytes,
    total_remaining: int,
    max_moves: int,
    fec: Optional[FECCodec],
) -> Tuple[List[chess.Move], int, str, int, int]:
    """
    Encode as much of data_slice as cleanly fits in one non-truncated legal game.
    Tries nonce=0..255 first (instant on >90% of games), shrinking chunk only if needed.
    Returns (moves, bits_encoded, pgn_result, bytes_consumed, nonce_used).
    """
    use_fec = fec is not None
    chunk_len = len(data_slice)

    while chunk_len >= 1:
        chunk = data_slice[:chunk_len]
        is_last = (chunk_len == total_remaining)
        for nonce in range(256):
            inner = _pack_inner_packet(nonce, game_idx, chunk, use_fec=use_fec, is_last=is_last)
            packet = fec.encode(inner) if fec is not None else inner
            moves, bits, result = _encode_packet_once(packet, max_moves)
            if moves is not None:
                return moves, bits, result, chunk_len, nonce
        # Extremely rare fallback (e.g., tight max_moves): shrink chunk for this single game.
        if chunk_len == 1:
            break
        chunk_len = max(1, (chunk_len * 3) // 4)

    raise RuntimeError(
        f"Could not encode even 1 byte into a legal game within {max_moves} plies. "
        "Try increasing --max-moves (recommended: 200)."
    )


# ═══════════════════════════════════════════════════════════════
# PGN Formatting & Parsing (Chess.com Compatible)
# ═══════════════════════════════════════════════════════════════

def moves_to_pgn(
    moves: List[chess.Move],
    game_num: int = 1,
    total_games: int = 1,
    result: str = "*",
    fec_symbols: int = 0,
    date_str: Optional[str] = None,
) -> str:
    """Format a legal move list into clean, Chess.com-compatible PGN text."""
    game = chess.pgn.Game()
    if date_str is None:
        date_str = datetime.now().strftime("%Y.%m.%d")

    game.headers["Event"] = (
        f"Data Storage Part {game_num}/{total_games}" if total_games > 1 else "Data Storage"
    )
    game.headers["Site"] = "Chess.com"
    game.headers["Date"] = date_str
    game.headers["Round"] = str(game_num)
    game.headers["White"] = "DataEncoder"
    game.headers["Black"] = "DataDecoder"
    game.headers["Result"] = result
    if fec_symbols > 0:
        game.headers["FECSymbols"] = str(fec_symbols)

    node = game
    for move in moves:
        node = node.add_variation(move)

    exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=False)
    return game.accept(exporter)


def parse_pgn_games_with_headers(pgn_text: str) -> List[Tuple[Dict[str, str], List[chess.Move]]]:
    """Parse multi-game PGN text into list of (headers_dict, moves_list)."""
    games: List[Tuple[Dict[str, str], List[chess.Move]]] = []
    pgn_io = io.StringIO(pgn_text)
    while True:
        game = chess.pgn.read_game(pgn_io)
        if game is None:
            break
        moves = list(game.mainline_moves())
        if moves:
            games.append((dict(game.headers), moves))
    return games


def parse_pgn_games(pgn_text: str) -> List[List[chess.Move]]:
    """Backward-compatible helper returning only move lists."""
    return [moves for _, moves in parse_pgn_games_with_headers(pgn_text)]


def _load_pgn_entries(input_path: Path) -> List[Tuple[Dict[str, str], List[chess.Move]]]:
    """Load PGN games from a single .pgn file OR a directory of .pgn files."""
    if input_path.is_dir():
        pgn_files = sorted(input_path.glob("*.pgn"))
        if not pgn_files:
            raise ValueError(f"No .pgn files found in directory: {input_path}")
        all_entries: List[Tuple[Dict[str, str], List[chess.Move]]] = []
        for pf in pgn_files:
            text = pf.read_text(encoding="utf-8", errors="replace")
            all_entries.extend(parse_pgn_games_with_headers(text))
        return all_entries
    text = input_path.read_text(encoding="utf-8", errors="replace")
    return parse_pgn_games_with_headers(text)


# ═══════════════════════════════════════════════════════════════
# High-Level Binary <-> Chess PGN Conversion
# ═══════════════════════════════════════════════════════════════

def binary_to_chess(
    binary_path: Path,
    pgn_output: Path,
    max_moves: int = DEFAULT_MAX_MOVES,
    use_fec: bool = False,
    fec_symbols: int = DEFAULT_FEC_SYMBOLS,
    split_games: int = 0,
    interactive_confirm: bool = False,
) -> dict:
    """Encode a .bin file into Chess.com-compatible PGN game(s)."""
    data = binary_path.read_bytes()
    fec: Optional[FECCodec] = None
    if use_fec:
        if not REED_SOLOMON_AVAILABLE:
            raise RuntimeError("reedsolo is not installed. Run: pip install reedsolo")
        fec = FECCodec(fec_symbols)

    max_chunk = _compute_max_chunk_size(max_moves, use_fec=use_fec, fec_nsym=fec_symbols)
    est_games = max(1, math.ceil(len(data) / max_chunk))

    print(f"  Input binary: {binary_path} ({format_size(len(data))})")
    print(
        f"  Settings: max_moves={max_moves} plies (~{max_moves // 2} full moves), "
        f"~{max_chunk} bytes/game"
        + (f", FEC RS({fec_symbols} parity, {fec_symbols // 2}B error correction/game)" if use_fec else "")
    )
    print(f"  Estimated games: ~{est_games}")

    if est_games > LARGE_GAME_WARN_THRESHOLD:
        est_pgn_mb = est_games * (max_moves * 5.0) / (1024 * 1024)
        print(
            f"  Note: Large file — generating ~{est_games:,} chess games "
            f"(~{est_pgn_mb:.1f} MB PGN) automatically."
        )

    games_data: List[Tuple[List[chess.Move], str, int]] = []
    offset = 0
    game_idx = 0
    total_len = len(data)
    non_zero_nonces = 0

    # Ensure even a 0-byte file produces 1 valid game holding an empty chunk.
    while offset < total_len or (total_len == 0 and game_idx == 0):
        remaining = total_len - offset
        slice_len = min(max_chunk, remaining)
        if slice_len == 0:
            # 0-byte payload edge case
            inner = _pack_inner_packet(0, 0, b"", use_fec=use_fec, is_last=True)
            packet = fec.encode(inner) if fec is not None else inner
            moves, bits, result = _encode_packet_once(packet, max_moves)
            if moves is None:
                raise RuntimeError("Failed to encode empty payload game")
            games_data.append((moves, result, bits))
            break

        data_slice = data[offset:offset + slice_len]
        moves, bits, result, consumed, nonce_used = _encode_chunk_with_nonce(
            game_idx=game_idx,
            data_slice=data_slice,
            total_remaining=remaining,
            max_moves=max_moves,
            fec=fec,
        )
        if nonce_used > 0:
            non_zero_nonces += 1
        games_data.append((moves, result, bits))
        offset += consumed
        game_idx += 1

        if game_idx % 250 == 0:
            print(f"    Encoded {game_idx}/{est_games} games ({offset}/{total_len} bytes)...")

    total_games = len(games_data)
    total_moves = sum(len(m) for m, _, _ in games_data)
    total_bits = sum(b for _, _, b in games_data)
    date_str = datetime.now().strftime("%Y.%m.%d")

    pgn_texts = [
        moves_to_pgn(
            moves,
            game_num=i + 1,
            total_games=total_games,
            result=result,
            fec_symbols=fec_symbols if use_fec else 0,
            date_str=date_str,
        )
        for i, (moves, result, _) in enumerate(games_data)
    ]

    if split_games and split_games > 0:
        parts_dir = get_unique_path(pgn_output.with_name(f"{pgn_output.stem}_parts"))
        parts_dir.mkdir(parents=True, exist_ok=True)
        part_count = 0
        for start in range(0, total_games, split_games):
            batch = pgn_texts[start:start + split_games]
            part_count += 1
            part_path = parts_dir / f"{pgn_output.stem}_part{part_count:04d}.pgn"
            part_path.write_text("\n\n".join(batch) + "\n", encoding="utf-8")
        out_desc = f"{parts_dir} ({part_count} PGN file(s))"
        pgn_bytes = sum(p.stat().st_size for p in parts_dir.glob("*.pgn"))
        final_out = parts_dir
    else:
        pgn_output = get_unique_path(pgn_output)
        pgn_output.parent.mkdir(parents=True, exist_ok=True)
        full_pgn = "\n\n".join(pgn_texts) + "\n"
        pgn_output.write_text(full_pgn, encoding="utf-8")
        out_desc = str(pgn_output)
        pgn_bytes = pgn_output.stat().st_size
        final_out = pgn_output

    print(f"  Encoded: {total_games} game(s), {total_moves:,} plies, {total_bits:,} bits")
    if non_zero_nonces:
        print(f"  Nonce retries used to avoid early game endings: {non_zero_nonces} game(s)")
    print(f"  PGN saved: {out_desc} ({format_size(pgn_bytes)})")
    return {
        "output": final_out,
        "games": total_games,
        "plies": total_moves,
        "bits": total_bits,
        "pgn_size": pgn_bytes,
        "non_zero_nonces": non_zero_nonces,
    }


def _try_decode_v2_packet(
    raw: bytes,
    prefer_fec: bool,
    fec_nsym_candidates: List[int],
) -> Optional[Tuple[int, bool, bool, bytes, int]]:
    """
    Attempt to decode raw game bytes as a v2 packet (standard or FEC).
    Returns (game_idx, used_fec, is_last, chunk_bytes, bytes_corrected) or None.
    """
    def try_std() -> Optional[Tuple[int, bool, bool, bytes, int]]:
        parsed = _unpack_inner_packet(raw)
        if parsed is None:
            return None
        _nonce, gidx, has_fec, is_last, chunk = parsed
        if has_fec:
            return None
        return gidx, False, is_last, chunk, 0

    def try_fec() -> Optional[Tuple[int, bool, bool, bytes, int]]:
        if not REED_SOLOMON_AVAILABLE:
            return None
        for nsym in fec_nsym_candidates:
            if len(raw) <= PKT_OVERHEAD + nsym or len(raw) > RS_MAX_CODEWORD:
                continue
            try:
                codec = FECCodec(nsym)
                decoded, corrected = codec.decode(raw)
            except Exception:
                continue
            parsed = _unpack_inner_packet(decoded)
            if parsed is None:
                continue
            _nonce, gidx, has_fec, is_last, chunk = parsed
            if not has_fec:
                continue
            return gidx, True, is_last, chunk, corrected
        return None

    if prefer_fec:
        return try_fec() or try_std()
    return try_std() or try_fec()


def _decode_legacy_v1_games(entries: List[Tuple[Dict[str, str], List[chess.Move]]]) -> Tuple[bytes, int, int]:
    """Decode legacy v1 format: [4B len][4B crc32][data]. Returns (bytes, ok_count, error_count)."""
    chunks: List[bytes] = []
    ok = 0
    errors = 0
    for i, (_hdrs, moves) in enumerate(entries):
        raw = decode_moves_to_data(moves)
        if len(raw) >= 8:
            clen = int.from_bytes(raw[:4], "big")
            expected_crc = int.from_bytes(raw[4:8], "big")
            chunk = raw[8:8 + clen]
            actual_crc = zlib.crc32(chunk) & 0xFFFFFFFF
            if len(chunk) == clen and actual_crc == expected_crc:
                ok += 1
            else:
                errors += 1
            chunks.append(chunk)
        elif len(raw) >= 4:
            clen = int.from_bytes(raw[:4], "big")
            chunks.append(raw[4:4 + clen])
            errors += 1
        else:
            errors += 1
        if (i + 1) % 2000 == 0:
            print(f"    Legacy decode progress: {i + 1}/{len(entries)} games...")
    return b"".join(chunks), ok, errors


def chess_to_binary(
    pgn_path: Path,
    binary_output: Optional[Path] = None,
    use_fec: bool = False,
    fec_symbols: int = DEFAULT_FEC_SYMBOLS,
) -> Tuple[bytes, dict]:
    """
    Decode PGN file (or directory of PGN files) back to raw container bytes.
    Auto-detects v2 standard, v2 FEC, and legacy v1 formats.
    """
    entries = _load_pgn_entries(pgn_path)
    if not entries:
        raise ValueError(f"No valid chess games found in: {pgn_path}")

    print(f"  Input PGN: {pgn_path} ({len(entries)} game(s))")

    # Collect candidate RS parity sizes from explicit arg, PGN headers, and default.
    nsym_candidates: List[int] = []
    for n in [fec_symbols]:
        if n not in nsym_candidates:
            nsym_candidates.append(n)
    for hdrs, _ in entries[:5]:
        tag_val = hdrs.get("FECSymbols")
        if tag_val and tag_val.isdigit():
            val = int(tag_val)
            if val not in nsym_candidates:
                nsym_candidates.append(val)
    if DEFAULT_FEC_SYMBOLS not in nsym_candidates:
        nsym_candidates.append(DEFAULT_FEC_SYMBOLS)

    # Probe first games to detect v2 vs legacy v1.
    is_v2 = False
    for hdrs, moves in entries[:min(5, len(entries))]:
        raw_probe = decode_moves_to_data(moves)
        prefer_fec = use_fec or ("FECSymbols" in hdrs)
        if _try_decode_v2_packet(raw_probe, prefer_fec, nsym_candidates) is not None:
            is_v2 = True
            break

    if not is_v2:
        print("  Detected legacy v1 PGN format (note: old encoder had truncation/CRC bugs).")
        data, ok_count, err_count = _decode_legacy_v1_games(entries)
        stats = {
            "format": "v1_legacy",
            "total_games": len(entries),
            "ok_games": ok_count,
            "error_games": err_count,
            "corrected_bytes": 0,
            "missing_indices": [],
            "fec_used": False,
        }
        print(
            f"  Legacy decode: {ok_count}/{len(entries)} game(s) CRC OK, "
            f"{err_count} game(s) with errors, {format_size(len(data))} recovered"
        )
        if binary_output is not None:
            binary_output = get_unique_path(binary_output)
            binary_output.parent.mkdir(parents=True, exist_ok=True)
            binary_output.write_bytes(data)
            print(f"  Binary saved: {binary_output}")
        return data, stats

    chunks_by_idx: Dict[int, bytes] = {}
    ok_games = 0
    error_games = 0
    corrected_total = 0
    fec_used = False
    saw_last_idx: Optional[int] = None
    duplicate_games = 0

    for i, (hdrs, moves) in enumerate(entries):
        raw = decode_moves_to_data(moves)
        prefer_fec = use_fec or ("FECSymbols" in hdrs)
        parsed = _try_decode_v2_packet(raw, prefer_fec, nsym_candidates)
        if parsed is None:
            error_games += 1
            print(f"    ERROR: Game #{i + 1} failed integrity check (CRC/FEC failed)")
            continue

        gidx, used_fec, is_last, chunk, corrected = parsed
        if used_fec:
            fec_used = True
        corrected_total += corrected
        if is_last:
            saw_last_idx = gidx
        if gidx in chunks_by_idx:
            duplicate_games += 1
            continue
        chunks_by_idx[gidx] = chunk
        ok_games += 1

        if (i + 1) % 500 == 0:
            print(f"    Decoded {i + 1}/{len(entries)} games...")

    if not chunks_by_idx:
        raise ValueError("No valid v2 data chunks could be decoded from PGN")

    max_idx = max(chunks_by_idx.keys())
    expected_end = saw_last_idx if saw_last_idx is not None else max_idx
    missing_indices = [k for k in range(expected_end + 1) if k not in chunks_by_idx]

    ordered = [chunks_by_idx[k] for k in sorted(chunks_by_idx.keys())]
    data = b"".join(ordered)

    mode_label = "v2 FEC" if fec_used else "v2 standard"
    print(f"  Format: {mode_label} | {ok_games} OK, {error_games} corrupted", end="")
    if duplicate_games:
        print(f", {duplicate_games} duplicate skipped", end="")
    if corrected_total:
        print(f", {corrected_total} byte(s) repaired by Reed-Solomon FEC", end="")
    print()

    if missing_indices:
        preview = ", ".join(str(x + 1) for x in missing_indices[:10])
        suffix = "..." if len(missing_indices) > 10 else ""
        print(f"  WARNING: Missing {len(missing_indices)} game(s): [{preview}{suffix}]")
    if saw_last_idx is None:
        print("  WARNING: Final end-of-stream game was not seen; output may be incomplete.")

    stats = {
        "format": "v2_fec" if fec_used else "v2_standard",
        "total_games": len(entries),
        "ok_games": ok_games,
        "error_games": error_games,
        "corrected_bytes": corrected_total,
        "missing_indices": missing_indices,
        "saw_last": saw_last_idx is not None,
        "fec_used": fec_used,
    }

    if binary_output is not None:
        binary_output = get_unique_path(binary_output)
        binary_output.parent.mkdir(parents=True, exist_ok=True)
        binary_output.write_bytes(data)
        print(f"  Binary recovered: {binary_output} ({format_size(len(data))})")

    return data, stats


# ═══════════════════════════════════════════════════════════════
# Mode Selection & Interactive CLI
# ═══════════════════════════════════════════════════════════════

def _resolve_file_type_for_encode(input_path: Path, requested_type: str) -> int:
    """Map CLI/menu type name to FileType enum, auto-detecting format cleanly."""
    explicit_map = {
        "color": FileType.IMAGE_COLOR,
        "gray": FileType.IMAGE_GRAY,
        "binary": FileType.IMAGE_BINARY,
        "raw": FileType.RAW,
        "image": FileType.IMAGE_EXACT,
        "video": FileType.VIDEO_EXACT,
        "audio": FileType.AUDIO_EXACT,
        "document": FileType.DOCUMENT_EXACT,
        "presentation": FileType.PRESENTATION_EXACT,
        "spreadsheet": FileType.SPREADSHEET_EXACT,
        "ebook": FileType.EBOOK_EXACT,
        "archive": FileType.ARCHIVE_EXACT,
        "code": FileType.CODE_EXACT,
        "data": FileType.DATA_EXACT,
        "font": FileType.FONT_EXACT,
        "model3d": FileType.MODEL3D_EXACT,
        "executable": FileType.EXECUTABLE_EXACT,
        "email": FileType.EMAIL_EXACT,
        "text": FileType.TEXT_EXACT,
    }
    if requested_type in explicit_map:
        return explicit_map[requested_type]

    category, _ = detect_media_category(input_path)
    return CATEGORY_TO_FILETYPE.get(category, FileType.RAW)


def _run_encode_flow(
    input_path: Path,
    output_arg: Optional[str],
    requested_type: str,
    invert: bool,
    max_moves: int,
    use_fec: bool,
    fec_symbols: int,
    compress: bool,
    split_games: int,
    keep_bin: bool,
    interactive: bool,
) -> None:
    if not input_path.exists():
        raise FileNotFoundError(f"Input path not found: {input_path}")

    # Warn if user accidentally tries to encode an already-packed BND2/BINDAT/BINIMG file
    if input_path.is_file() and has_container_header(input_path):
        print(f"Note: {input_path.name} already has a binary container header (BND2/BINDAT/BINIMG).")
        if interactive:
            ans = input("Decode it back to the original file instead? (Y/n): ").strip().lower()
            if ans != "n":
                out_opt = Path(output_arg) if output_arg else None
                unpack_container_to_file(
                    input_path.read_bytes(),
                    base_output_stem=input_path.with_name(f"{input_path.stem}_decoded"),
                    explicit_output=out_opt,
                    invert_override=True if invert else None,
                )
                return
        else:
            print("Continuing in non-interactive mode (wrapping container bytes)...")

    file_type = _resolve_file_type_for_encode(input_path, requested_type)

    if output_arg:
        pgn_path = Path(output_arg)
        if not pgn_path.is_absolute():
            pgn_path = (Path.cwd() / pgn_path).resolve()
    else:
        pgn_path = input_path.with_suffix(".pgn")

    bin_path = get_unique_path(input_path.with_suffix(".bin"))

    print("\nStep 1: Input File -> Binary Container (BND2)")
    file_to_binary(input_path, bin_path, file_type=file_type, invert=invert, compress=compress)

    print("\nStep 2: Binary Container -> Chess Games (PGN)")
    try:
        res = binary_to_chess(
            bin_path,
            pgn_path,
            max_moves=max_moves,
            use_fec=use_fec,
            fec_symbols=fec_symbols,
            split_games=split_games,
            interactive_confirm=interactive,
        )
    except Exception:
        if not keep_bin and bin_path.exists():
            bin_path.unlink()
        raise

    if not keep_bin and bin_path.exists():
        bin_path.unlink()
        bin_note = "(single output file only — intermediate .bin cleaned up; pass --keep-bin to retain it)"
    else:
        bin_note = f"Binary: {bin_path}"

    print("\nDone!")
    print(f"  Chess PGN: {res['output']}")
    print(f"  {bin_note}")
    print(f"  Games: {res['games']} | Plies: {res['plies']:,} | Format: Chess.com-compatible PGN")


def _run_decode_flow(
    input_path: Path,
    output_arg: Optional[str],
    use_fec: bool,
    fec_symbols: int,
    invert: bool,
    keep_bin: bool,
) -> None:
    if not input_path.exists():
        raise FileNotFoundError(f"Input path not found: {input_path}")

    explicit_out = None
    if output_arg:
        explicit_out = Path(output_arg)
        if not explicit_out.is_absolute():
            explicit_out = (Path.cwd() / explicit_out).resolve()

    invert_override = True if invert else None

    # Allow directly decoding a .bin container file as well
    if input_path.is_file() and has_container_header(input_path):
        print("Detected binary container file (BND2 / BINDAT / BINIMG). Reconstructing directly...")
        unpack_container_to_file(
            input_path.read_bytes(),
            base_output_stem=input_path.with_name(f"{input_path.stem}_decoded"),
            explicit_output=explicit_out,
            invert_override=invert_override,
        )
        print("\nDone!")
        return

    print("Step 1: Chess Games (PGN) -> Binary Container")
    bin_out = get_unique_path(input_path.with_name(f"{input_path.stem}_decoded.bin")) if keep_bin else None
    container_bytes, stats = chess_to_binary(
        input_path,
        binary_output=bin_out,
        use_fec=use_fec,
        fec_symbols=fec_symbols,
    )

    if stats["error_games"] > 0 or stats["missing_indices"]:
        print(
            f"\nWARNING: PGN decode had errors "
            f"({stats['error_games']} corrupted, {len(stats['missing_indices'])} missing)."
        )
        if stats["format"] == "v1_legacy":
            print("  This PGN was created by an older buggy encoder version; re-encode the original file with this fixed script for 100% lossless recovery.")

    print("\nStep 2: Binary Container -> Original File")
    stem_base = (
        input_path / "restored"
        if input_path.is_dir()
        else input_path.with_name(f"{input_path.stem}_decoded")
    )

    # Only attempt container unpack if header magic is present.
    if container_bytes.startswith(MAGIC_BND2) or container_bytes[:6] in (MAGIC_BINDAT_V1, MAGIC_BINIMG_V1):
        try:
            restored = unpack_container_to_file(
                container_bytes,
                base_output_stem=stem_base,
                explicit_output=explicit_out,
                invert_override=invert_override,
            )
            print(f"\nDone! Restored file: {restored}")
            return
        except Exception as e:
            print(f"  Could not fully reconstruct container: {e}")

    # Fallback: write raw recovered bytes
    raw_out = explicit_out if explicit_out is not None else stem_base.with_suffix(".bin")
    raw_out = get_unique_path(raw_out)
    raw_out.write_bytes(container_bytes)
    print(f"  Saved raw recovered bytes to: {raw_out} ({format_size(len(container_bytes))})")


def main() -> None:
    configure_console_encoding()

    parser = argparse.ArgumentParser(
        description=(
            "Universal Data <-> Chess Game (PGN) Converter (Chess.com compatible).\n"
            "Losslessly encodes images (full color/alpha), video (color + audio), audio,\n"
            "text, and any other file into legal chess games and restores them bit-for-bit."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Interactive mode (prompts Encode / Decode)
  python main.py

  # Encode any file losslessly (full color/video/audio preserved automatically)
  python main.py encode OIP.webp -o OIP.pgn
  python main.py encode clip.mp4 -o clip.pgn
  python main.py encode song.mp3 --fec -o song.pgn
  python main.py encode notes.txt -o notes.pgn

  # Split into 1 game per PGN file (easy to import into Chess.com)
  python main.py encode OIP.webp --split-games 1 -o OIP.pgn

  # Decode back to exact original file (auto-detects format, FEC, and extension)
  python main.py decode OIP.pgn
  python main.py decode OIP_parts/
  python main.py decode OIP.pgn -o restored.webp
        """,
    )

    parser.add_argument(
        "command", nargs="?", choices=["encode", "decode"],
        help="Operation: encode (file -> PGN) or decode (PGN/.bin -> original file)",
    )
    parser.add_argument("input", nargs="?", help="Input file or PGN folder (prompts if omitted)")
    parser.add_argument("-o", "--output", default=None, help="Output file path")
    parser.add_argument(
        "-t", "--type",
        choices=[
            "auto", "image", "video", "audio", "document", "presentation",
            "spreadsheet", "ebook", "archive", "code", "text", "data",
            "font", "model3d", "executable", "email", "raw",
            "color", "gray", "binary",
        ],
        default="auto",
        help="Input type/mode (default: auto = lossless exact bytes preserving color/audio/docs/metadata)",
    )
    parser.add_argument("--invert", action="store_true", help="Invert binary image (--type binary only)")
    parser.add_argument(
        "-m", "--max-moves", type=int, default=DEFAULT_MAX_MOVES,
        help=f"Max half-moves (plies) per chess game (default: {DEFAULT_MAX_MOVES} = {DEFAULT_MAX_MOVES // 2} full moves)",
    )
    parser.add_argument(
        "--fec", action="store_true",
        help="Enable Reed-Solomon Forward Error Correction per game (auto-enabled if reedsolo is installed)",
    )
    parser.add_argument(
        "--no-fec", action="store_true",
        help="Disable automatic Reed-Solomon Forward Error Correction",
    )
    parser.add_argument(
        "--fec-symbols", type=int, default=DEFAULT_FEC_SYMBOLS,
        help=f"Even number of RS parity bytes per game (default: {DEFAULT_FEC_SYMBOLS})",
    )
    parser.add_argument(
        "--no-compress", action="store_true",
        help="Disable automatic zlib compression inside BND2 container",
    )
    parser.add_argument(
        "--split-games", type=int, default=0,
        help="Optional: split output into separate PGN files of N games each (default: 0 = single .pgn file)",
    )
    parser.add_argument(
        "--keep-bin", action="store_true",
        help="Keep the intermediate .bin container file (default: output only the single .pgn / restored file)",
    )
    parser.add_argument(
        "--no-bin", action="store_true",
        help="Delete intermediate .bin file (default behavior)",
    )

    args = parser.parse_args()
    cwd = Path.cwd()
    interactive = (args.command is None)

    print("=== Universal Data <-> Chess PGN Converter ===")
    print(f"Working directory: {cwd}")

    try:
        if args.command:
            command = args.command
        else:
            print("\nSelect operation:")
            print("  1. Encode  (any file -> chess PGN)")
            print("  2. Decode  (chess PGN or .bin -> original file)")
            choice = input("Enter choice (1/2): ").strip()
            if choice == "1":
                command = "encode"
            elif choice == "2":
                command = "decode"
            else:
                print("Invalid choice. Enter 1 or 2.")
                sys.exit(1)

        if args.input:
            input_path = clean_input_path(args.input)
        else:
            label = "file to encode" if command == "encode" else "PGN file (folder or .bin)"
            input_path = clean_input_path(input(f"Enter {label} path (drag & drop works): "))

        if not input_path.is_absolute():
            input_path = (cwd / input_path).resolve()

        if command == "encode":
            requested_type = args.type
            invert = args.invert
            split_games = args.split_games
            if args.no_fec:
                use_fec = False
            elif args.fec:
                use_fec = True
            else:
                # Auto-enable Reed-Solomon FEC error correction when available.
                use_fec = REED_SOLOMON_AVAILABLE
                if use_fec:
                    print(f"Auto: Reed-Solomon FEC error correction enabled (RS-{args.fec_symbols}).")
            if interactive:
                category, label = detect_media_category(input_path)
                _, _, summary = probe_media_info(input_path, category)
                size_str = "folder" if input_path.is_dir() else format_size(input_path.stat().st_size)
                print(f"Auto-detected: {label} ({summary}, {size_str})")
                # Always output one single .pgn file containing all games for this input.
                split_games = 0
            keep_bin = args.keep_bin and not args.no_bin
            _run_encode_flow(
                input_path=input_path,
                output_arg=args.output,
                requested_type=requested_type,
                invert=invert,
                max_moves=args.max_moves,
                use_fec=use_fec,
                fec_symbols=args.fec_symbols,
                compress=not args.no_compress,
                split_games=split_games,
                keep_bin=keep_bin,
                interactive=interactive,
            )
        else:
            keep_bin = args.keep_bin and not args.no_bin
            _run_decode_flow(
                input_path=input_path,
                output_arg=args.output,
                use_fec=args.fec,
                fec_symbols=args.fec_symbols,
                invert=args.invert,
                keep_bin=keep_bin,
            )

    except InterruptedError as e:
        print(str(e))
        sys.exit(0)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
