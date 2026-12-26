// Runs before the first paint so that a saved dark theme does not flash.
(function () {
  var saved;
  try {
    saved = localStorage.getItem("payrekha-theme");
  } catch {
    saved = null;
  }
  var dark = saved ? saved === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = dark ? "dark" : "light";
})();
