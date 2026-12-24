import { api, ApiError, endpoint, send } from "./api.js";
import { administration, popup } from "./dialogs.js";
import { badge, button, byId, checkbox, el, errorMessage, field, input, time } from "./dom.js";
import { devicePreferences, saveDevicePreferences } from "./preferences.js";
const documents = { terms: "Terms of use", privacy: "Privacy notice", cookies: "Cookie settings", about: "About TruthLens" };
export function policyId(value) { return Object.hasOwn(documents, value); }
function policyLink(id, back) {
    const link = el("a", "text-link", documents[id]);
    link.href = "#" + id;
    link.addEventListener("click", event => {
        event.preventDefault();
        void policy(id, back);
    });
    return link;
}
function cookieControls() {
    const consent = checkbox("Remember appearance and most recent case on this device", devicePreferences());
    const status = el("p", "account-message");
    status.setAttribute("role", "status");
    const submit = button("Save choice", "check");
    submit.type = "submit";
    const form = el("form", "cookie-choice glass", el("h3", "", "Device preferences"), el("p", "hint", "Sign-in and your storage choice use essential storage. Device preferences are optional."), consent.element, el("div", "actions", submit, button("Essential only", undefined, "secondary", () => {
        consent.input.checked = false;
        save();
    })), status);
    function save() {
        status.textContent = saveDevicePreferences(consent.input.checked)
            ? (consent.input.checked ? "Device preferences enabled." : "Essential storage only. Saved device preferences cleared.")
            : "This browser did not allow the choice to be saved.";
    }
    form.addEventListener("submit", event => { event.preventDefault(); save(); });
    return form;
}
export async function policy(id, back) {
    const update = popup(documents[id], el("p", "hint", "Loading…"), "document");
    try {
        const document = await api("/policies/" + id);
        const version = id === "about" ? "Release" : "Version";
        update(el("article", "policy-document", back && button("Back to profile", undefined, "secondary", back), el("p", "eyebrow", version + " " + document.version), el("p", "policy-intro", document.summary), id === "cookies" && cookieControls(), ...document.sections.map(section => el("section", "policy-section", el("h3", "", section.title), el("p", "", section.body)))));
    }
    catch (error) {
        update(el("p", "error", errorMessage(error)));
    }
}
for (const link of document.querySelectorAll("[data-policy]")) {
    const id = link.dataset.policy ?? "";
    if (policyId(id))
        link.addEventListener("click", event => {
            event.preventDefault();
            void policy(id);
        });
}
let requestRevision = 0;
let emailAvailable;
const signInPassword = byId("password");
const showPassword = byId("password-visibility");
function revealPassword(reveal) {
    signInPassword.type = reveal ? "text" : "password";
    showPassword.textContent = reveal ? "Hide" : "Show";
    showPassword.setAttribute("aria-pressed", String(reveal));
}
export function setEmailAvailability(available) {
    emailAvailable = available;
    byId("send-password-link").disabled = !available;
    byId("recovery-notice").textContent = available
        ? "We’ll send a one-time password link to your workspace email."
        : "Email delivery is unavailable. Contact your workspace administrator for help with your password.";
    byId("signup-notice").hidden = available;
}
const reservedEmailDomains = new Set(["arpa", "invalid", "local", "localhost", "onion", "test"]);
function validationError(input, feedback, detail) {
    input.setAttribute("aria-invalid", "true");
    feedback.textContent = detail;
    input.focus();
}
function validEmail(email, feedback) {
    const address = email.value.trim();
    const domain = address.slice(address.lastIndexOf("@") + 1).toLowerCase().split(".");
    if (!address)
        validationError(email, feedback, "Enter your work email.");
    else if (email.validity.typeMismatch || domain.length < 2 ||
        domain.some(part => !part.length || part.startsWith("-") || part.endsWith("-")) ||
        reservedEmailDomains.has(domain[domain.length - 1])) {
        validationError(email, feedback, "Enter a valid email address.");
    }
    else
        return true;
    return false;
}
export function showEntrance(panel = "signin") {
    requestRevision++;
    byId("signin-panel").hidden = panel !== "signin";
    byId("signup-panel").hidden = panel !== "signup";
    byId("recovery-panel").hidden = panel !== "recovery";
    byId("access-sent").hidden = panel !== "sent";
    const glyph = { signin: "lock", signup: "user", recovery: "lock", sent: "inbox" }[panel];
    byId("entry-glyph").querySelector("use").setAttribute("href", "#i-" + glyph);
    byId("entry").dataset.panel = panel;
    signInPassword.value = "";
    revealPassword(false);
    for (const node of document.querySelectorAll("#sign-in form .account-message"))
        node.textContent = "";
    for (const input of document.querySelectorAll("#sign-in [aria-invalid]"))
        input.removeAttribute("aria-invalid");
}
function bindPasswordSignIn(openWorkspace) {
    const form = byId("sign-form");
    const email = byId("email");
    const action = form.querySelector('button[type="submit"]');
    const feedback = byId("sign-message");
    form.addEventListener("input", event => {
        feedback.textContent = "";
        event.target.removeAttribute("aria-invalid");
    });
    showPassword.addEventListener("click", () => revealPassword(signInPassword.type === "password"));
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (action.disabled)
            return;
        if (!validEmail(email, feedback))
            return;
        if (!signInPassword.value) {
            validationError(signInPassword, feedback, "Enter your password.");
            return;
        }
        const revision = ++requestRevision;
        action.disabled = true;
        byId("recover-tab").disabled = true;
        byId("signup-tab").disabled = true;
        email.readOnly = signInPassword.readOnly = true;
        const text = action.firstChild;
        text.textContent = "Signing in…";
        feedback.textContent = "";
        try {
            const result = await send("/auth/password", "POST", {
                email: email.value.trim(), password: signInPassword.value,
            });
            if (revision === requestRevision)
                openWorkspace(result);
        }
        catch (error) {
            if (revision !== requestRevision)
                return;
            revealPassword(false);
            if (error instanceof ApiError && error.status === 422)
                validationError(email, feedback, error.message);
            else
                feedback.textContent = errorMessage(error);
        }
        finally {
            action.disabled = false;
            byId("recover-tab").disabled = false;
            byId("signup-tab").disabled = false;
            email.readOnly = signInPassword.readOnly = false;
            text.textContent = "Sign in ";
        }
    });
}
function bindEmailRequest(recovery) {
    const form = byId(recovery ? "recovery-form" : "register-form");
    const email = byId(recovery ? "recovery-email" : "register-email");
    const action = form.querySelector('button[type="submit"]');
    const feedback = byId(recovery ? "recovery-message" : "register-message");
    const name = byId("register-name");
    form.addEventListener("input", event => {
        feedback.textContent = "";
        event.target.removeAttribute("aria-invalid");
    });
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (action.disabled || (recovery && emailAvailable === false))
            return;
        if (!recovery && name.value.trim().length < 2) {
            validationError(name, feedback, "Enter a name with at least two characters.");
            return;
        }
        if (!validEmail(email, feedback))
            return;
        const revision = ++requestRevision;
        const address = email.value.trim();
        const payload = recovery ? { email: address, recovery: true } : { email: address, name: name.value.trim() };
        const text = action.firstChild;
        const original = text.textContent;
        text.textContent = recovery ? "Sending link…" : "Sending request…";
        action.disabled = true;
        email.readOnly = true;
        if (!recovery)
            name.readOnly = true;
        feedback.textContent = "";
        try {
            const result = await send(recovery ? "/auth/request" : "/auth/signup", "POST", payload);
            if (revision !== requestRevision)
                return;
            showEntrance("sent");
            byId("result-heading").textContent = recovery ? "Check your inbox" : "Account request received";
            byId("result-message").textContent = recovery
                ? "If " + address + " has access, we’ll email you a password link. It expires in 20 minutes."
                : result.message;
            byId("result-heading").focus({ preventScroll: true });
        }
        catch (error) {
            if (revision !== requestRevision)
                return;
            if (recovery && error instanceof ApiError && error.status === 503)
                setEmailAvailability(false);
            else if (error instanceof ApiError && error.status === 422)
                validationError(email, feedback, error.message);
            else
                feedback.textContent = errorMessage(error);
        }
        finally {
            text.textContent = original;
            action.disabled = recovery && emailAvailable === false;
            email.readOnly = false;
            if (!recovery)
                name.readOnly = false;
        }
    });
}
export function connectEntrance(openWorkspace) {
    byId("year").textContent = String(new Date().getFullYear());
    byId("help").addEventListener("click", () => {
        popup("Sign-in help", el("article", "policy-document", el("section", "policy-section", el("h3", "", "Joining a team"), el("p", "", "Choose Create account to send a request. Once approved, open the invitation to verify your address and set a password.")), el("section", "policy-section", el("h3", "", "Password setup and recovery"), el("p", "", "Choose Set or reset password to get a link for your verified work email. Each link works once and expires after 20 minutes.")), el("section", "policy-section", el("h3", "", "Still waiting?"), el("p", "", "Request another link or ask your administrator to check your membership and workspace email delivery."))));
    });
    for (const [trigger, source] of [["signup-tab", "email"], ["recovery-signup", "recovery-email"]]) {
        byId(trigger).addEventListener("click", () => {
            showEntrance("signup");
            const email = byId("register-email");
            if (!email.value)
                email.value = byId(source).value;
            byId("signup-title").focus({ preventScroll: true });
        });
    }
    byId("recover-tab").addEventListener("click", () => {
        showEntrance("recovery");
        byId("recovery-email").value = byId("email").value;
        byId("recovery-title").focus({ preventScroll: true });
    });
    for (const id of ["signin-tab", "recovery-back", "access-back"]) {
        byId(id).addEventListener("click", () => {
            showEntrance();
            const email = byId("email");
            if (id === "recovery-back")
                email.value = byId("recovery-email").value;
            else if (!email.value)
                email.value = byId("register-email").value;
            byId("signin-title").focus({ preventScroll: true });
        });
    }
    bindPasswordSignIn(openWorkspace);
    bindEmailRequest(true);
    bindEmailRequest(false);
}
export function initials(person) {
    return person.name.trim().split(/\s+/u).slice(0, 2).map(word => Array.from(word)[0]?.toLocaleUpperCase()).join("") || "T";
}
function passwordSettings(state, afterSave) {
    const person = state.user;
    const panel = el("div", "form-stack");
    if (!person)
        return el("p", "error", "Sign in to manage your password.");
    const notice = el("p", "account-message");
    notice.setAttribute("role", "status");
    const emailLink = button("Email a password link", "mail", "secondary", async () => {
        emailLink.disabled = true;
        notice.classList.remove("error");
        try {
            await send("/auth/request", "POST", { email: person.email, recovery: true });
            notice.textContent = "Check your work email for a one-time link.";
        }
        catch (error) {
            notice.classList.add("error");
            notice.textContent = errorMessage(error);
        }
        finally {
            emailLink.disabled = false;
        }
    });
    if (!state.has_password && !state.can_set_password) {
        panel.append(el("p", "", state.email_configured
            ? "Verify your email with a password link before setting your first password."
            : "Email delivery is unavailable. Contact your workspace administrator to set up a password."));
        if (state.email_configured)
            panel.append(emailLink);
        panel.append(notice);
        return panel;
    }
    const current = input("password");
    const password = input("password");
    const confirm = input("password");
    current.autocomplete = "current-password";
    current.required = true;
    current.maxLength = 256;
    for (const field of [password, confirm]) {
        field.required = true;
        field.autocomplete = "new-password";
        field.maxLength = 256;
    }
    const identity = input("email", "", person.email);
    identity.autocomplete = "username";
    identity.readOnly = true;
    const submit = button("Save password", "check", "primary");
    submit.type = "submit";
    const needsCurrent = !state.can_set_password;
    const form = el("form", "form-stack", field("Work email", identity, "password-email"), needsCurrent && field("Current password", current, "current-password"), field("New password", password, "new-password"), el("p", "hint", "Use 15 to 128 characters."), field("Confirm new password", confirm, "confirm-password"), el("p", "hint", "Changing your password signs out your other browsers."), el("div", "actions", submit, state.email_configured ? emailLink : null), notice);
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (submit.disabled)
            return;
        const next = password.value.normalize("NFC");
        notice.classList.add("error");
        if ([...next].length < 15 || [...next].length > 128 || !next.trim()) {
            notice.textContent = "Use 15 to 128 characters for your new password.";
            password.focus();
            return;
        }
        if (next !== confirm.value.normalize("NFC")) {
            notice.textContent = "The new passwords do not match.";
            confirm.focus();
            return;
        }
        submit.disabled = true;
        try {
            await send("/auth/password", "PUT", { password: next, current_password: needsCurrent ? current.value : undefined });
            form.reset();
            afterSave();
        }
        catch (error) {
            notice.textContent = errorMessage(error);
        }
        finally {
            submit.disabled = false;
        }
    });
    panel.append(form);
    return panel;
}
export function promptForPassword(state) {
    const view = popup(state.has_password ? "Reset your password" : "Set your password", el("p", "hint", "Loading…"));
    view(passwordSettings(state, () => {
        const status = el("p", "account-message", "Password saved. You can now sign in with your work email and password.");
        status.setAttribute("role", "status");
        view(el("div", "form-stack", status, button("Continue to workspace", "arrow", "primary", () => byId("dialog").close())));
    }));
}
export async function accountProfile(updateViewer, signOut, initial = "Profile") {
    const content = el("div", "profile-content", el("p", "hint", "Loading…"));
    popup("Your profile", content);
    let data;
    try {
        data = await api("/profile");
    }
    catch (error) {
        content.replaceChildren(el("p", "error", errorMessage(error)));
        return;
    }
    const identity = el("div", "profile-identity");
    const tabs = el("div", "account-tabs profile-tabs");
    tabs.setAttribute("role", "tablist");
    tabs.setAttribute("aria-label", "Profile sections");
    const details = el("div", "profile-details");
    details.id = "profile-details";
    details.setAttribute("role", "tabpanel");
    details.tabIndex = 0;
    content.replaceChildren(identity, tabs, details);
    function header() {
        identity.replaceChildren(el("span", "profile-avatar", initials(data.user)), el("div", "", el("strong", "", data.user.name), el("p", "hint", data.user.email)), badge(data.user.admin ? "Administrator" : "Team member"));
    }
    function profilePanel() {
        const name = input("text", "Your name", data.user.name);
        name.required = true;
        name.minLength = 2;
        name.maxLength = 120;
        name.autocomplete = "name";
        const action = button("Save profile", "check", "primary");
        action.type = "submit";
        const feedback = el("p", "account-message");
        feedback.setAttribute("role", "status");
        const form = el("form", "form-stack", field("Display name", name, "profile-name"), el("p", "hint", data.user.created_at ? "Joined " + time(data.user.created_at) : ""), el("div", "actions", action, button("Sign out", undefined, "secondary", signOut)), feedback);
        if (data.user.admin)
            form.append(button("Administration", "settings", "secondary", administration));
        form.addEventListener("submit", async (event) => {
            event.preventDefault();
            action.disabled = true;
            feedback.classList.remove("error");
            try {
                data = await send("/profile", "PATCH", { name: name.value });
                updateViewer(data.user);
                header();
                feedback.textContent = "Profile saved.";
            }
            catch (error) {
                feedback.classList.add("error");
                feedback.textContent = errorMessage(error);
            }
            finally {
                action.disabled = false;
            }
        });
        return form;
    }
    async function sessionsPanel(container) {
        try {
            const { sessions } = await api("/profile/sessions");
            const error = el("p", "error");
            error.setAttribute("role", "status");
            const sessionList = el("div", "list");
            const bulk = button("Sign out other sessions", undefined, "secondary", () => {
                confirm.hidden = false;
                bulk.hidden = true;
                cancel.focus();
            });
            const endAll = button("Confirm sign-out", undefined, "secondary", () => void revoke(endAll, () => api("/profile/sign-out-other", { method: "POST" })));
            const cancel = button("Keep sessions", undefined, "secondary", () => {
                confirm.hidden = true;
                bulk.hidden = false;
                bulk.focus();
            });
            const confirm = el("div", "entry-card", el("p", "", "Sign out of TruthLens on every other browser?"), el("div", "actions", endAll, cancel));
            confirm.hidden = true;
            async function revoke(action, actionRequest) {
                action.disabled = true;
                try {
                    await actionRequest();
                    await sessionsPanel(container);
                }
                catch (failure) {
                    error.textContent = errorMessage(failure);
                    action.disabled = false;
                }
            }
            for (const session of sessions) {
                const row = el("article", "entry-card session-row", el("div", "", el("strong", "", session.browser), el("p", "hint", "Expires " + time(session.expires_at)), session.created_at && el("p", "hint", "Started " + time(session.created_at))));
                if (session.current)
                    row.append(badge("This browser"));
                else if (session.id) {
                    const id = session.id;
                    const end = button("End session", undefined, "secondary", () => void revoke(end, () => api("/profile/sessions/" + encodeURIComponent(id), { method: "DELETE" })));
                    row.append(end);
                }
                sessionList.append(row);
            }
            container.replaceChildren(sessionList, error, confirm, sessions.some(session => !session.current) ? bulk : el("p", "hint", "There are no other active sessions."));
        }
        catch (error) {
            container.replaceChildren(el("p", "error", errorMessage(error)));
        }
    }
    function privacyPanel() {
        const back = () => void accountProfile(updateViewer, signOut, "Privacy");
        const download = el("a", "secondary", "Download profile data");
        download.href = endpoint("/profile/export");
        download.download = "truthlens-profile.json";
        const { privacy } = data;
        return el("div", "form-stack", el("p", "", "Acknowledged " + (privacy.acknowledged_at ? time(privacy.acknowledged_at) : "—")), el("div", "profile-policies", el("p", "", policyLink("terms", back), " · " + privacy.terms_version), el("p", "", policyLink("privacy", back), " · " + privacy.privacy_version), policyLink("cookies", back)), el("div", "actions", download));
    }
    async function passwordPanel(container) {
        try {
            const state = await api("/session");
            container.replaceChildren(passwordSettings(state, () => {
                const status = el("p", "account-message", "Password saved. Other browsers have been signed out.");
                status.setAttribute("role", "status");
                container.replaceChildren(status);
            }));
        }
        catch (error) {
            container.replaceChildren(el("p", "error", errorMessage(error)));
        }
    }
    for (const section of ["Profile", "Password", "Sessions", "Privacy"]) {
        const control = button(section, undefined, "", () => {
            for (const item of tabs.querySelectorAll("button")) {
                item.setAttribute("aria-selected", String(item === control));
                item.tabIndex = item === control ? 0 : -1;
            }
            details.setAttribute("aria-labelledby", control.id);
            if (section === "Sessions" || section === "Password") {
                const list = el("div", "form-stack", el("p", "hint", "Loading…"));
                details.replaceChildren(list);
                if (section === "Sessions")
                    void sessionsPanel(list);
                else
                    void passwordPanel(list);
            }
            else
                details.replaceChildren(section === "Profile" ? profilePanel() : privacyPanel());
        });
        control.id = "profile-tab-" + section.toLowerCase();
        control.setAttribute("role", "tab");
        control.setAttribute("aria-controls", details.id);
        control.setAttribute("aria-selected", String(section === initial));
        control.tabIndex = section === initial ? 0 : -1;
        tabs.append(control);
    }
    tabs.addEventListener("keydown", event => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key))
            return;
        const controls = [...tabs.querySelectorAll("button")];
        const index = controls.indexOf(document.activeElement);
        if (index < 0)
            return;
        event.preventDefault();
        const next = event.key === "Home" ? 0 : event.key === "End" ? controls.length - 1
            : (index + (event.key === "ArrowRight" ? 1 : -1) + controls.length) % controls.length;
        controls[next].focus();
        controls[next].click();
    });
    header();
    details.setAttribute("aria-labelledby", "profile-tab-" + initial.toLowerCase());
    details.append(initial === "Profile" ? profilePanel() : privacyPanel());
}
