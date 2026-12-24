const originInput = document.querySelector("#origin");
const message = document.querySelector("#status");
const fallback = "http://127.0.0.1:8000";
chrome.storage.sync.get("workspaceOrigin").then(({ workspaceOrigin }) => {
  originInput.value = workspaceOrigin || fallback;
});
function origin() {
  const value = new URL(originInput.value);
  const local = ["127.0.0.1", "localhost", "[::1]"].includes(value.hostname);
  if ((value.protocol !== "https:" && !(local && value.protocol === "http:")) ||
      value.username || value.password || value.pathname !== "/" || value.search || value.hash) {
    throw new Error("Enter the HTTPS workspace origin or a local HTTP address.");
  }
  return value.origin;
}
document.querySelector("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await chrome.storage.sync.set({ workspaceOrigin: origin() });
    message.textContent = "Workspace address saved.";
  } catch (error) { message.textContent = error.message; }
});
document.querySelector("#open").addEventListener("click", async () => {
  try { await chrome.tabs.create({ url: origin() }); }
  catch (error) { message.textContent = error.message; }
});
