// Light markdown to DOM nodes. Text only ever becomes textContent, so nothing the
// model or a file says can turn into markup or load anything.
function inline(el, text) {
  for (const part of text.split(/(\*\*[^*]+\*\*|`[^`]+`)/)) {
    if (part.startsWith("**") && part.length > 4) {
      el.append(Object.assign(document.createElement("strong"), { textContent: part.slice(2, -2) }));
    } else if (part.startsWith("`") && part.length > 2) {
      el.append(Object.assign(document.createElement("code"), { textContent: part.slice(1, -1) }));
    } else if (part) {
      el.append(part);
    }
  }
  return el;
}

const cells = (line) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());

/** Split markdown into {type, ...} blocks. Kept free of the DOM so it can be tested. */
export function parse(source) {
  const blocks = [];
  const lines = source.replace(/\r\n?/g, "\n").split("\n");
  const last = () => blocks[blocks.length - 1];
  let gap = true;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    let m;
    if (/^\s*```/.test(line)) {
      const code = [];
      while (++i < lines.length && !/^\s*```/.test(lines[i])) code.push(lines[i]);
      blocks.push({ type: "code", text: code.join("\n") });
    } else if (!line.trim()) {
      gap = true;
      continue;
    } else if ((m = line.match(/^#{1,6}\s+(.*)/))) {
      blocks.push({ type: "heading", text: m[1] });
    } else if ((m = line.match(/^\s*(?:[-*•]|(\d+)[.)])\s+(.*)/))) {
      const type = m[1] ? "ordered" : "list";
      if (last()?.type !== type) blocks.push({ type, items: [] });
      last().items.push(m[2]);
    } else if (/^\s*\|.*\|\s*$/.test(line)) {
      if (last()?.type !== "table" || gap) blocks.push({ type: "table", rows: [] });
      if (!/^[\s|:-]+$/.test(line)) last().rows.push(cells(line));
    } else if (last()?.type === "text" && !gap) {
      last().text += `\n${line}`;
    } else {
      blocks.push({ type: "text", text: line });
    }
    gap = false;
  }
  return blocks;
}

export function render(source) {
  const el = (tag, text) => inline(document.createElement(tag), text ?? "");
  return parse(source).map((b) => {
    if (b.type === "heading") return el("h3", b.text);
    if (b.type === "code") return Object.assign(document.createElement("pre"), { textContent: b.text });
    if (b.type === "list" || b.type === "ordered") {
      const list = document.createElement(b.type === "list" ? "ul" : "ol");
      list.append(...b.items.map((x) => el("li", x)));
      return list;
    }
    if (b.type === "table") {
      const table = document.createElement("table");
      b.rows.forEach((row, i) => {
        const tr = document.createElement("tr");
        tr.append(...row.map((c) => el(i ? "td" : "th", c)));
        table.append(tr);
      });
      return table;
    }
    const p = el("p", b.text);
    p.style.whiteSpace = "pre-wrap";
    return p;
  });
}
