const DEFAULT_ORIGIN = "http://127.0.0.1:8000";

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: "open-truthlens-investigation",
    title: "Investigate in TruthLens",
    contexts: ["selection"],
  });
});

chrome.contextMenus.onClicked.addListener(async (info) => {
  if (info.menuItemId !== "open-truthlens-investigation" || !info.selectionText?.trim()) return;
  const { workspaceOrigin = DEFAULT_ORIGIN } = await chrome.storage.sync.get("workspaceOrigin");
  const target = new URL(workspaceOrigin);
  target.hash = new URLSearchParams({ investigate: info.selectionText.trim().slice(0, 2000) }).toString();
  await chrome.tabs.create({ url: target.href });
});
