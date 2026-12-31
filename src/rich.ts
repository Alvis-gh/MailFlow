import DOMPurify from "dompurify";

export function safeMail(html = "") {
  const fragment = DOMPurify.sanitize(html, {
    ALLOWED_TAGS:
      "p br div span b strong em i u strike s del ul ol li a blockquote pre code hr h1 h2 h3 h4 h5 h6 table thead tbody tfoot tr td th sub sup".split(
        " ",
      ),
    ALLOWED_ATTR: ["href"],
    ALLOW_DATA_ATTR: false,
    ALLOW_ARIA_ATTR: false,
    RETURN_DOM_FRAGMENT: true,
  });
  for (const a of fragment.querySelectorAll("a")) {
    if (!/^https?:\/\//i.test(a.getAttribute("href") || "") || !a.hostname) {
      a.removeAttribute("href");
      continue;
    }
    a.title = a.href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.referrerPolicy = "no-referrer";
  }
  const wrapper = document.createElement("div");
  wrapper.append(fragment);
  return wrapper.innerHTML;
}
