#!/usr/bin/env python3
"""Build a UI library from its library.json: validate it, then write

  tokens.css            CSS variables for every token, light and dark
  tokens.tailwind.css   the same tokens as a Tailwind v4 @theme
  tokens.json           the same tokens as JSON (design-tokens format), with use and evidence
  LIBRARY.md            the index an AI reads first
  components/<id>.md    one spec per component (anatomy, variants, rules, specs, HTML)
  index.html            the library site: overview, foundations, one article per component
  canvas.html           only with --canvas: a pan-and-zoom board of every specimen

  build.py <library-dir> [--inline-images] [--canvas] [--check]

--inline-images embeds crops and screens as data URIs so the HTML is one shareable file.
--check validates without writing anything. Exit code 1 means errors; warnings never fail.
"""
import argparse
import base64
import html
import json
import mimetypes
import os
import re
import sys

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVIDENCE = {"measured", "code", "documented", "observed", "inferred"}
SEVERITY = ("bug", "accessibility", "inconsistency", "note")
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9\-]*$")


# ---------- loading and validation ----------

def load_library(directory):
    path = os.path.join(directory, "library.json")
    if not os.path.exists(path):
        raise SystemExit(f"No library.json in {directory}")
    with open(path, encoding="utf-8") as handle:
        try:
            return json.load(handle)
        except ValueError as error:
            raise SystemExit(f"library.json is not valid JSON: {error}")


def token_variables(library):
    names = set()
    for group, tokens in library.get("tokens", {}).items():
        for name in tokens:
            names.add(f"--{group}-{name}")
    return names


def css_defined_variables(text):
    return set(re.findall(r"(--[\w\-]+)\s*:", text or ""))


def css_used_variables(text):
    return set(re.findall(r"var\(\s*(--[\w\-]+)", text or ""))


def all_items(component):
    for axis in component.get("variants", []):
        for item in axis.get("items", []):
            yield axis, item


def stylesheet_text(library, directory):
    parts = [library.get("head", "")]
    for name in library.get("stylesheets", []):
        path = os.path.join(directory, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as handle:
                parts.append(handle.read())
    return "\n".join(parts)


def validate(library, directory):
    errors, warnings = [], []
    for name in library.get("stylesheets", []):
        if not os.path.exists(os.path.join(directory, name)):
            errors.append(f"stylesheet '{name}' not found in the library folder")
    for field in ("name", "components", "tokens"):
        if field not in library:
            errors.append(f"library.json needs a top-level '{field}'")
    for item in (library.get("source") or {}).get("items", []):
        if re.match(r"^(/|~|[A-Za-z]:[\\/]|file:)", str(item)):
            warnings.append(f"source item '{item}' is an absolute path on this machine; LIBRARY.md prints it as is. "
                            "Use a path relative to the repo or library folder, or a URL")
    for group, tokens in library.get("tokens", {}).items():
        for name, token in tokens.items():
            if not isinstance(token, dict) or not ({"value", "light", "dark"} & set(token)):
                errors.append(f"token {group}.{name} needs 'value' or 'light'/'dark'")
            elif token.get("evidence") and token["evidence"] not in EVIDENCE:
                errors.append(f"token {group}.{name}: evidence '{token['evidence']}' is not one of {sorted(EVIDENCE)}")
            elif not token.get("evidence"):
                warnings.append(f"token {group}.{name} has no evidence label")
    if "bg" not in library.get("tokens", {}).get("color", {}) and not library.get("canvas", {}).get("bg"):
        warnings.append("no color.bg token and no canvas.bg: canvas frames fall back to white")

    known = token_variables(library) | css_defined_variables(library.get("css")) | css_defined_variables(stylesheet_text(library, directory))
    seen_ids = set()
    for component in library.get("components", []):
        cid = component.get("id", "")
        label = cid or component.get("name", "?")
        if not ID_PATTERN.match(cid):
            errors.append(f"component '{label}': id must be lowercase-with-hyphens")
        if cid in seen_ids:
            errors.append(f"duplicate component id '{cid}'")
        seen_ids.add(cid)
        for field in ("name", "category", "purpose"):
            if not component.get(field):
                errors.append(f"component '{label}' needs '{field}'")
        items = list(all_items(component))
        if not items:
            errors.append(f"component '{label}' has no variant items to render")
        for entry in component.get("rules", []) + component.get("specs", []):
            evidence = entry.get("evidence")
            if evidence not in EVIDENCE:
                errors.append(f"component '{label}': evidence '{evidence}' is not one of {sorted(EVIDENCE)}")
        for axis, item in items:
            where = f"{label} › {axis.get('axis', '?')} › {item.get('label', '?')}"
            if not item.get("html"):
                errors.append(f"{where}: missing html")
            for variable in sorted(css_used_variables(item.get("html", "") + " " + item.get("bg", "")) - known):
                warnings.append(f"{where}: uses {variable}, which no token or css defines")
            for field in ("ref", "ref_dark"):
                ref = item.get(field)
                if ref and not ref.startswith(("http", "data:")) and not os.path.exists(os.path.join(directory, ref)):
                    errors.append(f"{where}: {field} '{ref}' not found")
    images = [(f"screen {screen.get('src')}", screen.get("src")) for screen in library.get("screens", [])]
    images += [(f"{component.get('id')} figure", figure.get("src")) for component in library.get("components", []) for figure in component.get("figures", [])]
    for where, path in images:
        if not path:
            errors.append(f"{where}: missing src")
        elif not path.startswith(("http", "data:")) and not os.path.exists(os.path.join(directory, path)):
            errors.append(f"{where}: file not found")
    for variable in sorted(css_used_variables(library.get("css")) - known):
        warnings.append(f"shared css uses {variable}, which no token defines")
    for index, finding in enumerate(library.get("findings", []), 1):
        where = f"finding {index} ('{finding.get('title', '?')}')"
        if not finding.get("title") or not finding.get("detail"):
            errors.append(f"{where} needs 'title' and 'detail'")
        if finding.get("severity", "note") not in SEVERITY:
            errors.append(f"{where}: severity must be one of {list(SEVERITY)}")
        if finding.get("evidence") not in EVIDENCE:
            errors.append(f"{where}: evidence '{finding.get('evidence')}' is not one of {sorted(EVIDENCE)}")
        for cid in finding.get("components", []):
            if cid not in seen_ids:
                errors.append(f"{where}: unknown component '{cid}'")
    canvas = library.get("canvas", {})
    for field in ("bg", "fg", "specimen_css"):
        for variable in sorted(css_used_variables(canvas.get(field)) - known):
            warnings.append(f"canvas.{field} uses {variable}, which no token defines")
    return errors, warnings


# ---------- tokens.css ----------

def token_value(token, mode):
    """Value for a theme; a token captured in one appearance only uses that value everywhere."""
    for key in (mode, "value", "light", "dark"):
        if key in token:
            return token[key]
    return None


def has_two_appearances(library):
    """True when some token has both a light and a dark value; otherwise the library is one theme."""
    return any("light" in token and "dark" in token
               for tokens in library.get("tokens", {}).values() for token in tokens.values())


def tokens_css(library):
    if not has_two_appearances(library):
        lines = [f"  --{group}-{name}: {token_value(token, 'light')};"
                 for group, tokens in library.get("tokens", {}).items() for name, token in tokens.items()]
        return ":root {\n" + "\n".join(lines) + "\n}\n"
    light, dark = [], []
    for group, tokens in library.get("tokens", {}).items():
        for name, token in tokens.items():
            variable = f"--{group}-{name}"
            light.append(f"  {variable}: {token_value(token, 'light')};")
            if "dark" in token:
                dark.append(f"  {variable}: {token['dark']};")
    css = ":root, [data-theme=\"light\"] {\n" + "\n".join(light) + "\n}\n"
    if dark:
        css += "[data-theme=\"dark\"] {\n" + "\n".join(dark) + "\n}\n"
    return css


# Tailwind v4 theme namespaces: a token in one of these groups becomes utilities (bg-*, text-*, rounded-*).
TAILWIND_NAMESPACES = {"color", "font", "text", "font-weight", "tracking", "leading", "breakpoint", "container", "spacing",
                       "radius", "shadow", "inset-shadow", "drop-shadow", "blur", "perspective", "aspect", "ease", "animate"}
PLAIN_LENGTH = re.compile(r"^-?[\d.]+(px|rem|em|%)?$|^(calc|clamp|min|max)\(")


def in_tailwind_theme(group, token):
    if group not in TAILWIND_NAMESPACES:
        return False
    # Tailwind's --text-* is a font size; a full font shorthand would compile to an invalid font-size.
    return group != "text" or bool(PLAIN_LENGTH.match(str(token_value(token, "light")).strip()))


def tokens_tailwind(library):
    theme, other, dark = [], [], []
    for group, tokens in library.get("tokens", {}).items():
        for name, token in tokens.items():
            line = f"  --{group}-{name}: {token_value(token, 'light')};"
            (theme if in_tailwind_theme(group, token) else other).append(line)
            if "dark" in token and has_two_appearances(library):
                dark.append(f"  --{group}-{name}: {token['dark']};")
    css = f"/* {library['name']} tokens for Tailwind v4. Import after tailwindcss: @import \"./tokens.tailwind.css\"; */\n"
    css += "@theme {\n" + "\n".join(theme) + "\n}\n"
    if other:
        css += "/* Not a Tailwind namespace: use as var(--name). */\n:root {\n" + "\n".join(other) + "\n}\n"
    if dark:
        css += "[data-theme=\"dark\"], .dark {\n" + "\n".join(dark) + "\n}\n"
    return css


TOKEN_TYPES = {"color": "color", "font": "fontFamily", "radius": "dimension", "space": "dimension", "spacing": "dimension",
               "size": "dimension", "shadow": "shadow", "duration": "duration", "font-weight": "fontWeight", "ease": "cubicBezier"}


def tokens_json(library):
    output = {}
    for group, tokens in library.get("tokens", {}).items():
        for name, token in tokens.items():
            entry = {"$value": token_value(token, "light")}
            if group in TOKEN_TYPES:
                entry["$type"] = TOKEN_TYPES[group]
            if token.get("use"):
                entry["$description"] = token["use"]
            extensions = {key: token[key] for key in ("evidence", "source") if token.get(key)}
            if "dark" in token:
                extensions["dark"] = token["dark"]
            extensions["css"] = f"var(--{group}-{name})"
            entry["$extensions"] = {"ui-atlas": extensions}
            output.setdefault(group, {})[name] = entry
    return json.dumps(output, indent=2) + "\n"


COLOR_LITERAL = re.compile(r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b|rgba?\([^)]*\)")


def parse_color(value):
    """(r, g, b, alpha) with r, g, b in 0..255, from #rgb, #rrggbb, #rrggbbaa, rgb() or rgba(); None otherwise."""
    text = str(value).strip()
    match = re.fullmatch(r"#([0-9a-fA-F]{3,8})", text)
    if match:
        digits = match.group(1)
        if len(digits) in (3, 4):
            digits = "".join(c * 2 for c in digits)
        if len(digits) not in (6, 8):
            return None
        alpha = int(digits[6:8], 16) / 255 if len(digits) == 8 else 1.0
        return tuple(int(digits[i:i + 2], 16) for i in (0, 2, 4)) + (round(alpha, 3),)
    match = re.fullmatch(r"rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)(?:\s*[,/]\s*([\d.]+%?))?\s*\)", text)
    if not match:
        return None
    alpha = match.group(4) or "1"
    alpha = float(alpha[:-1]) / 100 if alpha.endswith("%") else float(alpha)
    return tuple(round(float(match.group(i))) for i in (1, 2, 3)) + (round(alpha, 3),)


def hex_to_lab(value):
    color = parse_color(value)
    if not color:
        return None
    channels = [channel / 255 for channel in color[:3]]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    x = (0.4124 * linear[0] + 0.3576 * linear[1] + 0.1805 * linear[2]) / 0.95047
    y = 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
    z = (0.0193 * linear[0] + 0.1192 * linear[1] + 0.9505 * linear[2]) / 1.08883
    f = lambda t: t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


def raw_colors(library, limit=8):
    """Color literals written into specimen styles or shared css instead of a token.

    Only inline style="" values, <style> blocks, SVG fill/stroke and the shared css are read: class names are the
    product's own (a Tailwind `bg-[#111]` in a repo specimen is what the code really says), and href="#…" is a link."""
    by_value = {}
    for name, token in library.get("tokens", {}).get("color", {}).items():
        for mode in ("value", "light", "dark"):
            color = parse_color(token.get(mode, "")) if mode in token else None
            if color:
                by_value.setdefault(color, f"color.{name}")
    styled = re.compile(r"style\s*=\s*(?:\"([^\"]*)\"|'([^']*)')|<style[^>]*>(.*?)</style>|(?:fill|stroke|stop-color)\s*=\s*\"([^\"]*)\"", re.S)

    def literals(text):
        found = []
        for match in styled.finditer(text or ""):
            chunk = next(group for group in match.groups() if group is not None)
            found += [literal for literal in COLOR_LITERAL.findall(re.sub(r"var\([^)]*\)", "", chunk))]
        return found

    places = [("shared css", COLOR_LITERAL.findall(re.sub(r"var\([^)]*\)", "", library.get("css") or "")))]
    for component in library.get("components", []):
        values = []
        for _, item in all_items(component):
            values += literals(item.get("html"))
        places.append((component.get("id", "?"), values))
    lines = []
    for where, values in places:
        unique = list(dict.fromkeys(values))
        if not unique:
            continue
        described = []
        for literal in unique[:4]:
            token = by_value.get(parse_color(literal))
            described.append(f"{literal} (= {token})" if token else literal)
        more = f" and {len(unique) - 4} more" if len(unique) > 4 else ""
        lines.append(f"{where} writes raw colors {', '.join(described)}{more}: use var(--…) so the theme switch and the docs follow")
    if len(lines) > limit:
        lines = lines[:limit] + [f"{len(lines) - limit} more places with raw colors"]
    return lines


def near_duplicate_colors(library, threshold=1.2, limit=6):
    """Color tokens that are different values but practically the same color (CIE76 distance under threshold).
    Exact duplicates are left out: those are usually deliberate aliases."""
    colors = list(library.get("tokens", {}).get("color", {}).items())
    modes = ("light", "dark") if any("dark" in token for _, token in colors) else ("light",)
    pairs = {}
    for mode in modes:
        labs = [(name, token_value(token, mode), hex_to_lab(token_value(token, mode))) for name, token in colors]
        labs = [entry for entry in labs if entry[2]]
        for index, (name_a, hex_a, lab_a) in enumerate(labs):
            for name_b, hex_b, lab_b in labs[index + 1:]:
                if abs(parse_color(hex_a)[3] - parse_color(hex_b)[3]) > 0.02:
                    continue  # translucent and opaque colors only look alike over one background
                distance = sum((p - q) ** 2 for p, q in zip(lab_a, lab_b)) ** 0.5
                key = tuple(sorted((name_a, name_b)))
                if 0 < distance < threshold and key not in pairs:
                    where = f" in {mode}" if len(modes) > 1 else ""
                    pairs[key] = (distance, f"color.{name_a} {hex_a} and color.{name_b} {hex_b} are nearly the same color{where} (ΔE {distance:.1f}); check whether that is intended")
    ranked = [text for _, text in sorted(pairs.values())]
    if len(ranked) > limit:
        ranked = ranked[:limit] + [f"{len(ranked) - limit} more near-identical color pairs"]
    return ranked


# ---------- markdown ----------

def md_cell(text):
    return str(text if text is not None else "").replace("|", "\\|").replace("\n", " ")


def evidence_tag(entry):
    evidence = entry.get("evidence", "")
    source = entry.get("source") or entry.get("ref")
    tag = evidence.capitalize()
    return f"{tag} — {source}" if source else tag


def token_display(token):
    if "light" in token or "dark" in token:
        return f"`{token.get('light', token.get('value', ''))}` / `{token.get('dark', '—')}`"
    return f"`{token['value']}`"


DEFAULT_USAGE = [
    "Use the tokens in `tokens.css` (`var(--group-name)`) instead of raw values; a hard-coded hex that matches a token is a bug.",
    "Before building a component, open its doc in `components/` and start from the HTML of the closest variant.",
    "Keep the rules: they are what makes a rebuild look like this product rather than a generic one.",
    "Values are labeled by evidence. Measured and Code are exact; Observed and Inferred are best readings and can be adjusted.",
    "Open `index.html` to browse every component, variant and state with its specs.",
]
REPO_USAGE = [
    "Build with the repo's own components (each doc names its source file and shows a usage line) and its utility classes or tokens; the HTML here is the visual reference for what they render.",
    "When a component doesn't exist yet, start from the closest variant's HTML and keep its classes and tokens.",
    "Keep the rules: they are what makes new screens look like the rest of the product.",
    "Values are labeled by evidence. Code and Measured are exact; Observed and Inferred are best readings and can be adjusted.",
    "Open `index.html` to browse every component, variant and state with its specs.",
]


def file_map(library):
    entries = ["`LIBRARY.md`: this file.",
               "`components/<id>.md`: one spec per component, with the HTML of every variant.",
               "`tokens.css`: every token as a CSS variable" + (", light and dark." if any("dark" in token for tokens in library.get("tokens", {}).values() for token in tokens.values()) else "."),
               "`tokens.tailwind.css`: the same tokens as a Tailwind v4 `@theme`.",
               "`tokens.json`: the same tokens as JSON, with what each is for and its evidence."]
    if library.get("css"):
        entries.append("`styles.css`: the class rules the component HTML uses; load it after `tokens.css`. Each component doc repeats the rules it needs.")
    entries += [f"`{name}`: compiled CSS the specimens use; load it with `tokens.css` to render the HTML exactly." for name in library.get("stylesheets", [])]
    entries += ["`library.json`: the source of all of the above; edit it and rebuild rather than editing generated files.",
                "`index.html`: the same library as a site for people, with live specimens."]
    return entries


def usage_steps(library):
    if library.get("usage"):
        return library["usage"]
    return REPO_USAGE if library.get("source", {}).get("kind") == "repo" else DEFAULT_USAGE


def library_markdown(library):
    lines = [f"# {library['name']} — UI library", ""]
    if library.get("summary"):
        lines += [library["summary"], ""]
    source = library.get("source", {})
    if source:
        lines += [f"Source: {source.get('kind', '?')} — {', '.join(source.get('items', [])[:6])}"
                  + (f" (+{len(source['items']) - 6} more)" if len(source.get('items', [])) > 6 else "")
                  + (f". Captured {source['captured']}." if source.get("captured") else "."), ""]
    lines += ["## How to use this library", "",
              "This file is the entry point for an AI building UI in this style. Read it whole, then open only the component docs you need.", ""]
    lines += [f"{index}. {step}" for index, step in enumerate(usage_steps(library), 1)] + [""]
    lines += ["Files in this folder:", ""] + [f"- {entry}" for entry in file_map(library)] + [""]
    if library.get("principles"):
        lines += ["## Principles", ""] + [f"- {principle}" for principle in library["principles"]] + [""]
    if library.get("findings"):
        lines += ["## Findings in the source", "",
                  "Problems found while extracting. The specimens reproduce the source as it is; in new work, avoid these unless asked to match the source exactly.", ""]
        for finding in library["findings"]:
            where = f" ({', '.join(finding['components'])})" if finding.get("components") else ""
            lines.append(f"- **{finding['title']}**{where} — {finding['detail']} *({finding.get('severity', 'note')}; {evidence_tag(finding)})*")
        lines.append("")
    themed = any("dark" in token for tokens in library.get("tokens", {}).values() for token in tokens.values() if isinstance(token, dict))
    all_tokens = [(group, name, token) for group, tokens in library.get("tokens", {}).items() for name, token in tokens.items()]
    shared = single_evidence([token.get("evidence", "").capitalize() for _, _, token in all_tokens])
    value_header = "Value (light / dark)" if themed else "Value"
    lines += ["## Tokens", ""]
    if shared:
        lines += [f"Every token value here is {shared.lower()}.", "", f"| Token | {value_header} | Used for |", "| --- | --- | --- |"]
        lines += [f"| `--{group}-{name}` | {token_display(token)} | {md_cell(token.get('use', ''))} |" for group, name, token in all_tokens]
    else:
        lines += [f"| Token | {value_header} | Used for | Evidence |", "| --- | --- | --- | --- |"]
        lines += [f"| `--{group}-{name}` | {token_display(token)} | {md_cell(token.get('use', ''))} | {md_cell(token.get('evidence', '').capitalize())} |" for group, name, token in all_tokens]
    lines += ["", "## Components", "", "| Component | Category | Use it for | Variants | Spec |", "| --- | --- | --- | --- | --- |"]
    for component in library.get("components", []):
        axes = "; ".join(f"{axis.get('axis')}: {', '.join(item.get('label', '') for item in axis.get('items', []))}" for axis in component.get("variants", []))
        lines.append(f"| {md_cell(component['name'])} | {md_cell(component['category'])} | {md_cell(component.get('when_to_use') or component['purpose'])} | {md_cell(axes)} | [{component['id']}.md](components/{component['id']}.md) |")
    if library.get("gaps"):
        lines += ["", "## Not captured", ""] + [f"- {gap}" for gap in library["gaps"]]
    return "\n".join(lines) + "\n"


def html_intro(library):
    styles = ["the library tokens (`tokens.css`)"]
    styles += [f"`{name}`" for name in library.get("stylesheets", [])]
    if library.get("css"):
        styles.append("`styles.css` (the rules this component uses are under CSS above)")
    joined = styles[0] if len(styles) == 1 else ", ".join(styles[:-1]) + " and " + styles[-1]
    return f"Rebuilt with {joined}. Every variant is also shown live in `index.html`."


def component_html_section(component):
    lines = []
    for axis in component.get("variants", []):
        for item in axis.get("items", []):
            note = f" — {item['note']}" if item.get("note") else ""
            lines += [f"### {axis.get('axis')}: {item.get('label')}{note}", "", "```html", item["html"].strip(), "```", ""]
    return lines


HTML_PLACEHOLDER = "<!--__VARIANT_HTML__-->"
CLASS_ATTRIBUTE = re.compile(r"""class\s*=\s*(?:"([^"]*)"|'([^']*)')""")
CLASS_SELECTOR = re.compile(r"\.(-?[_a-zA-Z][\w-]*)")


def single_evidence(tags):
    """The one evidence label every row shares, or None when they differ or any is missing."""
    unique = set(tags)
    return unique.pop() if len(unique) == 1 and "" not in unique else None


def css_rules(css):
    """Top-level (prelude, body, whole_rule) triples; at-rule blocks such as @media stay whole."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    rules, cursor = [], 0
    while True:
        brace = css.find("{", cursor)
        if brace < 0:
            return rules
        prelude = css[cursor:brace]
        prelude = prelude[prelude.rfind(";") + 1:].strip()  # drop @import-style statements before it
        end = block_end(css, brace)
        rules.append((prelude, css[brace + 1:end - 1], f"{prelude} {{{css[brace + 1:end - 1].strip()}}}"))
        cursor = end


def component_css(component, css):
    """The rules of the shared css whose selectors only use classes this component's HTML has."""
    used = set()
    for _, item in all_items(component):
        for match in CLASS_ATTRIBUTE.finditer(item.get("html", "")):
            used.update((match.group(1) or match.group(2) or "").split())
    if not used or not css:
        return ""

    def wanted(prelude):
        for selector in prelude.split(","):
            classes = set(CLASS_SELECTOR.findall(selector))
            if classes and classes <= used:
                return True
        return False

    def pick(text):
        kept = []
        for prelude, body, whole in css_rules(text):
            if prelude.startswith(("@media", "@supports", "@container", "@layer")):
                inner = pick(body)
                if inner:
                    kept.append(f"{prelude} {{\n" + "\n".join("  " + line for line in inner.splitlines()) + "\n}")
            elif not prelude.startswith("@") and wanted(prelude):
                kept.append(whole)
        return "\n".join(kept)

    return pick(css)


def component_markdown(component, library, html_placeholder=False):
    lines = [f"# {component['name']}", "", component["purpose"], ""]
    if component.get("when_to_use"):
        lines += [f"**Use it for:** {component['when_to_use']}", ""]
    if component.get("source_path"):
        lines += [f"**Source:** `{component['source_path']}`", ""]
    if component.get("anatomy"):
        lines += ["## Anatomy", ""] + [f"{index}. {part}" for index, part in enumerate(component["anatomy"], 1)] + [""]
    lines += ["## Variants", "", "| Axis | Options |", "| --- | --- |"]
    for axis in component.get("variants", []):
        lines.append(f"| {md_cell(axis.get('axis'))} | {md_cell(', '.join(item.get('label', '') for item in axis.get('items', [])))} |")
    lines.append("")
    if component.get("rules"):
        lines += ["## Best practices", ""]
        lines += [f"**{rule['text']}** *({evidence_tag(rule)})*" + "\n" for rule in component["rules"]]
    if component.get("specs"):
        shared = single_evidence([evidence_tag(spec) for spec in component["specs"]])
        if shared:
            lines += ["## Specifications", "", f"All {shared.lower()}.", "", "| Property | Value |", "| --- | --- |"]
            lines += [f"| {md_cell(spec['property'])} | {md_cell(spec['value'])} |" for spec in component["specs"]]
        else:
            lines += ["## Specifications", "", "| Property | Value | Evidence |", "| --- | --- | --- |"]
            lines += [f"| {md_cell(spec['property'])} | {md_cell(spec['value'])} | {md_cell(evidence_tag(spec))} |" for spec in component["specs"]]
        lines.append("")
    if component.get("code"):
        lines += ["## Usage in code", "", "```" + component.get("code_lang", "tsx"), component["code"].strip(), "```", ""]
    own_css = component_css(component, library.get("css") or "")
    if own_css:
        lines += ["## CSS", "", "The class rules this component's HTML uses (from `styles.css`), written in tokens from `tokens.css`.", "", "```css", own_css, "```", ""]
    lines += ["## HTML", "", html_intro(library), ""]
    lines += [HTML_PLACEHOLDER, ""] if html_placeholder else component_html_section(component)
    related = component.get("related", [])
    if related:
        lines += ["## Related", "", " · ".join(f"[{rid}]({rid}.md)" for rid in related), ""]
    return "\n".join(lines)


# ---------- canvas ----------

def image_size_points(path, scale):
    try:
        from PIL import Image
        with Image.open(path) as image:
            return round(image.width / scale, 1), round(image.height / scale, 1)
    except Exception:
        return None


def data_uri(path):
    """Embed an image, re-encoding opaque crops as JPEG when that is smaller (screenshots usually are)."""
    with open(path, "rb") as handle:
        original = handle.read()
    mime = mimetypes.guess_type(path)[0] or "image/png"
    try:
        import io
        from PIL import Image
        with Image.open(io.BytesIO(original)) as image:
            if image.mode in ("RGBA", "LA", "P") and "A" in image.getbands():
                raise ValueError("keep transparency")
            buffer = io.BytesIO()
            image.convert("RGB").save(buffer, "JPEG", quality=82, optimize=True)
            if buffer.tell() < len(original):
                original, mime = buffer.getvalue(), "image/jpeg"
    except Exception:
        pass
    return f"data:{mime};base64," + base64.b64encode(original).decode()


def resolve_image(path, directory, scale, inline_images, assets):
    """Returns (src for the page, size in points or None). Inlined images are stored once in assets."""
    if not path or path.startswith(("http", "data:")):
        return path, None
    local = os.path.join(directory, path)
    size = image_size_points(local, scale)
    if inline_images:
        if path not in assets:
            assets[path] = data_uri(local)
        return "asset:" + path, size
    return path, size


def page_payload(library, directory, inline_images):
    scale = float(library.get("source", {}).get("scale", 1) or 1)
    payload = json.loads(json.dumps(library))
    payload.pop("head", None)
    assets = {}
    for component in payload.get("components", []):
        for axis in component.get("variants", []):
            for item in axis.get("items", []):
                for field in ("ref", "ref_dark"):
                    if item.get(field):
                        item[field], size = resolve_image(item[field], directory, float(item.get("ref_scale", scale)), inline_images, assets)
                        if size:
                            item[field + "_size"] = size
        for figure in component.get("figures", []):
            figure["src"], figure["size"] = resolve_image(figure.get("src"), directory, 1, inline_images, assets)
        source_component = next(c for c in library["components"] if c["id"] == component["id"])
        component["_md"] = component_markdown(source_component, library, html_placeholder=True)
    for screen in payload.get("screens", []):
        screen["src"], screen["size"] = resolve_image(screen.get("src"), directory, 1, inline_images, assets)
    payload["_library_md"] = library_markdown(library)
    payload["_slug"] = os.path.basename(os.path.abspath(directory))
    payload["_token_formats"] = {"css": tokens_css(library), "tailwind": tokens_tailwind(library), "json": tokens_json(library)}
    if assets:
        payload["_assets"] = assets
    return payload


def script_safe_json(value):
    return json.dumps(value).replace("</", "<\\/").replace("<!--", "\\u003c!--")


def frame_variables(library):
    canvas = library.get("canvas", {})
    variables = ""
    if canvas.get("bg"):
        variables += f"--cv-frame-bg:{canvas['bg']};"
    if canvas.get("fg"):
        variables += f"--cv-frame-fg:{canvas['fg']};"
    return (":root{" + variables + "}") if variables else ""


def specimen_css(library, directory):
    """Everything specimens are styled by: compiled stylesheets, the library css, then the base text style."""
    stylesheets = stylesheet_text({"stylesheets": library.get("stylesheets", [])}, directory)
    base = ".cv-stage{" + library["canvas"]["specimen_css"] + "}" if library.get("canvas", {}).get("specimen_css") else ""
    return stylesheets + "\n" + library.get("css", "") + "\n" + base


def isolates_specimens(library):
    """Specimens render in shadow roots unless styles must reach them from the document (the Tailwind browser build)."""
    return library.get("isolate", True) is not False and "tailwindcss/browser" not in library.get("head", "")


# ---------- shadow-root CSS ----------
# Browsers ignore @font-face and @property inside a shadow root, and :root, html and body match nothing there.

def skip_comment_or_string(css, index):
    """Returns the index after a comment or string starting at index, or None."""
    if css.startswith("/*", index):
        end = css.find("*/", index + 2)
        return len(css) if end < 0 else end + 2
    if css[index] in "\"'":
        quote, cursor = css[index], index + 1
        while cursor < len(css) and css[cursor] != quote:
            cursor += 2 if css[cursor] == "\\" else 1
        return cursor + 1
    return None


def block_end(css, open_brace):
    depth, cursor = 0, open_brace
    while cursor < len(css):
        skipped = skip_comment_or_string(css, cursor)
        if skipped is not None:
            cursor = skipped
            continue
        if css[cursor] == "{":
            depth += 1
        elif css[cursor] == "}":
            depth -= 1
            if depth == 0:
                return cursor + 1
        cursor += 1
    return len(css)


def split_document_rules(css):
    """Moves @font-face and @property blocks out of css. Returns (document_css, remaining_css)."""
    document_rules, remaining, cursor = [], [], 0
    for match in re.finditer(r"@(?:font-face|property)\b", css):
        if match.start() < cursor:
            continue
        open_brace = css.find("{", match.end())
        if open_brace < 0:
            break
        end = block_end(css, open_brace)
        remaining.append(css[cursor:match.start()])
        document_rules.append(css[match.start():end])
        cursor = end
    remaining.append(css[cursor:])
    return "\n".join(document_rules), "".join(remaining)


ROOT_WITH_QUALIFIER = re.compile(r"(?<![\w\-.#\[:])(?:html|body|:root)((?:\.[\w-]+|\[[^\]]*\]|:not\([^)]*\))+)")
ROOT_ELEMENT = re.compile(r"(?<![\w\-.#\[:])(?:html|body|:root)(?![\w-])")


def selector_for_shadow(selector):
    selector = ROOT_WITH_QUALIFIER.sub(r":host(\1)", selector)
    selector = ROOT_ELEMENT.sub(":host", selector)
    selector = re.sub(r":host\s*>?\s*(:host\([^)]*\))", r"\1", selector)
    return re.sub(r"(:host(?:\([^)]*\))?)\s*>?\s*:host(?![\w(-])", r"\1", selector)


def css_for_shadow(css):
    """Rewrites :root, html and body in selectors to :host; declarations and at-rule preludes are left alone."""
    output, cursor, prelude_start = [], 0, 0
    while cursor < len(css):
        skipped = skip_comment_or_string(css, cursor)
        if skipped is not None:
            cursor = skipped
            continue
        character = css[cursor]
        if character in ";}":
            output.append(css[prelude_start:cursor + 1])
            prelude_start = cursor + 1
        elif character == "{":
            prelude = css[prelude_start:cursor]
            if not prelude.lstrip().startswith("@"):
                prelude = selector_for_shadow(prelude)
            output.append(prelude + "{")
            prelude_start = cursor + 1
        cursor += 1
    output.append(css[prelude_start:])
    return "".join(output)


def page_css(library, directory):
    """Returns (css for the document, css for specimen shadow roots or None when specimens share the document)."""
    css = specimen_css(library, directory)
    if not isolates_specimens(library):
        return css.replace("</style", "<\\/style") + "\n" + frame_variables(library), None
    document_rules, shadow_rules = split_document_rules(css)
    return (document_rules.replace("</style", "<\\/style") + "\n" + frame_variables(library)), css_for_shadow(shadow_rules)


def render_page(template_name, library, directory, inline_images):
    with open(os.path.join(SKILL_DIR, "assets", template_name), encoding="utf-8") as handle:
        template = handle.read()
    payload = page_payload(library, directory, inline_images)
    if template_name == "library-template.html":
        document_css, shadow_css = page_css(library, directory)
        if shadow_css is not None:
            payload["_specimen_css"] = shadow_css
    else:
        document_css = specimen_css(library, directory).replace("</style", "<\\/style") + "\n" + frame_variables(library)
    replacements = {
        "__TITLE__": html.escape(library["name"]),
        "/*__TOKENS_CSS__*/": tokens_css(library),
        "/*__LIBRARY_CSS__*/": document_css,
        "<!--__HEAD__-->": library.get("head", ""),
        "__LIBRARY_JSON__": script_safe_json(payload),
    }
    for marker, value in replacements.items():
        template = template.replace(marker, value)
    return template


# ---------- main ----------

def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def report_size(path):
    size_kb = os.path.getsize(path) / 1024
    note = ""
    if size_kb > 480:
        note = "  (some in-app preview panes refuse local files over ~512 KB: open it in a desktop browser or serve the folder over http)"
    return f"{os.path.basename(path)} {size_kb:.0f} KB{note}"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("directory")
    parser.add_argument("--inline-images", action="store_true")
    parser.add_argument("--canvas", action="store_true", help="also write canvas.html, a pan-and-zoom board of every specimen")
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    directory = os.path.abspath(options.directory)
    library = load_library(directory)

    errors, warnings = validate(library, directory)
    for warning in warnings:
        print(f"warning: {warning}")
    for suggestion in near_duplicate_colors(library):
        print(f"possible finding: {suggestion}")
    for line in raw_colors(library):
        print(f"raw color: {line}")
    for error in errors:
        print(f"error: {error}")
    if errors:
        print(f"{len(errors)} error(s); nothing written.")
        sys.exit(1)
    if options.check:
        print(f"OK: {len(library['components'])} components, {len(warnings)} warning(s).")
        return

    write(os.path.join(directory, "tokens.css"), tokens_css(library))
    write(os.path.join(directory, "tokens.tailwind.css"), tokens_tailwind(library))
    write(os.path.join(directory, "tokens.json"), tokens_json(library))
    if library.get("css"):
        write(os.path.join(directory, "styles.css"), "/* Class rules for the component HTML. Load after tokens.css. Generated from library.json › css. */\n" + library["css"].strip() + "\n")
    write(os.path.join(directory, "LIBRARY.md"), library_markdown(library))
    for component in library["components"]:
        write(os.path.join(directory, "components", f"{component['id']}.md"), component_markdown(component, library))
    outputs = [os.path.join(directory, "index.html")]
    write(outputs[0], render_page("library-template.html", library, directory, options.inline_images))
    if options.canvas:
        outputs.append(os.path.join(directory, "canvas.html"))
        write(outputs[1], render_page("canvas-template.html", library, directory, options.inline_images))
    item_count = sum(1 for component in library["components"] for _ in all_items(component))
    print(f"Built {len(library['components'])} components, {item_count} variants, {len(warnings)} warning(s) -> {directory}")
    for path in outputs:
        print("  " + report_size(path))


if __name__ == "__main__":
    main()
