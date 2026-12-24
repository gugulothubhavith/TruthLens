import { api, ApiError, events, send } from "./api.js";
import { administration, caseActivity, caseGraph, casePeople, confirmCaseDeletion, editCase, education, methodology, popup, sourceLibrary, systemStatus, toast, integrationStatus, importHistory } from "./dialogs.js";
import { badge, button, byId, checkbox, duration, el, errorMessage, field, icon, input, label, metrics, time } from "./dom.js";
import { reportView } from "./report.js";
import { accountProfile, connectEntrance, initials, policy, policyId, promptForPassword, setEmailAvailability, showEntrance } from "./account.js";
import { menu } from "./menu.js";
import { clearRememberedCase, rememberCase, rememberedCase } from "./preferences.js";
const terminal = new Set(["completed", "failed", "canceled"]);
const modes = [
    { kind: "claim", title: "Claim", icon: "claim", placeholder: "Enter a specific statement to verify.",
        hint: "Compare captured evidence for and against a statement." },
    { kind: "link", title: "Link", icon: "link", placeholder: "https://publisher.example/article",
        hint: "Extract the article and investigate its checkable statements." },
    { kind: "text", title: "Text", icon: "text", placeholder: "Paste an article, statement, or transcript.",
        hint: "Analyze text in the case and check claims against public sources when enabled." },
    { kind: "image", title: "Image", icon: "image", placeholder: "", hint: "Inspect image metadata, provenance markers, and JPEG recompression differences." },
    { kind: "batch", title: "Batch", icon: "batch", placeholder: "https://publisher.example/one\nhttps://publisher.example/two",
        hint: "Investigate up to five public links, each on its own line." },
];
const stages = [
    { id: "queue", name: "Queue", icon: "clock" },
    { id: "input", name: "Input and claim extraction", icon: "text" },
    { id: "search", name: "Public source discovery", icon: "globe" },
    { id: "capture", name: "Source capture", icon: "link" },
    { id: "validate", name: "Evidence validation", icon: "compare" },
    { id: "report", name: "Report assembly", icon: "check" },
];
let viewer = null;
let view = null;
let selected = null;
let stream = null;
let selection = 0;
let browsingArchive = false;
let report = null;
let feed = new Map();
let streamLabel = "";
let streamError = false;
let caseRevision = 0;
let filterTimer;
let pollStatus;
let pollingCase = false;
let lastRefresh = 0;
let sidebarCases = null;
let refreshing = false;
let showStatus;
let lastServiceStatus = null;
let statusFailures = 0;
let reportError = "";
let incomingClaim = "";
const viewArea = byId("case-area");
const service = byId("service-control");
const serviceName = byId("service-name");
const caseFilter = byId("case-filter");
const clearCaseFilter = byId("clear-case-filter");
const browse = byId("browse");
const acceptance = byId("accept-form");
let pending = null;
function requestedCase() {
    const id = new URLSearchParams(location.hash.slice(1)).get("case");
    return id && /^[a-f0-9]{32}$/.test(id) ? id : undefined;
}
connectEntrance(entrance => presentEntrance(entrance, requestedCase()));
browse.addEventListener("click", () => {
    const expanding = browse.getAttribute("aria-expanded") !== "true";
    browse.setAttribute("aria-expanded", String(expanding));
    if (expanding)
        void loadCases();
});
byId("new-case").addEventListener("click", () => editCase(null, id => {
    showArchive(false);
    void openCase(id).then(() => loadCases());
}));
function showArchive(archived) {
    browsingArchive = archived;
    sidebarCases = null;
    byId("rail-title").textContent = archived ? "Archive" : "Cases";
    byId("archives").querySelector("span").textContent = browsingArchive ? "Active cases" : "Archived cases";
    caseFilter.value = "";
    clearCaseFilter.hidden = true;
    clearTimeout(filterTimer);
}
byId("archives").addEventListener("click", () => {
    showArchive(!browsingArchive);
    void loadCases();
});
byId("source-library").addEventListener("click", sourceLibrary);
byId("methodology").addEventListener("click", methodology);
byId("integration-status").addEventListener("click", integrationStatus);
byId("admin-sidebar").addEventListener("click", administration);
service.addEventListener("click", () => {
    showStatus = systemStatus();
    if (lastServiceStatus)
        showStatus(lastServiceStatus);
    void refreshService();
});
byId("dialog").addEventListener("close", () => { showStatus = undefined; });
byId("account-control").addEventListener("click", () => {
    if (viewer)
        void accountProfile(person => {
            if (viewer?.id !== person.id)
                return;
            viewer = person;
            byId("account-control").textContent = initials(person);
        }, signOut);
});
byId("accept-sign-out").addEventListener("click", signOut);
caseFilter.addEventListener("input", () => {
    clearCaseFilter.hidden = !caseFilter.value;
    clearTimeout(filterTimer);
    filterTimer = window.setTimeout(() => void loadCases(), 160);
});
clearCaseFilter.addEventListener("click", () => {
    caseFilter.value = "";
    clearCaseFilter.hidden = true;
    clearTimeout(filterTimer);
    caseFilter.focus();
    void loadCases();
});
acceptance.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!pending)
        return;
    const { entrance, caseTarget, setupPassword } = pending;
    const action = acceptance.querySelector('button[type="submit"]');
    const feedback = byId("accept-message");
    action.disabled = true;
    feedback.textContent = "";
    try {
        const result = await send("/auth/accept", "POST", {
            terms_version: entrance.terms_version,
            privacy_version: entrance.privacy_version,
            accept_terms: byId("accept-terms").checked,
            acknowledge_privacy: byId("accept-privacy").checked,
        });
        if (pending?.entrance === entrance)
            presentEntrance(result, caseTarget, setupPassword);
    }
    catch (error) {
        if (error instanceof ApiError && [401, 409].includes(error.status))
            await resolveEntrance(true);
        feedback.textContent = errorMessage(error);
    }
    finally {
        action.disabled = false;
    }
});
function signOut() {
    void api("/auth/sign-out", { method: "POST" }).then(() => {
        const dialog = byId("dialog");
        if (dialog.open)
            dialog.close();
        clearRememberedCase();
        history.replaceState(null, "", location.pathname);
        incomingClaim = "";
        setViewer(null);
    }).catch(error => toast(errorMessage(error)));
}
function presentEntrance(entrance, caseTarget, setupPassword = false) {
    setEmailAvailability(entrance.email_configured);
    if (viewer && entrance.user?.id !== viewer.id)
        setViewer(null);
    setViewer(entrance.accepted ? entrance.user : null, caseTarget);
    if (!entrance.user)
        return;
    if (entrance.accepted) {
        if (setupPassword && entrance.can_set_password)
            promptForPassword(entrance);
        return;
    }
    pending = { entrance, caseTarget, setupPassword };
    acceptance.reset();
    byId("accept-message").textContent = "";
    byId("sign-in").hidden = true;
    byId("entry").dataset.panel = "confirm";
    byId("entry-glyph").querySelector("use").setAttribute("href", "#i-check");
    byId("verified-address").textContent = "Signed in as " + entrance.user.email;
    const gate = byId("acceptance");
    gate.hidden = false;
    byId("skip-link").href = "#acceptance";
    gate.focus({ preventScroll: true });
}
function setViewer(person, caseTarget) {
    pending = null;
    const wasMember = Boolean(viewer);
    viewer = person;
    byId("entry-stage").hidden = Boolean(person);
    byId("help").hidden = Boolean(person);
    byId("session-wait").hidden = true;
    byId("sign-in").hidden = Boolean(person);
    byId("acceptance").hidden = true;
    byId("workspace").hidden = !person;
    byId("account-control").hidden = !person;
    byId("admin-sidebar").hidden = !person?.admin;
    service.hidden = !person;
    byId("skip-link").href = person ? "#case-area" : "#entry";
    clearInterval(pollStatus);
    showEntrance();
    if (!person) {
        lastServiceStatus = null;
        statusFailures = 0;
        serviceName.textContent = "Workspace status";
        delete service.dataset.tone;
        if (wasMember) {
            byId("dialog").close();
            clearRememberedCase();
            byId("sign-form").reset();
            byId("register-form").reset();
            byId("recovery-form").reset();
            byId("result-message").textContent = "";
        }
        caseRevision++;
        openRevision++;
        openingCase?.abort();
        openingCase = undefined;
        closeRun();
        showArchive(false);
        browse.setAttribute("aria-expanded", "false");
        view = null;
        viewArea.replaceChildren();
        byId("case-list").replaceChildren();
        byId("account-control").textContent = "";
        return;
    }
    byId("account-control").textContent = initials(person);
    if (caseTarget)
        void openCase(caseTarget).finally(() => loadCases());
    else
        void loadCases();
    lastRefresh = Date.now();
    void refreshService();
    pollStatus = window.setInterval(() => {
        if (document.hidden)
            return;
        refreshClock();
        if (Date.now() - lastRefresh >= 5000)
            refreshWorkspace();
    }, 1000);
}
function refreshWorkspace() {
    if (!viewer)
        return;
    lastRefresh = Date.now();
    void refreshService();
    void pollCase();
    void loadCases(true);
}
document.addEventListener("visibilitychange", () => {
    if (!document.hidden && Date.now() - lastRefresh >= 5000)
        refreshWorkspace();
});
window.addEventListener("online", refreshWorkspace);
async function refreshService() {
    if (refreshing)
        return;
    refreshing = true;
    const userId = viewer?.id;
    try {
        const status = await api("/status");
        if (viewer?.id !== userId)
            return;
        const changed = JSON.stringify(lastServiceStatus) !== JSON.stringify(status) || statusFailures > 0;
        statusFailures = 0;
        lastServiceStatus = status;
        updateDiscoveryNotice();
        if (changed)
            showStatus?.(status);
        if (status.worker.state !== "online")
            setWorkerBadge("Worker offline", "warn");
        else if (status.searchgrid.state === "unavailable")
            setWorkerBadge("Search unavailable", "warn");
        else if (status.searchgrid.state === "degraded" || status.nvidia.state === "degraded"
            || status.nvidia.state === "not_configured")
            setWorkerBadge("Services degraded", "warn");
        else if (status.searchgrid.state === "partial")
            setWorkerBadge("Search limited", "warn");
        else
            setWorkerBadge("Worker online", "good");
    }
    catch (error) {
        if (viewer?.id !== userId)
            return;
        if (error instanceof ApiError && error.status === 401)
            setViewer(null);
        else if (error instanceof ApiError && error.status === 428)
            await resolveEntrance(true);
        else if (++statusFailures === (lastServiceStatus ? 2 : 1)) {
            showStatus?.(null);
            setWorkerBadge("Workspace unavailable", "warn");
        }
    }
    finally {
        refreshing = false;
    }
}
function setWorkerBadge(text, tone) {
    if (serviceName.textContent !== text)
        serviceName.textContent = text;
    if (service.dataset.tone !== tone)
        service.dataset.tone = tone;
}
function updateDiscoveryNotice() {
    const notice = document.getElementById("discovery-notice");
    if (!notice)
        return;
    const state = lastServiceStatus?.searchgrid.state;
    const selectedTab = document.querySelector(".mode-tabs [aria-selected='true']");
    const imageMode = selectedTab?.id === "mode-tab-image";
    const text = state === "unavailable" ? "Public-source discovery is unavailable. You can still submit text or a specific public link."
        : state === "disabled" ? "Public-source discovery is disabled for this workspace."
            : state === "degraded" || state === "partial" ? "Public search may return fewer results while some search engines are unavailable."
                : "";
    if (notice.textContent !== text)
        notice.textContent = text;
    notice.hidden = !text || imageMode;
}
async function loadCases(background = false) {
    if (!viewer)
        return;
    const revision = ++caseRevision;
    const query = caseFilter.value.trim();
    try {
        const data = await api(`/cases?archived=${browsingArchive}&query=${encodeURIComponent(query)}`);
        if (revision !== caseRevision || !viewer)
            return;
        const list = byId("case-list");
        if (background && sidebarCases?.length === data.cases.length && data.cases.every((item, i) => {
            const previous = sidebarCases?.[i];
            return previous?.id === item.id && previous.title === item.title;
        }))
            return;
        const focused = document.activeElement?.dataset.caseId;
        sidebarCases = data.cases;
        byId("case-count").textContent = `${data.cases.length} ${data.cases.length === 1 ? "case" : "cases"}`;
        list.replaceChildren(...data.cases.map(item => {
            const control = el("button", "case-link", icon("case"), el("span", "", item.title));
            control.type = "button";
            control.setAttribute("aria-current", String(view?.case.id === item.id));
            control.dataset.caseId = item.id;
            control.title = item.title;
            control.addEventListener("click", () => {
                if (browse.getAttribute("aria-expanded") === "true") {
                    browse.setAttribute("aria-expanded", "false");
                    browse.focus({ preventScroll: true });
                }
                if (view?.case.id !== item.id)
                    void openCase(item.id);
            });
            return el("div", "case-nav-row", control, menu({ name: "Actions for " + item.title, choices: caseActions(item, true), compact: true }));
        }));
        if (focused)
            list.querySelector(`[data-case-id="${focused}"]`)?.focus({ preventScroll: true });
        if (!data.cases.length)
            list.append(el("p", "empty-line", query ? "No matching cases." : "No cases here yet."));
        if (!view && !openingCase) {
            const requested = requestedCase();
            const remembered = rememberedCase();
            const initial = data.cases.find(item => item.id === (requested || remembered)) || data.cases[0];
            if (initial && !query && !browsingArchive)
                void openCase(initial.id);
            else
                emptyCase();
        }
    }
    catch (error) {
        if (revision !== caseRevision)
            return;
        if (error instanceof ApiError && error.status === 401)
            setViewer(null);
        else if (error instanceof ApiError && error.status === 428)
            await resolveEntrance(true);
        else if (!background) {
            sidebarCases = null;
            byId("case-list").replaceChildren(el("p", "error", errorMessage(error)));
        }
    }
}
function emptyCase() {
    viewArea.replaceChildren(el("section", "empty-case", el("h1", "", "Start an investigation"), el("p", "", "Keep claims, sources and reports together. Only you and the teammates you assign can open this case."), button("Create case", "plus", "primary", () => byId("new-case").click())));
}
let openRevision = 0;
let openingCase;
async function openCase(id) {
    if (!viewer)
        return;
    const revision = ++openRevision;
    openingCase?.abort();
    const request = new AbortController();
    openingCase = request;
    closeRun();
    view = null;
    const existing = byId("case-list").querySelector("[aria-current=true]");
    existing?.setAttribute("aria-current", "false");
    const loading = el("p", "glass panel hint", "Opening case…");
    loading.setAttribute("role", "status");
    viewArea.replaceChildren(loading);
    try {
        const next = await api(`/cases/${id}`, { signal: request.signal });
        if (revision !== openRevision || !viewer)
            return;
        view = next;
        browse.setAttribute("aria-expanded", "false");
        rememberCase(id);
        history.replaceState(null, "", `#case=${id}`);
        for (const link of document.querySelectorAll(".case-link")) {
            link.setAttribute("aria-current", String(link.dataset.caseId === id));
        }
        renderCase(next);
        if (next.runs.length)
            void openRun(next.runs[0]);
    }
    catch (error) {
        if (!request.signal.aborted && revision === openRevision) {
            viewArea.replaceChildren(el("section", "glass panel form-stack", el("p", "error", errorMessage(error)), button("Retry opening case", undefined, "secondary", () => void openCase(id))));
        }
    }
    finally {
        if (openingCase === request)
            openingCase = undefined;
    }
}
let refreshRevision = 0;
async function refreshCase(id) {
    const revision = openRevision;
    const request = ++refreshRevision;
    const updated = await api(`/cases/${id}`);
    if (revision === openRevision && request === refreshRevision && view?.case.id === id) {
        const previous = view;
        const newer = updated.runs.find(run => run.id === selected?.id);
        if (newer && selected && newer.cursor < selected.cursor)
            Object.assign(newer, selected);
        view = updated;
        if (updated.runs.length !== previous.runs.length || updated.runs.some((run, index) => {
            const before = previous.runs[index];
            return run.id !== before.id || run.state !== before.state;
        }))
            renderRunList();
        const archiveChanged = updated.case.archived !== previous.case.archived;
        if (updated.case.title !== previous.case.title || updated.case.notes !== previous.case.notes || archiveChanged) {
            byId("case-heading").replaceWith(caseHeading(updated.case));
        }
        if (archiveChanged) {
            byId("compose-area").replaceChildren(composer(updated.case));
            updateDiscoveryNotice();
        }
        if (archiveChanged || updated.members.length !== previous.members.length)
            updateCaseToolbar(updated);
    }
    return updated;
}
async function pollCase() {
    if (!view || pollingCase)
        return;
    const id = view.case.id;
    const revision = openRevision;
    pollingCase = true;
    try {
        const current = await refreshCase(id);
        if (revision !== openRevision || view !== current)
            return;
        if (!selected && current.runs.length)
            void openRun(current.runs[0]);
        else if (selected && !terminal.has(selected.state)) {
            const latest = current.runs.find(run => run.id === selected?.id);
            if (latest && (terminal.has(latest.state) || !stream || stream.readyState === EventSource.CLOSED)) {
                void openRun(latest);
            }
        }
    }
    catch (error) {
        if (revision === openRevision && error instanceof ApiError && error.status === 404) {
            closeRun();
            view = null;
            clearRememberedCase();
            history.replaceState(null, "", location.pathname);
            byId("dialog").close();
            emptyCase();
            void loadCases();
            toast("This case is no longer available to your account.");
        }
    }
    finally {
        pollingCase = false;
    }
}
function caseHeading(item) {
    const title = el("div", "", el("div", "eyebrow", icon(item.archived ? "archive" : "lock"), item.archived ? "Archived case" : "Restricted case"), el("h1", "", item.title), item.notes && el("p", "", item.notes));
    title.id = "case-heading";
    return title;
}
function renderCase(current) {
    const toolbar = el("div", "actions");
    toolbar.id = "case-toolbar";
    const head = el("section", "case-top", caseHeading(current.case), toolbar);
    const results = el("div", "");
    results.id = "report-region";
    results.tabIndex = -1;
    results.hidden = true;
    const runList = el("div", "run-list");
    runList.id = "run-list";
    const compose = el("div", "", composer(current.case));
    compose.id = "compose-area";
    const main = el("div", "case-main", compose, results, el("section", "glass panel", el("div", "panel-head", el("h2", "", icon("history"), "Investigations")), runList));
    const live = el("aside", "glass panel");
    live.id = "live-pane";
    live.setAttribute("aria-label", "Live investigation activity");
    viewArea.replaceChildren(head, el("div", "case-columns", main, live));
    updateDiscoveryNotice();
    updateCaseToolbar(current);
    renderRunList();
    drawLive();
}
function updateCaseToolbar(current) {
    const bar = document.getElementById("case-toolbar");
    if (!bar)
        return;
    const id = current.case.id;
    const version = `${id}:${current.case.archived}:${current.case.can_manage}`;
    if (bar.dataset.caseActions === version)
        return;
    bar.dataset.caseActions = version;
    bar.replaceChildren(button("Share", "people", "secondary", () => void shareCase(id)), button("Graph", "graph", "secondary", () => caseGraph(id, async (runId) => {
        try {
            const run = view?.runs.find(item => item.id === runId) ?? await api(`/runs/${runId}`);
            if (view?.case.id === id)
                await openRun(run, true);
        }
        catch (error) {
            toast(errorMessage(error));
        }
    })));
    bar.append(menu({ name: "Case actions", caption: "Case actions", choices: caseActions(current.case) }));
}
async function shareCase(id) {
    try {
        const current = view?.case.id === id ? view : await api(`/cases/${id}`);
        casePeople(current, () => refreshCase(id));
    }
    catch (error) {
        toast(errorMessage(error));
    }
}
function caseActions(item, includeShare = false) {
    const id = item.id;
    const actions = [{ label: "Activity", glyph: "activity", run: () => { void caseActivity(id); } }];
    if (includeShare)
        actions.unshift({ label: "Share case", glyph: "people", run: () => void shareCase(id) });
    if (item.can_manage) {
        actions.push({ label: "Rename case", glyph: "edit", run: () => editCase(view?.case.id === id ? view.case : item, changed => {
                void loadCases();
                void refreshCase(changed).catch(error => toast(errorMessage(error)));
            }) });
        if (!item.archived)
            actions.push({ label: "Import history", glyph: "batch", run: () => importHistory(id, async () => {
                    if (view?.case.id === id)
                        await openCase(id);
                }) });
        actions.push({ label: item.archived ? "Restore case" : "Archive case", glyph: "archive", run: async () => {
                try {
                    const saved = await send(`/cases/${id}`, "PATCH", { archived: !item.archived });
                    if (view?.case.id === id) {
                        await openCase(id);
                        if (view?.case.id === id)
                            showArchive(saved.archived);
                    }
                    await loadCases();
                    toast(saved.archived ? "Case archived." : "Case restored.");
                }
                catch (error) {
                    toast(errorMessage(error));
                }
            } });
        actions.push({ label: "Delete case", glyph: "trash", run: () => confirmCaseDeletion(view?.case.id === id ? view.case : item, () => {
                if (view?.case.id === id) {
                    openRevision++;
                    closeRun();
                    view = null;
                    clearRememberedCase();
                    history.replaceState(null, "", location.pathname);
                    emptyCase();
                }
                void loadCases();
                toast("Case deleted.");
            }) });
    }
    return actions;
}
function composer(current) {
    const header = el("div", "panel-head", el("h2", "", "New investigation"));
    if (current.archived)
        return el("section", "glass panel", header, el("p", "hint", "Restore this case to start another investigation."));
    const group = el("div", "mode-tabs");
    group.setAttribute("role", "tablist");
    group.setAttribute("aria-label", "Investigation input");
    const inputPanel = el("div", "form-stack");
    const feedback = el("p", "error");
    feedback.setAttribute("role", "alert");
    feedback.hidden = true;
    const options = el("div", "options");
    const discoveryNotice = el("p", "hint");
    discoveryNotice.id = "discovery-notice";
    discoveryNotice.hidden = true;
    const web = checkbox("Search the public web", true);
    const ai = checkbox("Use team-enabled AI", true);
    const vision = checkbox("Allow cloud inspection of this image");
    options.append(web.element, ai.element, vision.element);
    const submit = button("Start investigation", "arrow", "primary");
    submit.type = "submit";
    const draft = new Map();
    if (incomingClaim) {
        draft.set("claim", incomingClaim);
        incomingClaim = "";
    }
    let active = "claim";
    let fieldNode;
    let requestKey = null;
    let attachmentId = null;
    let saving = false;
    const tabs = modes.map((mode, index) => {
        const tab = el("button", "", icon(mode.icon), mode.title);
        tab.type = "button";
        tab.id = `mode-tab-${mode.kind}`;
        tab.setAttribute("role", "tab");
        tab.setAttribute("aria-controls", "input-panel");
        tab.addEventListener("click", () => activate(mode.kind));
        tab.addEventListener("keydown", event => {
            const next = { ArrowRight: (index + 1) % modes.length, ArrowLeft: (index + modes.length - 1) % modes.length,
                Home: 0, End: modes.length - 1 }[event.key];
            if (next !== undefined) {
                event.preventDefault();
                activate(modes[next].kind);
                tabs[next].focus();
            }
        });
        return tab;
    });
    group.append(...tabs);
    function clearError() { feedback.textContent = ""; feedback.hidden = true; fieldNode?.removeAttribute("aria-invalid"); }
    const uploader = input("file");
    uploader.accept = "image/jpeg,image/png,image/webp,image/gif,image/bmp";
    const imageField = field("Image attachment", uploader, "run-input");
    const imageHint = el("p", "hint", "JPEG, PNG, WebP, GIF or BMP · 10 MB maximum");
    uploader.addEventListener("change", () => {
        attachmentId = null;
        requestKey = null;
        clearError();
    });
    function activate(kind) {
        if (saving || (fieldNode && kind === active))
            return;
        active = kind;
        requestKey = null;
        const currentMode = modes.find(mode => mode.kind === kind);
        for (const tab of tabs) {
            const selected = tab.id === `mode-tab-${active}`;
            tab.setAttribute("aria-selected", String(selected));
            tab.tabIndex = selected ? 0 : -1;
        }
        inputPanel.id = "input-panel";
        inputPanel.setAttribute("role", "tabpanel");
        inputPanel.setAttribute("aria-labelledby", `mode-tab-${active}`);
        if (active === "image") {
            fieldNode = uploader;
            inputPanel.replaceChildren(imageField, imageHint);
        }
        else {
            const useTextarea = ["claim", "text", "batch"].includes(active);
            fieldNode = useTextarea ? el("textarea") : input("url");
            fieldNode.placeholder = currentMode.placeholder;
            fieldNode.maxLength = active === "claim" ? 2000 : active === "text" ? 30000 : active === "batch" ? 10000 : 2048;
            fieldNode.value = draft.get(active) || "";
            fieldNode.addEventListener("input", () => {
                draft.set(active, fieldNode.value);
                requestKey = null;
                clearError();
            });
            inputPanel.replaceChildren(field(active === "batch" ? "Public links" : active === "claim" ? "Claim to verify"
                : active === "text" ? "Source text" : "Public URL", fieldNode, "run-input"));
            if (active === "claim") {
                const examples = el("div", "examples");
                for (const [name, sample] of [["James Webb orbit", "The James Webb Space Telescope orbits the Sun near its second Lagrange point."],
                    ["Great Wall visibility", "The Great Wall of China is visible from the Moon with the naked eye."]]) {
                    examples.append(button(name, undefined, "secondary", () => {
                        fieldNode.value = sample;
                        fieldNode.dispatchEvent(new Event("input"));
                        fieldNode.focus();
                    }));
                }
                inputPanel.append(examples);
            }
        }
        fieldNode.setAttribute("aria-describedby", "mode-hint run-error");
        const hint = el("p", "hint", currentMode.hint);
        hint.id = "mode-hint";
        inputPanel.append(hint);
        web.element.hidden = active === "image";
        vision.element.hidden = active !== "image";
        updateDiscoveryNotice();
        clearError();
    }
    for (const control of [web.input, ai.input, vision.input])
        control.addEventListener("change", () => { requestKey = null; });
    feedback.id = "run-error";
    const form = el("form", "form-stack", group, inputPanel, feedback, discoveryNotice, el("footer", "form-bottom", options, submit));
    form.noValidate = true;
    function setSaving(busy) {
        saving = busy;
        form.setAttribute("aria-busy", String(busy));
        group.inert = inputPanel.inert = options.inert = busy;
        submit.disabled = busy;
        submit.replaceChildren(busy ? "Queuing…" : "Start investigation", icon("arrow"));
    }
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (saving)
            return;
        clearError();
        const kind = active;
        try {
            const file = uploader.files?.[0];
            const text = fieldNode.value.trim();
            if (kind === "image" && !file)
                throw new Error("Choose an image to inspect.");
            if (file && kind === "image" && file.size > 10 * 1024 * 1024)
                throw new Error("Choose an image that is 10 MB or smaller.");
            if (kind === "claim" && text.length < 10)
                throw new Error("Enter a claim with at least 10 characters.");
            if (kind === "text" && text.length < 20)
                throw new Error("Enter at least 20 characters of text.");
            const values = kind === "image" ? [] : kind === "batch" ? text.split(/\r?\n/).map(value => value.trim()).filter(Boolean) : [text];
            if (kind === "batch" && (values.length < 1 || values.length > 5))
                throw new Error("Paste between one and five public URLs.");
            if (["link", "batch"].includes(kind) && values.some(value => !/^https?:\/\//i.test(value))) {
                throw new Error("Enter complete HTTP or HTTPS links.");
            }
            setSaving(true);
            if (kind === "image" && file && !attachmentId) {
                const multipart = new FormData();
                multipart.set("file", file);
                attachmentId = (await api(`/cases/${current.id}/attachments`, { method: "POST", body: multipart })).id;
            }
            requestKey = requestKey ?? crypto.randomUUID().replaceAll("-", "");
            const run = await send(`/cases/${current.id}/runs`, "POST", {
                kind, values, attachment_id: kind === "image" ? attachmentId : null, request_key: requestKey,
                web: kind !== "image" && web.input.checked, allow_ai: ai.input.checked,
                allow_vision: !vision.element.hidden && vision.input.checked,
            });
            requestKey = null;
            if (view?.case.id === current.id) {
                refreshRevision++;
                view.runs = [run, ...view.runs.filter(item => item.id !== run.id)];
                void openRun(run);
                renderRunList();
            }
            void loadCases();
            toast("Investigation queued.");
        }
        catch (error) {
            feedback.hidden = false;
            feedback.textContent = errorMessage(error);
            fieldNode.setAttribute("aria-invalid", "true");
        }
        finally {
            setSaving(false);
            if (!feedback.hidden)
                fieldNode.focus();
        }
    });
    activate("claim");
    return el("section", "glass panel", header, form);
}
function renderRunList() {
    const list = document.getElementById("run-list");
    if (!list || !view)
        return;
    list.replaceChildren(...view.runs.map(run => {
        const entry = el("button", "run-link", el("span", "", run.label || label(run.kind), el("small", "", time(run.created_at))), badge(run.state === "completed" ? "report_ready" : run.state));
        entry.type = "button";
        entry.setAttribute("aria-current", String(run.id === selected?.id));
        entry.addEventListener("click", () => void openRun(run));
        return entry;
    }));
    if (!view.runs.length)
        list.append(el("p", "empty-line", "Runs will appear here as soon as you submit an investigation."));
}
function closeRun() {
    selection++;
    stream?.close();
    stream = null;
    streamError = false;
    selected = null;
    report = null;
    reportError = "";
    feed = new Map();
}
async function openRun(run, revealReport = false) {
    if (view?.case.id !== run.case_id)
        return;
    closeRun();
    selected = { ...run };
    const stamp = selection;
    streamLabel = "Connecting to timeline";
    renderRunList();
    drawLive();
    drawReport();
    const startedComplete = run.state === "completed";
    const loadingReport = startedComplete ? getReport(stamp, run) : undefined;
    try {
        const page = await api(`/runs/${run.id}/events?once=true`);
        if (stamp !== selection || !selected)
            return;
        for (const event of page.events)
            applyEvent(event);
        selected.state = page.state;
        const cursor = page.events.at(-1)?.seq || 0;
        if (terminal.has(page.state) && cursor >= page.cursor) {
            streamLabel = "Timeline saved";
            if (!startedComplete)
                void getReport(stamp, selected);
        }
        else
            openStream(run.id, cursor, stamp);
        renderRunList();
        drawLive();
    }
    catch (error) {
        if (stamp !== selection)
            return;
        streamLabel = errorMessage(error);
        streamError = true;
        drawLive();
    }
    if (revealReport && loadingReport) {
        await loadingReport;
        if (stamp !== selection)
            return;
        const region = document.getElementById("report-region");
        if (region && !region.hidden) {
            region.focus({ preventScroll: true });
            region.scrollIntoView({ block: "start" });
        }
    }
}
function applyEvent(event) {
    if (!selected || feed.has(event.seq))
        return;
    feed.set(event.seq, event);
    selected.cursor = Math.max(selected.cursor, event.seq);
    selected.stage = event.stage;
    if (event.type === "started" || event.type === "worker_recovered") {
        selected.state = "running";
        selected.started_at ??= event.at;
        if (typeof event.details.attempt === "number")
            selected.attempt = event.details.attempt;
    }
    if (event.type === "cancel_requested")
        selected.state = "cancelling";
    if (["completed", "failed", "canceled"].includes(event.type)) {
        selected.state = event.type;
        selected.finished_at = event.at;
    }
    const item = view?.runs.find(run => run.id === selected?.id);
    if (item)
        Object.assign(item, selected);
}
function openStream(id, cursor, stamp) {
    stream = events(id, cursor);
    const active = stream;
    let pendingFrame = false;
    function updateActivity() {
        if (pendingFrame)
            return;
        pendingFrame = true;
        requestAnimationFrame(() => {
            pendingFrame = false;
            if (stamp === selection)
                drawLive();
        });
    }
    active.onopen = () => {
        if (stamp !== selection)
            return;
        streamLabel = "Live connection";
        streamError = false;
        updateActivity();
    };
    active.addEventListener("run", event => {
        if (stamp !== selection)
            return;
        const before = selected?.state;
        applyEvent(JSON.parse(event.data));
        if (before !== selected?.state)
            renderRunList();
        updateActivity();
    });
    active.addEventListener("end", () => {
        active.close();
        if (stamp !== selection || !selected)
            return;
        streamLabel = "Timeline saved";
        streamError = false;
        updateActivity();
        void getReport(stamp, selected);
    });
    active.addEventListener("access", () => {
        active.close();
        if (stamp !== selection)
            return;
        closeRun();
        view = null;
        emptyCase();
        toast("Access to this investigation ended.");
        void loadCases();
    });
    active.onerror = () => {
        if (stamp !== selection)
            return;
        streamLabel = "Connection interrupted · Reconnecting";
        streamError = true;
        updateActivity();
    };
}
async function getReport(stamp, run) {
    if (run.state !== "completed")
        return;
    try {
        const response = await api(`/runs/${run.id}/report`);
        if (stamp !== selection)
            return;
        report = response.report;
        drawReport();
    }
    catch (error) {
        if (stamp !== selection)
            return;
        reportError = errorMessage(error);
        drawReport();
    }
}
function drawReport() {
    const region = document.getElementById("report-region");
    if (!region)
        return;
    region.hidden = !report && !reportError;
    if (report && selected && selected.case_id === view?.case.id)
        region.replaceChildren(reportView(report, selected.id, selected.case_id, education));
    else if (reportError)
        region.replaceChildren(el("p", "glass panel error", reportError));
    else
        region.replaceChildren();
}
function refreshClock() {
    const clock = document.getElementById("run-clock");
    if (clock && selected)
        clock.textContent = duration(selected.started_at, selected.finished_at);
}
function drawLive() {
    const panel = document.getElementById("live-pane");
    if (!panel)
        return;
    const focusAction = document.activeElement?.dataset.liveAction;
    const previousLogOpen = panel.querySelector("details")?.open ?? true;
    const focusedSummary = panel.querySelector("summary") === document.activeElement;
    const run = selected;
    const title = el("header", "status-head", el("h2", "", "Research activity"), badge(run?.state === "completed" ? "report_ready" : run?.state || "ready", true));
    const currentStage = stages.findIndex(stage => stage.id === run?.stage);
    const visited = new Set([...feed.values()].map(event => event.stage));
    const skipped = new Set([...feed.values()].filter(event => event.type === "skipped").map(event => event.stage));
    const stageList = el("ol", "stage-list", ...stages.map((stage, index) => {
        const row = el("li", "", el("span", "stage-icon", icon(stage.icon)), stage.name);
        row.dataset.state = run?.state === "failed" && currentStage === index ? "failed" :
            run?.state === "canceled" && currentStage === index ? "canceled" : skipped.has(stage.id) ? "skipped" :
                run && !terminal.has(run.state) && currentStage === index ? "active" : visited.has(stage.id) ? "done" : "waiting";
        if (["skipped", "canceled", "failed"].includes(row.dataset.state))
            row.append(badge(row.dataset.state));
        if (row.dataset.state === "active")
            row.setAttribute("aria-current", "step");
        return row;
    }));
    if (!run) {
        panel.replaceChildren(title, stageList, el("p", "hint", "Start an investigation to see agent activity and provider outcomes."));
        return;
    }
    const list = [...feed.values()].sort((a, b) => a.seq - b.seq);
    const captured = list.filter(event => event.type === "source_result" && event.details.status === "captured").length;
    const candidates = list.filter(event => event.stage === "search" && typeof event.details.candidates === "number")
        .reduce((sum, event) => sum + Number(event.details.new_candidates ?? event.details.candidates), 0);
    const clock = el("span", "", duration(run.started_at, run.finished_at));
    clock.id = "run-clock";
    const stats = metrics([["Elapsed", "—"], ["Candidate links", candidates], ["Captured", captured]]);
    stats.querySelector("dd")?.replaceChildren(clock);
    const activity = el("p", streamError ? "error" : "hint", streamLabel);
    const timeline = (entries) => el("ol", "timeline", ...entries.map(event => {
        const details = event.details;
        const meta = [details.provider, details.model, details.domain,
            typeof details.page === "number" ? `Page ${details.page}` : "",
            typeof details.status === "string" ? label(details.status) : "", details.query]
            .filter(value => typeof value === "string" && value).join(" · ");
        const elapsed = Math.max(0, event.at - (list[0]?.at ?? event.at));
        const stamp = el("time", "", `+${elapsed < 10 ? elapsed.toFixed(1) : Math.floor(elapsed)}s`);
        stamp.dateTime = new Date(event.at * 1000).toISOString();
        stamp.title = time(event.at, true);
        return el("li", "", stamp, el("div", "event-description", event.message, meta && el("small", "", meta)));
    }));
    const full = list.length > 6 ? button("View full timeline", "history", "secondary", () => {
        popup("Investigation timeline", timeline(list), "scroll");
    }) : null;
    if (full)
        full.dataset.liveAction = "show-events";
    const log = el("details", "", el("summary", "", `Event timeline · ${list.length}`), timeline(list.slice(-6)), full);
    log.open = previousLogOpen;
    const canCancel = viewer?.id === view?.case.owner_id || viewer?.id === run.author_id;
    const cancel = canCancel && ["queued", "running"].includes(run.state) ? button("Cancel run", "close", "secondary", async () => {
        try {
            const result = await send(`/runs/${run.id}/cancel`, "POST", {});
            if (selected?.id !== result.id)
                return;
            selected = result;
            drawLive();
        }
        catch (error) {
            toast(errorMessage(error));
        }
    }) : null;
    if (cancel)
        cancel.dataset.liveAction = "cancel";
    panel.replaceChildren(title, stageList, stats, el("div", "row", activity, cancel), log);
    if (focusedSummary)
        log.querySelector("summary")?.focus({ preventScroll: true });
    if (focusAction)
        panel.querySelector(`[data-live-action="${focusAction}"]`)?.focus({ preventScroll: true });
}
async function resolveEntrance(checkSession = false) {
    const fragment = location.hash.slice(1);
    if (policyId(fragment) && !byId("dialog").open)
        void policy(fragment);
    const params = new URLSearchParams(fragment);
    const recovery = params.get("recover-password");
    const token = recovery || params.get("sign-in");
    const selectionText = params.get("investigate");
    const linkedCase = requestedCase();
    if (selectionText)
        incomingClaim = selectionText.slice(0, 2000);
    if (token || selectionText)
        history.replaceState(null, "", location.pathname);
    if (!checkSession && !token) {
        if (linkedCase && viewer && view?.case.id !== linkedCase) {
            await openCase(linkedCase);
            void loadCases();
        }
        else if (selectionText && view) {
            renderCase(view);
            drawReport();
        }
        return;
    }
    try {
        const result = token
            ? await send("/auth/exchange", "POST", { token })
            : await api("/session");
        presentEntrance(result, linkedCase, Boolean(recovery) || Boolean(token && !result.has_password));
    }
    catch (error) {
        if (viewer)
            toast(errorMessage(error));
        else {
            setViewer(null);
            byId("sign-message").classList.add("error");
            byId("sign-message").textContent = errorMessage(error);
        }
    }
}
const library = "../vendor/liquid-glass.js";
void import(library).then(({ createGlass, createSpring }) => {
    const reducedGlass = matchMedia("(prefers-reduced-transparency: reduce), (prefers-contrast: more)");
    const animate = matchMedia("(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)");
    const stage = byId("entry-stage");
    const skin = stage.querySelector(".glass-skin");
    const jewel = stage.querySelector(".glass-jewel");
    const flare = stage.querySelector(".flare");
    const layers = [];
    const light = createSpring(0, (position) => {
        flare.style.translate = `${position * 14}px ${position * -10.5}px`;
        jewel.style.backgroundPosition = `${50 + position * 40}% center`;
    }, { stiffness: 120, damping: 22 });
    function updateGlass() {
        for (const layer of layers.splice(0))
            layer.destroy();
        if (reducedGlass.matches)
            return;
        layers.push(createGlass(skin, {
            fit: true, radius: parseFloat(getComputedStyle(skin).borderRadius),
            refraction: 21, bezel: .21, chroma: .12, specularWidth: 1.3, specular: .35,
        }));
        layers.push(createGlass(jewel, {
            fit: true, radius: parseFloat(getComputedStyle(jewel).borderRadius),
            refraction: 9, bezel: .84, chroma: .12, specularWidth: 1.65, specular: .68,
        }));
    }
    stage.addEventListener("pointermove", event => {
        if (!animate.matches || reducedGlass.matches || event.pointerType !== "mouse")
            return;
        light.set(event.clientX / innerWidth - event.clientY / innerHeight);
    });
    stage.addEventListener("pointerleave", () => light.set(0));
    animate.addEventListener("change", () => light.set(0, { immediate: true }));
    reducedGlass.addEventListener("change", updateGlass);
    updateGlass();
}).catch(() => { });
window.addEventListener("hashchange", () => void resolveEntrance());
void resolveEntrance(true);
