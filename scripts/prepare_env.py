#!/usr/bin/env python3
"""Готовит Postman-файлы к прогону тестов (в CI, до запуска newman).

1) Заполняет v1/postman/environment.json значениями из переменных окружения
   (в GitHub Actions это секреты):
       SERVICE_URL           — адрес gateway (по умолчанию http://localhost:8080)
       IDENTITY_PROVIDER_URL — адрес IdP (если не задан, берётся AUTH_ISSUER)
       IDP_USERNAME, IDP_PASSWORD, IDP_CLIENT_ID, IDP_CLIENT_SECRET

2) Адаптирует копию v1/postman/collection.json под текущий Auth0:
   * параметры токен-запроса переименовываются clientId -> client_id,
     clientSecret -> client_secret (с версии 2024 Auth0 не принимает
     legacy camelCase-имена в теле запроса и отвечает access_denied);
   * в токен-запрос добавляется audience = {{audience}} (как в эталонной
     коллекции v3): без него Auth0 выдаёт дефолтный OIDC-токен с aud
     вида [tenant, tenant/userinfo], и сервисы его не принимают;
   * подставляются тестовые данные варианта v1: flightNumber = AFL031.

Файлы коллекции и environment.json в репозитории НЕ меняются — правится только
рабочая копия перед прогоном (git status после локального запуска: git restore v1/postman/).
"""
import json
import os

ENV_FILE = "v1/postman/environment.json"
COLLECTION_FILE = "v1/postman/collection.json"

CLIENT_PARAMS = {"clientId": "client_id", "clientSecret": "client_secret"}

env_values = {
    "serviceUrl": os.getenv("SERVICE_URL", "http://localhost:8080").rstrip("/"),
    "identityProviderUrl": (os.getenv("IDENTITY_PROVIDER_URL") or os.getenv("AUTH_ISSUER", "")).rstrip("/"),
    "username": os.getenv("IDP_USERNAME", ""),
    "password": os.getenv("IDP_PASSWORD", ""),
    "clientId": os.getenv("IDP_CLIENT_ID", ""),
    "clientSecret": os.getenv("IDP_CLIENT_SECRET", ""),
}

# 1. environment.json
with open(ENV_FILE) as f:
    env = json.load(f)
for v in env["values"]:
    if v["key"] in env_values and env_values[v["key"]]:
        v["value"] = env_values[v["key"]]
        v["enabled"] = True

audience = os.getenv("AUTH_AUDIENCE", "")
if audience and not any(v["key"] == "audience" for v in env["values"]):
    env["values"].append({"key": "audience", "value": audience, "enabled": True})
with open(ENV_FILE, "w") as f:
    json.dump(env, f, ensure_ascii=False, indent=4)

# 2. collection.json
with open(COLLECTION_FILE) as f:
    collection = json.load(f)


def patch_items(items):
    for item in items:
        if "item" in item:
            patch_items(item["item"])
            continue
        body = item.get("request", {}).get("body", {})
        for fields in (body.get("urlencoded", []), body.get("formdata", [])):
            for field in fields:
                if field.get("key") in CLIENT_PARAMS:
                    field["key"] = CLIENT_PARAMS[field["key"]]
        # токен-запрос: явный audience (как в эталонной коллекции v3)
        if body.get("mode") == "urlencoded" and audience:
            keys = {f.get("key") for f in body["urlencoded"]}
            if "grant_type" in keys and "audience" not in keys:
                body["urlencoded"].append(
                    {"key": "audience", "value": "{{audience}}", "type": "text"})


patch_items(collection["item"])

for v in collection.get("variable", []):
    if v.get("key") == "flightNumber" and not v.get("value"):
        v["value"] = "AFL031"

with open(COLLECTION_FILE, "w") as f:
    json.dump(collection, f, ensure_ascii=False, indent="\t")

filled = ", ".join(k for k, val in env_values.items() if val)
print("Заполнены переменные:", filled or "нет (не заданы переменные окружения)")
print("Коллекция адаптирована: client_id/client_secret, flightNumber=AFL031")
