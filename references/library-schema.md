# library.json schema

One JSON object. Everything the build writes comes from it, so put every fact here.

## Top level

| Field | Required | What it holds |
| --- | --- | --- |
| `name` | yes | Display name, e.g. "Claude iOS" or "Acme web". |
| `summary` | no | Two or three sentences: what this UI feels like and what makes it distinctive. Goes at the top of LIBRARY.md. |
| `source` | no | `{ "kind": "screenshots" \| "url" \| "repo" \| "figma" \| "mixed", "items": [repo-relative paths or URLs, never absolute paths from this machine], "captured": "YYYY-MM-DD", "scale": 2 }`. `scale` is the source pixels per point: crops are shown at `pixels / scale` so they match the 1:1 rebuild. |
| `principles` | no | 3–6 sentences, each a rule for the whole system ("Grey until it matters: color only for the brand, selection and destructive actions."). |
| `tokens` | yes | `{ group: { name: token } }`. Becomes `--group-name`. Include `color.bg` and `color.fg`, or set `canvas.bg` / `canvas.fg`. |
| `css` | no | Shared CSS for the specimens. Prefix classes you invent (`.cl-…`); keep the product's real class names as they are. Use `var(--token)`. |
| `stylesheets` | no | CSS files in the library folder to inline into the pages, e.g. `["tailwind.css"]` from `compile_tailwind.mjs`. Their variables count as defined for validation. |
| `isolate` | no | Default `true`: on the site every specimen renders in its own shadow root, so the product's CSS (resets, globals, `body` rules, Tailwind layers) styles only the specimens and the page's styles never reach them. `:root`, `html` and `body` selectors are rewritten to the specimen root, and `@font-face` / `@property` rules are hoisted to the page. Set `false` only if a specimen needs styles from the document; it is off automatically when `head` loads the Tailwind browser build. |
| `head` | no | Extra HTML for `<head>` (a pinned web font, the Tailwind browser build). Pin exact versions. |
| `canvas` | no | `{ "bg": "var(--color-bg-base)", "fg": "var(--color-text-primary)", "specimen_css": "font: 400 15px/1.4 var(--font-sans); letter-spacing: -0.01em;" }`: the stage colors (canvas frames and site specimen panels) and the base text style every specimen inherits. |
| `usage` | no | List of sentences replacing the default "How to use this library" steps in LIBRARY.md. Set it in repo mode: "Use `<Button>` from `src/components/ui/button.tsx`; the HTML here is a visual reference." |
| `default_theme` | no | `"light"` or `"dark"`: how the canvas opens. Default follows the viewer when the library has dark values. |
| `screens` | no | Full captured screens for the overview: `[{ "src": "screens/settings.png", "caption": "Settings" }]`. Tall images render phone-shaped. |
| `components` | yes | Array of components (below). |
| `findings` | no | Problems found in the source, shown on the overview and the affected component pages and listed in LIBRARY.md: `[{ "title": "Medium buttons render 8 px tall", "detail": "The theme redefines --spacing-8 as 0.5rem, so h-8 is 8 px, not 32 px.", "severity": "bug", "evidence": "code", "components": ["button"], "source": "src/app/globals.css" }]`. `severity` is `bug`, `accessibility`, `inconsistency` or `note`. |
| `gaps` | no | What wasn't captured and why. Listed at the end of LIBRARY.md. |

## Token

```json
{ "value": "12px", "use": "Card and sheet corners", "evidence": "measured" }
{ "light": "#F9F9F7", "dark": "#151515", "use": "Page background", "evidence": "measured", "source": "crops/settings.png" }
```

`value` for single values, `light` + `dark` for themed ones. Typical groups: `color`, `font` (families), `text` (full `font` shorthands like `500 15px/20px var(--font-sans)`, or a size alone as in Tailwind's `--text-sm`), `tracking`, `leading`, `font-weight`, `space`, `radius`, `shadow`, `ease`, `motion`. A size-only `text` token can carry `line_height` and `tracking` so the type specimen shows the pairing.

## Component

| Field | Required | What it holds |
| --- | --- | --- |
| `id` | yes | `lowercase-with-hyphens`, stable across rebuilds. File name of its doc. |
| `name` | yes | "Button", "Settings row". |
| `category` | yes | Actions, Inputs, Navigation, Content, Feedback, Overlays, Layout, or the product's own. |
| `purpose` | yes | One sentence: what it is for in this product. |
| `when_to_use` | no | When to reach for it rather than a neighbor. |
| `source_path` | no | Repo mode: file path. Shown under the frame title. |
| `anatomy` | no | Parts, in reading order: `"Label — 15 pt medium, truncates at one line"`. |
| `rules` | no | `[{ "text": "...", "evidence": "measured", "source": "crops/x.png" }]`. |
| `specs` | no | `[{ "property": "Height", "value": "44 pt", "evidence": "measured" }]`. |
| `variants` | yes | `[{ "axis": "Style", "items": [item, …] }]`. At least one item. |
| `code` | no | Repo mode: how to use the real component, e.g. `<Button variant="ghost" size="sm">Cancel</Button>`. `code_lang` defaults to `tsx`. |
| `related` | no | Other component ids. |
| `figures` | no | Screens where this component appears, shown under "In context": `[{ "src": "screens/settings.png", "caption": "Settings, where these rows live" }]`. |

## Variant item

| Field | Required | What it holds |
| --- | --- | --- |
| `label` | yes | Caption under the specimen: `primary`, `disabled`, `with leading icon`. |
| `html` | yes | The specimen. Self-contained, tokens only, no scripts, no external images. |
| `state` | no | `hover`, `pressed`. Added to the caption unless the label already says it. |
| `width` | no | Specimen width in px. Set it for full-width components. |
| `height` | no | Specimen height in px. With it the specimen clips and becomes `position: relative`, so overlays placed `position: absolute` inside it render as in a mock viewport. |
| `bg` | no | A background behind this specimen only (e.g. the grouped-list grey a row sits on). |
| `ref` | no | Path to the source crop, relative to the library folder. Crop with equal margins around the component: the compare slider centers crop and rebuild on each other. |
| `ref_dark` | no | The same crop captured in dark appearance. The compare views use it when the site is in dark mode. |
| `ref_scale` | no | Overrides `source.scale` for this crop. |
| `note` | no | One line shown in the inspector and the doc. |

## Complete example

```json
{
  "name": "Example app",
  "summary": "A quiet settings-heavy iOS app: inset grouped lists on a warm off-white page, one blue accent.",
  "source": { "kind": "screenshots", "items": ["shots/settings.png"], "captured": "2026-12-04", "scale": 3 },
  "principles": ["Every row leads with an icon and ends with an element that says what the row does."],
  "tokens": {
    "color": {
      "bg": { "light": "#F9F9F7", "dark": "#151515", "use": "Page", "evidence": "measured" },
      "fg": { "light": "#131313", "dark": "#F9F9F7", "use": "Primary text", "evidence": "measured" },
      "surface": { "light": "#FFFFFF", "dark": "#20201F", "use": "Grouped rows", "evidence": "measured" },
      "separator": { "light": "#E7E7E7", "dark": "#363635", "use": "Row dividers", "evidence": "measured" },
      "muted": { "light": "#7B7974", "dark": "#97958D", "use": "Values, chevrons", "evidence": "measured" },
      "accent": { "light": "#256ABF", "dark": "#5598E7", "use": "Switch on, selection", "evidence": "measured" }
    },
    "font": { "sans": { "value": "-apple-system, 'SF Pro Text', system-ui, sans-serif", "evidence": "inferred" } },
    "text": { "body": { "value": "400 17px/22px var(--font-sans)", "evidence": "inferred" } },
    "radius": { "group": { "value": "25px", "evidence": "measured" } },
    "space": { "inset": { "value": "20px", "evidence": "measured" } }
  },
  "css": ".ex-group{background:var(--color-surface);border-radius:var(--radius-group);overflow:hidden}.ex-row{display:flex;align-items:center;gap:14px;height:55px;padding:0 20px;font:var(--text-body);color:var(--color-fg)}.ex-row+.ex-row{box-shadow:inset 54px 1px 0 -53px var(--color-separator)}.ex-row .ex-val{margin-left:auto;color:var(--color-muted)}",
  "components": [
    {
      "id": "settings-row",
      "name": "Settings row",
      "category": "Lists",
      "purpose": "One setting inside an inset group.",
      "anatomy": ["Icon — 20 pt outline, muted", "Label — body", "Trailing — value, chevron, switch or checkmark"],
      "rules": [{ "text": "Let the trailing element say what the row does: chevron opens a page, switch changes now.", "evidence": "observed" }],
      "specs": [{ "property": "Row height", "value": "55 pt", "evidence": "measured" }],
      "variants": [
        { "axis": "Trailing", "items": [
          { "label": "chevron", "width": 390, "ref": "crops/row-chevron.png",
            "html": "<div class=\"ex-group\"><div class=\"ex-row\"><span>Profile</span><span class=\"ex-val\">›</span></div></div>" },
          { "label": "value", "width": 390,
            "html": "<div class=\"ex-group\"><div class=\"ex-row\"><span>Plan</span><span class=\"ex-val\">Max</span></div></div>" }
        ]}
      ]
    }
  ],
  "gaps": ["Pressed state: not visible in still captures."]
}
```
