// Apply a saved appearance before the first paint, when preference storage is enabled.
try {
  const choice = localStorage.getItem("truthlens-device-prefs-v1");
  if (choice === "allow") {
    const appearance = localStorage.getItem("truthlens-appearance");
    const light = appearance === "light" ||
      (appearance === "system" && matchMedia("(prefers-color-scheme: light)").matches);
    document.documentElement.dataset.theme = light ? "light" : "dark";
  }
} catch {
  // The document defaults to dark when storage is unavailable.
}
