import { describe, expect, test } from "vitest";
import { citation } from "@/test/data";
import { inReadingOrder } from "./citations";
import { findQuote } from "./highlight";
import { flagColor, formatBytes, plural } from "./utils";

const page = (html: string) => {
  const root = document.createElement("div");
  root.innerHTML = html;
  return root;
};

describe("findQuote", () => {
  test("matches across line breaks, elements and hyphenation", () => {
    const root = page("<span>Up to 5</span><br><span>un-</span><span>used days may be carried over.</span>");
    expect(findQuote(root, "Up to 5\nunused days may be carried")?.toString()).toBe("Up to 5un-used days may be carried");
  });
  test("handles Hindi vowel signs", () => {
    expect(findQuote(page("<p>पुस्तकालय सोमवार से खुला रहता है।</p>"), "सोमवार से खुला")?.toString()).toBe("सोमवार से खुला");
  });
  test("returns nothing rather than a wrong place", () => {
    expect(findQuote(page("<p>Something else</p>"), "Not on this page")).toBeNull();
  });
});

test("sources are numbered in the order they are read, and sorted", () => {
  const result = inReadingOrder({
    content: "First [4]. Second [2][4].",
    citations: [citation({ marker: 2, label: "B" }), citation({ marker: 4, label: "A" })],
  });
  expect(result.content).toBe("First [1]. Second [2][1].");
  expect(result.citations.map((c) => [c.marker, c.label])).toEqual([[1, "A"], [2, "B"]]);
});

test("a document always has the same colour", () => {
  expect(flagColor("d1")).toBe(flagColor("d1"));
});

test("sizes and counts read naturally", () => {
  expect(formatBytes(5_868)).toBe("5.7 KB");
  expect(plural(1, "page")).toBe("1 page");
  expect(plural(2, "page")).toBe("2 pages");
});
