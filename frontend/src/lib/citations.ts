import type { Citation } from "@/api/types";

/**
 * Numbers sources 1, 2, 3 in the order they are read. The server numbers them by search
 * rank, so an answer that cites the fourth result first would otherwise open with a "4".
 */
export function inReadingOrder<T extends { content: string; citations: Citation[] }>(item: T): T {
  const order = new Map<number, number>();
  const number = (marker: number) => {
    if (!order.has(marker)) order.set(marker, order.size + 1);
    return order.get(marker)!;
  };
  const content = item.content.replace(/\[(\d+)\]/g, (_, marker: string) => `[${number(Number(marker))}]`);
  const citations = item.citations
    .map((citation) => ({ ...citation, marker: number(citation.marker) }))
    .sort((a, b) => a.marker - b.marker);
  return { ...item, content, citations };
}
