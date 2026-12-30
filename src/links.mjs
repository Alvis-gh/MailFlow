// Graph returns plain text in the form "label<destination>".
// Keep the source body untouched for copy, replies and forwards.
export function messageParts(body) {
  const parts = [];
  let pos = 0;
  const pattern =
    /<((?:https?:\/\/|mailto:)[^<>\s]+)>|https?:\/\/[^\s<>"。，、！？；：“”【】（）]+/gi;
  for (const match of body.matchAll(pattern)) {
    let before = body.slice(pos, match.index);
    const wrapped = match[1];
    let raw = wrapped || match[0].replace(/[.,;!?']+$/u, "");
    if (!wrapped && raw.endsWith(")") && !raw.includes("("))
      raw = raw.slice(0, -1);
    pos = match.index + (wrapped ? match[0].length : raw.length);
    if (/^mailto:/i.test(raw)) {
      const address = raw.slice(7);
      if (/^[^<>\s?]+@[^<>\s?]+$/.test(address)) {
        parts.push({
          text: before.trimEnd().endsWith(address) ? before : before + address,
        });
      } else parts.push({ text: before + match[0] });
      continue;
    }
    let url;
    try {
      url = new URL(raw);
      if (
        !["http:", "https:"].includes(url.protocol) ||
        url.username ||
        url.password ||
        /[\\\u0000-\u001f\u202a-\u202e\u2066-\u2069]/u.test(raw)
      )
        throw Error();
    } catch {
      parts.push({ text: before + (wrapped ? match[0] : raw) });
      continue;
    }
    let label = "";
    if (wrapped) {
      const prefix = before.trimEnd();
      if (prefix.endsWith(raw)) {
        before = prefix.slice(0, -raw.length);
      } else {
        // Avoid making an entire paragraph or a different domain clickable.
        const candidate = prefix
          .slice(-64)
          .split(/选择|点击|单击|请|可以|[\n，。：、；！？]/u)
          .at(-1)
          .trim();
        if (/^[\p{L}\p{N}][\p{L}\p{N} -]{0,23}$/u.test(candidate))
          label = candidate;
        if (label) before = prefix.slice(0, -label.length);
      }
    }
    if (before) parts.push({ text: before });
    const display = url.host + (url.pathname === "/" ? "" : url.pathname);
    parts.push({
      href: url.href,
      host: url.host,
      text:
        label ||
        (display.length > 52
          ? url.host + "/…"
          : display + (url.search || url.hash ? "…" : "")),
      named: !!label,
    });
  }
  if (pos < body.length) parts.push({ text: body.slice(pos) });
  return parts;
}
