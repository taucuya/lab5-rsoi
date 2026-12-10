"""Unit-тесты авторизации (security.py): конфигурация, 401, пользователь из JWT.

Полная проверка JWT (подпись RS256 по JWKs, issuer, audience, exp) выполняется
интеграционно Postman-коллекцией против реального IdP.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from flask import Flask, g, jsonify

import security
from security import require_auth, get_username


@pytest.fixture()
def client():
    app = Flask(__name__)

    @app.route("/api/v1/protected")
    @require_auth
    def protected():
        return jsonify({"username": g.username})

    return app.test_client()


# --- конфигурация (fail-fast при старте, как в эталонной реализации) ---------

def test_init_auth_rejects_http_issuer(monkeypatch):
    monkeypatch.setattr(security, "AUTH_ISSUER", "http://example.com")
    monkeypatch.setattr(security, "AUTH_AUDIENCE", "https://lab5-api")
    with pytest.raises(RuntimeError):
        security.init_auth()


def test_init_auth_requires_audience(monkeypatch):
    monkeypatch.setattr(security, "AUTH_ISSUER", "https://example.com")
    monkeypatch.setattr(security, "AUTH_AUDIENCE", "")
    with pytest.raises(RuntimeError):
        security.init_auth()


# --- 401 ----------------------------------------------------------------------

def test_401_without_token(client):
    resp = client.get("/api/v1/protected")
    assert resp.status_code == 401
    assert resp.headers.get("WWW-Authenticate") == "Bearer"


def test_401_wrong_scheme_and_empty_token(client):
    assert client.get("/api/v1/protected", headers={"Authorization": "Basic abc"}).status_code == 401
    assert client.get("/api/v1/protected", headers={"Authorization": "Bearer"}).status_code == 401
    assert client.get("/api/v1/protected", headers={"Authorization": "Bearer "}).status_code == 401


def test_401_on_invalid_token(client, monkeypatch):
    def broken(token):
        raise Exception("invalid token")

    monkeypatch.setattr(security, "validate_token", broken)
    resp = client.get("/api/v1/protected", headers={"Authorization": "Bearer bad.token"})
    assert resp.status_code == 401


def test_401_when_no_user_in_claims(client, monkeypatch):
    monkeypatch.setattr(security, "validate_token", lambda t: {"scope": "openid"})
    resp = client.get("/api/v1/protected", headers={"Authorization": "Bearer good"})
    assert resp.status_code == 401


# --- успешный запрос ----------------------------------------------------------

def test_valid_token_200_and_username(client, monkeypatch):
    monkeypatch.setattr(security, "validate_token", lambda t: {"preferred_username": "alice", "sub": "1"})
    resp = client.get("/api/v1/protected", headers={"Authorization": "Bearer good"})
    assert resp.status_code == 200
    assert resp.get_json()["username"] == "alice"


def test_username_priority():
    assert get_username({"preferred_username": "a", "email": "b"}) == "a"
    assert get_username({"email": "b", "sub": "s"}) == "b"
    assert get_username({"sub": "auth0|1"}) == "auth0|1"
