export function $(sel, root = document) {
  return root.querySelector(sel);
}

export function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

export function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value == null || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("on") && typeof value === "function") {
      node.addEventListener(key.slice(2).toLowerCase(), value);
    } else if (key === "dataset") {
      Object.assign(node.dataset, value);
    } else {
      node.setAttribute(key, value === true ? "" : String(value));
    }
  }
  for (const child of [].concat(children)) {
    if (child == null || child === false) continue;
    node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
  }
  return node;
}

export function svgIcon(pathD, viewBox = "0 0 24 24") {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", viewBox);
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", pathD);
  svg.appendChild(path);
  return svg;
}

export function isHttpUrl(url) {
  try {
    const parsed = new URL(url, window.location.href);
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

export function initials(name) {
  const text = (name || "?").trim();
  if (!text) return "?";
  const chars = Array.from(text);
  if (/^[\u3040-\u30ff\u4e00-\u9faf]/.test(text)) return chars.slice(0, 1).join("");
  const parts = text.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return chars.slice(0, 2).join("").toUpperCase();
}

export const ICONS = {
  home: "M12 3.2 3 10.2V21h6.2v-6.2h5.6V21H21V10.2L12 3.2zm0 2.3 7 5.4V19h-2.2v-6.2H7.2V19H5v-8.1l7-5.4z",
  homeFill: "M12 3.2 3 10.2V21h6.5v-6.5h5V21H21V10.2L12 3.2z",
  bookmark: "M6 3.5h12A1.5 1.5 0 0 1 19.5 5v16.1l-7.5-3.4-7.5 3.4V5A1.5 1.5 0 0 1 6 3.5zm0 1.7v12.7l6-2.7 6 2.7V5.2H6z",
  bookmarkFill: "M6 3.5h12A1.5 1.5 0 0 1 19.5 5v16.1l-7.5-3.4-7.5 3.4V5A1.5 1.5 0 0 1 6 3.5z",
  settings: "M19.4 13a7.8 7.8 0 0 0 .1-1 7.8 7.8 0 0 0-.1-1l2.1-1.6-2-3.5-2.5 1a7.3 7.3 0 0 0-1.7-1L14.9 3h-5.8L8.7 5.9a7.3 7.3 0 0 0-1.7 1l-2.5-1-2 3.5L4.6 11a7.8 7.8 0 0 0-.1 1 7.8 7.8 0 0 0 .1 1L2.5 14.6l2 3.5 2.5-1a7.3 7.3 0 0 0 1.7 1L9.1 21h5.8l.4-2.9a7.3 7.3 0 0 0 1.7-1l2.5 1 2-3.5L19.4 13zM12 15.5A3.5 3.5 0 1 1 12 8.5a3.5 3.5 0 0 1 0 7z",
  search: "M10.5 3a7.5 7.5 0 0 1 5.9 12.1l4.2 4.3-1.4 1.4-4.3-4.2A7.5 7.5 0 1 1 10.5 3zm0 2a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11z",
  refresh: "M12 5V2L8 6l4 4V7a5 5 0 1 1-5 5H5a7 7 0 1 0 7-7z",
  open: "M14 4h6v6h-2V7.4l-7.3 7.3-1.4-1.4L16.6 6H14V4zM5 6h6v2H7v9h9v-4h2v6H5V6z",
  copy: "M8 4h10v12h-2V6H8V4zM6 8h10v12H6V8zm2 2v8h6v-8H8z",
  filter: "M4 5h16v2l-6 6v5l-4 2v-7L4 7V5z",
};
