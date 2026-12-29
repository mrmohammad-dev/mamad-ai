const paths = {
  panel: "M5 3.8h14a2 2 0 0 1 2 2v12.4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5.8a2 2 0 0 1 2-2ZM15 4v16",
  plus: "M12 5v14M5 12h14",
  up: "M12 20V4m-7 7 7-7 7 7",
  down: "m6 9 6 6 6-6",
  left: "m15 6-6 6 6 6",
  close: "M6 6l12 12M6 18 18 6",
  grid: "M5 3h4q1 0 1 1v5q0 1-1 1H4q-1 0-1-1V5q0-2 2-2ZM15 3h4q2 0 2 2v4q0 1-1 1h-5q-1 0-1-1V4q0-1 1-1ZM4 14h5q1 0 1 1v5q0 1-1 1H5q-2 0-2-2v-4q0-1 1-1ZM15 14h5q1 0 1 1v4q0 2-2 2h-4q-1 0-1-1v-5q0-1 1-1Z",
  folder: "M3 8V6a2 2 0 0 1 2-2h5l3 3h6a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8ZM3 10h18",
  key: "M14 14A6 6 0 1 0 10 10l-7 7v4h4v-3h3v-2l2-2Z M16.8 7.3h.1",
  chart: "M4 20h16M6 16v-5m6 5V4m6 12V8",
  search: "M17.5 10.5a7 7 0 1 1-14 0 7 7 0 1 1 14 0ZM16 16l5 5",
  user: "M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4.5 21c.7-7.7 14.3-7.7 15 0",
  tune: "M3 7h3m5 0h10M3 17h10m5 0h3M11 7a2.5 2.5 0 1 0-5 0 2.5 2.5 0 1 0 5 0ZM18 17a2.5 2.5 0 1 0-5 0 2.5 2.5 0 1 0 5 0Z",
  clip: "m21 11-8.5 8.5a6 6 0 1 1-8.5-8.5l8.4-8.1a4 4 0 0 1 5.7 5.6l-8.6 8.4a2 2 0 0 1-2.8-2.8l8-7.8",
  bulb: "M9 18c0-3.8-4-4.9-4-9a7 7 0 0 1 14 0c0 4.1-4 5.2-4 9H9Zm1 3.2h4M10 8q.4-1.6 2-1.9",
  code: "m7 6-5 6 5 6m10-12 5 6-5 6m-3-15-4 18",
  lines: "M4 5h16M4 10h11M4 15h16M4 20h8",
  translate: "M2 5h13M8.5 2v3M5 8q1 5 7 8M12 5q0 7-9 12m9 4 5-12 5 12m-8.5-3.5h7",
  chat: "M3 7q0-3 3-3h12q3 0 3 3v8q0 3-3 3H9l-5 3v-4q-1-1-1-2Z",
  copy: "M9 8h10q2 0 2 2v9q0 2-2 2H9q-2 0-2-2v-9q0-2 2-2ZM3 15V5q0-2 2-2h10",
  file: "M14 3H6q-2 0-2 2v14q0 2 2 2h12q2 0 2-2V9Zm0 0v6h6M8 13h8m-8 4h6",
  delete: "M3 6h18M9 6V3h6v3m-10 0 1 14q0 1 2 1h8q2 0 2-1l1-14m-9 4v7m4-7v7",
  edit: "M4 16 17 3l4 4L8 20l-5 1ZM14 6l4 4",
  check: "M4 12l5 5L20 6",
  stop: "M6 6h12v12H6z",
  more: "M5 12h.2M12 12h.2M19 12h.2",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
};
export const $ = (q) => document.querySelector(q);
export const escape = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
export function icon(name) {
  return (
    '<svg aria-hidden="true" viewBox="0 0 24 24" fill="' +
    (name === "stop" ? "currentColor" : "none") +
    '" stroke="currentColor" stroke-width="' +
    (name === "more" ? 3.2 : 1.75) +
    '" stroke-linecap="round" stroke-linejoin="round"><path d="' +
    paths[name] +
    '"/></svg>'
  );
}
export function modelTag(id) {
  if (!id) return "انتخاب مدل";
  const qwen = id.toLowerCase().startsWith("qwen"),
    parts = id.split(":");
  const brand = qwen
    ? '<svg class="qwen" viewBox="0 0 32 32" fill="#7455ed" aria-hidden="true">' +
      [0, 120, 240]
        .map(
          (a) =>
            '<path transform="rotate(' +
            a +
            ' 16 16)" d="m16 0 5.6 9.5h8.8L25 18l-2.4-4.2h-3.5L16 8.6 13 14H8z"/>',
        )
        .join("") +
      '<path d="M16 12l3.6 6h-7.2Z"/></svg>'
    : icon("grid");
  return (
    '<span class="modelbadge" dir="ltr">' +
    brand +
    "<b>" +
    escape(parts[0][0]?.toUpperCase() + parts[0].slice(1)) +
    "</b>" +
    (parts[1] ? "<small>" + escape(parts[1].toUpperCase()) + "</small>" : "") +
    "</span>"
  );
}
export function copyBtn(title = "کپی") {
  return (
    '<button class="icon" data-action="copy" aria-label="' +
    title +
    '" title="' +
    title +
    '">' +
    icon("copy") +
    "</button>"
  );
}
export function codeBlock(content, lang = "") {
  return (
    '<section class="code" dir="ltr"><div>' +
    escape(lang) +
    copyBtn("کپی کد") +
    "</div><pre><code>" +
    escape(content) +
    "</code></pre></section>"
  );
}
export function markdown(text) {
  // Only create HTML from a fixed set of tags. Escape user and model text first.
  return text
    .split(/^\x60{3}/gm)
    .map((part, i) => {
      if (i % 2) {
        const n = part.indexOf("\n");
        return n < 0 ? codeBlock(part) : codeBlock(part.slice(n + 1).trimEnd(), part.slice(0, n).trim());
      }
      return escape(part.trim())
        .replace(/\x60([^\n\x60]+)\x60/g, "<code>$1</code>")
        .replace(/\*\*([^\n]+?)\*\*/g, "<strong>$1</strong>")
        .replace(/^#{1,4} (.+)$/gm, "<strong>$1</strong>");
    })
    .join("");
}
export const fa = (n) => Number(n).toLocaleString("fa-IR");
export const bytes = (n) =>
  n > 1e9
    ? (n / 1e9).toFixed(1) + " GB"
    : n > 1e6
      ? Math.ceil(n / 1e6) + " MB"
      : Math.ceil(n / 1024) + " KB";
