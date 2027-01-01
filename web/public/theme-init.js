// Apply the saved theme before first paint to avoid a flash.
// Loaded as an external script so the strict Content-Security-Policy
// (script-src 'self', no inline scripts) allows it.
(function () {
  try {
    var saved = window.localStorage.getItem("aaydoccapio-theme");
    var theme = saved === "light" || saved === "dark" ? saved : "system";
    var dark =
      theme === "dark" ||
      (theme === "system" &&
        window.matchMedia("(prefers-color-scheme: dark)").matches);
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    if (dark) document.documentElement.classList.add("dark");
    document.documentElement.style.colorScheme = dark ? "dark" : "light";
  } catch (e) {
    document.documentElement.dataset.theme = "light";
  }
})();
