"""
LTI 1.3 / LTI Advantage tool provider (plan §9) — SCAFFOLD
=========================================================
The protocol surface that works across Canvas / Blackboard / Moodle / D2L:

  * OIDC third-party login initiation        (login)
  * JWKS — our public keys                    (public_jwks)
  * Launch id_token verification              (verify_launch)
  * Deep Linking content-selection response   (deep_link_response)
  * Assignment & Grades Service score post    (post_grade)

RSA JWT sign/verify needs PyJWT + cryptography; the flow needs a registered LMS
(env vars below). When those are absent everything degrades gracefully and the
endpoints report exactly what is missing. Nothing here is exercisable without a
real LMS registration, so it ships as a documented, structurally-complete scaffold.

Env: TL_LTI_ISSUER, TL_LTI_CLIENT_ID, TL_LTI_DEPLOYMENT_ID, TL_LTI_AUTH_LOGIN_URL,
     TL_LTI_AUTH_TOKEN_URL, TL_LTI_PLATFORM_JWKS_URL, TL_LTI_TOOL_URL,
     TL_LTI_PRIVATE_KEY_PATH
"""

from __future__ import annotations

import os
import json
import time
import secrets
import logging
from typing import Dict, Any, List
from urllib.parse import urlencode

logger = logging.getLogger("TruthLensAI.LTI")

_LTI = "https://purl.imsglobal.org/spec/lti/claim/"
_DL = "https://purl.imsglobal.org/spec/lti-dl/claim/"
_AGS = "https://purl.imsglobal.org/spec/lti-ags/claim/"
_KID = "truthlens-1"


def _config() -> Dict[str, str]:
    return {
        "issuer": os.getenv("TL_LTI_ISSUER", ""),
        "client_id": os.getenv("TL_LTI_CLIENT_ID", ""),
        "deployment_id": os.getenv("TL_LTI_DEPLOYMENT_ID", ""),
        "auth_login_url": os.getenv("TL_LTI_AUTH_LOGIN_URL", ""),
        "auth_token_url": os.getenv("TL_LTI_AUTH_TOKEN_URL", ""),
        "platform_jwks_url": os.getenv("TL_LTI_PLATFORM_JWKS_URL", ""),
        "tool_url": os.getenv("TL_LTI_TOOL_URL", "http://localhost:8000"),
        "private_key_path": os.getenv("TL_LTI_PRIVATE_KEY_PATH", ""),
    }


def _have_jwt() -> bool:
    try:
        import jwt  # noqa: F401  (PyJWT)
        return True
    except Exception:
        return False


def _private_key():
    cfg = _config()
    path = cfg["private_key_path"]
    if path and os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    return None


def status() -> Dict[str, Any]:
    cfg = _config()
    configured = all(cfg[k] for k in ("issuer", "client_id", "auth_login_url", "platform_jwks_url"))
    return {
        "configured": configured,
        "pyjwt_available": _have_jwt(),
        "has_private_key": bool(_private_key()),
        "issuer": cfg["issuer"] or None,
        "tool_url": cfg["tool_url"],
        "note": "Register the tool in your LMS and set TL_LTI_* env vars to activate.",
    }


def login(params: Dict[str, str]) -> Dict[str, Any]:
    """OIDC third-party login initiation → platform authorization redirect URL."""
    cfg = _config()
    if not cfg["auth_login_url"] or not cfg["client_id"]:
        return {"ok": False, "error": "LTI not configured (set TL_LTI_* env vars)."}
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    q = {
        "scope": "openid", "response_type": "id_token", "response_mode": "form_post",
        "prompt": "none", "client_id": cfg["client_id"],
        "redirect_uri": cfg["tool_url"].rstrip("/") + "/api/lti/launch",
        "login_hint": params.get("login_hint", ""),
        "lti_message_hint": params.get("lti_message_hint", ""),
        "state": state, "nonce": nonce,
    }
    return {"ok": True, "redirect": cfg["auth_login_url"] + "?" + urlencode(q),
            "state": state, "nonce": nonce}


def verify_launch(id_token: str) -> Dict[str, Any]:
    """Verify a launch id_token against the platform JWKS; return its claims."""
    cfg = _config()
    if not _have_jwt():
        return {"ok": False, "error": "Install PyJWT + cryptography (pip install pyjwt cryptography)."}
    if not cfg["platform_jwks_url"] or not id_token:
        return {"ok": False, "error": "LTI platform JWKS not configured or no id_token."}
    try:
        import jwt
        from jwt import PyJWKClient
        signing_key = PyJWKClient(cfg["platform_jwks_url"]).get_signing_key_from_jwt(id_token).key
        claims = jwt.decode(id_token, signing_key, algorithms=["RS256"], audience=cfg["client_id"])
        return {
            "ok": True,
            "message_type": claims.get(_LTI + "message_type"),
            "roles": claims.get(_LTI + "roles", []),
            "context": claims.get(_LTI + "context", {}),
            "claims": claims,
        }
    except Exception as e:
        return {"ok": False, "error": f"launch verification failed: {e}"}


def public_jwks() -> Dict[str, Any]:
    """Expose our public key as JWKS so the platform can verify our signed JWTs."""
    if not _have_jwt():
        return {"keys": [], "error": "PyJWT/cryptography not installed."}
    pk = _private_key()
    if not pk:
        return {"keys": [], "error": "No TL_LTI_PRIVATE_KEY_PATH configured (see generate_keypair_pem)."}
    try:
        from jwt.algorithms import RSAAlgorithm
        from cryptography.hazmat.primitives.serialization import load_pem_private_key
        pub = load_pem_private_key(pk.encode(), password=None).public_key()
        jwk = json.loads(RSAAlgorithm.to_jwk(pub))  # type: ignore[arg-type]
        jwk.update({"use": "sig", "alg": "RS256", "kid": _KID})
        return {"keys": [jwk]}
    except Exception as e:
        return {"keys": [], "error": str(e)}


def deep_link_response(claims: Dict[str, Any], items: List[Dict]) -> Dict[str, Any]:
    """Signed Deep Linking response JWT carrying selected content items."""
    cfg = _config()
    pk = _private_key()
    if not _have_jwt() or not pk:
        return {"ok": False, "error": "Deep Linking requires PyJWT + a configured private key."}
    try:
        import jwt
        now = int(time.time())
        payload = {
            "iss": cfg["client_id"], "aud": cfg["issuer"], "iat": now, "exp": now + 600,
            "nonce": secrets.token_urlsafe(16),
            _LTI + "message_type": "LtiDeepLinkingResponse",
            _LTI + "version": "1.3.0",
            _LTI + "deployment_id": cfg["deployment_id"],
            _DL + "content_items": items,
        }
        token = jwt.encode(payload, pk, algorithm="RS256", headers={"kid": _KID})
        settings = claims.get(_DL + "deep_linking_settings", {})
        return {"ok": True, "jwt": token, "return_url": settings.get("deep_link_return_url", "")}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def post_grade(claims: Dict[str, Any], score: float, maximum: float = 100) -> Dict[str, Any]:
    """Submit a score via the Assignment & Grades Service (AGS)."""
    ags = claims.get(_AGS + "endpoint", {})
    lineitem = ags.get("lineitem") if isinstance(ags, dict) else None
    if not lineitem:
        return {"ok": False, "error": "No AGS lineitem in launch claims."}
    if not _have_jwt() or not _config()["auth_token_url"]:
        return {"ok": False, "error": "AGS requires PyJWT + TL_LTI_AUTH_TOKEN_URL."}
    # Production: client_credentials OAuth2 with a signed client assertion to get an
    # access token, then POST an LTI-AGS Score to {lineitem}/scores. Scaffolded here.
    return {
        "ok": False,
        "scaffold": True,
        "error": "AGS score submission is scaffolded — wire client_credentials token exchange for production.",
        "lineitem": lineitem, "score": score, "maximum": maximum,
    }


def generate_keypair_pem() -> Dict[str, Any]:
    """One-time helper: generate an RSA keypair. Store the private key, serve the public via JWKS."""
    try:
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives import serialization
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        priv = key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption()).decode()
        return {"ok": True, "private_key_pem": priv}
    except Exception as e:
        return {"ok": False, "error": f"cryptography not installed: {e}"}
