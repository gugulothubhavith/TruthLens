import { api, send } from "./api.js";
import { badge, button, byId, checkbox, el, errorMessage, field, input, label, metrics, time, webLink } from "./dom.js";
import { fold, verdictBadge } from "./report.js";
import { menu } from "./menu.js";
const dialog = byId("dialog");
const body = byId("dialog-body");
const title = byId("dialog-title");
let revision = 0;
let toastTimer;
byId("close-dialog").addEventListener("click", () => dialog.close());
dialog.addEventListener("close", () => {
    if (dialog.open)
        return;
    revision++;
    dialog.querySelector("video")?.pause();
    body.replaceChildren();
    document.body.append(byId("toast"));
});
export function toast(message) {
    const node = byId("toast");
    (dialog.open ? dialog : document.body).append(node);
    node.textContent = message;
    node.hidden = false;
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => { node.hidden = true; }, 4200);
}
export function popup(heading, content, layout = "default") {
    const token = ++revision;
    dialog.classList.remove("graph-dialog");
    dialog.classList.toggle("document-dialog", layout === "document");
    dialog.classList.toggle("scroll-dialog", layout === "scroll");
    if (layout !== "default")
        body.tabIndex = 0;
    else
        body.removeAttribute("tabindex");
    title.textContent = heading;
    body.replaceChildren(content);
    if (!dialog.open)
        dialog.showModal();
    else
        byId("close-dialog").focus({ preventScroll: true });
    dialog.scrollTop = 0;
    body.scrollTop = 0;
    return (next) => {
        if (dialog.open && token === revision) {
            body.replaceChildren(next);
            dialog.scrollTop = 0;
            body.scrollTop = 0;
        }
    };
}
async function display(heading, request, render, layout) {
    const set = popup(heading, el("p", "hint", "Loading…"), layout);
    try {
        set(render(await request));
    }
    catch (error) {
        set(el("p", "error", errorMessage(error)));
    }
}
function message() {
    const node = el("p", "error");
    node.setAttribute("role", "status");
    return node;
}
function bindForm(form, action, feedback, request, success) {
    action.type = "submit";
    form.addEventListener("submit", event => {
        event.preventDefault();
        if (action.disabled)
            return;
        action.disabled = true;
        feedback.textContent = "";
        request().then(success).catch(error => {
            feedback.textContent = errorMessage(error);
        }).finally(() => { action.disabled = false; });
    });
}
export function editCase(current, saved) {
    const name = input("text", "Name this investigation", current?.title ?? "");
    name.required = true;
    name.maxLength = 160;
    const note = el("textarea");
    note.maxLength = 4000;
    note.placeholder = "Add context for assigned teammates";
    note.value = current?.notes ?? "";
    const submit = button(current ? "Save case" : "Create case", "arrow", "primary");
    const feedback = message();
    const form = el("form", "form-stack", field("Case name", name, "case-name"), field("Case notes", note, "case-note"), submit, feedback);
    bindForm(form, submit, feedback, () => send(current ? `/cases/${current.id}` : "/cases", current ? "PATCH" : "POST", { title: name.value, notes: note.value }), result => {
        dialog.close();
        saved(result.id);
    });
    popup(current ? "Rename or edit case" : "Create a private case", form);
    name.focus();
}
export function casePeople(view, refresh) {
    const link = new URL(location.pathname, location.origin);
    link.hash = new URLSearchParams({ case: view.case.id }).toString();
    const address = input("url", "", link.href);
    address.readOnly = true;
    const copyMessage = el("p", "account-message");
    copyMessage.setAttribute("role", "status");
    const copy = button("Copy case link", "link", "secondary", async () => {
        try {
            await navigator.clipboard.writeText(link.href);
            copyMessage.textContent = "Private case link copied.";
        }
        catch {
            address.focus();
            address.select();
            copyMessage.textContent = "Link selected. Copy it with your device’s Copy command.";
        }
    });
    const sharing = el("div", "form-stack", field("Private case link", address, "case-share-link"), el("p", "hint", "Only the case owner and assigned workspace members can open this link."), el("div", "actions", copy), copyMessage);
    const access = el("div", "form-stack");
    function panel(current) {
        const people = el("div", "list");
        for (const teammate of current.members) {
            const row = el("div", "entry-card", el("strong", "", teammate.name), el("p", "", teammate.email, " · ", teammate.id === current.case.owner_id ? "Case owner" : teammate.active ? "Assigned" : "Access revoked"));
            if (current.case.can_manage && teammate.id !== current.case.owner_id) {
                row.append(button("Remove from case", undefined, "secondary", async () => {
                    try {
                        await api(`/cases/${current.case.id}/members/${teammate.id}`, { method: "DELETE" });
                        access.replaceChildren(panel(await refresh()));
                    }
                    catch (error) {
                        toast(errorMessage(error));
                    }
                }));
            }
            people.append(row);
        }
        if (!current.case.can_manage)
            return people;
        const email = input("email", "teammate@team.org");
        email.required = true;
        const submit = button("Assign teammate", "plus", "primary");
        const feedback = message();
        const form = el("form", "form-stack", field("Workspace member email", email, "assign-email"), submit, feedback);
        bindForm(form, submit, feedback, () => send(`/cases/${current.case.id}/members`, "PUT", { email: email.value }), async () => {
            access.replaceChildren(panel(await refresh()));
            toast("Teammate assigned. You can now send them the case link.");
        });
        return el("div", "", people, form);
    }
    access.append(panel(view));
    popup("Share case", el("div", "form-stack", sharing, el("h3", "", "People with access"), access));
}
export function confirmCaseDeletion(item, removed) {
    const feedback = message();
    const remove = button("Delete case", "trash", "danger-button", async () => {
        remove.disabled = cancel.disabled = true;
        feedback.textContent = "";
        try {
            await api(`/cases/${item.id}`, { method: "DELETE" });
            dialog.close();
            removed();
        }
        catch (error) {
            feedback.textContent = errorMessage(error);
            remove.disabled = cancel.disabled = false;
        }
    });
    const cancel = button("Keep case", undefined, "secondary", () => dialog.close());
    popup("Permanently delete this case?", el("div", "form-stack", el("strong", "", item.title), el("p", "", "This removes the case, its investigations, reports, attachments and access history."), el("div", "actions", cancel, remove), feedback));
    cancel.focus({ preventScroll: true });
}
export function systemStatus() {
    const panel = el("div", "form-stack", el("p", "hint", "Checking services…"));
    const checks = el("div", "form-stack");
    popup("Workspace status", el("div", "form-stack", panel, checks), "scroll");
    return function update(status) {
        if (!panel.isConnected)
            return;
        if (!status) {
            panel.replaceChildren(el("p", "error", "The workspace is unreachable. Retrying automatically."));
            return;
        }
        function provider(name, data) {
            const detail = data.last_outcome && data.last_signal
                ? el("p", "hint", "Last run: ", label(data.last_outcome), " · ", time(data.last_signal)) : null;
            const note = data.state === "partial" ? "Search returned results. Some upstream engines did not respond."
                : data.state === "configured" ? "Awaiting a successful check on the configured model."
                    : data.state === "not_configured" ? "The server needs a provider key."
                        : data.state === "degraded" && data.last_outcome === "model_unavailable" ? "The configured model is unavailable."
                            : "";
            return el("article", "service-row", el("div", "", el("strong", "", name), data.model && el("p", "hint provider-model", data.model), detail, note && el("p", "hint", note)), badge(data.state, true));
        }
        const { worker, queue } = status;
        const workers = el("article", "service-row", el("div", "", el("strong", "", "Investigation worker"), el("p", "hint", worker.last_signal ? "Heartbeat at " + time(worker.last_signal, true) : "Waiting for a heartbeat")), badge(worker.state, true));
        const providers = [provider("SearchGrid", status.searchgrid), provider("NVIDIA NIM", status.nvidia)];
        panel.replaceChildren(workers, ...providers);
        if (queue)
            panel.append(metrics(["queued", "running", "cancelling"].map(state => [label(state), queue[state] ?? 0])));
        panel.append(el("p", "hint", "Updated " + time(Date.now() / 1000, true)));
        if (queue && !checks.childElementCount) {
            for (const [name, title] of [["searchgrid", "SearchGrid"], ["nvidia", "NVIDIA NIM"]]) {
                const feedback = message();
                const check = button("Check " + title, undefined, "secondary", async () => {
                    check.disabled = true;
                    feedback.textContent = "Running a test with sample data…";
                    try {
                        const result = await send(`/admin/provider-check/${name}`, "POST", {});
                        feedback.textContent = [
                            label(result.state),
                            result.candidates === undefined ? "" : `${result.candidates} candidates`,
                            result.elapsed_ms === undefined ? "" : `${(result.elapsed_ms / 1000).toFixed(1)} s`,
                        ].filter(Boolean).join(" · ");
                    }
                    catch (error) {
                        feedback.textContent = errorMessage(error);
                    }
                    finally {
                        check.disabled = false;
                    }
                });
                feedback.classList.add("hint");
                checks.append(el("div", "form-stack", check, feedback));
            }
        }
    };
}
export function methodology() {
    const video = el("video", "method");
    video.preload = "none";
    video.playsInline = true;
    video.src = "/static/assets/evidence-trail.mp4";
    video.poster = "/static/assets/evidence-trail-poster.webp";
    video.setAttribute("aria-label", "Silent animation of the research method. A written explanation follows.");
    const mediaFeedback = message();
    const play = button("Play animation", undefined, "secondary", async () => {
        if (!video.paused)
            video.pause();
        else {
            try {
                await video.play();
            }
            catch {
                mediaFeedback.textContent = "The animation could not be played.";
            }
        }
    });
    const seek = input("range");
    seek.min = "0";
    seek.max = "0";
    seek.step = "0.1";
    seek.disabled = true;
    seek.setAttribute("aria-label", "Animation position");
    video.addEventListener("loadedmetadata", () => {
        if (Number.isFinite(video.duration) && video.duration > 0) {
            seek.max = String(video.duration);
            seek.disabled = false;
        }
    });
    video.addEventListener("timeupdate", () => {
        seek.value = String(video.currentTime);
        seek.setAttribute("aria-valuetext", `${Math.floor(video.currentTime)} seconds`);
    });
    video.addEventListener("play", () => { play.textContent = "Pause animation"; });
    for (const event of ["pause", "ended"])
        video.addEventListener(event, () => { play.textContent = "Play animation"; });
    seek.addEventListener("input", () => { video.currentTime = Number(seek.value); });
    popup("How TruthLens checks a claim", el("div", "form-stack", video, el("div", "media-controls", play, seek), mediaFeedback, el("ol", "", ...[
        "Extract the statements that can be checked.",
        "Find public sources when discovery is enabled.",
        "Capture passages and check the evidence for and against the claim.",
        "Deliver an automated report with citations and any limits on its findings.",
    ].map(text => el("li", "", text)))));
}
export function sourceLibrary() {
    const name = input("text", "example.org");
    name.required = true;
    const results = el("div", "list");
    const submit = button("Look up source", "lens", "primary");
    const feedback = message();
    const form = el("form", "form-stack", field("Publisher domain", name, "source-domain"), submit, feedback);
    bindForm(form, submit, feedback, () => api(`/source-library?domain=${encodeURIComponent(name.value)}`), profile => results.replaceChildren(el("article", "entry-card", el("strong", "", String(profile.name || profile.domain || name.value)), el("p", "", profile.known_source ? "Profile available from the local source database." : "This domain is not in the source database."), fold("Source profile details", profile))));
    popup("Source library", el("div", "", form, results));
}
export function caseGraph(id, openReport) {
    const update = popup("Case evidence graph", el("p", "hint", "Loading…"), "scroll");
    dialog.classList.add("graph-dialog");
    void api(`/cases/${id}/graph`).then(result => {
        const claims = result.nodes.filter(node => node.kind === "claim");
        if (!claims.length) {
            update(el("p", "hint", "Complete a claim, link, text, or batch investigation to see connections to its sources."));
            return;
        }
        const names = new Map(result.nodes.map(node => [node.id, node.label]));
        const connections = new Map();
        for (const edge of result.edges) {
            const list = connections.get(edge.from) ?? [];
            list.push(edge);
            connections.set(edge.from, list);
        }
        let selected = claims[0];
        const filter = input("search", "Search claim text");
        const picker = el("div", "graph-picker-options");
        const matches = el("p", "hint");
        matches.setAttribute("role", "status");
        const detail = el("div", "form-stack");
        function updatePicker() {
            const query = filter.value.trim().toLocaleLowerCase();
            const matching = claims.filter(claim => claim.label.toLocaleLowerCase().includes(query));
            matches.textContent = matching.length ? `${matching.length} of ${claims.length} claims` : "No claims match this search.";
            const next = matching.find(claim => claim.id === selected.id) ?? matching[0];
            if (next) {
                selected = next;
                picker.replaceChildren(menu({ name: "Select claim", selected: matching.indexOf(next), wrap: true,
                    choices: matching.map(claim => ({
                        label: claim.label,
                        detail: time(claim.created_at),
                        run() { selected = claim; draw(); },
                    })) }));
                draw();
            }
            else {
                picker.replaceChildren(el("p", "hint", "No selectable claims."));
                detail.replaceChildren();
            }
        }
        function draw() {
            const edges = connections.get(selected.id) ?? [];
            const claim = el("section", "graph-root entry-card", el("div", "row", verdictBadge(selected.verdict), el("small", "hint", time(selected.created_at))), el("h3", "", selected.label), selected.summary && el("p", "", selected.summary), button("Open investigation report", "text", "secondary", () => {
                dialog.close();
                openReport(selected.run_id);
            }));
            if (!edges.length) {
                detail.replaceChildren(claim, el("p", "hint", "No cited publishers for this claim."));
                return;
            }
            const groups = new Map();
            for (const edge of edges) {
                const group = groups.get(edge.to) ?? [];
                group.push(edge);
                groups.set(edge.to, group);
            }
            let stance = "all";
            const branches = el("div", "graph-branches");
            const searchSource = input("search", "Search publisher domains");
            searchSource.setAttribute("aria-label", "Find a publisher");
            const filters = el("div", "actions graph-filters");
            const options = [["all", "All sources"], ["supports", "Supports"], ["contradicts", "Contradicts"], ["context", "Context"]];
            const controls = options.map(([value, title]) => {
                const count = value === "all" ? groups.size : [...groups.values()].filter(group => group.some(edge => edge.stance === value)).length;
                const control = button(`${title} · ${count}`, undefined, "secondary", () => {
                    stance = value;
                    for (const item of controls)
                        item.setAttribute("aria-pressed", String(item === control));
                    drawBranches();
                });
                control.setAttribute("aria-pressed", String(value === "all"));
                control.disabled = count === 0;
                return control;
            });
            filters.setAttribute("role", "group");
            filters.setAttribute("aria-label", "Filter by evidence relationship");
            filters.append(...controls);
            function drawBranches() {
                const term = searchSource.value.trim().toLocaleLowerCase();
                const rows = [];
                for (const [key, group] of groups) {
                    const domain = names.get(key) ?? key;
                    if (!domain.toLocaleLowerCase().includes(term))
                        continue;
                    const shown = stance === "all" ? group : group.filter(edge => edge.stance === stance);
                    if (!shown.length)
                        continue;
                    const relations = [...new Set(shown.map(edge => edge.stance))];
                    const count = shown.reduce((total, edge) => total + edge.evidence.length, 0);
                    const row = el("details", "entry-card graph-publisher", el("summary", "", el("span", "graph-node-title", el("strong", "", domain), el("small", "hint", `${count} passage${count === 1 ? "" : "s"}`)), el("span", "row", ...relations.map(relation => badge(relation)))));
                    row.dataset.relationship = relations.length === 1 ? relations[0] : "mixed";
                    for (const edge of shown) {
                        for (const evidence of edge.evidence)
                            row.append(el("article", "graph-evidence", badge(edge.stance), evidence.url ? webLink(evidence.url, evidence.title) : el("strong", "", evidence.title), evidence.excerpt && el("p", "", evidence.excerpt)));
                    }
                    rows.push(row);
                }
                branches.replaceChildren(...rows);
                if (!rows.length)
                    branches.append(el("p", "hint", "No publishers match these filters."));
            }
            searchSource.addEventListener("input", drawBranches);
            drawBranches();
            detail.replaceChildren(claim, filters, searchSource, branches);
        }
        filter.addEventListener("input", updatePicker);
        updatePicker();
        update(el("div", "form-stack", metrics([["Claims", claims.length],
            ["Publishers", result.nodes.length - claims.length], ["Relationships", result.edges.length]]), el("div", "graph-picker", field("Find a claim", filter, "graph-claim-search"), el("div", "field", el("p", "graph-picker-label", "Select claim"), picker)), matches, detail));
    }).catch(error => update(el("p", "error", errorMessage(error))));
}
export function caseActivity(id) {
    void display("Case audit trail", api(`/cases/${id}/activity`), result => el("div", "list", ...result.activity.map(row => el("article", "entry-card", el("strong", "", label(row.action)), el("p", "", row.actor, " · ", time(row.at)), fold("Details", row.details)))));
}
export function education(runId) {
    let kind = "quiz";
    const materials = {};
    const selector = menu({ name: "Material", selected: 0, choices: [
            { label: "Quiz", glyph: "check", run() { kind = "quiz"; draw(); } },
            { label: "Worksheet", glyph: "text", run() { kind = "worksheet"; draw(); } },
        ] });
    const count = input("number", "", "5");
    count.min = "1";
    count.max = "15";
    count.required = true;
    const submit = button("Generate", "arrow", "primary");
    const feedback = message();
    const result = el("div", "list learning-result");
    function draw() {
        const material = materials[kind];
        result.replaceChildren();
        if (!material)
            return;
        result.append(el("h3", "", material.topic));
        if (material.questions)
            result.append(el("ol", "list", ...material.questions.map(item => el("li", "entry-card", el("strong", "", item.question), el("ol", "", ...item.options.map(option => el("li", "", option))), el("details", "", el("summary", "", "Show answer"), el("p", "", item.options[item.answer_index]), el("p", "hint", item.explanation))))));
        if (material.prompts)
            result.append(el("ol", "list", ...material.prompts.map(prompt => el("li", "entry-card", prompt))));
    }
    const form = el("form", "form-stack", el("strong", "", "Material"), selector, field("Items", count, "education-count"), submit, feedback);
    bindForm(form, submit, feedback, async () => {
        const requested = kind;
        const content = await send(`/runs/${runId}/education`, "POST", { kind: requested, count: Number(count.value) });
        return { requested, content };
    }, ({ requested, content }) => {
        materials[requested] = content;
        draw();
        toast("Learning material saved.");
    });
    popup("Case learning materials", el("div", "", form, result));
    void api(`/runs/${runId}/education`).then(saved => {
        for (const key of ["quiz", "worksheet"])
            materials[key] ??= saved.materials[key];
        draw();
    }).catch(error => { feedback.textContent = errorMessage(error); });
}
export function administration() {
    popup("Administration", el("div", "actions", button("Team members", "people", "secondary", teamAdmin), button("Access requests", "clock", "secondary", accessRequests), button("Provider settings", "settings", "secondary", providerSettings)));
}
function accessRequests() {
    const set = popup("Access requests", el("p", "hint", "Loading…"));
    async function load() {
        try {
            const { requests } = await api("/admin/access-requests");
            const list = el("div", "list", button("Back to administration", undefined, "secondary", administration));
            if (!requests.length)
                list.append(el("p", "hint", "There are no pending access requests."));
            for (const item of requests) {
                const actions = el("div", "actions");
                for (const decision of ["approve", "decline"]) {
                    actions.append(button(decision === "approve" ? "Approve and invite" : "Decline", undefined, decision === "approve" ? "primary" : "secondary", async () => {
                        const controls = actions.querySelectorAll("button");
                        controls.forEach(control => { control.disabled = true; });
                        try {
                            const result = await api(`/admin/access-requests/${encodeURIComponent(item.id)}/${decision}`, { method: "POST" });
                            toast(decision === "decline" ? "Request declined." : result.delivery === "sent"
                                ? "Request approved and invitation sent." : "Request approved. Email delivery is unavailable.");
                            await load();
                        }
                        catch (error) {
                            controls.forEach(control => { control.disabled = false; });
                            toast(errorMessage(error));
                        }
                    }));
                }
                list.append(el("article", "entry-card", el("strong", "", item.name), el("p", "", item.email), el("p", "hint", time(item.created_at)), actions));
            }
            set(list);
        }
        catch (error) {
            set(el("p", "error", errorMessage(error)));
        }
    }
    void load();
}
function teamAdmin() {
    const set = popup("Workspace team", el("p", "hint", "Loading…"));
    async function load() {
        try {
            const data = await api("/admin/team");
            const invite = input("email", "teammate@team.org");
            invite.required = true;
            invite.maxLength = 254;
            invite.autocomplete = "off";
            const name = input("text", "Display name");
            name.maxLength = 120;
            let role = "member";
            const roleDetail = el("p", "hint", "Members can work on their own cases and cases they’re assigned.");
            const accountRole = menu({
                name: "Account role", selected: 0, choices: [
                    { label: "Member", glyph: "user", run: () => {
                            role = "member";
                            roleDetail.textContent = "Members can work on their own cases and cases they’re assigned.";
                        } },
                    { label: "Administrator", glyph: "lock", run: () => {
                            role = "admin";
                            roleDetail.textContent = "Administrators can also manage membership, access requests, and workspace settings.";
                        } },
                ],
            });
            const submit = button("Send invitation", "arrow", "primary");
            const feedback = message();
            const form = el("form", "form-stack", el("h3", "", "Invite someone"), field("Work email", invite, "invite-email"), field("Display name (optional)", name, "invite-name"), el("div", "form-stack", el("span", "", "Account role"), accountRole, roleDetail), submit, feedback);
            bindForm(form, submit, feedback, () => send("/admin/invitations", "POST", { email: invite.value, name: name.value, role }), async (result) => {
                toast(result.delivery === "sent" ? "Invitation sent." : "Account saved. Email delivery is unavailable.");
                await load();
            });
            const rows = data.members.map(member => {
                const controls = el("div", "actions");
                const action = button(member.active ? "Revoke access" : "Restore access", undefined, "secondary", () => {
                    if (!member.active) {
                        void updateAccess(action);
                        return;
                    }
                    action.hidden = true;
                    confirm.hidden = false;
                    keep.focus();
                });
                async function updateAccess(control) {
                    control.disabled = true;
                    try {
                        await api(`/admin/team/${member.id}?active=${!member.active}`, { method: "PATCH" });
                        await load();
                    }
                    catch (error) {
                        toast(errorMessage(error));
                        control.disabled = false;
                    }
                }
                const revoke = button("Confirm revoke", undefined, "danger-button", () => void updateAccess(revoke));
                const keep = button("Keep access", undefined, "secondary", () => {
                    confirm.hidden = true;
                    action.hidden = false;
                    action.focus();
                });
                const confirm = el("div", "form-stack", el("p", "hint", "This ends the member’s active sessions."), el("div", "actions", keep, revoke));
                confirm.hidden = true;
                if (member.id === data.viewer_id)
                    controls.append(el("p", "hint", "Your account"));
                else
                    controls.append(action, confirm);
                return el("article", "entry-card", el("div", "row", el("strong", "", member.name), badge(member.active ? "active" : "revoked")), el("p", "", member.email, member.admin ? " · Administrator" : " · Member"), controls);
            });
            set(el("div", "form-stack", button("Back to administration", undefined, "secondary", administration), form, el("h3", "", "Members"), el("div", "list", ...rows)));
        }
        catch (error) {
            set(el("p", "error", errorMessage(error)));
        }
    }
    void load();
}
function providerSettings() {
    void display("Provider settings", api("/admin/policy"), data => {
        const nvidia = checkbox("Allow NVIDIA NIM to process selected claim text and excerpts", data.nvidia);
        const vision = checkbox("Allow cloud image inspection when the run also permits it", data.cloud_vision);
        vision.input.disabled = !nvidia.input.checked;
        nvidia.input.addEventListener("change", () => {
            vision.input.disabled = !nvidia.input.checked;
            if (vision.input.disabled)
                vision.input.checked = false;
        });
        const save = button("Save provider settings", "check", "primary");
        const detail = message();
        const form = el("form", "form-stack", el("p", "", "These settings apply to new provider requests. Investigations can continue with local analysis when cloud AI is disabled."), nvidia.element, vision.element, save, detail);
        bindForm(form, save, detail, () => send("/admin/policy", "PUT", { nvidia: nvidia.input.checked, cloud_vision: vision.input.checked }), () => toast("Provider settings saved."));
        return el("div", "form-stack", button("Back to administration", undefined, "secondary", administration), form);
    });
}
export function integrationStatus() {
    void display("Integrations", api("/integrations"), data => el("div", "list", ...data.features.map(feature => el("article", "entry-card", el("div", "row", el("strong", "", feature.name), badge(feature.state)), el("p", "", feature.note)))), "scroll");
}
export function importHistory(id, refresh) {
    const file = input("file");
    file.accept = "application/json,.json";
    file.required = true;
    const preview = button("Preview records", "lens", "primary");
    const feedback = message();
    const result = el("div", "form-stack");
    const form = el("form", "form-stack", el("p", "", "Import legacy article summaries into this case. Their original evidence and attachments stay separate."), field("History JSON", file, "history-file"), preview, feedback, result);
    bindForm(form, preview, feedback, async () => {
        const item = file.files?.[0];
        if (!item || item.size > 700_000)
            throw new Error("Choose a history JSON file smaller than 700 KB.");
        const parsed = JSON.parse(await item.text());
        const records = Array.isArray(parsed) ? parsed
            : parsed && typeof parsed === "object" && "results" in parsed ? parsed.results : null;
        if (!Array.isArray(records) || !records.length || records.length > 100) {
            throw new Error("Choose a history JSON file with 1 to 100 legacy summaries.");
        }
        const check = await send(`/cases/${id}/history-import`, "POST", { records, preview: true });
        return { check, records };
    }, ({ check, records }) => {
        const confirm = button("Import these summaries", "plus", "primary", async () => {
            confirm.disabled = true;
            try {
                const imported = await send(`/cases/${id}/history-import`, "POST", { records, preview: false });
                toast(`Imported ${imported.imported} summaries into this case.`);
                dialog.close();
                await refresh();
            }
            catch (error) {
                feedback.textContent = errorMessage(error);
            }
            finally {
                confirm.disabled = false;
            }
        });
        result.replaceChildren(metrics([["New records", check.imported], ["Duplicates", check.duplicates]]), ...(check.imported ? [confirm] : []));
    });
    file.addEventListener("change", () => result.replaceChildren());
    popup("Import legacy history", form);
}
