"""Валидация JWT (OAuth2/OIDC) по JWKs Identity Provider.

Как в эталонной реализации:
  * при старте сервис проверяет конфигурацию и загружает OIDC metadata + JWKs
    (при ошибке сервис не стартует — fail-fast);
  * каждый запрос проверяется локально: подпись RS256, issuer, audience, exp —
    к IdP за проверкой не ходим.
"""
import logging
import os
from functools import wraps

import jwt
import requests
from flask import g, jsonify, request
from jwt import PyJWKClient

AUTH_ISSUER = os.getenv("AUTH_ISSUER", "").rstrip("/")
AUTH_AUDIENCE = os.getenv("AUTH_AUDIENCE", "")

_jwk_client = None
_issuer = None


def init_auth():
    """Проверяет конфигурацию и загружает ключи IdP. Вызывается при старте сервиса."""
    global _jwk_client, _issuer
    if not AUTH_ISSUER.startswith("https://"):
        raise RuntimeError(
            "AUTH_ISSUER не задан или без https:// — нужен домен IdP, "
            "например https://dev-xxxxx.us.auth0.com"
        )
    if not AUTH_AUDIENCE:
        raise RuntimeError(
            "AUTH_AUDIENCE не задан — нужен Identifier API из Auth0, "
            "например https://lab5-api"
        )
    cfg = requests.get(
        f"{AUTH_ISSUER}/.well-known/openid-configuration", timeout=10
    ).json()
    _issuer = cfg["issuer"]
    _jwk_client = PyJWKClient(cfg["jwks_uri"], cache_keys=True)
    _jwk_client.get_signing_keys()  # JWKs должен быть доступен уже на старте
    logging.info("OIDC metadata загружена: issuer=%s", _issuer)


def validate_token(token):
    """Подпись RS256 + issuer + audience + exp + sub. Бросает исключение при ошибке."""
    if _jwk_client is None:
        init_auth()
    key = _jwk_client.get_signing_key_from_jwt(token)
    return jwt.decode(
        token,
        key.key,
        algorithms=["RS256"],
        issuer=_issuer,
        audience=AUTH_AUDIENCE,
        options={"require": ["exp", "sub"]},
    )


def get_username(claims):
    """Пользователь из JWT (вместо удалённого заголовка X-User-Name)."""
    for claim in ("preferred_username", "email", "nickname", "name"):
        if claims.get(claim):
            return claims[claim]
    return claims.get("sub")


def _unauthorized():
    resp = jsonify({"message": "Unauthorized"})
    resp.status_code = 401
    resp.headers["WWW-Authenticate"] = "Bearer"
    return resp


def require_auth(view):
    """Закрывает метод token-based авторизацией: 401 без/с невалидным токеном."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return _unauthorized()
        try:
            claims = validate_token(header[7:].strip())
        except Exception as exc:
            # причина отказа видна в логах сервиса (истёк exp, чужой aud, подпись и т.п.)
            logging.warning("JWT rejected: %s", exc)
            return _unauthorized()
        g.claims = claims
        g.username = get_username(claims)
        if not g.username:
            return _unauthorized()
        return view(*args, **kwargs)

    return wrapper
