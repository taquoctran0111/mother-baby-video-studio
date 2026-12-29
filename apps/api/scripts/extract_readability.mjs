import { JSDOM } from "jsdom";
import { Readability } from "@mozilla/readability";
import { createInterface } from "node:readline";

const lines = [];
const input = createInterface({ input: process.stdin });
for await (const line of input) lines.push(line);

const payload = JSON.parse(lines.join("\n"));
const dom = new JSDOM(payload.html, { url: payload.url });
const article = new Readability(dom.window.document).parse();

if (!article) {
  process.stdout.write(JSON.stringify({ title: "", paragraphs: [] }));
  process.exit(0);
}

const cleanDom = new JSDOM(`<body>${article.content}</body>`);
const body = cleanDom.window.document.body;
const paragraphs = [];

for (const element of body.querySelectorAll("p, li")) {
  const text = (element.textContent || "").replace(/\s+/g, " ").trim();
  if (text.length >= 20) {
    paragraphs.push({ id: `p${paragraphs.length + 1}`, text });
  }
}

process.stdout.write(
  JSON.stringify({
    title: (article.title || payload.title || "").replace(/\s+/g, " ").trim(),
    paragraphs,
  }),
);
