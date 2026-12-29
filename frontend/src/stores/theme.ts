import { create } from "zustand";
import { persist } from "zustand/middleware";

export type ThemeMode = "light" | "dark" | "system";

const prefersDark = () => window.matchMedia("(prefers-color-scheme: dark)");

export function applyTheme(mode: ThemeMode) {
  const dark = mode === "dark" || (mode === "system" && prefersDark().matches);
  document.documentElement.classList.toggle("dark", dark);
}

export const useTheme = create<{ mode: ThemeMode; setMode: (mode: ThemeMode) => void }>()(
  persist(
    (set) => ({
      mode: "system",
      setMode: (mode) => {
        applyTheme(mode);
        set({ mode });
      },
    }),
    { name: "documind-theme" },
  ),
);

/** Follow the operating system while the choice is "system". */
export function watchSystemTheme() {
  applyTheme(useTheme.getState().mode);
  prefersDark().addEventListener("change", () => applyTheme(useTheme.getState().mode));
}
