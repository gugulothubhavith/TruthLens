# TruthLens Workspace browser extension

This optional Manifest V3 extension opens selected text in a signed-in TruthLens workspace. It is available as an unpacked extension for Chromium browsers.

1. Start TruthLens using [the setup guide](../WORKSPACE.md).
2. Open `chrome://extensions` or `edge://extensions` and enable **Developer mode**.
3. Choose **Load unpacked** and select this `browser_extension/` directory.
4. In the extension popup, set your workspace origin if it differs from [http://127.0.0.1:8000](http://127.0.0.1:8000).
5. Select text on a page and choose **Investigate in TruthLens** from the context menu. Review the draft in TruthLens, choose the case and provider options, and start the investigation yourself.

The extension uses context menu and storage permissions. The selected text is placed into the workspace tab’s URL fragment and becomes an investigation draft. The configured workspace origin is stored with Chromium extension storage. Case access and investigation submission are handled by the workspace.
