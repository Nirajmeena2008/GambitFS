<div align="center">

<img src="assets/logo.png" alt="GambitFS Logo" width="112" />

<br /><br />

<img src="assets/banner.svg" alt="GambitFS Banner" width="100%" />

<br />

<img src="assets/hero-art.jpg" alt="GambitFS — Glass chess knight emitting emerald and amber data packets" width="100%" />

<br /><br />

![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Chess PGN](https://img.shields.io/badge/Output-Chess.com%20PGN-10B981?style=for-the-badge&logo=chessdotcom&logoColor=white)
![Error Correction](https://img.shields.io/badge/FEC-Reed--Solomon%20RS--16-F59E0B?style=for-the-badge)
![Integrity](https://img.shields.io/badge/Integrity-SHA--256%20Verified-38BDF8?style=for-the-badge)
![Lossless](https://img.shields.io/badge/Storage-100%25%20Lossless-A78BFA?style=for-the-badge)
![Open Source](https://img.shields.io/badge/Open%20Source-Welcome-2DD4BF?style=for-the-badge)

**Turn any file into a single, Chess.com-compatible PGN — and restore it bit-for-bit.**

[Quick Start](#-how-to-use) · [Web UI](#-local-web-ui) · [How It Works](#-how-it-works) · [Supported Formats](#-supported-formats) · [CLI Options](#-optional-cli-flags)

</div>

---

## ✨ What Is GambitFS?

**GambitFS** is an open-source, standalone Python desktop application (`GambitFS.py` + `main.py`) that encodes **any file or folder** into legal standard chess games (`.pgn`) and reconstructs the exact original file whenever you need it.

Full color, alpha transparency, audio tracks, video streams, slides, formulas, fonts, and file extensions are preserved identically via a self-verifying **BND2** container protected by **Reed-Solomon error correction (RS-16)** and **SHA-256**.

---

## 🎯 Key Highlights

| | Feature | What It Does |
|---|---|---|
| 🔒 | **Bit-for-Bit Lossless** | Stores exact original bytes inside a `BND2` container with `zlib` compression (applied only when smaller) and SHA-256 verification on decode. |
| ♟️ | **Chess.com-Compatible PGN** | Every game starts from the standard board, uses strictly legal SAN moves, and includes the Seven Tag Roster (`Event`, `Site`, `Date`, `Round`, `White`, `Black`, `Result`). |
| 🛡️ | **Self-Healing FEC** | Reed-Solomon **RS-16** is enabled automatically, repairing up to **8 corrupted bytes per game** alongside CRC32 validation. |
| 🧩 | **Header-Independent** | Each game embeds a `nonce`, 24-bit `game_idx`, and CRC32 directly inside the moves—decoding still succeeds if PGN headers are stripped or games are shuffled. |
| 📄 | **Single Output File** | Interactive mode asks only **2 prompts** and produces **one `.pgn` file** containing all games for that input (no extra `.bin` clutter or split folders). |
| 🧠 | **Auto-Detection** | Inspects file signatures (OOXML ZIP internals, OLE2 Office streams, PDF headers, RIFF chunks, magic bytes) to classify files automatically. |

---

## 🖥️ Desktop App

Launch **GambitFS** as a standalone local desktop application (UI is embedded directly inside `GambitFS.py` — no separate HTML, CSS, or JS files needed; runs strictly on desktop `127.0.0.1` and closes automatically when you close the window):

```bash
python GambitFS.py
```

Uses a dedicated frameless Edge/Chrome desktop window (`1280×860`, no tabs or address bar) with custom `assets/logo.png` / `assets/logo.ico` branding. Pass `--port <N>` or `--no-window` if needed.

| Encode & Packet Layout | Interactive Board Inspector |
| :---: | :---: |
| <img src="assets/ui-encode.png" alt="GambitFS Web UI Encode view with BND2 packet layout" width="100%" /> | <img src="assets/ui-board.png" alt="GambitFS Web UI Board Inspector replaying an encoded chess game" width="100%" /> |

<details>
<summary><b>View Decode &amp; Inline Media Preview Screenshot</b></summary>
<br />
<img src="assets/ui-decode.png" alt="GambitFS Web UI Decode view showing SHA-256 verification and restored color PNG preview" width="100%" />
</details>

- **Encode tab:** Drag-and-drop any file, view real game/ply/compression stats, SHA-256 digest, proportional **BND2 + RS-16** packet byte layout, and download one single `.pgn` file.
- **Decode tab:** Drop a `.pgn` or `.bin` container to verify RS-16 + CRC32 + SHA-256, preview restored raster images, audio, video, or text safely inline, and download exact original bytes.
- **Board inspector:** Replay any encoded game move-by-move on an interactive SVG chessboard with keyboard controls (`←`/`→`, `Space`, `Home`/`End`), game selector, flip board, and Seven Tag Roster headers.
- **Design system:** Documented in [`DESIGN.md`](DESIGN.md) — responsive from `320px` to `1440px+`, WCAG AA contrast, zero external CDN dependencies.

---

## 🚀 How to Use

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

> **Optional:** Having `ffprobe` on your `PATH` enables rich video/audio stream summaries during encode/decode. Core encoding and decoding work without it.

### 2. Run Interactive Mode (2 Prompts)

```bash
python main.py
```

<div align="center">
  <img src="assets/terminal-ui.svg" alt="GambitFS interactive encode and decode terminal UI" width="100%" />
</div>

1. Choose **`1`** (Encode) or **`2`** (Decode).
2. Enter or drag-and-drop the file path (or a folder path on encode, or a `.pgn` / `.bin` / folder of `.pgn`s on decode).

Data type detection, **RS-16** error correction, `zlib` compression, and single-`.pgn` output all happen automatically—for files of any size.

### 3. Command-Line Usage

```bash
# Encode any file into a single PGN (RS-16 FEC enabled automatically)
python main.py encode report.pdf -o report.pgn
python main.py encode photo.webp -o photo.pgn
python main.py encode clip.mp4 -o clip.pgn
python main.py encode my_folder/ -o archive.pgn

# Decode back to the exact original file (auto-detects format, FEC, and extension)
python main.py decode report.pgn
python main.py decode report.pgn -o restored.pdf
```

### Optional CLI Flags

| Flag | Default | Purpose |
|---|---|---|
| `-o, --output <path>` | Auto | Custom output file path |
| `-t, --type <mode>` | `auto` | Override type (`image`, `video`, `audio`, `document`, `presentation`, `spreadsheet`, `ebook`, `archive`, `code`, `text`, `data`, `font`, `model3d`, `executable`, `email`, `raw`, or pixel modes `color`/`gray`/`binary`) |
| `-m, --max-moves <N>` | `200` | Max half-moves (plies) per chess game (`200` = ~100 full moves) |
| `--no-fec` | Off | Disable automatic Reed-Solomon FEC for slightly higher capacity |
| `--fec-symbols <N>` | `16` | Even number of RS parity bytes per game (repairs `N/2` byte errors) |
| `--no-compress` | Off | Skip automatic `zlib` compression inside `BND2` |
| `--split-games <N>` | `0` | Split into separate PGN files of `N` games each (`0` = single `.pgn`) |
| `--keep-bin` | Off | Retain the intermediate `.bin` container file |
| `--invert` | Off | Invert black/white when using `-t binary` |

---

## ⚙️ How It Works

<div align="center">
  <img src="assets/pipeline.svg" alt="GambitFS encoding and decoding pipeline" width="100%" />
</div>

1. **Container (`BND2`):** Wraps the exact input bytes with metadata (file type, sanitized filename & extension, raw/stored size, optional `zlib` compression, and a 32-byte **SHA-256** digest). Legacy `BINDAT` / `BINIMG` v1 containers and PGNs remain readable.
2. **Self-Contained Packet Framing:** Each game carries a single packet:
   ```text
   [nonce: 1B] [flags: 1B] [game_idx: 3B] [chunk_len: 1B] [data: N B] [CRC32: 4B] [+ RS parity]
   ```
   Byte `0` is a **nonce**—if a move sequence reaches checkmate, stalemate, draw, or `max-moves` before the packet finishes, the encoder increments `nonce` (changing the opening branch immediately) so no data is ever truncated.
3. **Deterministic Move Encoding:** Legal moves are sorted lexicographically by UCI string. Each move encodes `⌊log₂(num_legal_moves)⌋` bits. Final partial bits are **zero-padded** on encode and trimmed cleanly to complete bytes on decode—preventing trailing-bit loss.
4. **Verification & Restore:** On decode, games are validated via RS-16 + CRC32, reassembled in order by `game_idx`, decompressed if flagged, verified against the embedded **SHA-256** digest, and written back with the original file extension.

---

## 🗂️ Supported Formats

Every format stores its exact original bytes losslessly—no re-encoding, no quality loss, and no dropped color or audio channels.

| Category | Formats | Metadata Probed |
|---|---|---|
| **Images** | `PNG`, `JPG`, `WEBP`, `GIF`, `BMP`, `TIFF`, `AVIF`, `HEIC`, `ICO`, `SVG`, `PSD`, `EXR`, `HDR`, `JXL`, `RAW` | Dimensions, RGB/RGBA/gray, animated frames, ICC profile |
| **Video** | `MP4`, `MOV`, `MKV`, `WEBM`, `AVI`, `M4V`, `WMV`, `FLV`, `MPG`, `TS`, `3GP`, `OGV`, `VOB` | Resolution, codec, color pixel format, FPS, audio stream, duration *(via `ffprobe`)* |
| **Audio** | `MP3`, `WAV`, `FLAC`, `OGG`, `OPUS`, `M4A`, `AAC`, `WMA`, `AIFF`, `AMR`, `MIDI`, `AC3` | Codec, sample rate, mono/stereo/channels, duration *(via `ffprobe`/`mutagen`/`wave`)* |
| **Documents** | `PDF`, `DOCX`, `DOCM`, `DOC`, `ODT`, `RTF`, `XPS`, `PAGES`, `WPD`, `ODG` | PDF version/pages/encryption/title, OOXML title/author/media, OLE2 `.doc` check |
| **Presentations** | `PPTX`, `PPTM`, `PPSX`, `PPT`, `ODP`, `KEY` | Slide count, embedded media, title, OLE2 `.ppt` detection |
| **Spreadsheets** | `XLSX`, `XLSM`, `XLSB`, `XLS`, `ODS`, `CSV`, `TSV`, `NUMBERS` | Sheet count, title, row count, OLE2 `.xls` detection |
| **eBooks** | `EPUB`, `MOBI`, `AZW/AZW3`, `FB2`, `CBZ`, `CBR`, `DJVU` | Chapter & archive item counts |
| **Archives & Folders** | `ZIP`, `7Z`, `RAR`, `TAR`, `GZ`, `BZ2`, `XZ`, `ZST`, `ISO`, `APK`, `JAR`, `WHL`, `MSI`, **any folder** | Distinguishes APK/JAR/WHL/Office inside ZIPs; packs folders losslessly to `.zip` |
| **Code & Text** | `PY`, `JS`, `TS`, `HTML`, `CSS`, `JSON`, `XML`, `YAML`, `SQL`, `C/C++`, `Rust`, `Go`, `TXT`, `MD`, `SRT`, etc. | Line count & exact UTF-8/CRLF preservation |
| **Data & Databases** | `SQLite/DB`, `Parquet`, `Feather`, `Arrow`, `NPY/NPZ`, `HDF5`, `Pickle`, `WASM`, `ONNX`, `PT`, `Safetensors` | SQLite header & page size (never executed) |
| **Fonts · 3D · Other** | `TTF`, `OTF`, `WOFF/WOFF2`, `STL`, `OBJ`, `GLB/GLTF`, `FBX`, `BLEND`, `DXF`, `EML`, `MSG`, `ICS`, `VCF`, `PEM`, `EXE`, `DLL`, `ELF` | Signature detection; executables stored strictly as opaque bytes |

---

## 📌 Practical Notes

- **Capacity per game:** At the default `200` plies (`~100` full moves), each game holds roughly **62 bytes** with RS-16 FEC (**78 bytes** with `--no-fec`). Multi-game files are bundled cleanly into **one single `.pgn` file**.
- **Large files:** Encoding works on files of any size, though multi-MB videos or decks produce very large PGNs that are better suited for local storage/experimentation than manual copy-paste into Chess.com.
- **Legacy Office metadata:** Binary OLE2 `.doc`/`.ppt`/`.xls` files round-trip 100% identically; page/slide counts are inspected for OOXML (`.docx`/`.pptx`/`.xlsx`) and PDF files.
- **Encrypted files:** Password-protected PDFs, Office files, and ZIPs are preserved byte-for-byte; metadata probing safely skips unreadable internals.

---

## 🌐 Open Source

**GambitFS** is an open-source project. Contributions, bug reports, feature ideas, and pull requests are welcome on [GitHub](https://github.com/Nirajmeena2008/GambitFS).

---

<div align="center">
  <sub>Open-source project built with <code>python-chess</code> &amp; <code>reedsolo</code> · <b>GambitFS</b></sub>
</div>
