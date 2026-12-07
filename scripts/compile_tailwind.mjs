#!/usr/bin/env node
// Compile exactly the Tailwind v4 classes your specimens use, with the repo's own Tailwind and theme.
// Offline and version-exact; reads the repo, never writes to it.
//
//   node compile_tailwind.mjs <repo>/src/app/globals.css <library-dir>
//
// Writes <library-dir>/tailwind.css and adds "tailwind.css" to library.json › stylesheets,
// which build.py inlines into canvas.html. Re-run after changing specimen HTML, then rebuild.
// Needs the repo's node_modules (it uses @tailwindcss/node from there). Tailwind v3 repos:
// run the repo's `npx tailwindcss -i <css> --content <file-with-specimen-html>` instead.
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const [cssPath, libraryDir] = process.argv.slice(2);
if (!cssPath || !libraryDir) {
  console.error("usage: node compile_tailwind.mjs <repo-entry.css> <library-dir>");
  process.exit(2);
}

function findTailwindNode(startDirectory) {
  let directory = path.resolve(startDirectory);
  while (true) {
    const candidate = path.join(directory, "node_modules", "@tailwindcss", "node", "dist", "index.mjs");
    if (fs.existsSync(candidate)) return candidate;
    // pnpm keeps unhoisted packages in node_modules/.pnpm/<name>@<version>/node_modules/<name>
    const store = path.join(directory, "node_modules", ".pnpm");
    if (fs.existsSync(store)) {
      const versions = fs.readdirSync(store).filter((name) => name.startsWith("@tailwindcss+node@")).sort().reverse();
      for (const version of versions) {
        const pnpmCandidate = path.join(store, version, "node_modules", "@tailwindcss", "node", "dist", "index.mjs");
        if (fs.existsSync(pnpmCandidate)) return pnpmCandidate;
      }
    }
    const parent = path.dirname(directory);
    if (parent === directory) return null;
    directory = parent;
  }
}

function classCandidates(text) {
  const names = new Set();
  for (const match of text.matchAll(/class(?:Name)?\s*=\s*(?:"([^"]*)"|'([^']*)')/g)) {
    for (const name of (match[1] ?? match[2]).split(/\s+/)) if (name) names.add(name);
  }
  return names;
}

const libraryPath = path.join(libraryDir, "library.json");
const library = JSON.parse(fs.readFileSync(libraryPath, "utf8"));
const candidates = new Set();
for (const component of library.components ?? [])
  for (const axis of component.variants ?? [])
    for (const item of axis.items ?? []) for (const name of classCandidates(item.html ?? "")) candidates.add(name);

const modulePath = findTailwindNode(path.dirname(cssPath));
if (!modulePath) {
  console.error(`No node_modules/@tailwindcss/node above ${cssPath}. Install the repo's dependencies, or use the Tailwind CDN route.`);
  process.exit(1);
}
const { compile, optimize } = await import(pathToFileURL(modulePath).href);
const base = path.dirname(path.resolve(cssPath));
const compiler = await compile(fs.readFileSync(cssPath, "utf8"), { base, onDependency() {} });
const { code } = optimize(compiler.build([...candidates]), { minify: true });

const versionMatch = modulePath.match(/@tailwindcss\+node@([^/]+)/) || [];
let version = versionMatch[1] || "";
try { version = version || JSON.parse(fs.readFileSync(path.join(path.dirname(modulePath), "..", "package.json"), "utf8")).version; } catch {}
// No absolute paths in the header: the library may be shared.
const header = `/* ${path.basename(cssPath)} compiled with @tailwindcss/node ${version} for ${candidates.size} specimen classes. Regenerate with compile_tailwind.mjs after editing specimen HTML. */\n`;
fs.writeFileSync(path.join(libraryDir, "tailwind.css"), header + code);
library.stylesheets = Array.from(new Set([...(library.stylesheets ?? []), "tailwind.css"]));
fs.writeFileSync(libraryPath, JSON.stringify(library, null, 1));
console.log(`${candidates.size} class candidates -> ${code.length} bytes -> ${path.join(libraryDir, "tailwind.css")}`);
