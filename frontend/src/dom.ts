type Child = Node | string | number | null | undefined | false;

export const byId = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;

export function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls = "", ...children: Child[]): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  for (const child of children) {
    if (child !== null && child !== undefined && child !== false) node.append(child instanceof Node ? child : String(child));
  }
  return node;
}

export function icon(name: string): SVGSVGElement {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  const use = document.createElementNS(ns, "use");
  use.setAttribute("href", `#i-${name}`);
  svg.setAttribute("aria-hidden", "true");
  svg.append(use);
  return svg;
}

export function button(label: string, glyph?: string, cls = "secondary", action?: () => void): HTMLButtonElement {
  const node = el("button", cls, glyph && icon(glyph), label);
  node.type = "button";
  if (action) node.addEventListener("click", action);
  return node;
}

const statuses: Record<string, string> = {
  nvidia: "NVIDIA NIM", local: "Local analysis", confirmed: "Confirmed", origin_undetermined: "Origin undetermined",
  claim_breakdown: "Claim breakdown", batch_complete: "Batch complete", supported: "Supported",
  disputed: "Conflicting evidence", contradicted: "Contradicted", inconclusive: "Inconclusive",
  queued: "Queued", running: "Running", completed: "Completed", failed: "Failed", canceled: "Canceled",
  cancelling: "Cancelling", not_configured: "Not configured", blocked_by_policy: "Blocked by policy",
  unavailable: "Unavailable", no_matches: "No matches", rate_limited: "Rate limited",
};

export function label(value: string): string {
  return statuses[value] ?? value.replaceAll("_", " ").replace(/^./, (first) => first.toUpperCase());
}

export function badge(value: string, dot = false) {
  const b = el("span", "badge", dot && el("i", "status-dot"), label(value));
  b.dataset.tone = ["online", "completed", "supported", "ok"].includes(value) ? "good"
    : ["failed", "contradicted", "offline", "unavailable"].includes(value) ? "bad"
    : ["inconclusive", "partial", "disputed", "cancelling", "degraded"].includes(value) ? "warn"
    : "active";
  return b;
}

export function time(at: number, short = false) {
  return new Intl.DateTimeFormat(undefined, short
    ? { hour: "2-digit", minute: "2-digit", second: "2-digit" }
    : { dateStyle: "medium", timeStyle: "short" }).format(new Date(at * 1000));
}

export function duration(start?: number | null, end?: number | null) {
  if (!start) return "—";
  const seconds = Math.max(0, Math.round((end ?? Date.now() / 1000) - start));
  return seconds < 60 ? `${seconds}s` : `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
}

export function metrics(entries: [string, string | number][]) {
  return el("dl", "metrics", ...entries.map(([title, value]) =>
    el("div", "metric", el("dt", "", title), el("dd", "", value))));
}

export function field(title: string, input: HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement, id: string) {
  input.id = id;
  const name = el("label", "", title);
  name.htmlFor = id;
  return el("div", "form-stack", name, input);
}

export function input(type: string, placeholder = "", value = "") {
  const item = el("input");
  item.type = type;
  item.placeholder = placeholder;
  item.value = value;
  return item;
}

export function checkbox(title: string, checked = false) {
  const item = input("checkbox");
  item.checked = checked;
  return { element: el("label", "check", item, title), input: item };
}

export function webLink(url: string, title: string) {
  try {
    const parsed = new URL(url);
    if (!["https:", "http:"].includes(parsed.protocol) || parsed.username || parsed.password) return el("span", "", title);
    const a = el("a", "", title, icon("external"));
    a.href = parsed.href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    return a;
  } catch { return el("span", "", title); }
}

export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "The request could not be completed.";
}

export function section(title: string, ...children: Child[]) {
  return el("section", "report-card", el("h3", "", title), ...children);
}
