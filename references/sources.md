# Sources

How to gather evidence for each kind of source. Read only the section you need.

## Screenshots

Works for app captures, web screenshots, frames pulled from a screen recording, and Dribbble-style shots.

1. **Get the scale.** `measure.py shot.png info`. iPhone captures are detected (3× or 2×); for anything else pass `--scale` (1 for a 1× web capture, 2 for retina). Every number the script prints is then in points / CSS px, which is what the rebuild uses.
2. **Look at every image** (open it with your image-reading tool) and write the inventory: components, variants, states, and which screenshot shows each.
3. **Tokens.**
   - `measure.py shot.png palette --top 16` for the dominant surfaces.
   - `measure.py shot.png frame "send:358,850,40,40" "row:20,300,390,55"` for the fill and the ink (text/icon) inside a component, plus their contrast.
   - `measure.py shot.png color x y …` for exact points (a 1 px separator, a dot).
   - `measure.py shot.png profile --row 300` (or `--col 215 --y 100 900`) prints the runs of color along one line: where each surface starts and ends, insets, separators, row pitch. It is the most reliable tool for edges because it doesn't guess a background; use it first for layout.
   - `measure.py shot.png bands --x 20 410 --y 140 700` for content rhythm inside one surface; the background is taken from the slice's edges, so keep the slice inside a single surface. `columns --y top bottom` does the same horizontally.
   - `measure.py shot.png radius "group:20,149,390,137"` for corner radius; frame the shape exactly (find its edges with `profile`). `radius_pt` is the CSS `border-radius` (within about 0.5 pt); for iOS and macOS apps, whose corners are continuous squircles, use `continuous_pt` instead.
   - `measure.py shot.png text "label:80,425,200,36"` for type: it thresholds halfway between fill and ink, so it works on filled controls too. Frame one line of capitals or digits; font size ≈ cap height / 0.70 for SF, Inter and most UI sans (`inferred`).
   - `frame` reports the ink from the cores of strokes, not the anti-aliased edges; for very thin text, confirm with `color` on a stem.
4. **Crops.** `measure.py shot.png crop x y w h design-library/<slug>/crops/<id>-<label>.png` for each specimen you will rebuild. Crop the component with a few points of background around it. Set `source.scale` in library.json to the capture's scale so the canvas shows crops at 1:1.
5. **Two appearances.** If both light and dark captures exist, measure the same frames in each and write `light` / `dark` token values.

Measure every value from one saved capture per screen. A live screenshot taken a moment later can sit a few points off in scroll, and a crop from one with numbers from the other won't line up.

`text` thresholds inside the frame you give it, so a frame that starts a pixel inside the glyphs clips the cap height. Frame with a point or two of fill above and below the line.

From a screen recording: extract frames with ffmpeg (`ffmpeg -i rec.mp4 -vf fps=4 frames/%03d.png`), pick frames that show distinct states, and note durations by counting frames between start and end of a transition (`observed`, ± one frame).

Never measure a JPEG's edges for exact colors: sample the middle of flat areas, where compression noise is lowest. A capture that was downscaled (a 3× screenshot saved 860 px wide is detected as 2×: points are right, but hairlines blur to ~1.5 pt) can give separator colors, not separator widths; write those as "1 px (inferred)" or leave them in `gaps`.

## iPhone or iPad app in the Simulator

When the user has the app in Xcode or the app ships with the Simulator (Settings, Health, Contacts), capture it yourself instead of asking for screenshots. Use the Simulator tool if this session has one, and pass the device explicitly every time.

1. **Find the device and launch the app.** `xcrun simctl list devices booted` gives the UDID. Built-in apps launch with `xcrun simctl launch <UDID> com.apple.Health`; the user's own app is built and launched with their tools first.
2. **Capture at full resolution:** `xcrun simctl io <UDID> screenshot screens/<name>.png`. That saves the device's real pixels (3× on current iPhones), which `measure.py` reads in points with no flags. The Simulator tool's own screenshots are downscaled: use them to see where to tap, not to measure.
3. **Both appearances:** `xcrun simctl ui <UDID> appearance dark`, capture the same screens at the same scroll position, then set it back to what it was. Put dark crops in `ref_dark` so the compare view shows them in dark mode.
4. **Moving around:** taps and swipes are in points (screenshot pixels ÷ scale). Wait about 1.5 s after a scroll, a sheet or a tab change before the next tap or capture; input sent during a transition is often dropped.
5. **Don't type personal data or sign in.** Get past onboarding with "Not Now", "Skip" or "Continue", and document anything behind a sign-in or real data (charts, filled states) in `gaps`.

What the Simulator can't show: pressed and highlighted states (a long touch doesn't hold the highlight), haptics, and materials that depend on content behind them (tab bars and navigation bars blur whatever scrolls under them, so sample those colors over a plain area and mark them `inferred`). SF Pro renders through `-apple-system` on a Mac; SF Symbols, app icons and artwork become placeholders.

## Live website

Use the browser tools (Claude in Chrome or the built-in browser) to look, read styles and try states. Their screenshots only come back to you as images, so save the captures you will measure and crop from with headless Chrome, which ships with Chrome and needs no install:

```
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless --hide-scrollbars \
  --window-size=1440,900 --force-device-scale-factor=2 --virtual-time-budget=8000 \
  --screenshot=design-library/<slug>/screens/home.png https://example.com/
```

On Linux the binary is `google-chrome` or `chromium`. `--force-device-scale-factor=2` gives a retina capture (measure with `--scale 2`); leave it out for 1×. `--virtual-time-budget` lets scripts and fonts settle first. For sections further down, raise the window height (`--window-size=1440,3200`) and capture again.

1. **Match the viewport.** Set the browser tool's window to the same size as the capture (the built-in browser's resize tool takes a width and height), so the rects you read there are the rects in the file. Check one: `measure.py home.png profile --row <y> --scale 2` should show an edge where the rect says one is. Pages with `100vh` heroes lay out differently at other heights, so a tall capture needs a tall browser window too.
2. **Read styles.** Load `scripts/extract_styles.js` with the JavaScript tool (paste the file's contents), then:
   - `uiExtractText(["Sign up", "Get started for free", "Pricing"])` finds elements by their visible text and returns the text's own style (font, size, tracking, color) and its boxed ancestor's style (fill, border, radius, padding, size). Use it first on sites built with design tools (Framer, Webflow, Wix), where buttons are `<a>` or `<div>` with hashed classes and the obvious selectors find nothing.
   - `uiExtract(["button", "input", "[role=tab]", "nav a"], 6)` does the same for CSS selectors on hand-written sites.

   Both return computed values (`measured`), per-side borders, `::before` / `::after` that draw a border or fill, and `font-variation-settings`: when it holds `"wght" 480`, that is the real weight, whatever `font-weight` says. `uiExtract` also returns the page's CSS variables from `:root`, `html`, `body`, `.dark` and `[data-theme]`.
3. **Name the tokens by role.** Hand-written sites name their variables well; keep those names. Hashed ones (Framer's `--token-<uuid>`) come back grouped by value in `hashedVariables`; name each token by what it does (`color.fg-muted`) and put the original variable in the token's `source`.
4. **States and motion.** On hand-written sites, read `:hover` and `:focus-visible` rules from the stylesheet (`code`). On sites built with design tools, hover and scroll effects come from JavaScript and have no CSS rules: read the element with `uiExtractText`, hover it with the browser tool, read it again, and record what changed (`observed`). Scroll-linked fades, carousels and typed placeholders move between reads, so scroll the element into view, wait a second, and read its rect again right before you crop. A section that is still faded in the capture gets its colors from computed styles, not pixels.
5. **Crop** specimens from the saved capture with `measure.py crop` (`--scale` = the capture's device pixel ratio), using the rects you read at the same window size.

Fixed widgets (cookie banners, chat bubbles, promo bars) can differ between loads; document each version you saw and rebuild them as overlays on a stage. Don't accept cookies, sign in, submit forms or change settings on the site to reach a state: hide a banner in your own view with JavaScript if it covers something, ask the user, or document the state as not captured. A licensed web font that isn't served to you (a `@font-face` you can't load) becomes a fallback at the same size and tracking; name it in `gaps`.

## Repo

1. `python3 scripts/scan_repo.py <repo> --out design-library/<slug>/inventory.json`. It lists component files ranked by how often they're imported, with cva / tailwind-variants axes, class maps (`const TONE = { info: "bg-blue-50 …" }`, each one a variant axis), string-union props, state props and sub-parts (`Dialog.Content`), plus CSS variables. It's a starting point: read each component's source before trusting its axes (a union in a constant map can look like a prop), and drop app-specific compositions (pages, one-off sections) unless the user wants those too. Read its warnings first: a theme that redefines `--spacing-*` changes what half the utilities render.
2. **Look past `components/`.** Many apps build screens from CSS recipes in their global stylesheet (`.panel`, `.card-surface`) more than from a ui folder. Count usages (`grep -rc "panel" src`) and include the recipes that carry the look.
3. **Tokens** come from the CSS variables (`:root`, `.dark`, `@theme`) and the Tailwind config. Keep the repo's own variable names (`color.bg-base` → `--color-bg-base`) so the library maps one-to-one onto the code. Mark them `code`. If the repo has scoped section themes (`.theme-warm`) rather than a real dark mode, keep the canvas single-theme and document the scopes as a component axis instead: mapping them onto the light/dark switch would misrepresent the app, especially with `@theme inline`, where utilities don't follow variable overrides.
4. **Specimens.** Pick per repo:
   - **Tailwind v4 with node_modules installed (best): compile with the repo's own Tailwind.** Write specimens with exactly the classes the component renders (base + variant + size, conflicts resolved as tailwind-merge would), then run `node scripts/compile_tailwind.mjs <repo>/src/app/globals.css design-library/<slug>` (use the repo's real CSS entry). Offline, version-exact, includes the repo's custom classes and global CSS. It writes `tailwind.css` into the library and adds it to `stylesheets`; ship that file with the library, since the component docs reference it. Re-run after each specimen change, then build.
   - **Tailwind without node_modules: the browser build.** Put `<script src="https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.1.11"></script>` and a `<style type="text/tailwindcss">` with the repo's `@theme` in `head`. Needs network to render; say so in `gaps`.
   - **Everything else: rebuild in plain CSS** from the component's styles, in tokens.
5. Set `source_path` and `code` (a real usage line) on each component, so a reader can go from the specimen to the code. Set `usage` in library.json to say how an AI should build in this repo (use the components and utilities, not raw HTML); the default text assumes a plain-CSS library.
6. **Optional live canvas.** If the user wants the real components rendered (not rebuilds), offer to add a dev-only route to their repo (for Next.js, `app/(dev)/canvas/page.tsx`) that imports each component and renders every axis combination from the inventory. This changes their repo, so ask first, and keep the static library either way: it is what an AI reads.

Taking screenshots of the running app as well (if the user runs it) and adding them as `ref` crops gives Compare mode something to compare against.

## Figma

If the Figma MCP tools are available: `get_variable_defs` for tokens (`documented`), `get_design_context` and `get_screenshot` per component set or frame for structure and references, `get_metadata` to list a page's frames. Component sets map directly to `variants` axes (Figma variant properties are the axes). Without the MCP, ask the user to export frames as PNG at 2× and treat them as screenshots.
