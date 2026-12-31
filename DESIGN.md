# GambitFS Design System

Design contract for the GambitFS local Web UI (`web/index.html`, `web/styles.css`, `web/app.js`). All visual decisions bind `@frontend` and serve as the audit baseline for `@verifier`.

This system synthesizes:
- **Brand continuity** from [banner.svg](file:///C:/Projects/Chess/assets/banner.svg), [hero-art.jpg](file:///C:/Projects/Chess/assets/hero-art.jpg), [pipeline.svg](file:///C:/Projects/Chess/assets/pipeline.svg), and [terminal-ui.svg](file:///C:/Projects/Chess/assets/terminal-ui.svg) — matte obsidian/graphite neutrals, emerald/teal primary accent (`#10b981` / `#2dd4bf`), warm amber (`#f59e0b`) reserved for Reed-Solomon FEC and warnings.
- **ui-ux-pro-max** run (`"developer tool file encoder chess dark minimal" -p "GambitFS"`) — dark developer palette, single primary CTA focus, clean mobile-first flow, no emoji icons, `cursor: pointer` on clickables, 150–300ms hover transitions, visible focus states, `prefers-reduced-motion`, 375/768/1024/1440 checks. Adapted away from the script's generic *Vibrant & Block-based* / *Space Mono-only* suggestion to fit a calm, long-session file utility.
- **unslop** — quiet graphite chrome, zero purple/violet gradients, zero glows/blobs/gradient text, zero emoji UI icons, 4px spacing grid, weights `400`–`600` only, sentence case everywhere, `tabular-nums`, nested radii, single easing curve, and **one rich focal moment**: the interactive SVG chessboard PGN replay + BND2 packet inspector.
- **design-taste-frontend** — task-first **Operate** mode (opens directly inside the tool, no marketing hero), plain direct language, no card trios, no uppercase tracked eyebrows, no decorative numbering, no fake metrics.
- **frontend-ui-engineering** — WCAG AA `>= 4.5:1` contrast (verified below), semantic tokens, responsive `320px / 768px / 1024px / 1440px`, keyboard focus rings, ARIA APG Tabs pattern, `aria-live="polite"` updates.

> Credit: unslop principles adapted from Damir Sokolovsky (`@heydamir`, CC BY 4.0).

---

## 1. Direction

- **Product.** GambitFS losslessly encodes any local file into a single Chess.com-compatible legal PGN file and restores it bit-for-bit with Reed-Solomon RS-16 FEC and SHA-256 verification.
- **Character.** Quiet, exact, mechanical.
- **World.** Smoked-glass chess pieces on dark slate (`hero-art.jpg`) and precision binary-packet instrumentation (`terminal-ui.svg`).
- **Moment.** The interactive SVG chessboard PGN replay paired with the proportional BND2 packet byte-layout bar. Everything else in the chrome stays calm matte graphite so the board and data read immediately.
- **Signature.** Compact monospace keycaps (`←`, `→`, `Space`) paired with `tabular-nums` plies and byte counts.

### Brand Asset Adaptation

| Asset | Kept | Intentionally Dropped in App Chrome |
| --- | --- | --- |
| `banner.svg` | Matte obsidian `#0b1016` → `#0b0e11`, emerald `#10b981`, teal `#2dd4bf`, amber `#f59e0b`, geometric rook/board emblem | Violet pill (`#a78bfa`), radial color glows, horizontal hue gradient text |
| `hero-art.jpg` | Smoked slate/obsidian square contrast, crisp specular edges on dark chess pieces, emerald/amber data-stream cue | Glossy light flares and cinematic glow halos |
| `pipeline.svg` | BND2 stage taxonomy (`nonce`, header, data, `CRC32`, `RS-16` parity), sky `#38bdf8` strictly as secondary checksum hue in the packet legend | Uppercase tracked `HOW GAMBITFS WORKS`, violet step cards, 5-card equal row |
| `terminal-ui.svg` | Crisp monospace figures, direct concise status wording (`SHA-256 verified`, `RS-16 FEC`) | macOS traffic-light dots, decorative shell chrome |

---

## 2. Design Tokens (`:root` CSS Custom Properties)

Copy these tokens directly into `web/styles.css`. Do not introduce ad-hoc hex colors, one-off spacing values, or purple/violet hues.

```css
:root {
  color-scheme: dark;

  /* ── Neutrals (Obsidian / Graphite Ramp) ───────────────────────────── */
  --bg: #0b0e11;                /* Page canvas */
  --surface: #11161c;           /* Panels, header bar, primary cards */
  --surface-raised: #161d24;    /* Inputs, nested blocks, inactive controls, hover */
  --surface-elevated: #1c252e;  /* Active row, pressed hover, tooltips, move highlight */
  --border: rgba(237, 242, 247, 0.08);        /* Quiet 1px hairline */
  --border-strong: rgba(237, 242, 247, 0.16); /* Active control / dropzone edge */

  /* ── Text Roles ────────────────────────────────────────────────────── */
  --text-primary: #edf2f7;      /* Headings, primary values, active labels */
  --text-secondary: #a3b1c2;    /* Body copy, descriptions, table labels */
  --text-muted: #8595a8;        /* Meta, hints, coordinates, inactive icons (>= 5.0:1) */

  /* ── Primary Accent (Emerald / Teal from GambitFS brand) ──────────── */
  --accent: #10b981;            /* Primary CTA fill, active indicator, selected tab edge */
  --accent-hover: #0ea472;      /* Primary CTA hover (tone step, no glow) */
  --accent-bright: #2dd4bf;     /* Subtle highlight inside board / packet bar / inline links */
  --accent-soft: rgba(16, 185, 129, 0.12);    /* Selected surface tint, dragover bg */
  --accent-border: rgba(16, 185, 129, 0.42);  /* Dragover / active outline */
  --accent-ink: #051d15;        /* Text on --accent solid fill (6.94:1) */

  /* ── Semantic Status (Toned, Never Neon) ──────────────────────────── */
  --success: #34d399;           /* SHA-256 verified, healthy backend dot */
  --success-soft: rgba(52, 211, 153, 0.12);
  --success-ink: #051d15;

  --amber: #f59e0b;             /* Reed-Solomon FEC parity, FEC-repaired, warnings */
  --amber-text: #fbbf24;        /* Small warning copy on dark tint */
  --amber-soft: rgba(245, 158, 11, 0.12);
  --amber-border: rgba(245, 158, 11, 0.40);
  --amber-ink: #1a1204;

  --danger: #f87171;            /* Corrupt game, decode failure, offline dot, errors */
  --danger-soft: rgba(248, 113, 113, 0.12);
  --danger-border: rgba(248, 113, 113, 0.40);
  --danger-ink: #220707;

  --info: #38bdf8;              /* CRC32 segment & read-only technical meta only */
  --info-soft: rgba(56, 189, 248, 0.12);

  /* ── Interactive SVG Chessboard ───────────────────────────────────── */
  --board-frame: #0e1318;            /* Outer board bezel inside panel */
  --board-light: #3b4754;            /* Muted slate light square */
  --board-dark: #222b35;             /* Deep obsidian dark square */
  --board-highlight-light: #2c5c50;  /* Last-move from/to over light square */
  --board-highlight-dark: #1f443b;   /* Last-move from/to over dark square */
  --board-check: #5f2b30;            /* King-in-check square tint (muted crimson) */
  --board-coord: #cbd5e1;            /* Outer gutter algebraic labels (a-h, 1-8) */
  --board-coord-muted: #8595a8;      /* Gutter labels on --surface */
  --board-coord-hl: #d7e2ec;         /* Coordinate fallback on highlighted squares */
  --piece-white-fill: #eef2f6;       /* Crisp ivory-white Staunton fill */
  --piece-white-stroke: #11161c;     /* Dark graphite contour for clean edge */
  --piece-black-fill: #0f1419;       /* Smoked obsidian piece fill */
  --piece-black-stroke: #c5d0dc;     /* Light steel contour for dark squares */

  /* ── BND2 Packet Byte-Layout Bar ──────────────────────────────────── */
  --seg-nonce: #475569;         /* Nonce (retry counter for early-game avoidance) */
  --seg-header: #2dd4bf;        /* Flags + game_idx + payload length */
  --seg-data: #10b981;          /* Compressed/raw payload bytes */
  --seg-crc: #38bdf8;           /* CRC32 frame checksum */
  --seg-fec: #f59e0b;           /* Reed-Solomon RS-16 parity bytes */

  /* ── Spacing Scale (Strict 4px Grid) ──────────────────────────────── */
  --space-1: 4px;
  --space-2: 8px;
  --space-3: 12px;
  --space-4: 16px;
  --space-5: 20px;
  --space-6: 24px;
  --space-8: 32px;
  --space-10: 40px;
  --space-12: 48px;
  --space-16: 64px;

  /* ── Border Radii (Nested: inner = outer - padding, min 4px) ──────── */
  --radius-xs: 4px;             /* Keycaps, tiny ticks, inner progress bars */
  --radius-sm: 6px;             /* Small icon buttons, inline chips */
  --radius-md: 8px;             /* Inputs, buttons, nav tabs, move rows */
  --radius-lg: 12px;            /* Dropzones, stat tiles, inner code blocks */
  --radius-xl: 16px;            /* Primary workspace panels, board frame card */

  /* ── Typography (Offline-First Local Crisp Stack) ─────────────────── */
  --font-sans: "Inter", "Segoe UI Variable Text", "Segoe UI", system-ui,
    -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif;
  --font-mono: "JetBrains Mono", "Cascadia Mono", "SFMono-Regular",
    Consolas, "Liberation Mono", Menlo, monospace;

  --text-xs: 12px;              /* Meta, coordinates, keycaps, table headers */
  --text-sm: 13px;              /* Secondary labels, helper copy, move SAN */
  --text-base: 14px;            /* Body copy, buttons, tabs, form fields */
  --text-md: 15px;              /* Emphasized file names, card headers */
  --text-lg: 18px;              /* Panel titles, wordmark */
  --text-xl: 24px;              /* Primary numeric stat figures */
  --text-2xl: 28px;             /* Large focal figure (desktop) */

  --leading-tight: 1.15;
  --leading-snug: 1.35;
  --leading-normal: 1.5;

  --weight-regular: 400;
  --weight-medium: 500;
  --weight-semibold: 600;       /* Max weight allowed (no 700-900) */

  /* ── Motion (Single Curve, No Loops / Bounce) ─────────────────────── */
  --ease: cubic-bezier(0.22, 1, 0.36, 1);
  --dur-fast: 140ms;            /* Hover, press, focus, move highlight */
  --dur-base: 220ms;            /* Tab switch, drawer expand, copy feedback */
  --dur-slow: 360ms;            /* Initial view entrance fade/rise (6–8px) */

  /* ── Elevation & Hairlines (Zero Colored Glows) ───────────────────── */
  --shadow-none: none;
  --shadow-panel: inset 0 1px 0 rgba(255, 255, 255, 0.04);
  --shadow-button-primary: inset 0 1px 0 rgba(255, 255, 255, 0.18);
  --shadow-button-secondary: inset 0 1px 0 rgba(255, 255, 255, 0.06);
  --shadow-popover: 0 8px 24px rgba(0, 0, 0, 0.36);
  --focus-ring: 0 0 0 2px var(--bg), 0 0 0 4px var(--accent);

  /* ── Shell Dimensions ─────────────────────────────────────────────── */
  --shell-max: 1280px;
  --topbar-h: 56px;
}
```

### Nested Radius Rule

Every nested element satisfies `inner_radius = max(4px, outer_radius - padding)`:
- Primary panel (`16px`) with `8px` inner padding → nested slot (`8px`).
- Primary panel (`16px`) with `16px` padding → inner dropzone or code preview (`12px` card-step or `8px` exact control).
- Board bezel (`16px`) with `8px` gutter → SVG board grid (`8px`) → individual squares (`0px`, crisp flush chess grid).
- Button (`8px`) inside control group (`12px`) with `4px` padding → exact `8px`.

---

## 3. Verified WCAG AA Contrast Matrix

All values computed mathematically against the exact hex tokens above (WCAG 2.1 relative luminance):

| Foreground | On `--bg` (`#0b0e11`) | On `--surface` (`#11161c`) | On `--surface-raised` (`#161d24`) | On `--surface-elevated` (`#1c252e`) | Status |
| --- | --- | --- | --- | --- | --- |
| `--text-primary` `#edf2f7` | `17.18:1` | `16.14:1` | `15.09:1` | `13.78:1` | AAA |
| `--text-secondary` `#a3b1c2` | `8.87:1` | `8.33:1` | `7.79:1` | `7.11:1` | AAA |
| `--text-muted` `#8595a8` | `6.32:1` | `5.94:1` | `5.55:1` | `5.07:1` | AA+ |
| `--accent` `#10b981` | `7.63:1` | `7.17:1` | `6.70:1` | `6.12:1` | AA+ |
| `--accent-bright` `#2dd4bf` | `10.40:1` | `9.76:1` | `9.13:1` | `8.34:1` | AAA |
| `--amber` `#f59e0b` | `9.01:1` | `8.46:1` | `7.92:1` | `7.22:1` | AAA |
| `--amber-text` `#fbbf24` | `11.59:1` | `10.89:1` | `10.18:1` | `9.29:1` | AAA |
| `--danger` `#f87171` | `7.00:1` | `6.57:1` | `6.15:1` | `5.61:1` | AA+ |
| `--success` `#34d399` | `10.07:1` | `9.45:1` | `8.84:1` | `8.07:1` | AAA |
| `--info` `#38bdf8` | `—` | `—` | `—` | `—` | Legend/dot |

Solid button fills:
- `--accent-ink` `#051d15` on `--accent` `#10b981` → **`6.94:1`** (AA+)
- `--bg` `#0b0e11` on `--text-primary` `#edf2f7` → **`17.18:1`** (AAA)
- `--amber-ink` `#1a1204` on `--amber` `#f59e0b` → **`8.59:1`** (AAA)

Chessboard legibility:
- White piece fill `#eef2f6` on light square `#3b4754` → **`8.43:1`**, on dark square `#222b35` → **`12.74:1`**, on emerald last-move light `#2c5c50` → **`6.78:1`**.
- Black piece stroke `#c5d0dc` on light square `#3b4754` → **`6.06:1`**, on dark square `#222b35` → **`9.17:1`**.
- Algebraic coordinates sit in a dedicated outer gutter (`--board-coord-muted` `#8595a8` on `--surface` `#11161c`, **`5.94:1`**). If rendered inside corner squares, use `#cbd5e1` (`6.38:1` light / `5.59:1` dark) and `#d7e2ec` (`5.80:1` on highlighted light) — **never** dark ink on slate squares.

---

## 4. Typography & Copy Rules

- **Offline-first fonts.** Zero required CDN fetches so the local server renders instantly with zero network/console errors.
- **Weights.** Only `400` (body, labels), `500` (tabs, buttons, figures, wordmark), and `600` (rare emphasis such as active tab or page title). **Never** `700`–`900`.
- **Case.** Sentence case everywhere (`Encode`, `Decode`, `Board inspector`, `Advanced options`, `SHA-256 verified`). **No** uppercase tracked labels (`ENCODING OPTIONS`, `STEP 1`, `NAVIGATION`).
- **Tracking.** `0` for all text `< 16px` (optional `+0.01em` on `12px` muted meta). `-0.015em` max on `24px–28px` figures and wordmark.
- **Numbers.** Always apply `font-variant-numeric: tabular-nums;` to byte counts, game indices, plies, percentages, hashes, SAN move numbers, and playback counters.
- **No italics** for emphasis.
- **No exclamation marks**, no greetings (`Welcome back!`), no hype words (`supercharge`, `seamless`, `magic`, `unlock`), and no trailing periods on headings, labels, buttons, or single-line captions.
- **Real data only.** Never display placeholder metrics or invented numbers; show clean empty states until a real file or PGN is processed.

---

## 5. Icons

- One single inline SVG icon family (Lucide geometry): `16px × 16px` (default) or `18px × 18px` (dropzone), `viewBox="0 0 24 24"`, `fill="none"`, `stroke="currentColor"`, `stroke-width="1.5"`, `stroke-linecap="round"`, `stroke-linejoin="round"`.
- Icons inherit `--text-muted` or `--text-secondary` (or button ink color). Icons never receive decorative rainbow colors.
- **Zero emojis** anywhere in the UI (no chess piece emojis, checkmarks, warning triangles, or rockets). Chess pieces on the board are pure geometric Staunton-style inline SVGs drawn in the two contrast-verified fills/strokes above.
- Keep icon-to-label gap fixed at `8px` (`--space-2`).
- GambitFS top-bar mark: minimal flat 3-rect + base rook silhouette (`24px × 24px`) in `#edf2f7` with one `#10b981` battlement accent (no gradient, no glow).

---

## 6. Layout Grid & Responsive Breakpoints

Single quiet app shell, fluid inside `max-width: 1280px`, `margin-inline: auto`, with zero horizontal overflow at every viewport.

### Shell Anatomy

1. **Top bar** (`height: 56px`, sticky `top: 0`, `background: var(--bg)` with `border-bottom: 1px solid var(--border)`):
   - Left: GambitFS SVG mark + wordmark (`16px`, weight `600`).
   - Center / Left-aligned group: ARIA APG `role="tablist"` with 3 tabs: `Encode`, `Decode`, `Board inspector`.
   - Right: Backend status indicator — `8px` solid dot (`--success` online, `--danger` offline, zero pulsing) + plain label (`Local ready` / `Offline`).
   - On `< 640px`: tabs sit cleanly in a second scrollable/wrapped compact row below the brand+status row so no label clips or overflows.
2. **Main workspace** (`padding: 24px 32px` desktop, `16px` mobile; `min-height: calc(100vh - 56px - 52px)`).
3. **Footer** (`border-top: 1px solid var(--border)`, `padding: 16px 32px`, quiet single row, wraps on mobile):
   - Left: `GambitFS · Local-only processing · No files leave your machine`
   - Right: keyboard shortcut keycaps (`←` `→` moves, `Space` play/pause).

### Breakpoints

| Breakpoint | Shell Padding | Encode / Decode Grid | Board Inspector Grid |
| --- | --- | --- | --- |
| `1440px` (wide) | `24px 32px` (capped `1280px`) | 2-col asymmetric: `minmax(360px, 440px) 1fr`, gap `24px` | 2-col: `minmax(420px, 540px) 1fr`, gap `24px` |
| `1024px` (laptop) | `24px` | 2-col: `minmax(320px, 380px) 1fr`, gap `20px` | 2-col: `minmax(360px, 460px) 1fr`, gap `20px` |
| `768px` (tablet) | `20px` | 1-col stacked (input above results), gap `20px` | 1-col stacked (board max `480px` centered above controls/moves) |
| `320px`–`375px` (mobile) | `12px`–`16px` | 1-col stacked, compact stat grid (`2` cols), wrap buttons cleanly, zero overflow | 1-col stacked, board `100%` width (`aspect-ratio: 1 / 1`), move list max-height `240px` |

### View Blueprints

- **Encode view**:
  - Left column (`--surface` panel, `20px` padding, `16px` radius): drag-and-drop file zone (`min-height: 200px`, dashed `--border-strong`), selected-file row (file icon, sanitized filename, byte size, detected extension, clear button), collapsible `<details>` **Advanced options** drawer (**closed by default**: max plies `200`, Reed-Solomon FEC toggle default ON + parity select `16 / 24 / 32`, zlib compression toggle default ON, type override select default `Auto`), and full-width primary CTA `Encode to PGN`.
  - Right column: live results panel (empty state before first encode). When encoded:
    - Compact stat strip (`4` stats max, **varied grid** — not decorative equal cards with icons/sparklines): `Games`, `Plies`, `PGN size`, `Ratio` in one clean hairline-divided bar with `tabular-nums`, plus a quiet `SHA-256` row with copy button and `RS-16 FEC` status line.
    - **BND2 packet byte-layout bar**: single proportional horizontal bar (`height: 16px`, `radius: 4px`, `gap: 2px`) showing `nonce`, `header`, `data`, `CRC32`, `RS parity` segments + quiet inline legend with exact byte counts.
    - Action row: primary-ish secondary pair `Download .pgn` and `Inspect games on board`.
    - Clean monospace PGN preview (`max-height: 260px`, scrollable, copy button, `--bg` recessed fill).
- **Decode view**:
  - Left column: `.pgn` / `.bin` drag-and-drop zone + collapsible `Paste PGN text` textarea toggle + primary CTA `Decode and verify`.
  - Right column: verification summary banner (solid quiet surface tint + left `3px` status bar: emerald `SHA-256 verified`, amber `Verified with FEC repair` / warning, red `Integrity error`), exact count grid (`OK`, `Repaired`, `Corrupted`, `Missing`), original filename + detected media summary, **inline preview surface** (`<img>` for restored images, `<audio controls>` for audio, `<video controls>` for video, recessed `<pre>` for text — never active SVG/HTML inline!), `Download restored file`, and `Inspect games on board`.
- **Board inspector view** (The Focal Moment):
  - Empty state when no games are loaded: centered quiet icon, one-sentence guide, two sibling actions (`Go to Encode` and `Paste PGN to inspect` inline drawer calling `/api/inspect-pgn`).
  - Active state:
    - **Board column**: crisp square SVG chessboard (`aspect-ratio: 1 / 1`) with outer coordinate gutter (`a–h` bottom, `1–8` left), subtle border bezel (`--board-frame`), smooth 140ms highlight transitions, playback toolbar directly beneath (`First`, `Prev`, `Play`/`Pause`, `Next`, `Last` + move counter `12 / 184`).
    - **Inspector column**: Game selector (`<select>` + prev/next game buttons for multi-game PGNs), compact PGN Seven Tag Roster key-value table (`Event`, `Site`, `Date`, `Round`, `White`, `Black`, `Result` — hidden if empty), scrollable 2-column algebraic SAN move list (`1. e4 e5`) with clickable moves (`tabular-nums`, active move `--accent-soft` + `--accent-bright` text, keyboard focus ring), and `Copy game PGN` button.

---

## 7. Component States

Every interactive control must explicitly style all applicable states.

| Component | State | Visual Specification |
| --- | --- | --- |
| **Dropzone** | `idle` | `--bg` recessed surface, `1px dashed var(--border-strong)`, `--radius-lg`, centered 18px icon in `--text-muted`, plain prompt + `Browse file` button |
| | `hover` | Border shifts to `rgba(237, 242, 247, 0.28)`, background shifts to `--surface-raised` (`140ms`) |
| | `dragover` | Border `1px dashed var(--accent)`, background `--accent-soft`, prompt text becomes `Drop file to select` |
| | `selected` | Shows file summary row inside dropzone with sibling `Remove` icon button (never nested `<button>` inside `role="button"`) |
| | `disabled` | `opacity: 0.55`, `cursor: not-allowed` |
| **Primary button** | `idle` | Fill `--accent`, ink `--accent-ink`, `--shadow-button-primary`, `--radius-md`, height `40px`, weight `500`, `cursor: pointer` |
| | `hover` | Fill `--accent-hover` (no glow, no lift) |
| | `active` | `transform: scale(0.98)` (`140ms`) |
| | `focus-visible` | `outline: none; box-shadow: var(--focus-ring);` |
| | `busy` | `disabled`, inline 14px SVG spinner (single smooth CSS rotate, hidden when reduced-motion replaces with static text), label changes (`Encoding…` / `Decoding…`) |
| | `disabled` | Fill `--surface-elevated`, ink `--text-muted`, `box-shadow: none`, `cursor: not-allowed` |
| **Secondary button** | `idle` | Fill `--surface-raised`, border `1px solid var(--border-strong)`, ink `--text-primary`, `--shadow-button-secondary`, height `36px`–`40px` |
| | `hover` | Fill `--surface-elevated`, border `rgba(237, 242, 247, 0.24)` |
| | `focus-visible` | `box-shadow: var(--focus-ring)` |
| **APG Tab** | `inactive` | Transparent fill, ink `--text-secondary`, `2px solid transparent` bottom indicator, height `40px` |
| | `hover` | Ink `--text-primary`, fill `rgba(237, 242, 247, 0.04)` |
| | `selected` | Ink `--text-primary`, weight `500`, bottom indicator `2px solid var(--accent)`, subtle `--surface-raised` surface step optional on mobile |
| | `focus-visible` | `box-shadow: var(--focus-ring)` inside safe offset |
| **Status / Banner** | `empty` | Quiet dashed or flat `--surface` panel, 1–2 lines explaining what appears after running the action |
| | `success` | `--success-soft` fill, `3px solid var(--success)` left rule, `--text-primary` title, `--text-secondary` detail |
| | `warning` / `FEC` | `--amber-soft` fill, `3px solid var(--amber)` left rule, `--amber-text` status label |
| | `error` | `--danger-soft` fill, `3px solid var(--danger)` left rule, `--danger` title, exact backend message without stack trace |
| **Move list item** | `idle` | Transparent, ink `--text-primary`, `font-family: var(--font-mono)`, `tabular-nums`, radius `--radius-xs` |
| | `hover` | Fill `--surface-elevated` |
| | `active` | Fill `--accent-soft`, ink `--accent-bright`, weight `500`, `aria-current="step"` |
| **Copy action** | `copied` | Label briefly reads `Copied` (`1800ms`) with check icon in `--success` |

---

## 8. Accessibility & Interaction Contract

- **ARIA APG Tabs**: `role="tablist"` with `aria-label="GambitFS views"`, each tab `role="tab"` with `aria-selected`, `aria-controls`, roving `tabindex` (`0` on selected, `-1` on inactive). Support `ArrowLeft`, `ArrowRight`, `Home`, and `End` keys on tabs to move focus and activate cleanly. Each view is `role="tabpanel"` with `aria-labelledby`.
- **Keyboard playback**: When Board inspector is active (and focus is NOT inside `<input>`, `<textarea>`, or `<select>`): `ArrowLeft` previous ply, `ArrowRight` next ply, `Home` start position, `End` last ply, `Space` play/pause.
- **Screen reader feedback**: Dedicated `aria-live="polite"` region announces encoding/decoding start, completion, errors, copy confirmations, and current ply on manual step.
- **No nested interactives**: File dropzone `<label for="file-input">` wraps text/icon trigger or uses sibling `<input type="file">` + `<button>` — never a `<button>` nested inside a `role="button"` container.
- **Motion discipline**:
  - Transition only `color`, `background-color`, `border-color`, `opacity`, and `transform` — **never** `transition: all` or animated width/height/layout properties.
  - `@media (prefers-reduced-motion: reduce)` collapses transitions and animations to `0.01ms` and disables auto-rise entrance offsets.
  - Zero looping pulses, pings, shimmers, or bounces (the single exception is the busy spinner strictly while an API request is in flight).
- **Safe previewing**: Restored SVG or HTML files are **never** rendered inline — only offered as `Download restored file` attachments.

---

## 9. Anti-Patterns Checklist ("Do Not")

- [ ] No purple, violet, indigo, or hue-to-hue gradients anywhere
- [ ] No radial glow washes, colored box-shadows, neon borders, or glossy blobs
- [ ] No gradient text or wordmarks
- [ ] No emojis as UI icons, labels, or chess pieces
- [ ] No uppercase wide-tracked eyebrow labels or `01 / 02` decorative numbering
- [ ] No card trios or equal decorative metric cards with sparklines
- [ ] No font weight `>= 700`
- [ ] No exclamation marks in UI copy or unverified marketing claims
- [ ] No nested `<button>` inside `role="button"`
- [ ] No `transition: all`, `animate-pulse`, `animate-ping`, or `hover:scale` on cards
- [ ] No horizontal scrollbar at `320px`, `375px`, `768px`, `1024px`, or `1440px`
- [ ] No external CDN fonts/scripts required to render cleanly offline
