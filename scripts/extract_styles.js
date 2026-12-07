// Paste this file into a browser JavaScript tool on the page, then call one of:
//   uiExtract(["button", "input", "nav a", ".card"], 6)   computed styles for CSS selectors
//   uiExtractText(["Sign up", "Get started for free"])    find elements by their visible text
// Values are as rendered (measured). Rects are CSS px: `y` in page coordinates, `vy` in the viewport,
// so crops line up with a full-page capture (y) or a viewport capture (vy) taken at the same window size.
(function () {
  const PROPERTIES = ["color", "background-color", "background-image",
    "border-top-width", "border-right-width", "border-bottom-width", "border-left-width",
    "border-top-style", "border-top-color", "border-right-color", "border-bottom-color", "border-left-color",
    "border-radius", "outline", "padding-top", "padding-right", "padding-bottom", "padding-left",
    "font-family", "font-size", "font-weight", "font-variation-settings", "font-feature-settings",
    "line-height", "letter-spacing", "text-transform", "text-decoration-line", "box-shadow", "opacity", "gap",
    "backdrop-filter", "transition", "transform"];
  const EMPTY = new Set(["", "none", "normal", "0px", "auto", "rgba(0, 0, 0, 0)", "0px none rgb(0, 0, 0)", "all"]);
  // Hashed design-tool tokens (Framer's --token-<uuid>, Webflow's ids) say nothing by name; they are grouped by value.
  const HASHED = /--[\w-]*?[0-9a-f]{8}-?[0-9a-f]{4}/i;
  const THEME_SELECTOR = /^(:root|html|body|\.dark|\[data-theme[^\]]*\]|html\.dark|html\[data-theme[^\]]*\])$/;

  function rectOf(element) {
    const box = element.getBoundingClientRect();
    const round = (value) => Math.round(value * 10) / 10;
    return { x: round(box.x), y: round(box.y + window.scrollY), vy: round(box.y), w: round(box.width), h: round(box.height) };
  }

  function styleOf(element, pseudo) {
    const style = getComputedStyle(element, pseudo || null);
    const picked = {};
    for (const property of PROPERTIES) {
      const value = style.getPropertyValue(property).trim();
      if (!EMPTY.has(value)) picked[property] = value;
    }
    for (const side of ["top", "right", "bottom", "left"]) {
      if (!(`border-${side}-width` in picked)) delete picked[`border-${side}-color`];
    }
    if (/\bnone\b/.test(picked.outline || "")) delete picked.outline;
    if (!("border-top-width" in picked)) delete picked["border-top-style"];
    return picked;
  }

  // ::before / ::after that draw something (borders and fills on overlay pseudo-elements are common on sites built with design tools).
  function pseudoStyles(element) {
    const found = {};
    for (const pseudo of ["::before", "::after"]) {
      const style = getComputedStyle(element, pseudo);
      if (style.content === "none" || style.display === "none") continue;
      const picked = styleOf(element, pseudo);
      const draws = ["border-top-width", "background-color", "background-image", "box-shadow"].some((key) => key in picked);
      if (draws) found[pseudo] = Object.assign({ content: style.content, position: style.position, inset: style.inset }, picked);
    }
    return Object.keys(found).length ? found : undefined;
  }

  function classesOf(element) {
    const name = element.className;
    return String(name && name.baseVal !== undefined ? name.baseVal : name || "").slice(0, 200);
  }

  function describe(element) {
    return {
      tag: element.tagName.toLowerCase(),
      text: (element.innerText || element.value || element.getAttribute("aria-label") || "").trim().slice(0, 60),
      classes: classesOf(element),
      rect: rectOf(element),
      style: styleOf(element),
      pseudo: pseudoStyles(element),
    };
  }

  function visible(element) {
    const box = element.getBoundingClientRect();
    if (box.width < 1 || box.height < 1) return false;
    const style = getComputedStyle(element);
    return style.visibility !== "hidden" && style.display !== "none";
  }

  // The element that gives a piece of text its box: the nearest ancestor with a fill, border, shadow, radius or padding.
  function boxedAncestor(element) {
    for (let node = element, depth = 0; node && node !== document.body && depth < 8; node = node.parentElement, depth++) {
      const style = getComputedStyle(node);
      const hasFill = style.backgroundColor !== "rgba(0, 0, 0, 0)" || style.backgroundImage !== "none";
      const hasEdge = parseFloat(style.borderTopWidth) > 0 || style.boxShadow !== "none" || parseFloat(style.borderTopLeftRadius) > 0;
      const hasPadding = parseFloat(style.paddingLeft) > 0 || parseFloat(style.paddingTop) > 0;
      if (hasFill || hasEdge || hasPadding || pseudoStyles(node)) return node;
    }
    return null;
  }

  function cssVariables() {
    const variables = {};
    const hashed = {};
    let hashedCount = 0;
    const walk = (list) => {
      for (const rule of Array.from(list || [])) {
        if (rule.cssRules && !rule.selectorText) { walk(rule.cssRules); continue; }
        if (!rule.selectorText || !rule.style) continue;
        for (const selector of rule.selectorText.split(",").map((part) => part.trim())) {
          if (!THEME_SELECTOR.test(selector)) continue;
          for (const name of Array.from(rule.style)) {
            if (!name.startsWith("--")) continue;
            const value = rule.style.getPropertyValue(name).trim();
            if (HASHED.test(name)) {
              hashedCount++;
              const names = (hashed[value] = hashed[value] || []);
              if (names.length < 3) names.push(name);
              continue;
            }
            (variables[selector] = variables[selector] || {})[name] = value;
          }
        }
      }
    };
    for (const sheet of Array.from(document.styleSheets)) {
      try { walk(sheet.cssRules); } catch (error) { /* cross-origin sheet */ }
    }
    return { variables, hashedVariables: hashedCount ? { count: hashedCount, byValue: hashed } : undefined };
  }

  function pageInfo() {
    return { url: location.href, dpr: window.devicePixelRatio, viewport: [innerWidth, innerHeight], scrollY: window.scrollY };
  }

  window.uiExtract = function uiExtract(selectors, perSelector) {
    const limit = perSelector || 6;
    const elements = {};
    for (const selector of selectors || []) {
      elements[selector] = Array.from(document.querySelectorAll(selector)).filter(visible).slice(0, limit).map(describe);
    }
    return Object.assign(pageInfo(), cssVariables(), { elements });
  };

  // For each string: the element whose own text matches (its type style) and the boxed ancestor around it
  // (its fill, border, radius, padding, size). Use it when buttons are <a> or <div> with hashed classes.
  window.uiExtractText = function uiExtractText(texts, perText) {
    const limit = perText || 3;
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const textNodes = [];
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (node.nodeValue.trim()) textNodes.push(node);
    }
    const results = {};
    for (const wanted of texts || []) {
      const needle = wanted.trim().toLowerCase();
      const matches = [];
      for (const node of textNodes) {
        const element = node.parentElement;
        if (!element || !visible(element)) continue;
        const own = (element.innerText || node.nodeValue).trim().toLowerCase();
        if (!own.includes(needle) || own.length > needle.length * 3 + 20) continue;
        if (matches.some((match) => match.element === element)) continue;
        matches.push({ element });
        if (matches.length >= limit) break;
      }
      results[wanted] = matches.map(({ element }) => {
        const box = boxedAncestor(element);
        return { text: describe(element), box: box && box !== element ? describe(box) : undefined };
      });
    }
    return Object.assign(pageInfo(), { elements: results });
  };
})();
"uiExtract and uiExtractText ready";
