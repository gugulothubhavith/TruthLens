from __future__ import annotations

import hashlib
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from unicodedata import normalize

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from email_validator import EmailNotValidError, validate_email
from sqlalchemy import delete, select, update

from .config import Settings
from .store import Challenge, PasswordAuthorization, PasswordCredential, SessionDetails, SessionToken, User

COOKIE = "truthlens_session"
SESSION_SECONDS = 12 * 60 * 60
LINK_SECONDS = 20 * 60
MIN_PASSWORD_LENGTH = 15
MAX_PASSWORD_LENGTH = 128
password_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)
dummy_password_hash = password_hasher.hash(secrets.token_urlsafe(32))


def encode_password(password: str) -> str:
    normalized = normalize("NFC", password)
    if not MIN_PASSWORD_LENGTH <= len(normalized) <= MAX_PASSWORD_LENGTH:
        raise ValueError(f"Use {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters for your password.")
    if not normalized.strip():
        raise ValueError("Choose a password that contains more than spaces.")
    return password_hasher.hash(normalized)


def verify_password(password: str, credential: PasswordCredential | None) -> bool:
    encoded = credential.encoded if credential else dummy_password_hash
    try:
        valid = password_hasher.verify(encoded, normalize("NFC", password))
    except (VerificationError, ValueError):
        return False
    return valid and credential is not None


def normalized_email(value: str) -> str:
    try:
        return validate_email(value.strip(), check_deliverability=False).normalized.casefold()
    except EmailNotValidError as exc:
        raise ValueError("Enter a valid email address.") from exc


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def issue_link(session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    now = time.time()
    session.execute(delete(Challenge).where(Challenge.expires_at <= now))
    session.add(Challenge(digest=digest(token), user_id=user.id, expires_at=now + LINK_SECONDS))
    return token


def exchange_link(session, token: str, browser: str = "Browser") -> tuple[User, str] | None:
    now = time.time()
    challenge_digest = digest(token)
    user_id = session.scalar(select(Challenge.user_id).where(
        Challenge.digest == challenge_digest, Challenge.consumed_at.is_(None), Challenge.expires_at > now,
    ))
    user = lock_active_user(session, user_id) if user_id else None
    if user is None:
        return None
    consumed = session.execute(
        update(Challenge).where(
            Challenge.digest == challenge_digest, Challenge.consumed_at.is_(None),
            Challenge.expires_at > time.time(),
        ).values(consumed_at=time.time()).returning(Challenge.user_id)
    ).scalar_one_or_none()
    if not consumed:
        return None
    key = issue_session(session, user, browser)
    session.add(PasswordAuthorization(session_digest=digest(key), expires_at=now + LINK_SECONDS))
    return user, key


def lock_active_user(session, user_id: str) -> User | None:
    # The write locks this account before credentials or sessions are changed on either database.
    return session.scalar(update(User).where(User.id == user_id, User.active.is_(True))
                          .values(active=True).returning(User).execution_options(populate_existing=True))


def issue_session(session, user: User, browser: str) -> str:
    key = secrets.token_urlsafe(32)
    now = time.time()
    session.execute(delete(SessionToken).where(SessionToken.expires_at <= now))
    key_digest = digest(key)
    session.add(SessionToken(digest=key_digest, user_id=user.id, expires_at=now + SESSION_SECONDS))
    session.flush()
    session.add(SessionDetails(token_digest=key_digest, browser=browser))
    return key


def can_set_password(session, token: str | None) -> bool:
    if not token or len(token) > 128:
        return False
    expiry = session.scalar(select(PasswordAuthorization.expires_at).join(
        SessionToken, SessionToken.digest == PasswordAuthorization.session_digest,
    ).where(PasswordAuthorization.session_digest == digest(token), SessionToken.expires_at > time.time()))
    return expiry is not None and expiry > time.time()


def replace_password(session, user: User, encoded: str) -> None:
    session.merge(PasswordCredential(user_id=user.id, encoded=encoded))
    session.execute(delete(Challenge).where(Challenge.user_id == user.id))
    session.execute(delete(SessionToken).where(SessionToken.user_id == user.id))


def user_for_session(session, token: str | None) -> User | None:
    if not token or len(token) > 128:
        return None
    return session.scalar(
        select(User).join(SessionToken, SessionToken.user_id == User.id).where(
            SessionToken.digest == digest(token), SessionToken.expires_at > time.time(),
            User.active.is_(True),
        )
    )


def revoke_session(session, token: str | None):
    if token and len(token) <= 128:
        session.execute(delete(SessionToken).where(SessionToken.digest == digest(token)))


def send_sign_in(settings: Settings, email: str, token: str, *, recovery: bool = False) -> None:
    if not settings.smtp_host or not settings.smtp_sender:
        raise RuntimeError("Email delivery is not configured.")
    msg = EmailMessage()
    msg["To"] = email
    msg["From"] = settings.smtp_sender
    msg["Subject"] = "Set your TruthLens password" if recovery else "Sign in to your TruthLens workspace"
    instructions = ("Open this link to set a new password for your TruthLens account." if recovery
                    else "Open this link to sign in to your private TruthLens workspace.")
    action = "recover-password" if recovery else "sign-in"
    msg.set_content(
        f"{instructions} "
        "The link works once and expires in 20 minutes.\n\n"
        f"{settings.origin}/#{action}={token}\n"
    )
    context = ssl.create_default_context()
    if settings.smtp_mode == "ssl":
        client = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=12, context=context)
    else:
        client = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=12)
    with client:
        if settings.smtp_mode == "starttls":
            client.starttls(context=context)
        elif settings.smtp_mode not in {"ssl", "plain"}:
            raise RuntimeError("Unsupported SMTP mode.")
        elif settings.smtp_mode == "plain" and settings.smtp_host not in {"127.0.0.1", "localhost", "::1", "mailpit"}:
            raise RuntimeError("Plain SMTP is limited to the local test mail service.")
        if settings.smtp_user:
            client.login(settings.smtp_user, settings.smtp_password)
        client.send_message(msg)


def browser_name(user_agent: str) -> str:
    for token, name in [
        ("Edg/", "Microsoft Edge"), ("Firefox/", "Firefox"),
        ("Chromium/", "Chromium"), ("Chrome/", "Chrome"), ("Safari/", "Safari"),
    ]:
        if token in user_agent:
            return name
    return "Browser"
