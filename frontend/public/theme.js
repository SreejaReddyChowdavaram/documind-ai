// Runs before the first paint so a dark page never flashes white. A file, not inline, so the
// Content-Security-Policy can forbid inline scripts.
(function () {
  try {
    var choice = JSON.parse(localStorage.getItem("documind-theme") || "{}").state;
    var mode = (choice && choice.mode) || "system";
    var dark = mode === "dark" || (mode === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
    document.documentElement.classList.toggle("dark", dark);
  } catch {
    // Storage can be blocked; the light theme is a fine default.
  }
})();
