import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, vi } from "vitest";
import { queryClient } from "@/api/queries";
import { useSession } from "@/stores/session";
import { useUploads } from "@/components/upload";
import { server } from "./server";

// What jsdom leaves out of the browser.
globalThis.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
Element.prototype.scrollIntoView = () => {};
Element.prototype.scrollTo = () => {};
window.scrollTo = () => {};
Range.prototype.getClientRects = () => [] as unknown as DOMRectList;
Range.prototype.getBoundingClientRect = () => new DOMRect();

/** Set to a narrow width to test the phone layout. */
export const screenWidth = { value: 1440 };
vi.stubGlobal("matchMedia", (query: string) => {
  const min = /min-width: (\d+)px/.exec(query);
  return { matches: min ? screenWidth.value >= Number(min[1]) : false, media: query, addEventListener() {}, removeEventListener() {} };
});

// Pages load on demand, and the first load of a chunk is slow on a busy machine.
configure({ asyncUtilTimeout: 8000 });

beforeAll(() => {
  queryClient.setDefaultOptions({ queries: { ...queryClient.getDefaultOptions().queries, retry: false } });
  // A request no test expected is a mistake in the test or the page.
  server.listen({ onUnhandledFrame: "error" });
});
afterEach(() => {
  cleanup();
  server.resetHandlers();
  queryClient.clear();
  localStorage.clear();
  screenWidth.value = 1440;
  useSession.setState({ status: "loading", user: null, token: null });
  useUploads.setState(useUploads.getInitialState(), true);
});
afterAll(() => server.close());
