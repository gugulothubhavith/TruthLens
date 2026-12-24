import { byId } from "./dom.js";
import { menu } from "./menu.js";
const choiceKey = "truthlens-device-prefs-v1";
const themeKey = "truthlens-appearance";
const caseKey = "truthlens-current-case";
const system = matchMedia("(prefers-color-scheme: light)");
const cookieBanner = byId("cookie-banner");
const appearances = [
    { value: "dark", label: "Dark", glyph: "moon" },
    { value: "light", label: "Light", glyph: "sun" },
    { value: "system", label: "System", glyph: "system" },
];
function saved(key) {
    try {
        return localStorage.getItem(key);
    }
    catch {
        return null;
    }
}
export function devicePreferences() { return saved(choiceKey) === "allow"; }
function showCookieBanner() {
    const choice = saved(choiceKey);
    cookieBanner.hidden = choice === "allow" || choice === "essential";
}
export function saveDevicePreferences(enabled) {
    try {
        localStorage.setItem(choiceKey, enabled ? "allow" : "essential");
        if (enabled) {
            localStorage.setItem(themeKey, theme);
            const id = new URLSearchParams(location.hash.slice(1)).get("case");
            if (id && /^[a-f0-9]{32}$/.test(id))
                localStorage.setItem(caseKey, id);
        }
        else {
            localStorage.removeItem(themeKey);
            localStorage.removeItem(caseKey);
        }
        showCookieBanner();
        return true;
    }
    catch {
        return false;
    }
}
export function rememberedCase() { return devicePreferences() ? saved(caseKey) : null; }
export function rememberCase(id) {
    try {
        if (devicePreferences())
            localStorage.setItem(caseKey, id);
    }
    catch { }
}
export function clearRememberedCase() {
    try {
        localStorage.removeItem(caseKey);
    }
    catch { }
}
function applyTheme() {
    const active = theme === "system" ? (system.matches ? "light" : "dark") : theme;
    document.documentElement.dataset.theme = active;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", active === "light" ? "#f7f8fa" : "#000000");
}
const storedTheme = devicePreferences() ? saved(themeKey) : null;
const initial = Math.max(0, appearances.findIndex(option => option.value === storedTheme));
let theme = appearances[initial].value;
byId("appearance").append(menu({
    name: "Appearance", compact: true, selected: initial,
    choices: appearances.map(option => ({
        ...option,
        run() {
            theme = option.value;
            if (devicePreferences())
                saveDevicePreferences(true);
            applyTheme();
        },
    })),
}));
system.addEventListener("change", applyTheme);
applyTheme();
showCookieBanner();
window.addEventListener("storage", event => {
    if (event.key === choiceKey || event.key === null)
        showCookieBanner();
});
for (const [id, enabled] of [["cookie-essential", false], ["cookie-allow", true]]) {
    byId(id).addEventListener("click", event => {
        if (saveDevicePreferences(enabled)) {
            if (event.detail === 0) {
                document.querySelector(".site-footer [data-policy='cookies']")?.focus({ preventScroll: true });
            }
        }
        else {
            byId("cookie-banner-message").textContent = "This browser could not save your choice.";
        }
    });
}
