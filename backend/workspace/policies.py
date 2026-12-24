from __future__ import annotations

from .store import LegalAcceptance

TERMS_VERSION = "1.0"
PRIVACY_VERSION = "1.1"

DOCUMENTS = {
    "terms": {
        "title": "Terms of use", "version": TERMS_VERSION,
        "summary": "Rules for access and responsible use of a private TruthLens workspace.",
        "sections": [
            {"title": "Workspace access", "body": "Your team administrator controls membership. Keep your sign-in links private and use your own verified email address. Case owners control who can open each case."},
            {"title": "Material you submit", "body": "Submit material you have permission to use. Respect source rights and workplace confidentiality. Check the provider settings on a run before sending sensitive claims, excerpts, or images to an external service."},
            {"title": "Using findings", "body": "TruthLens produces automated research reports. Read the cited passages and coverage limits, especially before relying on a conclusion or sharing it outside the workspace. Treat image signals and AI observations as leads that need context."},
            {"title": "Sharing and account management", "body": "Authorized team members can export case reports. Handle downloaded copies under your team's data and sharing rules. Contact your workspace administrator for access changes, corrections, or support."},
        ],
    },
    "privacy": {
        "title": "Privacy notice", "version": PRIVACY_VERSION,
        "summary": "How this deployment uses account, device, and investigation data.",
        "sections": [
            {"title": "Account and access", "body": "The workspace stores your email, display name, membership, and policy acknowledgements. If you set a password, the workspace stores an Argon2id hash for password verification. It stores a browser label, creation time, and expiry for new sessions. Sign-in and password setup links use the email service configured by your administrator."},
            {"title": "Requests to join", "body": "When you request an account, your workspace administrator can see the name and email address you submit and decide whether to invite you. Approval creates a membership. Verify your email with the sign-in link to use it."},
            {"title": "Cases and investigations", "body": "The workspace stores submissions, attachments, timeline events, captured sources, reports, and case activity. These records support the investigation and can be opened by the case creator and assigned teammates. Workspace administrators manage accounts and provider settings."},
            {"title": "Public search and AI providers", "body": "An investigation that enables public search may send a derived query through SearchGrid to configured search services. When the team enables NVIDIA NIM, eligible claim text and captured excerpts can be sent for analysis. Cloud image inspection also requires permission for the individual run."},
            {"title": "Access, retention, and requests", "body": "Update your display name, review your sessions, and download your profile data from Profile. Ask your workspace administrator about account or case records, deletion requests, deployment backups, and the retention rules applied by your team."},
        ],
    },
    "cookies": {
        "title": "Cookies and device storage", "version": "1.0",
        "summary": "See what TruthLens stores in this browser and which preferences you can change.",
        "sections": [
            {"title": "Sign-in and your storage choice", "body": "The truthlens_session cookie keeps you signed in for up to 12 hours. Signing out ends that session and clears its cookie. The browser also stores your device-storage choice so it can apply that choice on later visits."},
            {"title": "Optional browser preferences", "body": "If you enable device preferences, TruthLens remembers the appearance and most recent case on this browser. You can clear these saved preferences at any time from Cookie settings. Case records and your account stay in the workspace."},
            {"title": "Tracking", "body": "This workspace interface uses no advertising or behavioral analytics cookies. Your workspace administrator can explain any additional tooling used by their deployment."},
        ],
    },
    "about": {
        "title": "About TruthLens", "version": "8",
        "summary": "A private evidence workspace for research teams.",
        "sections": [
            {"title": "Investigate and follow the evidence", "body": "Submit a claim, link, text, image, or batch of links. TruthLens traces the work from intake through discovery, source capture, and evidence validation."},
            {"title": "Read the source", "body": "Reports connect findings to captured passages. The activity timeline records provider outcomes and coverage gaps. Assigned teammates can return to a shared case and see the same saved work."},
            {"title": "Manage your workspace", "body": "The account profile shows your membership, privacy acknowledgements, and sessions. Your team administrator can help with invitations, case access, and provider configuration."},
        ],
    },
}


def acceptance(session, user_id: str) -> LegalAcceptance | None:
    return session.get(LegalAcceptance, (user_id, TERMS_VERSION, PRIVACY_VERSION))


def versions() -> dict:
    return {"terms_version": TERMS_VERSION, "privacy_version": PRIVACY_VERSION}
