export class ApiError extends Error {
    status;
    constructor(message, status) {
        super(message);
        this.status = status;
    }
}
export async function api(path, options = {}) {
    const response = await fetch("/api/workspace" + path, {
        cache: "no-store", credentials: "same-origin", ...options,
    });
    if (!response.ok) {
        const failure = await response.json().catch(() => ({}));
        const text = Array.isArray(failure.detail) ? failure.detail[0]?.msg : failure.detail;
        throw new ApiError(text || `The workspace returned HTTP ${response.status}.`, response.status);
    }
    if (response.status === 204)
        return undefined;
    return response.json();
}
export function send(path, method, payload) {
    return api(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
}
export function events(runId, cursor) {
    return new EventSource(`/api/workspace/runs/${encodeURIComponent(runId)}/events?after=${cursor}`);
}
export function endpoint(path) { return "/api/workspace" + path; }
