#!/usr/bin/env python3
"""Inventory the UI components and design tokens of a frontend repo.

  scan_repo.py <repo> [--out inventory.json]

Finds React/Vue/Svelte component files, their exported names, variant axes
(class-variance-authority / tailwind-variants `variants: {...}` blocks and string-union
props), boolean state props, Storybook stories, how often each component is imported,
and CSS custom properties from :root / .dark / @theme blocks. The result is a starting
inventory: read the component source before trusting any axis it reports.
"""
import argparse
import json
import os
import re
from collections import defaultdict

SKIP_DIRS = {"node_modules", ".git", ".next", "dist", "build", "out", ".turbo", ".vercel", "coverage", ".svelte-kit", ".nuxt", "vendor"}
COMPONENT_EXTENSIONS = (".tsx", ".jsx", ".vue", ".svelte")
SOURCE_EXTENSIONS = COMPONENT_EXTENSIONS + (".ts", ".js", ".mdx")
STATE_PROPS = ["disabled", "loading", "selected", "active", "checked", "open", "invalid", "error", "readOnly", "pressed", "busy", "isLoading", "isDisabled"]

EXPORT_PATTERNS = [
    re.compile(r"export\s+(?:default\s+)?(?:async\s+)?function\s+([A-Z]\w*)"),
    re.compile(r"export\s+const\s+([A-Z]\w*)\s*[:=]"),
    re.compile(r"export\s+(?:default\s+)?class\s+([A-Z]\w*)"),
    re.compile(r"export\s*\{([^}]*)\}"),
]
UNION_PROP = re.compile(r"(\w+)\??\s*:\s*((?:['\"][\w\- ]+['\"]\s*\|\s*)+['\"][\w\- ]+['\"])")
VARIANT_CALL = re.compile(r"\b(cva|tv)\s*\(")


def walk_files(root, extensions):
    for directory, subdirs, files in os.walk(root):
        subdirs[:] = [name for name in subdirs if name not in SKIP_DIRS and not name.startswith(".")]
        for name in files:
            if name.endswith(extensions):
                yield os.path.join(directory, name)


def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="ignore") as handle:
            return handle.read()
    except OSError:
        return ""


def matching_brace(text, open_index):
    depth = 0
    for index in range(open_index, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return index
    return len(text) - 1


def top_level_keys(block):
    """Keys at depth 1 of an object literal body, e.g. `default: '...', outline: {...}`."""
    keys, depth, token_start, quote = [], 0, 0, None
    for index, char in enumerate(block):
        if quote:
            if char == quote and block[index - 1] != "\\":
                quote = None
            continue
        if char in "'\"`":
            quote = char
            continue
        if char in "{[(":
            depth += 1
        elif char in "}])":
            depth -= 1
        elif char == ":" and depth == 0:
            key = re.findall(r"['\"]?([\w\-]+)['\"]?\s*$", block[token_start:index])
            if key:
                keys.append(key[0])
        elif char == "," and depth == 0:
            token_start = index + 1
    return keys


def object_body(text, key):
    match = re.search(r"\b" + key + r"\s*:\s*\{", text)
    if not match:
        return None
    start = match.end() - 1
    return text[start + 1:matching_brace(text, start)]


def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    return re.sub(r"(^|[\s,{(\[])//[^\n]*", r"\1", text, flags=re.M)


def variant_axes(text):
    text = strip_comments(text)
    axes = {}
    for call in VARIANT_CALL.finditer(text):
        window = text[call.end():call.end() + 20000]
        variants = object_body(window, "variants")
        if variants is None:
            continue
        for axis in top_level_keys(variants):
            options = object_body(variants, re.escape(axis))
            if options is not None:
                axes.setdefault(axis, top_level_keys(options))
        defaults = object_body(window, "defaultVariants")
        if defaults:
            for pair in re.finditer(r"(\w+)\s*:\s*['\"]?([\w\-]+)", defaults):
                axes.setdefault("_defaults", {})[pair.group(1)] = pair.group(2)
    return axes


STYLE_MAP = re.compile(r"\b(?:const|let)\s+([A-Za-z_]\w*)\s*(?::[^=;]{1,200})?=\s*\{")
STYLE_ENTRY = re.compile(r"""(?:^|[,{\s])['"]?([\w-]+)['"]?\s*:\s*['"`]([^'"`]*)['"`]""")
UTILITY = re.compile(r"(?:^|\s)(?:[\w-]+:)?(?:bg|text|border|ring|shadow|rounded|fill|stroke|px|py|p|gap|h|w|font)-[\w\[\]/.#%-]+")


def style_maps(text):
    """Constant maps from a key to class strings (`const TONE = { info: "bg-blue-50 text-blue-700" }`).
    Many components pick their look from one of these instead of cva, so each map is a variant axis."""
    text = strip_comments(text)
    maps = {}
    for match in STYLE_MAP.finditer(text):
        start = match.end() - 1
        body = text[start + 1:matching_brace(text, start)]
        entries = [(key, value) for key, value in STYLE_ENTRY.findall(body) if UTILITY.search(value)]
        if len(entries) >= 2:
            maps[match.group(1)] = [key for key, _ in entries]
    return maps


def union_props(text):
    props = {}
    for match in UNION_PROP.finditer(text):
        name = match.group(1)
        if name in ("type", "as") and "variant" not in name:
            continue
        props[name] = re.findall(r"['\"]([\w\- ]+)['\"]", match.group(2))
    return props


def exported_names(text, path):
    names = []
    for pattern in EXPORT_PATTERNS[:3]:
        names += pattern.findall(text)
    for group in EXPORT_PATTERNS[3].findall(text):
        names += [part.split(" as ")[-1].strip() for part in group.split(",") if part.strip()[:1].isupper()]
    if path.endswith((".vue", ".svelte")):
        names.append(re.sub(r"\W", "", os.path.splitext(os.path.basename(path))[0].title()))
    return sorted(set(name for name in names if name and name[0].isupper()))


def local_parts(text, exports):
    """PascalCase components defined in the file but not exported by name (Dialog.Content style namespaces)."""
    defined = re.findall(r"(?:const|function)\s+([A-Z]\w*)\s*(?:[=(<:]|\s*=)", text)
    return sorted(set(defined) - set(exports))


def theme_warnings(tokens):
    warnings = []
    for selector, variables in tokens.items():
        if not selector.startswith("@theme"):
            continue
        numeric = sorted(name for name in variables if re.match(r"--spacing-\d+(\.\d+)?$", name))
        if numeric:
            warnings.append(
                f"{selector} defines {', '.join(numeric[:6])}{'…' if len(numeric) > 6 else ''}: in Tailwind v4 these override the "
                "default x4 spacing scale for those keys only (h-8, px-2, size-4 …), so utilities may render far smaller than intended. "
                "Check computed sizes before trusting specimens.")
    return warnings


def looks_like_component_file(path, text, names):
    if path.endswith((".vue", ".svelte")):
        return True
    if not names or ".stories." in path or ".test." in path or ".spec." in path:
        return False
    return "<" in text and ("return" in text or "=>" in text)


def css_tokens(root):
    blocks = defaultdict(dict)
    for path in walk_files(root, (".css", ".scss")):
        text = read_text(path)
        for selector_match in re.finditer(r"(:root|\.dark|\[data-theme=['\"]?\w+['\"]?\]|@theme(?:\s+inline)?)\s*\{", text):
            start = selector_match.end() - 1
            body = text[start + 1:matching_brace(text, start)]
            selector = selector_match.group(1)
            for name, value in re.findall(r"(--[\w\-]+)\s*:\s*([^;]+);", body):
                blocks[selector][name] = value.strip()
            relative = os.path.relpath(path, root)
            blocks[selector].setdefault("__files__", [])
            if relative not in blocks[selector]["__files__"]:
                blocks[selector]["__files__"].append(relative)
    return blocks


def import_counts(root, component_names):
    counts = defaultdict(int)
    pattern = re.compile(r"import\s+(?:type\s+)?([^;]+?)\s+from\s+['\"]([^'\"]+)['\"]")
    for path in walk_files(root, SOURCE_EXTENSIONS):
        for imported, _ in pattern.findall(read_text(path)):
            for name in re.findall(r"[A-Z]\w*", imported):
                if name in component_names:
                    counts[name] += 1
    return counts


def scan(root):
    components = []
    story_files = {os.path.basename(path).split(".stories.")[0] for path in walk_files(root, SOURCE_EXTENSIONS) if ".stories." in path}
    for path in walk_files(root, COMPONENT_EXTENSIONS):
        text = read_text(path)
        names = exported_names(text, path)
        if not looks_like_component_file(path, text, names):
            continue
        axes = variant_axes(text)
        defaults = axes.pop("_defaults", {})
        unions = {name: options for name, options in union_props(text).items() if name not in axes}
        stem = os.path.splitext(os.path.basename(path))[0]
        components.append({
            "path": os.path.relpath(path, root),
            "exports": names,
            "parts": local_parts(text, names),
            "variant_axes": axes,
            "default_variants": defaults,
            "union_props": unions,
            "style_maps": style_maps(text),
            "state_props": [prop for prop in STATE_PROPS if re.search(r"\b" + prop + r"\??\s*[:=,}]", text)],
            "has_story": stem in story_files,
            "lines": text.count("\n") + 1,
        })
    all_names = {name for component in components for name in component["exports"]}
    counts = import_counts(root, all_names)
    for component in components:
        component["imported_by"] = sum(counts[name] for name in component["exports"])
    components.sort(key=lambda component: (-component["imported_by"], component["path"]))
    return components


def frameworks(root):
    package = os.path.join(root, "package.json")
    if not os.path.exists(package):
        return {}
    try:
        manifest = json.loads(read_text(package))
    except ValueError:
        return {}
    dependencies = {**manifest.get("dependencies", {}), **manifest.get("devDependencies", {})}
    wanted = ["react", "next", "vue", "nuxt", "svelte", "@sveltejs/kit", "tailwindcss", "class-variance-authority",
              "tailwind-variants", "@radix-ui/react-slot", "@base-ui-components/react", "styled-components", "@emotion/react",
              "@storybook/react", "framer-motion", "motion", "lucide-react"]
    return {name: dependencies[name] for name in wanted if name in dependencies}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("repo")
    parser.add_argument("--out")
    options = parser.parse_args()
    root = os.path.abspath(options.repo)
    components = scan(root)
    tokens = css_tokens(root)
    inventory = {
        "repo": os.path.basename(root),
        "frameworks": frameworks(root),
        "component_count": len(components),
        "components": components,
        "css_tokens": tokens,
        "warnings": theme_warnings(tokens),
    }
    text = json.dumps(inventory, indent=2)
    if options.out:
        with open(options.out, "w", encoding="utf-8") as handle:
            handle.write(text)
        count = lambda field: sum(1 for component in components if component[field])
        token_total = sum(len([key for key in block if key != "__files__"]) for block in tokens.values())
        imported = sum(1 for component in components if component["imported_by"])
        print(f"{len(components)} component files: {count('variant_axes')} with cva/tv variants, {count('style_maps')} with class maps, "
              f"{count('union_props')} with string-union props, {imported} imported elsewhere; {token_total} CSS variables -> {options.out}")
        for warning in inventory["warnings"]:
            print(f"warning: {warning}")
    else:
        print(text)


if __name__ == "__main__":
    main()
