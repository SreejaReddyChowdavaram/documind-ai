/** Finds a quote inside rendered text and returns the ranges to highlight. */

const isWord = /[\p{L}\p{N}\p{M}]/u;

/**
 * The quote comes from extracted text and the page from a PDF or Markdown renderer, so spacing, line
 * breaks, hyphens and list markers differ. Comparing letters and digits only makes them line up.
 */
export function findQuote(root: Node, quote: string): Range | null {
  const letters: { node: Text; offset: number }[] = [];
  let haystack = "";
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode() as Text | null; node; node = walker.nextNode() as Text | null) {
    for (let offset = 0; offset < node.data.length; offset += 1) {
      const char = node.data[offset]!;
      if (!isWord.test(char)) continue;
      // Lower-casing can change the length of a few characters, so keep one letter per position.
      haystack += char.toLowerCase()[0];
      letters.push({ node, offset });
    }
  }
  const needle = Array.from(quote).filter((char) => isWord.test(char)).map((char) => char.toLowerCase()[0]).join("");
  if (needle.length < 4) return null;
  const start = haystack.indexOf(needle);
  if (start < 0) return null;
  const first = letters[start]!;
  const last = letters[start + needle.length - 1]!;
  const range = document.createRange();
  range.setStart(first.node, first.offset);
  range.setEnd(last.node, last.offset + 1);
  return range;
}
