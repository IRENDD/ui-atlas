# ui-atlas

A skill for Claude Code and other coding agents. Feed it screenshots of any app, a live site, Figma, or a repo. It measures the real tokens and maps every component into an Apple HIG-style guide for people, plus `LIBRARY.md` and CSS/Tailwind tokens for AI.

![Overview of a library built from three Claude iOS screenshots](docs/overview.jpg)

The demo video is attached to the [latest release](https://github.com/IRENDD/ui-atlas/releases/latest).

## What you get

Every library is one `library.json`. A build script turns it into:

- **A guidelines site** (`index.html`, one file, works offline). It has an overview, foundations for color, type and shape, and one page per component with every variant and state. Each specimen is live HTML you can compare against the source capture with a slider or side by side. Inspect mode shows the size, spacing, colors and token behind any part you point at.
- **Files for AI.** `LIBRARY.md` is the index an assistant reads first. `components/<id>.md` holds one self-contained spec per component, and the tokens come as `tokens.css`, `tokens.tailwind.css` and `tokens.json`.
- **Findings.** Contrast failures, inconsistent paddings and theme bugs found along the way are listed on the overview and in `LIBRARY.md`.

Every value carries how it was obtained: measured from pixels, read from code, documented, observed or inferred. The site hides those labels until you turn on "Show evidence"; the AI files always include them.

![Source capture and live rebuild side by side, with Inspect showing the pill's tokens](docs/compare.jpg)

![The same color tokens as the AI reads them, with a one-click copy](docs/for-ai.jpg)

## Install

Claude Code, Cursor, Codex and other agents that read skills:

```bash
npx skills add IRENDD/ui-atlas
```

Or clone it into your Claude Code skills folder:

```bash
git clone https://github.com/IRENDD/ui-atlas ~/.claude/skills/ui-atlas
```

For the Claude apps, download `ui-atlas.skill` from the [latest release](https://github.com/IRENDD/ui-atlas/releases/latest) and add it in your skill settings.

### Requirements

- Python 3.9 or newer.
- `scripts/measure.py`, which measures screenshots, also needs numpy and Pillow. Install them with `python3 -m pip install numpy pillow`, or run the script with `uv run scripts/measure.py …`, which installs them for you.
- Node, only for Tailwind v4 repos, where `scripts/compile_tailwind.mjs` compiles specimens with the repo's own Tailwind.
- Google Chrome or Chromium, only for capturing live websites headlessly.

## Use it

Ask in plain words, for example:

- "Turn these screenshots of our app into a design library."
- "Extract the design system from https://example.com."
- "Show every component in this repo with all its variants."
- "Build a settings screen in the style of the library in `design-library/acme`."

The skill inventories the components first, measures tokens, writes `library.json`, builds it, then compares each rebuild against the source and fixes what doesn't match. Output goes to `design-library/<name>/`.

## How it works

| Script | What it does |
| --- | --- |
| `scripts/measure.py` | Measures screenshots in points: colors, fill and ink with contrast, edges and insets, corner radii (including iOS continuous corners), type size from cap height, crops. |
| `scripts/scan_repo.py` | Inventories a frontend repo: components ranked by use, variant axes from cva, tailwind-variants, class maps and props, plus CSS variables. |
| `scripts/extract_styles.js` | Pasted into a browser, reads computed styles and CSS variables from a live page. |
| `scripts/compile_tailwind.mjs` | Compiles exactly the classes the specimens use with the repo's own Tailwind, offline. |
| `scripts/build.py` | Validates `library.json` and writes the site, the markdown and the token files. |

`SKILL.md` has the full workflow, and `references/` has the `library.json` schema and how to capture each kind of source.

## License

[MIT](LICENSE)
