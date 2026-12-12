# InboxPilot: Frontend, UI and UX Design System

> Companion to `README.md`. Covers the visual identity, typography, color, motion, ASCII motion language, every core screen, and the UX rules behind them.
> Target stack: Next.js + TypeScript (`apps/web`), Tailwind, Motion (`motion/react`), optional GSAP for the hero timeline.

---

## Contents

1. [Design concept](#1-design-concept)
2. [Color system](#2-color-system)
3. [Typography](#3-typography)
4. [Layout, spacing, shape](#4-layout-spacing-shape)
5. [Effects library](#5-effects-library)
6. [Motion system](#6-motion-system)
7. [ASCII motion design](#7-ascii-motion-design)
8. [Screens and wireframes](#8-screens-and-wireframes)
9. [Components](#9-components)
10. [UX principles and flows](#10-ux-principles-and-flows)
11. [Microcopy](#11-microcopy)
12. [Accessibility and reduced motion](#12-accessibility-and-reduced-motion)
13. [Responsive behavior](#13-responsive-behavior)
14. [Performance budgets](#14-performance-budgets)
15. [Implementation notes](#15-implementation-notes)
16. [Quality checklist](#16-quality-checklist)

---

## 1. Design concept

**Name of the look: Night Flight.**

InboxPilot is a copilot, so the interface borrows from a quiet cockpit at night: deep indigo glass, a few well-placed instrument lights, and one warm saffron signal that always means "your decision is needed." The mood is calm, expensive, and confident. A stressed inbox goes in and an orderly flight plan comes out.

**One memorable thing: the Sorting Field.** On the landing hero, a cloud of ASCII mail (`✉ ░ ▒ ·`) drifts in disorder, then sorts itself into five glowing lanes (Urgent, Needs reply, FYI, Newsletter, Low priority). It is the product promise, drawn in type. Everything else on the page stays quiet so this moment lands.

**Core UX idea, made visible: the Approval Gate.** Nothing leaves the building without passing a saffron gate. Every outbound action (send, schedule, create task) sits behind it, and approving triggers an ASCII touchdown animation so the principle *AI proposes, the human approves* is something users feel, not just read.

### Personality in four words

| Word | Shows up as |
|---|---|
| Calm | Slow, soft motion; generous space; no flashing |
| Precise | Tight type, exact alignment, monospace data |
| Premium | Grain, glass depth, restrained gold-toned signal |
| Trustworthy | Always shows what the AI will do before it does it |

### What we deliberately avoided

The plan was checked against common generated-design defaults and revised:

- No cream background with terracotta or serif-display look. Light mode uses a cool linen-lavender instead.
- No pure near-black with neon green. The dark base is a saturated deep indigo, and the signal color is saffron.
- No identical rounded card grids with the same shadow. Radius and elevation change with hierarchy (see §4).
- No tracked-out all-caps eyebrow above every heading. Section labels are sentence case and only appear where they carry meaning.
- No fade-and-slide on every section. One orchestrated hero sequence, plus motion that answers user actions.
- Monospace appears only where it earns its place: ASCII art, shortcuts, timestamps, and counts.

---

## 2. Color system

Dark mode is the default and the hero experience. Light mode is a full peer, not an afterthought.

### 2.1 Core palette

| Token | Name | Hex | Role |
|---|---|---|---|
| `--hangar` | Midnight Hangar | `#0F1024` | App background (dark) |
| `--cabin` | Cabin Dusk | `#1A1C3C` | Panels, sidebars |
| `--cabin-raised` | Cabin Raised | `#24275A` | Hovered rows, popovers |
| `--contrail` | Contrail | `#ECEAF8` | Primary text (dark) |
| `--contrail-dim` | Contrail Dim | `#A7A9CF` | Secondary text (dark) |
| `--saffron` | Runway Saffron | `#F2B84B` | Primary action, the Approval Gate, "needs you" |
| `--cirrus` | Cirrus Violet | `#8C7CFF` | AI activity, focus rings, links |
| `--jade` | Glideslope Jade | `#45D9A8` | Success, sent, saved time |
| `--coral` | Beacon Coral | `#FF6B7A` | Urgent, destructive, errors |
| `--linen` | Cloud Linen | `#F2F3FA` | App background (light) |

### 2.2 Triage colors (never color alone)

Every category pairs a color with a glyph, so meaning survives color blindness and grayscale.

| Category | Glyph | Dark mode | Light mode |
|---|---|---|---|
| Urgent | `▲` | `#FF6B7A` | `#C8283C` |
| Needs reply | `◆` | `#F2B84B` | `#8A5A00` |
| FYI | `●` | `#8C7CFF` | `#5B49D6` |
| Newsletter / promo | `▤` | `#7F89BD` | `#4F5987` |
| Low priority | `▫` | `#555C93` | `#6F77A6` |

### 2.3 Gradients (use sparingly)

| Name | Definition | Where |
|---|---|---|
| Dusk Horizon | `linear-gradient(180deg, #0F1024 0%, #2A1F5C 55%, #7A4B6E 80%, #F2B84B 120%)` | Landing hero backdrop only |
| Signal Sheen | `linear-gradient(110deg, #F2B84B 0%, #FFD98A 45%, #F2B84B 100%)` | Primary button, animated on hover |
| Aurora Wash | radial blobs of `#8C7CFF` at 18% and `#45D9A8` at 10% | Behind AI panels, blurred 80px |

Rule: one gradient per viewport. The Dusk Horizon owns the landing hero, so nothing else on that screen gets one.

### 2.4 CSS tokens

```css
:root {
  /* Base (dark default) */
  --hangar: #0F1024;
  --cabin: #1A1C3C;
  --cabin-raised: #24275A;
  --line: rgba(236, 234, 248, 0.10);
  --line-strong: rgba(236, 234, 248, 0.22);
  --text: #ECEAF8;
  --text-dim: #A7A9CF;
  --text-faint: #7479A8;

  /* Signals */
  --saffron: #F2B84B;
  --on-saffron: #1A1200;
  --cirrus: #8C7CFF;
  --jade: #45D9A8;
  --coral: #FF6B7A;

  /* Triage */
  --t-urgent: #FF6B7A;
  --t-reply: #F2B84B;
  --t-fyi: #8C7CFF;
  --t-news: #7F89BD;
  --t-low: #555C93;

  /* Glow */
  --glow-saffron: 0 0 0 1px rgba(242,184,75,.45), 0 8px 40px -8px rgba(242,184,75,.45);
  --glow-cirrus: 0 0 0 1px rgba(140,124,255,.45), 0 8px 40px -8px rgba(140,124,255,.4);
}

:root[data-theme="light"] {
  --hangar: #F2F3FA;
  --cabin: #FFFFFF;
  --cabin-raised: #E8EAF7;
  --line: rgba(15, 16, 36, 0.10);
  --line-strong: rgba(15, 16, 36, 0.22);
  --text: #14153A;
  --text-dim: #4B4E7D;
  --text-faint: #7479A8;
  --saffron: #F2B84B;      /* fills only; use --saffron-ink for text */
  --saffron-ink: #8A5A00;
  --cirrus: #5B49D6;
  --jade: #0E8F6B;
  --coral: #C8283C;
}

@media (prefers-color-scheme: light) {
  :root:not([data-theme="dark"]) { /* mirror the light block above */ }
}
```

### 2.5 Contrast targets

- Body text on any surface: at least 7:1 (`--text` on `--hangar` is about 14:1).
- Secondary text: at least 4.5:1. `--text-faint` is for non-essential metadata only.
- Saffron button: `--on-saffron` on `--saffron` is above 9:1.
- Focus ring: 2px `--cirrus` with 2px offset, visible on every surface in both themes.

---

## 3. Typography

Three families, each with a single clear job.

| Role | Family | Why |
|---|---|---|
| Display and UI | **Bricolage Grotesque** (variable: weight, width, optical size) | Characterful grotesque with condensed-to-wide range; headlines can breathe wide while dense UI stays tight |
| Email and draft text | **Newsreader** (variable, optical size) | Drafts read like real letters; a serif body signals "this is your voice," distinct from the UI |
| ASCII, shortcuts, counts, time | **Martian Mono** (variable width) | Wide, geometric monospace that makes ASCII art feel designed rather than terminal-default |

### 3.1 Type scale

Base 16px, ratio about 1.25, fluid between 360px and 1440px viewports.

| Token | Size (clamp) | Weight / width | Line height | Tracking | Use |
|---|---|---|---|---|---|
| `display-xl` | `clamp(3rem, 2rem + 5vw, 6.5rem)` | 700 / wdth 100 | 0.95 | -0.035em | Landing hero |
| `display-l` | `clamp(2.25rem, 1.6rem + 3vw, 4rem)` | 650 / wdth 92 | 1.0 | -0.03em | Section titles |
| `title` | `1.5rem` | 600 / wdth 96 | 1.2 | -0.015em | Screen and panel titles |
| `heading` | `1.125rem` | 600 | 1.3 | -0.01em | Card headings |
| `ui` | `0.9375rem` | 500 | 1.4 | 0 | Buttons, rows, menus |
| `body` | `1rem` (Newsreader) | 400 | 1.6 | 0 | Email and draft text |
| `small` | `0.8125rem` | 450 | 1.4 | 0.005em | Metadata |
| `mono` | `0.75rem` (Martian Mono) | 400 / wdth 100 | 1.5 | 0.02em | ASCII, kbd, timestamps |

### 3.2 Typographic rules

- Headlines use width and weight as expression: hero headline at wide width, UI at normal. Do not pick one word to italicize or color.
- Line length: UI text at most 70 characters, serif email text at most 72 characters.
- Serif body text gets 1.6 line height, UI sans gets 1.4.
- Numerals in tables and counters use tabular figures (`font-variant-numeric: tabular-nums`).
- Sentence case everywhere. Labels are never all caps.
- Optical size is on (`font-optical-sizing: auto`) so large and small text each get the right drawing.

### 3.3 Display headline motion

The hero headline is set in lines, and each line has a hidden "mask" container. On load the lines rise from below their masks over 700ms, staggered 90ms, while the variable `wdth` axis eases from 75 to 100. The letterforms visibly relax into place. This is the only animated typography on the landing page.

```css
.hero-line { display: block; overflow: hidden; }
.hero-line > span {
  display: inline-block;
  font-variation-settings: "wdth" 75;
  transform: translateY(105%);
  animation: rise 700ms var(--ease-out) forwards,
             relax 900ms var(--ease-out) forwards;
}
.hero-line:nth-child(2) > span { animation-delay: 90ms; }
.hero-line:nth-child(3) > span { animation-delay: 180ms; }
@keyframes rise  { to { transform: translateY(0); } }
@keyframes relax { to { font-variation-settings: "wdth" 100; } }
```

### 3.4 Loading fonts

```ts
// app/fonts.ts
import { Bricolage_Grotesque, Newsreader, Martian_Mono } from "next/font/google";

export const display = Bricolage_Grotesque({
  subsets: ["latin"], variable: "--font-display", axes: ["opsz", "wdth"], display: "swap",
});
export const serif = Newsreader({
  subsets: ["latin"], variable: "--font-serif", style: ["normal", "italic"], display: "swap",
});
export const mono = Martian_Mono({
  subsets: ["latin"], variable: "--font-mono", display: "swap",
});
```

Fallback stacks: `ui-sans-serif, system-ui` for display, `Georgia, serif` for serif, `ui-monospace, Menlo` for mono. Verify the variable axes your installed version supports.

---

## 4. Layout, spacing, shape

### 4.1 Spacing scale

4px base: `4, 8, 12, 16, 24, 32, 48, 64, 96, 144`. Use 24 or 32 inside panels, 64 or more between landing sections.

### 4.2 Radius changes with hierarchy

Different roles get different radii, which avoids the "everything is the same rounded card" look.

| Element | Radius |
|---|---|
| Inputs, chips, kbd | 6px |
| Buttons | 10px |
| Email rows | 0 (rows are separated by hairlines, not boxed) |
| Panels | 18px |
| The Approval Gate / draft card | 22px top, 6px bottom (a slightly "docked" shape) |
| Modals, command palette | 24px |

### 4.3 Elevation

Depth comes from layered surfaces and light, not one repeated shadow.

| Level | Treatment |
|---|---|
| 0, app canvas | `--hangar` with grain overlay |
| 1, panels | `--cabin`, 1px `--line` border, no shadow |
| 2, popovers | `--cabin-raised`, blur backdrop, `0 24px 60px -20px rgba(0,0,0,.6)` |
| Signal | Saffron or cirrus glow ring (only on the thing that needs attention) |

### 4.4 Grid

- App shell: 12-column, 1440px max content width, 24px gutters.
- Landing: 12-column, content aligned left with the hero ASCII field bleeding to the right edge.
- Text alignment: left-aligned everywhere. Center alignment only for the pricing headline and empty states.

---

## 5. Effects library

Each effect has a job. If an effect has no job on a screen, leave it off.

### 5.1 Film grain

A fixed full-screen noise overlay gives the dark surfaces a tactile, printed-glass feel.

```css
.grain::after {
  content: ""; position: fixed; inset: 0; pointer-events: none; z-index: 100;
  background-image: url("/textures/noise.png"); /* 256px tileable noise */
  opacity: .06; mix-blend-mode: overlay;
}
```

### 5.2 Spotlight cursor (panels)

A soft cirrus glow follows the pointer inside a panel, highlighting where the person is looking.

```css
.spotlight { position: relative; }
.spotlight::before {
  content: ""; position: absolute; inset: 0; border-radius: inherit; pointer-events: none;
  background: radial-gradient(260px circle at var(--mx, 50%) var(--my, 50%),
              rgba(140,124,255,.14), transparent 70%);
  opacity: 0; transition: opacity 300ms;
}
.spotlight:hover::before { opacity: 1; }
```

```ts
el.addEventListener("pointermove", (e) => {
  const r = el.getBoundingClientRect();
  el.style.setProperty("--mx", `${e.clientX - r.left}px`);
  el.style.setProperty("--my", `${e.clientY - r.top}px`);
});
```

### 5.3 Orbit border (the Approval Gate)

A conic gradient slowly orbits the draft card's border while it waits for approval. Motion stops the instant the draft is sent.

```css
@property --angle { syntax: "<angle>"; initial-value: 0deg; inherits: false; }
.gate {
  border: 1px solid transparent;
  background:
    linear-gradient(var(--cabin), var(--cabin)) padding-box,
    conic-gradient(from var(--angle), transparent 0 70%, var(--saffron) 85%, transparent 100%) border-box;
  animation: orbit 6s linear infinite;
}
@keyframes orbit { to { --angle: 360deg; } }
.gate[data-state="sent"] { animation: none; border-color: var(--jade); }
```

### 5.4 Frosted glass

For popovers, the command palette, and the sticky top bar.

```css
.glass {
  background: color-mix(in oklab, var(--cabin) 72%, transparent);
  backdrop-filter: blur(18px) saturate(140%);
  border: 1px solid var(--line);
}
```

### 5.5 Magnetic primary button

On pointer approach the button drifts up to 6px toward the cursor, then springs back. The Signal Sheen gradient sweeps across on hover.

```css
.btn-primary {
  background: linear-gradient(110deg, #F2B84B 0%, #FFD98A 45%, #F2B84B 100%);
  background-size: 220% 100%; background-position: 100% 0;
  color: var(--on-saffron); transition: background-position 700ms var(--ease-out), box-shadow 300ms;
}
.btn-primary:hover { background-position: 0 0; box-shadow: var(--glow-saffron); }
```

### 5.6 Horizon bloom (landing only)

A blurred saffron ellipse sits at the bottom of the hero like a sunrise on the horizon. It slowly breathes (opacity 0.55 to 0.8 over 8s). Nothing else on the page glows.

### 5.7 Text scramble (data changes)

When a number or status changes (unread count, hours saved), the characters scramble through the ASCII ramp for 400ms and settle. See §7.7.

---

## 6. Motion system

### 6.1 Principles

1. **Calm by default.** Ambient motion is slow (6s or longer loops), low contrast, and never competes with reading.
2. **Motion explains.** Every user-triggered animation shows what changed: a draft moves, a row collapses, a gate opens.
3. **One hero sequence.** The landing page gets one orchestrated entrance. Elsewhere, no scroll-triggered fade-ins on every block.
4. **Everything is interruptible.** Animations never block input.
5. **Reduced motion is a real design.** See §12.

### 6.2 Tokens

```css
:root {
  --ease-out:    cubic-bezier(0.16, 1, 0.3, 1);   /* entrances, most things */
  --ease-in-out: cubic-bezier(0.65, 0, 0.35, 1);  /* position swaps */
  --ease-in:     cubic-bezier(0.5, 0, 0.75, 0);   /* exits */

  --dur-instant: 90ms;   /* press feedback */
  --dur-fast:    160ms;  /* hover, toggles */
  --dur-base:    280ms;  /* panels, chips */
  --dur-slow:    520ms;  /* overlays, route changes */
  --dur-hero:    1400ms; /* landing sequence */
}
```

Spring presets (Motion):

| Name | Config | Use |
|---|---|---|
| `snappy` | `{ type: "spring", stiffness: 520, damping: 38 }` | Buttons, toggles, chips |
| `settle` | `{ type: "spring", stiffness: 260, damping: 30 }` | Drawers, reordering |
| `float` | `{ type: "spring", stiffness: 120, damping: 20, mass: 1.2 }` | Draft card landing |

### 6.3 Choreography catalog

| Moment | Trigger | Motion | Duration |
|---|---|---|---|
| Hero sequence | Page load | Headline rises, sorting field sorts, CTA fades in last | 1.4s total |
| Email arrives | New mail event | Row slides in from top (height 0 to auto), triage glyph pulses once | 400ms |
| Triage chip changes | AI or user reclassifies | Glyph morphs (scale 0.6 to 1) while the row color cross-fades | 280ms |
| Open thread | Click or Enter | List compresses to the left, reader expands (shared layout animation) | 360ms |
| Draft generating | "Draft reply" | Cirrus shimmer sweeps the empty draft, ASCII scan line runs (§7.4), text streams in word by word | until done |
| Approval Gate idle | Draft ready | Orbit border rotates, saffron button breathes once every 4s | loop |
| Approve and send | Click "Send" | Gate closes, ASCII touchdown plays (§7.3), card collapses upward, toast appears | 900ms |
| Undo window | After send | Progress line drains across the toast over 8s | 8s |
| Task created | Email → task | Task flies from email row to the Tasks tab icon along a curved path; icon bumps | 600ms |
| Count updates | Any number change | Text scramble, 400ms | 400ms |
| Route change | Navigation | Content cross-fades with 8px vertical drift; shell stays fixed | 280ms |

### 6.4 Motion code: shared variants

```ts
// lib/motion.ts
export const spring = {
  snappy: { type: "spring", stiffness: 520, damping: 38 },
  settle: { type: "spring", stiffness: 260, damping: 30 },
  float:  { type: "spring", stiffness: 120, damping: 20, mass: 1.2 },
} as const;

export const rowEnter = {
  initial: { height: 0, opacity: 0 },
  animate: { height: "auto", opacity: 1, transition: { duration: 0.4, ease: [0.16, 1, 0.3, 1] } },
  exit:    { height: 0, opacity: 0, transition: { duration: 0.2, ease: [0.5, 0, 0.75, 0] } },
};

export const heroStagger = {
  animate: { transition: { staggerChildren: 0.09, delayChildren: 0.1 } },
};
```

---

## 7. ASCII motion design

ASCII is the brand's secret signature: a unique, typographic way to show that the AI is *working* on the user's behalf. It is used for ambient hero art, AI-activity indicators, loaders, empty states, and the approval touchdown. It is never used for body content or long text.

### 7.1 Glyph language

| Concept | Glyph | Notes |
|---|---|---|
| Mail | `✉` | The actor in every animation |
| Unsorted noise | `· ░ ▒` | Low-density characters |
| Urgent lane | `▲` | Coral |
| Needs reply lane | `◆` | Saffron |
| FYI lane | `●` | Cirrus |
| Newsletter lane | `▤` | Slate |
| Low priority lane | `▫` | Dim |
| Runway / gate | `═ ╪ ╲ ╱` | Saffron |
| Success | `✓` | Jade |
| Progress | `▰▱` | Cirrus |

**Density ramps** used for shading and fades:

```
Soft:   ' ' . · : ░ ▒ ▓ █
Sharp:  ' ' . : - = + * # % @
Wave:   ▁ ▂ ▃ ▄ ▅ ▆ ▇ █
```

### 7.2 The Sorting Field (landing hero)

Roughly 90 motes drift across a grid of 96 columns by 16 rows. Over about 2.8 seconds they ease into five horizontal lanes, each tinted by its triage color, and then keep gliding gently in formation.

```
t = 0.0s  (chaos)                       t = 3.0s  (sorted)

  ·  ░   ✉     ▒  ·     ░                 ▲ ▲  ▲ ▲   ▲▲  ▲   ▲ ▲ ▲  ▲   ▲
     ▒  ·  ░ ✉   ·  ▒                                                       
 ✉   ·    ░    ▒     ·  ✉               ◆  ◆ ◆   ◆  ◆ ◆   ◆  ◆   ◆ ◆  ◆
   ░    ·  ▒   ·   ░                                                        
 ·   ▒  ✉   ░   ·     ▒                  ●  ● ●  ●  ●    ● ●  ●   ●  ● 
    ·     ░   ▒  ✉  ·                                                       
  ▒  ·  ░    ·    ▒  ░                 ▤  ▤  ▤ ▤   ▤  ▤   ▤  ▤ ▤   ▤  ▤
                                                                           
 ░  ·    ▒  ✉   ·   ░                  ▫   ▫  ▫   ▫  ▫  ▫  ▫    ▫   ▫  ▫
```

Mote behavior:

- Each mote has a fixed target lane, assigned round-robin, so the final lane sizes are balanced.
- Mail motes (`✉`, about one in seven) glide slightly faster so the eye can follow individual messages.
- When a mote reaches its lane it swaps its glyph to the lane glyph, which is the moment of "triaged."
- Hovering the field pulls nearby motes toward the pointer in a soft 6-cell radius, then releases them.
- Pausing: field pauses when off-screen (IntersectionObserver) and when the tab is hidden.

**Implementation (framework-agnostic frame generator):**

```ts
// lib/ascii-field.ts
const clamp = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v));
const smoothstep = (a: number, b: number, x: number) => {
  const t = clamp((x - a) / (b - a), 0, 1);
  return t * t * (3 - 2 * t);
};

export function makeField(cols: number, rows: number, laneRows: number[]) {
  const LANE_GLYPH = ["▲", "◆", "●", "▤", "▫"];
  const motes = Array.from({ length: 90 }, (_, i) => ({
    x: Math.random() * cols,
    y: Math.random() * rows,
    lane: i % laneRows.length,
    mail: i % 7 === 0,
    speed: 0.15 + Math.random() * 0.35,
    noise: "·░▒"[i % 3],
  }));

  // Returns one string per row; rows that are lanes carry a data-lane index for color.
  return function frame(t: number): string[] {
    const sort = smoothstep(1.2, 2.8, t);
    const grid = Array.from({ length: rows }, () => Array<string>(cols).fill(" "));

    for (const m of motes) {
      m.x = (m.x + m.speed * (0.4 + sort) * (m.mail ? 1.4 : 1)) % cols;
      const chaosY = m.y + Math.sin(t * 1.3 + m.x * 0.2) * 1.5;
      const y = chaosY + (laneRows[m.lane] - chaosY) * sort;
      const gx = Math.floor(m.x);
      const gy = Math.round(clamp(y, 0, rows - 1));
      grid[gy][gx] = sort > 0.92 ? LANE_GLYPH[m.lane] : m.mail ? "✉" : m.noise;
    }
    return grid.map((r) => r.join(""));
  };
}
```

```tsx
// components/AsciiHero.tsx
"use client";
import { useEffect, useRef } from "react";
import { makeField } from "@/lib/ascii-field";

const LANES = [2, 5, 8, 11, 14];
const STATIC_FRAME = "(pre-rendered sorted frame as a string, used for reduced motion and SSR)";

export function AsciiHero() {
  const ref = useRef<HTMLPreElement>(null);

  useEffect(() => {
    const el = ref.current!;
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce) { el.textContent = STATIC_FRAME; return; }

    const frame = makeField(96, 16, LANES);
    const start = performance.now();
    let raf = 0, last = 0, visible = true;

    const io = new IntersectionObserver(([e]) => (visible = e.isIntersecting));
    io.observe(el);

    const loop = (now: number) => {
      raf = requestAnimationFrame(loop);
      if (!visible || document.hidden || now - last < 33) return; // cap ~30fps
      last = now;
      const rows = frame((now - start) / 1000);
      el.innerHTML = rows
        .map((r, i) => `<span class="row${LANES.includes(i) ? ` lane-${LANES.indexOf(i)}` : ""}">${r}</span>`)
        .join("\n");
    };
    raf = requestAnimationFrame(loop);
    return () => { cancelAnimationFrame(raf); io.disconnect(); };
  }, []);

  return <pre ref={ref} aria-hidden="true" className="ascii-field" />;
}
```

```css
.ascii-field {
  font: 400 clamp(9px, 1.05vw, 13px)/1.35 var(--font-mono);
  color: var(--text-faint); white-space: pre; user-select: none;
  mask-image: linear-gradient(90deg, transparent 0, #000 12%, #000 100%);
}
.ascii-field .lane-0 { color: var(--t-urgent); }
.ascii-field .lane-1 { color: var(--t-reply); }
.ascii-field .lane-2 { color: var(--t-fyi); }
.ascii-field .lane-3 { color: var(--t-news); }
.ascii-field .lane-4 { color: var(--t-low); }
```

The field is decorative, so it has `aria-hidden`. The headline and subtext carry the real message.

### 7.3 The Approval Touchdown

Played when the person presses **Send**. A mail glyph descends a glideslope onto a saffron runway. On contact the runway flashes jade and a check appears. About 900ms total, interruptible with Esc.

```
 f0            f1            f2            f3            f4            f5
   ✉
    ╲            ✉
     ╲            ╲            ✉
      ╲            ╲            ╲            ✉
       ╲            ╲            ╲            ╲            ✉
 ═══════╪══   ═══════╪══   ═══════╪══   ═══════╪══   ═══════╪══   ═════✓═╪══
 saffron       saffron       saffron       saffron       touch         jade
                                                         (squash)      Sent
```

```ts
export const TOUCHDOWN = [
  "  ✉          \n   ╲         \n    ╲        \n     ╲       \n      ╲      \n═══════╪═════",
  "             \n  ✉          \n   ╲         \n    ╲        \n     ╲       \n═══════╪═════",
  "             \n             \n  ✉          \n   ╲         \n    ╲        \n═══════╪═════",
  "             \n             \n             \n   ✉         \n    ╲        \n═══════╪═════",
  "             \n             \n             \n             \n     ✉       \n═══════╪═════",
  "             \n             \n             \n             \n             \n═════✓═╪═════",
];
// Play at 150ms per frame (about 900ms total). Final frame: runway color → --jade.
```

### 7.4 AI is working: scan line

While the AI drafts or summarizes, a scan bar sweeps across a mono strip above the content:

```
░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
░░░░▒▓█▓▒░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
░░░░░░░░░░░▒▓█▓▒░░░░░░░░░░░░░░░░░░░░░░░░
░░░░░░░░░░░░░░░░░░░░▒▓█▓▒░░░░░░░░░░░░░░░
```

Label beside it names what is happening, in plain words: "Reading the thread", then "Writing in your tone", then "Checking your calendar." Each label cross-fades. This builds trust by showing the steps.

### 7.5 Micro loaders

| Use | Frames | Rate |
|---|---|---|
| Inline spinner | `⠋ ⠙ ⠹ ⠸ ⠼ ⠴ ⠦ ⠧ ⠇ ⠏` | 80ms |
| Sync progress | `▱▱▱▱▱` → `▰▱▱▱▱` → … → `▰▰▰▰▰` | by real progress |
| Waiting for reply | `▁ ▂ ▃ ▄ ▅ ▆ ▇ █ ▇ ▆ ▅ ▄ ▃ ▂` | 100ms |
| Background sync badge | `· ·· ···` | 400ms |

### 7.6 Empty states and success moments

**Inbox zero:** a single paper plane flies across a calm field and fades.

```
                                      ·
                         ·                 ╱▏
        ·                              ╱╱  ▏
                               ·    ╱╱╱────╯        ·
              ·                        
                                                   You're clear.
                  ·          ·                     Nothing needs a reply.
```

**No follow-ups pending:** a flat horizon line with a sun that slowly rises (3 frames, 2s each).

```
 ───────────────────────────    ──── ◜◝ ────────────────    ─── ░▒▓◯▓▒░ ───────
```

### 7.7 Text scramble

```ts
const RAMP = "·:-=+*#%@";
export function scramble(el: HTMLElement, to: string, ms = 400) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) { el.textContent = to; return; }
  const start = performance.now();
  const tick = (now: number) => {
    const p = Math.min(1, (now - start) / ms);
    el.textContent = [...to]
      .map((ch, i) => (i / to.length < p ? ch : RAMP[(Math.random() * RAMP.length) | 0]))
      .join("");
    if (p < 1) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}
```

Use on counters, the "hours saved" number, and the unread badge. Do not use on anything the person is trying to read at that moment.

### 7.8 Thread summary typewriter

Summary lines stream in using a block cursor `▌`, 18ms per character. Key asks and deadlines then "stamp" in as small chips with a 160ms scale-in. The cursor disappears once the stream ends.

### 7.9 Rules for ASCII use

- It is decoration plus status, never content. Screen readers skip it (`aria-hidden`), and a text equivalent always exists.
- Maximum one large ASCII piece per screen.
- Always `white-space: pre`, always the mono family, never scale below 9px.
- Always provide a static frame for reduced motion.

---

## 8. Screens and wireframes

### 8.1 Landing page

Flow: hero (Sorting Field) → how it works → trust → pricing → footer. Left-aligned, long vertical rhythm.

```
┌────────────────────────────────────────────────────────────────────┐
│ ✈ InboxPilot             Product   Trust   Pricing      Sign in  ▸ │
├────────────────────────────────────────────────────────────────────┤
│                                                                    │
│  Your inbox,                       · ░ ✉ ▒ ·   ░ ▒ ·  ✉  ░  ·      │
│  sorted before                     ▲ ▲ ▲  ▲   ▲▲  ▲   ▲  ▲ ▲       │
│  you open it.                      ◆  ◆ ◆   ◆  ◆ ◆   ◆  ◆  ◆       │
│                                    ●  ● ●  ●  ●    ● ●  ●   ●      │
│  InboxPilot triages, drafts        ▤  ▤  ▤ ▤   ▤  ▤   ▤  ▤ ▤       │
│  and schedules. Nothing sends      ▫   ▫  ▫   ▫  ▫  ▫  ▫    ▫      │
│  until you say so.                                                 │
│                                                                    │
│  [ Connect Gmail ]  [ Connect Outlook ]                            │
│                                                                    │
│ ░░░░░░░░░░░░░ saffron horizon bloom ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░ │
└────────────────────────────────────────────────────────────────────┘
```

**Hero sequence (1.4s):**

1. 0.0s: background Dusk Horizon is present (no fade).
2. 0.1s: headline lines rise and relax in width (§3.3).
3. 0.4s: Sorting Field begins in chaos on the right.
4. 1.2s to 2.8s: field sorts into lanes.
5. 1.2s: subtext and CTAs fade in. CTAs come last so the headline and field get the first look.

**Below the hero:**

- **How it works:** a real sequence, so numbered steps are justified. Four steps, each with a small live ASCII illustration that plays on hover only.

  ```
  1  Connect     2  Triage      3  Review      4  Send
     ✉ → ┃          ✉ ✉ ✉ → ▲◆●    ✉ [draft]      ✉ ═══╪═══ ✓
  ```

- **Trust:** a three-column block in plain language (stays on your terms, nothing sends without approval, delete anytime). A live "Approval Gate" mini demo sits beside it.
- **Pricing:** three plans from README §15, with Pro visually emphasized by the orbit border (the only place that border appears outside the product).

### 8.2 Onboarding and connect

Goal: get from sign-up to first approved draft in the first session (matches README activation metric).

```
┌──────────────────────────────────────────────────────────────┐
│ ▰▰▰▱▱   Step 2 of 4: Choose what InboxPilot can do           │
├──────────────────────────────────────────────────────────────┤
│                                                              │
│  Pick your access level                                      │
│                                                              │
│  ( ) Read only          Triage and summaries. No drafts.     │
│  (•) Read and draft     Drafts appear for you to approve.    │
│  ( ) Read, draft, send  Still asks before every send.        │
│                                                              │
│  ┌ What we store ───────────────────────────────────────┐    │
│  │  ✓ Labels, summaries, and embeddings                 │    │
│  │  ✗ Full email bodies beyond processing time          │    │
│  │  ✗ Training on your mail                             │    │
│  └──────────────────────────────────────────────────────┘    │
│                                                              │
│                                       [ Back ]  [ Continue ] │
└──────────────────────────────────────────────────────────────┘
```

UX notes:

- Four steps: connect, choose access, sync, first draft. This is a true sequence, so progress is shown with `▰▱`.
- Step 3 (initial sync) shows the Sorting Field at small scale, filling in with the user's real counts as mail is classified. Waiting becomes a preview.
- The "What we store" card is always visible during permissions, never hidden in a link.
- Default to "Read and draft." Sending is opt-in.

### 8.3 Inbox (the main screen)

Three panes. Triage is the organizing idea, not folders.

```
┌─────────────┬──────────────────────────┬─────────────────────────┐
│ ✈ InboxPilot│ Needs reply          12  │ Q3 contract renewal     │
│             │ ─────────────────────────│ Maya Ortiz  ·  9:41 am  │
│ ▲ Urgent  3 │ ▲ Maya Ortiz        9:41 │                         │
│ ◆ Reply  12 │   Q3 contract renewal    │ Summary                 │
│ ● FYI    28 │   Needs signed copy by…  │ Maya needs the signed   │
│ ▤ News   41 │ ◆ Dev Patel         9:12 │ renewal by Friday and   │
│ ▫ Low    17 │   Can we move Thursday?  │ asks about a 5% discount│
│             │ ◆ Lena Fischer      8:50 │                         │
│ Tasks     6 │   Invoice 4021 question  │ Asks                    │
│ Digest      │ ● Stripe            8:02 │ [Sign by Fri] [Discount]│
│ Insights    │   Your payout is on its… │                         │
│             │                          │ ┌ Draft reply ─────────┐│
│ ⌘K  Search  │                          │ │ Hi Maya, thanks for  ││
│             │                          │ │ the nudge…           ││
│ 3h 20m saved│                          │ │ [Edit] [Send ▸]      ││
└─────────────┴──────────────────────────┴─────────────────────────┘
```

**Behavior:**

- Left rail collapses to glyph-only at widths below 1100px.
- The list is dense: two lines per row, no boxes, hairline separators. The selected row gets a saffron 2px left edge and a `--cabin-raised` fill.
- Triage glyphs are clickable to reclassify; each correction trains the per-user classifier (README §9) and shows a quiet "Got it" confirmation.
- The reader pane always leads with the AI summary, then asks and deadlines, then the original thread collapsed below. The person can always see the source.
- The "saved" counter in the rail bottom ties to README §14 (measurable ROI) and uses the scramble effect when it changes.

### 8.4 Draft reply and the Approval Gate

The draft card is where the product's promise is visible.

```
┌─ Draft reply  ·  in your tone ─────────────────────── ✎ Edit ─┐
│                                                               │
│  Hi Maya,                                                     │
│                                                               │
│  Thanks for the nudge. I'll send the signed copy by Thursday. │
│  On the 5% discount, can we talk Wednesday?                   │
│                                                               │
│  Best,  Sam                                                   │
│                                                               │
├────────────────────────────────────────────────────────────────┤
│ Sends to: Maya Ortiz   Subject: Re: Q3 contract renewal       │
│ ◆ Asks covered: Sign by Friday ✓   Discount ✓                 │
│                                                               │
│ [ Regenerate ▾ ]   [ Shorter ]   [ More formal ]    [ Send ▸ ]│
└────────────────────────────────────────────────────────────────┘
   saffron orbit border rotates while waiting for approval
```

**Rules:**

- Draft text is in the serif face (Newsreader) so it reads like a real letter in the person's voice.
- The footer states exactly what will happen: recipient, subject, any attachments, any calendar change. No surprises.
- "Asks covered" checks the draft against the extracted asks, so the user sees at a glance if something was missed.
- Send is the only saffron-filled button on the screen. Secondary actions are quiet outlines.
- After Send: touchdown animation (§7.3), then an 8-second undo toast.
- Low-confidence drafts show a cirrus note at the top: "I'm not sure about the discount. Check this part." with the sentence highlighted.

### 8.5 Scheduling

```
┌─ Dev asked to meet Thursday ─────────────────────────────────┐
│ Proposed times (your time zone: IST, Dev's: CET)             │
│                                                              │
│  Thu 9 Oct   ┃▓▓▓░░░░┃  10:00–10:30   ✓ free                 │
│  Thu 9 Oct   ┃░░░▓▓▓░┃  14:30–15:00   ✓ free                 │
│  Fri 10 Oct  ┃░▓▓░░░░┃  11:00–11:30   ⚠ near another meeting │
│                                                              │
│  Attendees: Dev Patel                                        │
│  [ Add Meet link ]  [ Change times ]       [ Send options ▸ ]│
└──────────────────────────────────────────────────────────────┘
```

- The `┃▓▓░░░░┃` mini timeline shows the day with existing events as filled blocks; the proposed slot pulses saffron.
- Time zones are shown for both people, always explicitly.
- Nothing is added to the calendar until the other person accepts or the user approves.

### 8.6 Tasks

```
┌─ Tasks from email ───────────────────────────── 6 open ─┐
│ ☐ Send signed Q3 renewal to Maya       Fri 10 Oct  ◆    │
│     from: "Q3 contract renewal"          confidence ●●● │
│ ☐ Answer Lena about invoice 4021       Mon 13 Oct  ◆    │
│     confidence ●●○  suggested, not added yet            │
│ ☑ Confirm Thursday call with Dev       done        ✓    │
└─────────────────────────────────────────────────────────┘
```

- Confidence is shown as three dots. Low-confidence items are visibly "suggested" and need one tap to accept, matching README §9.
- Completing a task: checkbox fills with a jade ring, text strikes through left to right in 200ms, and the row slides to "done."

### 8.7 Daily digest

A morning briefing with calm pacing. Vertical, single column, 640px.

```
┌──────────────────────────────────────────────┐
│ Good morning, Sam.                           │
│ 3 things need you today.                     │
│                                              │
│ ▲ Maya's contract needs a signature by Fri   │
│ ◆ 2 replies are waiting more than 3 days     │
│ ● Thursday 10:00 call with Dev (proposed)    │
│                                              │
│ Today's meetings                             │
│   10:00  Product sync                        │
│   14:30  Candidate call                      │
│                                              │
│ [ Start with the urgent one ▸ ]              │
└──────────────────────────────────────────────┘
```

The digest is the one place a gentle staggered entrance (lines at 60ms intervals) is allowed outside the hero, because it is read like a briefing, top to bottom.

### 8.8 Insights (analytics)

- Three headline numbers: hours saved, median reply time, drafts accepted without edits.
- One wave chart in `▁▂▃▄▅▆▇█` style for weekly volume, rendered as real SVG with an ASCII-styled axis to keep it accessible and crisp.
- Every chart has a text summary directly above it: "Reply time dropped from 6h to 2h 10m this month."

### 8.9 Settings and privacy

Trust is the product, so this is a first-class screen, not buried.

```
┌─ Privacy and control ───────────────────────────────────────┐
│ Access level           Read and draft            [ Change ] │
│ Retention              Delete bodies after 24h   [ Change ] │
│ Learn from my sent mail  ● On                               │
│ Use my data to train models  ○ Off  (always off by default) │
│                                                             │
│ Activity log                                                │
│   9:41  Drafted reply to Maya          you approved at 9:43 │
│   9:12  Suggested 3 meeting times      awaiting you         │
│                                                             │
│ [ Export my data ]             [ Disconnect and delete all ]│
└─────────────────────────────────────────────────────────────┘
```

- The activity log shows every AI action and every approval (README §12, auditability).
- "Disconnect and delete all" is coral, requires typing the account email, and shows exactly what will be removed.

### 8.10 Command palette (⌘K)

Frosted glass modal, 24px radius, opens with a 280ms scale from 0.97 and fade. Supports "Reply to Maya," "Snooze until Monday," "Go to Tasks," and plain-language actions. Results show their shortcut in mono.

---

## 9. Components

| Component | Design notes |
|---|---|
| **Button, primary** | Saffron Signal Sheen, `--on-saffron` text, 10px radius, 40px height; magnetic hover; press scale 0.97 |
| **Button, secondary** | 1px `--line-strong` outline, transparent fill; hover fills `--cabin-raised` |
| **Button, destructive** | Coral text, coral outline; fills only on confirm step |
| **Triage chip** | Glyph + label, 6px radius, tinted background at 14% of category color |
| **Email row** | Two lines, hairline separator, glyph at left; hover reveals quick actions (reply, snooze, task) sliding in from right, 160ms |
| **Approval Gate card** | Orbit border while pending; jade border and no animation after send |
| **Toast** | Bottom-left, glass, mono timer; has Undo; progress line drains over 8s |
| **Kbd** | Mono, 6px radius, 1px border, 1px bottom emphasis |
| **Input** | 6px radius, `--line` border; focus: cirrus 2px ring, label does not float |
| **Switch** | 40×22 pill, thumb springs with `snappy`; "On" and "Off" text always present |
| **Skeleton** | `░▒░` mono shimmer bars, never gray boxes |
| **Tooltip** | Glass, 200ms delay, explains the action in one short sentence |
| **Confidence dots** | `●●●` / `●●○` / `●○○`, with text equivalent in `aria-label` |
| **AI note** | Cirrus left border, small `✦` mark, appears only when the AI is uncertain or has done something the person should know |

Component states (all components): default, hover, focus-visible, active, disabled, loading, error. Disabled controls explain *why* on hover.

---

## 10. UX principles and flows

### 10.1 Principles

1. **AI proposes, the human approves.** Every outbound action has a visible gate and a plain-language preview of what will happen.
2. **Show the source.** Summaries and extractions always link back to the original text.
3. **One primary action per screen.** If saffron appears twice, one of them is wrong.
4. **Make correction cheap.** One click to reclassify, regenerate, or undo. Corrections visibly improve results.
5. **Close the loop.** Email becomes a task, meeting, or tracked follow-up. The app always shows what is still open.
6. **Respect attention.** No badge-count anxiety; counts are quiet, and the digest replaces constant checking.
7. **Be explicit about uncertainty.** Low confidence is shown, not hidden.

### 10.2 Core flows

**Reply flow**

```
Open email → read AI summary → click "Draft reply" → AI works (scan line)
→ review draft + "asks covered" → edit if needed → Send → touchdown → undo window
```

Target: under 15 seconds from open to send for a simple reply.

**Schedule flow**

```
Email with meeting intent detected → banner: "Dev wants to meet Thursday"
→ click "Suggest times" → review slots → Send options → on acceptance, create event
```

**Email to task**

```
AI detects action item → appears as suggestion with confidence
→ accept (A) / edit (E) / dismiss (X) → task lands in Tasks with due date and reminder
```

**Follow-up reminder**

```
User sends email expecting reply → "Remind me if no reply in 3 days" (default on, editable)
→ day 3: item resurfaces in Needs reply with "No reply yet" glyph
```

### 10.3 Keyboard shortcuts

| Key | Action |
|---|---|
| `J` / `K` | Next / previous email |
| `Enter` | Open thread |
| `R` | Draft reply |
| `⌘ Enter` | Send (opens gate confirmation first time each session) |
| `S` | Suggest meeting times |
| `T` | Create task from email |
| `E` | Archive |
| `H` | Snooze |
| `1`–`5` | Reclassify to Urgent / Needs reply / FYI / Newsletter / Low |
| `⌘ K` | Command palette |
| `?` | Show all shortcuts |

### 10.4 States

| State | Treatment |
|---|---|
| **Loading** | Mono skeleton rows; AI tasks show the scan line with named steps |
| **Empty** | One ASCII illustration, one sentence, one action |
| **Error** | Says what failed, whether anything was lost, and the next step. No apologies, no vague text |
| **Offline** | Quiet banner; drafts save locally and sync later |
| **Sync in progress** | Mono `▰▱` strip in the rail with real percentage |
| **Permission lost** | Inline reconnect card in place of the inbox, with the specific scope needed |

---

## 11. Microcopy

Voice: plain, direct, calm. Sentence case. Active verbs. One name per action across the whole flow.

| Place | Copy |
|---|---|
| Hero headline | Your inbox, sorted before you open it. |
| Hero subtext | InboxPilot triages, drafts and schedules. Nothing sends until you say so. |
| Primary CTA | Connect Gmail |
| Send button | Send |
| Toast after send | Sent to Maya. Undo (8s) |
| Draft loading | Reading the thread → Writing in your tone → Checking your calendar |
| Empty inbox | You're clear. Nothing needs a reply. |
| Empty tasks | No open tasks. New ones appear when an email asks for something. |
| Low-confidence note | I'm not sure about the discount. Check this part. |
| Sync error | Gmail didn't respond, so nothing new was loaded. Your drafts are safe. Try again. |
| Permission error | InboxPilot can no longer read your mail. Reconnect Gmail to continue. |
| Delete confirm | This removes all summaries, drafts and tasks. Type your email to confirm. |
| Disabled send | Add a recipient to send. |

Rules: the button that says "Send" produces a toast that says "Sent." Errors never say "Oops" or "Something went wrong."

---

## 12. Accessibility and reduced motion

- WCAG 2.2 AA minimum across both themes.
- Visible keyboard focus everywhere (2px cirrus ring, 2px offset). Never remove outlines without replacement.
- Every interactive element reachable by keyboard; logical focus order; focus is moved into the draft card when it opens and returned to the row on close.
- Triage meaning is never color alone: glyph plus label.
- Touch targets at least 44×44px on mobile.
- Live regions: new mail and AI completion announce politely (`aria-live="polite"`); errors use `role="alert"`.
- ASCII art is `aria-hidden`; every ASCII status has a real text label.
- Minimum text size 12px, except ASCII art which is decorative.

### Reduced motion

When `prefers-reduced-motion: reduce`:

| Normal | Reduced |
|---|---|
| Sorting Field animates | Static sorted frame |
| Headline rise and width relax | Instant, fully visible |
| Orbit border rotates | Static saffron border |
| Touchdown animation | Instant jade border + check, text "Sent" |
| Text scramble | Instant swap |
| Typewriter summary | Whole summary appears |
| Spotlight, magnetic hover, sheen | Off |
| Route and row transitions | 120ms opacity-only |

Also provide an in-app switch in Settings → Appearance: "Reduce motion," independent of the OS setting.

---

## 13. Responsive behavior

| Breakpoint | Layout |
|---|---|
| ≥1440 | Three panes, full rail |
| 1100–1439 | Three panes, rail collapses to glyphs |
| 768–1099 | Two panes: list and reader; reader slides over list |
| <768 | Single column; bottom tab bar (Inbox, Tasks, Digest, Insights); reader is a full-screen route |

Mobile notes:

- Swipe on a row: right to create a task, left to snooze. Both show a colored action reveal with glyph.
- Approval Gate becomes a bottom sheet with a large Send button in thumb reach.
- Sorting Field reduces to 48 columns × 12 rows, with 40 motes.
- The hero headline drops to `display-l` and left-aligns above the field.

---

## 14. Performance budgets

| Metric | Budget |
|---|---|
| LCP (landing) | ≤ 2.0s on mid-range mobile, 4G |
| INP | ≤ 150ms |
| CLS | ≤ 0.05 |
| JS on landing (compressed) | ≤ 170KB |
| Fonts | 3 families, variable files, `display: swap`, subset to Latin; preload display font only |
| ASCII field | ≤ 30fps, paused off-screen and in hidden tabs, ≤ 2% main-thread budget |
| Animations | Only `transform` and `opacity`; `will-change` only during the animation |
| Grain texture | 256px PNG tile, under 20KB |

The hero headline is server-rendered text (not an image or canvas), so it paints with the first HTML.

---

## 15. Implementation notes

### 15.1 Tailwind tokens

```ts
// tailwind.config.ts
import type { Config } from "tailwindcss";

export default {
  darkMode: ["class", '[data-theme="dark"]'],
  theme: {
    extend: {
      colors: {
        hangar: "var(--hangar)", cabin: "var(--cabin)", raised: "var(--cabin-raised)",
        text: "var(--text)", dim: "var(--text-dim)", faint: "var(--text-faint)",
        saffron: "var(--saffron)", cirrus: "var(--cirrus)", jade: "var(--jade)", coral: "var(--coral)",
      },
      fontFamily: {
        display: ["var(--font-display)", "ui-sans-serif", "system-ui"],
        serif: ["var(--font-serif)", "Georgia", "serif"],
        mono: ["var(--font-mono)", "ui-monospace", "Menlo", "monospace"],
      },
      borderRadius: { chip: "6px", btn: "10px", panel: "18px", modal: "24px" },
      transitionTimingFunction: {
        out: "cubic-bezier(0.16,1,0.3,1)", inout: "cubic-bezier(0.65,0,0.35,1)",
      },
    },
  },
} satisfies Config;
```

### 15.2 Folder structure (inside `apps/web`)

```
apps/web/
├── app/
│   ├── (marketing)/page.tsx          # Landing
│   ├── (app)/
│   │   ├── inbox/page.tsx
│   │   ├── tasks/page.tsx
│   │   ├── digest/page.tsx
│   │   ├── insights/page.tsx
│   │   └── settings/page.tsx
│   ├── fonts.ts
│   └── globals.css                   # tokens from §2.4 and §6.2
├── components/
│   ├── ascii/                        # AsciiHero, Touchdown, ScanLine, Spinner
│   ├── inbox/                        # EmailRow, Reader, TriageChip
│   ├── gate/                         # ApprovalGate, SendButton, UndoToast
│   ├── schedule/                     # SlotPicker, MiniTimeline
│   ├── ui/                           # Button, Input, Switch, Kbd, Tooltip
│   └── shell/                        # Rail, TopBar, CommandPalette
├── lib/
│   ├── motion.ts                     # springs and variants (§6.4)
│   ├── ascii-field.ts                # frame generator (§7.2)
│   ├── scramble.ts                   # §7.7
│   └── use-reduced-motion.ts         # OS + in-app setting
└── public/textures/noise.png
```

### 15.3 State and data

- Server state: TanStack Query. Optimistic updates for reclassify, archive, and snooze.
- Drafts stream over SSE or fetch streaming; the UI appends tokens into the serif draft card.
- Local UI state: Zustand for selection, palette, theme, reduced motion.
- A single `useReducedMotion()` hook merges `prefers-reduced-motion` with the in-app switch, and every animated component reads it.

### 15.4 Suggested libraries

| Need | Library |
|---|---|
| Component motion and layout animation | `motion` (`motion/react`) |
| Hero timeline (optional) | GSAP |
| Accessible primitives | Radix UI |
| Command palette | cmdk |
| Icons | Lucide, with ASCII glyphs for triage |
| Charts | visx or Recharts (SVG, accessible) |

---

## 16. Quality checklist

**Visual**
- [ ] Only one gradient visible per viewport
- [ ] Saffron fill appears once per screen (the primary action or the gate)
- [ ] No all-caps labels; headlines never accent a single word
- [ ] Radius follows the hierarchy in §4.2
- [ ] Dark and light themes both reviewed on every screen

**Motion**
- [ ] Ambient loops are 6s or longer and low contrast
- [ ] Every animation is interruptible
- [ ] ASCII animations pause off-screen and in hidden tabs
- [ ] Reduced-motion variants exist for every animation in §12

**UX**
- [ ] Every outbound action has a gate and a plain preview
- [ ] AI output always links back to its source
- [ ] Low-confidence results are labeled, never hidden
- [ ] Undo exists for send, archive, snooze, and task creation
- [ ] The privacy screen shows the full activity log

**Accessibility and performance**
- [ ] Keyboard-only run-through of reply, schedule, and task flows
- [ ] Screen reader pass on the draft card and toasts
- [ ] Contrast checked for all triage colors in both themes
- [ ] Lighthouse: LCP, INP, CLS inside §14 budgets on a mid-range phone

---

*This design system is a living document. Revisit palette contrast, font availability, and animation budgets after the first usability sessions from the README validation plan.*
