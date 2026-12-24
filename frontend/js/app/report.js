import { endpoint } from "./api.js";
import { badge, button, el, icon, label, metrics, section, time, webLink } from "./dom.js";
const verdictDisplay = {
    supported: { title: "Likely true", tone: "good", icon: "check" },
    contradicted: { title: "Likely false", tone: "bad", icon: "close" },
    disputed: { title: "Sources disagree", tone: "warn", icon: "compare" },
    inconclusive: { title: "Not enough evidence", tone: "warn", icon: "lens" },
    claim_breakdown: { title: "Verdicts by claim", tone: "active", icon: "text" },
    batch_complete: { title: "Verdicts by link", tone: "active", icon: "batch" },
    origin_undetermined: { title: "Image authenticity undetermined", tone: "warn", icon: "image" },
};
export function verdictLabel(verdict) {
    return verdictDisplay[verdict]?.title ?? label(verdict);
}
export function verdictBadge(verdict) {
    const value = badge(verdict);
    value.textContent = verdictLabel(verdict);
    return value;
}
export function reportView(data, runId, caseId, education) {
    const root = el("section", "glass panel");
    const exportHtml = el("a", "secondary", icon("download"), "Report");
    exportHtml.href = endpoint(`/runs/${runId}/export?format=html`);
    const exportJson = el("a", "secondary", icon("download"), "JSON");
    exportJson.href = endpoint(`/runs/${runId}/export`);
    const actions = el("div", "actions", exportHtml, exportJson);
    const soleFinding = data.findings.length === 1 ? data.findings[0] : undefined;
    if (data.findings.length === 1) {
        const claimReview = el("a", "secondary", "ClaimReview");
        claimReview.href = endpoint(`/runs/${runId}/export?format=claimreview`);
        actions.append(claimReview);
    }
    const verdict = verdictDisplay[data.verdict];
    const outcome = el("section", "verdict-panel", el("span", "verdict-icon", icon(verdict?.icon ?? "text")), el("div", "verdict-copy", el("p", "hint", data.kind === "image" ? "Image assessment" : "Evidence verdict"), el("h3", "", verdictLabel(data.verdict)), el("p", "report-summary", data.summary)), data.mode && badge(data.mode));
    outcome.dataset.tone = verdict?.tone ?? "active";
    root.append(el("header", "panel-head", el("h2", "", icon("text"), "Evidence report"), actions), outcome, el("div", "report-subject", el("p", "hint", data.kind === "claim" ? "Claim checked" : "Investigation input"), el("h3", "report-title", data.title)));
    if (data.coverage) {
        const compared = data.findings.filter(finding => finding.comparison
            ? finding.comparison === "compared"
            : data.citations.some(citation => finding.citations.includes(citation.id) && ["supports", "contradicts"].includes(citation.stance))).length;
        root.append(metrics([
            ["Claims identified", data.coverage.identified_claims],
            ["Compared with evidence", compared],
            ["Without a clear comparison", Math.max(0, data.coverage.identified_claims - compared)],
            ["Cited passages", data.citations.length],
        ]));
    }
    if (data.legacy)
        root.append(fold("Imported record", data.legacy));
    if (data.original) {
        root.append(section("Input source", webLink(data.original.url, data.original.domain || data.original.title)));
    }
    if (data.limitations?.length) {
        root.append(section("Limitations", ...data.limitations.map(text => el("p", "hint", text))));
    }
    if (data.items?.length) {
        root.append(section("Batch results", ...data.items.map(item => el("article", "entry-card", el("div", "row", el("strong", "", item.title), verdictBadge(item.verdict)), el("p", "", item.summary)))));
    }
    const captures = new Map();
    for (const finding of data.findings) {
        for (const capture of finding.sources ?? [])
            if (capture.id)
                captures.set(capture.id, capture);
    }
    const evidence = new Map();
    for (const [index, citation] of data.citations.entries()) {
        evidence.set(citation.id, citationCard(citation, index + 1, captures.get(citation.source_id ?? "")));
    }
    if (data.findings.length) {
        const findings = data.findings.map((finding, idx) => {
            const links = el("div", "citation-links");
            for (const id of finding.citations) {
                const card = evidence.get(id);
                if (!card)
                    continue;
                const link = button(card.dataset.reference || id, undefined, "", () => {
                    card.focus({ preventScroll: true });
                    card.scrollIntoView({ block: "center" });
                });
                link.setAttribute("aria-label", `Evidence ${card.dataset.reference ?? id} for claim ${idx + 1}`);
                links.append(link);
            }
            const repeatsHeadline = finding === soleFinding && finding.claim.trim() === data.title.trim();
            const status = finding.comparison === "unchecked" ? badge("no_comparable_evidence")
                : finding.comparison === "context_only" ? badge("context_only") : null;
            const coverage = [
                ["Candidates", finding.coverage.candidates], ["Documents", finding.coverage.documents],
                ["Passages", finding.coverage.passages], ["Publisher groups", finding.coverage.publishers],
            ];
            if (finding.coverage.pages_searched !== undefined)
                coverage.push(["Search pages", finding.coverage.pages_searched]);
            if (finding.coverage.supporting_publishers !== undefined && finding.coverage.contradicting_publishers !== undefined)
                coverage.push(["Publishers supporting", finding.coverage.supporting_publishers], ["Publishers contradicting", finding.coverage.contradicting_publishers]);
            const stop = {
                corroborated: "Research stopped after finding corroborating evidence and looking for opposing evidence.",
                exhausted: "The search stopped producing new candidate links.",
                time_budget: "The research time budget elapsed.",
                provider_unavailable: "The search provider could not complete its requests.",
            }[finding.research_stop ?? ""];
            return el("article", "entry-card", el("div", "row", !repeatsHeadline && verdictBadge(finding.verdict), !repeatsHeadline && el("strong", "", finding.claim), status), finding.summary !== data.summary && el("p", "", finding.summary), metrics(coverage), stop && el("p", "hint", stop), ...finding.limitations.map(text => el("p", "hint", text)), links);
        });
        root.append(section(soleFinding?.claim.trim() === data.title.trim() ? "Evidence coverage" : "Claim findings", ...findings));
    }
    if (evidence.size)
        root.append(section("Captured evidence", ...evidence.values()));
    if (data.unchecked_claims?.length)
        root.append(fold("Unchecked statements", data.unchecked_claims));
    if (data.image) {
        const image = data.image;
        const preview = el("img", "report-image");
        preview.src = endpoint(`/cases/${caseId}/attachments/${image.preview_id}`);
        preview.alt = "JPEG recompression difference preview";
        preview.loading = "lazy";
        root.append(section("Image inspection", metrics([
            ["Format", image.format], ["Size", `${image.width} × ${image.height}`], ["Difference signal", image.diff_score],
            ["Credentials", label(image.credentials?.status ?? "unavailable")],
        ]), ...image.markers.map(marker => el("p", "hint", marker)), preview, image.ai_observation && el("p", "hint", image.ai_observation)));
    }
    if (data.transcript)
        root.append(el("details", "", el("summary", "", "Transcript"), el("pre", "details-text", data.transcript)));
    if (data.source_profile)
        root.append(fold("Source profile", data.source_profile));
    if (data.language_signals)
        root.append(fold("Language and readability signals", data.language_signals));
    if (data.findings.length && data.citations.length)
        root.append(section("Learning tools", button("Open quiz or worksheet", "text", "secondary", () => education(runId))));
    return root;
}
function citationCard(c, index, capture) {
    const body = el("article", "evidence-card", el("div", "row", el("span", "badge", `[${index}]`), webLink(c.url, c.title), badge(c.stance), c.source_kind === "fact_check" && badge("fact_check_publisher")), el("p", "", c.excerpt), el("p", "hint", `${c.domain} · Captured ${time(c.captured_at)} · ${label(c.method)}`));
    body.tabIndex = -1;
    body.dataset.reference = `[${index}]`;
    if (capture?.captured_text) {
        const captured = capture.captured_text;
        const note = el("details", "capture-detail", el("summary", "", "Inspect captured source"));
        const start = c.offset ?? -1;
        const end = start + (c.length ?? c.excerpt.length);
        note.addEventListener("toggle", () => {
            if (!note.open || note.querySelector("p"))
                return;
            const view = el("p", "capture-view");
            if (start >= 0 && captured.slice(start, end) === c.excerpt) {
                const match = el("mark", "", captured.slice(start, end));
                view.append(captured.slice(0, start), match, captured.slice(end));
                note.append(view);
                view.scrollTop = Math.max(0, match.offsetTop - view.offsetTop - 36);
            }
            else {
                view.textContent = captured;
                note.append(view);
            }
        });
        body.append(note);
    }
    return body;
}
export function fold(name, detail) {
    return el("details", "", el("summary", "", name), el("pre", "details-text", JSON.stringify(detail, null, 2)));
}
