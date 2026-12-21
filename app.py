
import os
import re
import json
import base64
import secrets
from pathlib import Path
from urllib.parse import urlencode
from datetime import datetime, timedelta, timezone

import requests
from flask import Flask, redirect, request, session, jsonify, send_from_directory
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"
load_dotenv(ENV_PATH, override=True)

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY") or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax"
)

ENVIRONMENT = os.getenv("EBAY_ENV", "PRODUCTION").strip().upper()
IS_SANDBOX = ENVIRONMENT == "SANDBOX"

API_BASE = (
    "https://api.sandbox.ebay.com"
    if IS_SANDBOX else "https://api.ebay.com"
)
AUTH_BASE = (
    "https://auth.sandbox.ebay.com"
    if IS_SANDBOX else "https://auth.ebay.com"
)

CLIENT_ID = os.getenv("EBAY_CLIENT_ID", "").strip()
CLIENT_SECRET = os.getenv("EBAY_CLIENT_SECRET", "").strip()
RUNAME = os.getenv("EBAY_RUNAME", "").strip()
SCOPES = os.getenv("EBAY_SCOPES", "").split()
MARKETPLACE_ID = os.getenv("EBAY_MARKETPLACE_ID", "EBAY_FR").strip()


def json_error(message, status=400, details=None):
    body = {"ok": False, "error": message}
    if details:
        body["details"] = details
    return jsonify(body), status


def ebay_credentials():
    if not CLIENT_ID or not CLIENT_SECRET:
        raise RuntimeError("Identifiants eBay manquants dans .env")

    raw = f"{CLIENT_ID}:{CLIENT_SECRET}".encode()
    return base64.b64encode(raw).decode()


def get_access_token():
    load_dotenv(ENV_PATH, override=True)

    refresh_token = os.getenv("EBAY_REFRESH_TOKEN", "").strip()

    if not refresh_token:
        raise RuntimeError("Refresh Token absent. Reconnectez eBay.")

    response = requests.post(
        f"{API_BASE}/identity/v1/oauth2/token",
        headers={
            "Authorization": f"Basic {ebay_credentials()}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            **({"scope": " ".join(SCOPES)} if SCOPES else {}),
        },
        timeout=25,
    )

    if not response.ok:
        raise RuntimeError(
            f"eBay refuse le renouvellement du jeton ({response.status_code})."
        )

    return response.json()["access_token"]


def ebay_request(method, path, **kwargs):
    token = get_access_token()

    headers = kwargs.pop("headers", {})
    headers.update({
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    })

    if "json" in kwargs:
        headers["Content-Type"] = "application/json"

    response = requests.request(
        method,
        f"{API_BASE}{path}",
        headers=headers,
        timeout=30,
        **kwargs
    )

    try:
        data = response.json() if response.content else {}
    except ValueError:
        data = {"message": response.text[:1500]}

    if not response.ok:
        message = data.get(
            "errors",
            data.get("message", f"Erreur eBay HTTP {response.status_code}")
        )
        raise RuntimeError(json.dumps(message, ensure_ascii=False)[:1800])

    return data


@app.get("/")
def home():
    return send_from_directory(BASE_DIR, "mobistore-dashboard.html")


@app.get("/health")
def health():
    return jsonify({
        "application": "Mobistore",
        "status": "online",
        "environment": ENVIRONMENT.lower()
    })


@app.get("/ebay/connect")
def ebay_connect():
    if not all([CLIENT_ID, CLIENT_SECRET, RUNAME, SCOPES]):
        return json_error(
            "Configuration eBay incomplète. Vérifiez le fichier .env.",
            500
        )

    state = secrets.token_urlsafe(32)
    session["ebay_state"] = state

    params = {
        "client_id": CLIENT_ID,
        "response_type": "code",
        "redirect_uri": RUNAME,
        "scope": " ".join(SCOPES),
        "state": state,
    }

    return redirect(
        f"{AUTH_BASE}/oauth2/authorize?{urlencode(params)}"
    )


@app.get("/ebay/callback")
def ebay_callback():
    if request.args.get("error"):
        return json_error("Autorisation eBay refusée.", 400)

    if request.args.get("state") != session.pop("ebay_state", None):
        return json_error(
            "Vérification de sécurité OAuth incorrecte.",
            400
        )

    code = request.args.get("code")

    if not code:
        return json_error(
            "eBay n'a pas retourné de code d'autorisation.",
            400
        )

    response = requests.post(
        f"{API_BASE}/identity/v1/oauth2/token",
        headers={
            "Authorization": f"Basic {ebay_credentials()}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": RUNAME,
        },
        timeout=30,
    )

    if not response.ok:
        return json_error(
            "Échec de l'échange OAuth eBay.",
            400,
            response.text[:1000]
        )

    refresh_token = response.json().get("refresh_token")

    if not refresh_token:
        return json_error(
            "eBay n'a pas fourni de Refresh Token.",
            400
        )

    lines = (
        ENV_PATH.read_text(encoding="utf-8").splitlines()
        if ENV_PATH.exists() else []
    )

    replaced = False

    for i, line in enumerate(lines):
        if line.startswith("EBAY_REFRESH_TOKEN="):
            lines[i] = "EBAY_REFRESH_TOKEN=" + refresh_token
            replaced = True

    if not replaced:
        lines.append("EBAY_REFRESH_TOKEN=" + refresh_token)

    temp = ENV_PATH.with_suffix(".env.tmp")
    temp.write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8"
    )
    temp.replace(ENV_PATH)

    load_dotenv(ENV_PATH, override=True)

    return redirect("/?ebay=connected")


@app.get("/api/ebay/status")
@app.get("/ebay/status")
def ebay_status():
    try:
        get_access_token()

        return jsonify({
            "connected": True,
            "environment": ENVIRONMENT.lower(),
            "marketplace": MARKETPLACE_ID
        })

    except Exception as exc:
        return jsonify({
            "connected": False,
            "environment": ENVIRONMENT.lower(),
            "message": str(exc)
        })


@app.get("/api/ebay/inventory")
@app.get("/ebay/annonces")
def ebay_inventory():
    try:
        limit = min(
            max(int(request.args.get("limit", 100)), 1),
            200
        )

        data = ebay_request(
            "GET",
            "/sell/inventory/v1/inventory_item",
            params={"limit": limit}
        )

        items = data.get("inventoryItems", [])

        return jsonify({
            "ok": True,
            "total": data.get("total", len(items)),
            "items": items
        })

    except Exception as exc:
        return json_error(
            "Impossible de récupérer le stock eBay.",
            400,
            str(exc)
        )


@app.get("/api/ebay/offers")
def ebay_offers():
    try:
        limit = min(
            max(int(request.args.get("limit", 100)), 1),
            200
        )

        data = ebay_request(
            "GET",
            "/sell/inventory/v1/offer",
            params={
                "limit": limit,
                "marketplace_id": MARKETPLACE_ID
            }
        )

        return jsonify({
            "ok": True,
            "total": data.get("total", 0),
            "offers": data.get("offers", [])
        })

    except Exception as exc:
        return json_error(
            "Impossible de récupérer les offres eBay.",
            400,
            str(exc)
        )


@app.get("/api/ebay/orders")
def ebay_orders():
    try:
        days = min(
            max(int(request.args.get("days", 30)), 1),
            90
        )

        start = (
            datetime.now(timezone.utc) - timedelta(days=days)
        ).strftime("%Y-%m-%dT%H:%M:%S.000Z")

        filt = f"creationdate:[{start}..]"

        data = ebay_request(
            "GET",
            "/sell/fulfillment/v1/order",
            params={
                "limit": 100,
                "filter": filt
            }
        )

        orders = data.get("orders", [])

        total = sum(
            float(
                o.get("pricingSummary", {})
                .get("total", {})
                .get("value", 0) or 0
            )
            for o in orders
        )

        return jsonify({
            "ok": True,
            "orders": orders,
            "count": len(orders),
            "revenue": round(total, 2),
            "currency": "EUR",
            "days": days
        })

    except Exception as exc:
        return json_error(
            "Impossible de récupérer les commandes.",
            400,
            str(exc)
        )


@app.post("/api/ebay/publish")
def publish_listing():
    payload = request.get_json(silent=True) or {}

    required = [
        "sku",
        "title",
        "description",
        "price",
        "quantity",
        "category_id"
    ]

    missing = [
        key for key in required
        if payload.get(key) in (None, "")
    ]

    if missing:
        return json_error(
            "Champs obligatoires manquants : " + ", ".join(missing),
            400
        )

    sku = str(payload["sku"]).strip()

    if not re.fullmatch(r"[A-Za-z0-9._-]{1,50}", sku):
        return json_error("SKU invalide.", 400)

    try:
        price = float(payload["price"])
        quantity = int(payload["quantity"])

        if price <= 0 or quantity < 1:
            raise ValueError()

    except (TypeError, ValueError):
        return json_error("Prix ou quantité invalide.", 400)

    location_key = os.getenv("EBAY_MERCHANT_LOCATION_KEY", "").strip()
    payment_policy = os.getenv("EBAY_PAYMENT_POLICY_ID", "").strip()
    return_policy = os.getenv("EBAY_RETURN_POLICY_ID", "").strip()
    fulfillment_policy = os.getenv("EBAY_FULFILLMENT_POLICY_ID", "").strip()

    if not all([
        location_key,
        payment_policy,
        return_policy,
        fulfillment_policy
    ]):
        return json_error(
            "Configuration de publication incomplète. "
            "Les identifiants des politiques eBay et du lieu d'expédition "
            "doivent être configurés dans .env.",
            400
        )

    try:
        product = {
            "title": str(payload["title"])[:80],
            "description": str(payload["description"]),
            "imageUrls": payload.get("image_urls", [])[:12],
            "aspects": payload.get("aspects", {}),
        }

        ebay_request(
            "PUT",
            f"/sell/inventory/v1/inventory_item/{sku}",
            json={
                "availability": {
                    "shipToLocationAvailability": {
                        "quantity": quantity
                    }
                },
                "condition": payload.get("condition", "NEW"),
                "product": product,
            }
        )

        offer = ebay_request(
            "POST",
            "/sell/inventory/v1/offer",
            json={
                "sku": sku,
                "marketplaceId": MARKETPLACE_ID,
                "format": "FIXED_PRICE",
                "availableQuantity": quantity,
                "categoryId": str(payload["category_id"]),
                "merchantLocationKey": location_key,
                "listingDescription": str(payload["description"]),
                "pricingSummary": {
                    "price": {
                        "value": f"{price:.2f}",
                        "currency": "EUR"
                    }
                },
                "listingPolicies": {
                    "paymentPolicyId": payment_policy,
                    "returnPolicyId": return_policy,
                    "fulfillmentPolicyId": fulfillment_policy,
                },
            }
        )

        offer_id = offer.get("offerId")

        if not offer_id:
            return json_error(
                "eBay n'a pas retourné d'identifiant d'offre.",
                502,
                offer
            )

        published = ebay_request(
            "POST",
            f"/sell/inventory/v1/offer/{offer_id}/publish"
        )

        return jsonify({
            "ok": True,
            "message": "Annonce publiée sur eBay.",
            "sku": sku,
            "offer_id": offer_id,
            "result": published
        })

    except Exception as exc:
        return json_error(
            "La publication n'a pas abouti.",
            400,
            str(exc)
        )


@app.get("/api/amazon/status")
def amazon_status():
    access_key = os.getenv("AMAZON_ACCESS_KEY", "").strip()
    secret_key = os.getenv("AMAZON_SECRET_KEY", "").strip()
    partner_tag = os.getenv("AMAZON_PARTNER_TAG", "").strip()

    ready = bool(access_key and secret_key and partner_tag)

    return jsonify({
        "connected": ready,
        "provider": "Amazon Creators API / Product Advertising API",
        "credentials_configured": ready,
        "live_data": False,
        "message": (
            "Identifiants détectés. L'intégration API doit encore être validée."
            if ready
            else "Accès API Amazon non configuré. Aucun prix ni stock Amazon n'est simulé."
        )
    })


@app.post("/api/research/calculate")
def research_calculate():
    payload = request.get_json(silent=True) or {}

    try:
        cost = float(payload.get("cost", 0))
        shipping = float(payload.get("shipping", 0))
        fees = float(payload.get("fees_percent", 12))
        ads = float(payload.get("ads_percent", 5))
        target = float(payload.get("margin_percent", 30))
        other = float(payload.get("other_costs", 0))

        if min(cost, shipping, fees, ads, target, other) < 0:
            raise ValueError()

        if fees >= 100 or ads >= 100 or target >= 100 or fees + ads + target >= 100:
            return json_error(
                "Les pourcentages de frais et de marge sont trop élevés.",
                400
            )

        fixed = cost + shipping + other
        raw = fixed / (1 - (fees + ads + target) / 100)

        price = (int(raw) + (1 if raw > int(raw) + 0.99 else 0)) + 0.99

        if price < raw:
            price += 1

        variable = price * (fees + ads) / 100
        profit = price - fixed - variable

        return jsonify({
            "ok": True,
            "recommended_price": round(price, 2),
            "fixed_costs": round(fixed, 2),
            "estimated_variable_fees": round(variable, 2),
            "estimated_profit": round(profit, 2),
            "estimated_margin_percent": round(profit / price * 100, 2) if price else 0,
            "source": "calculation_only",
            "warning": "Estimation uniquement : aucun prix, stock ou frais réels Amazon/eBay n'a été vérifié."
        })

    except (TypeError, ValueError):
        return json_error("Valeurs de calcul invalides.", 400)


@app.get("/api/config")
def config_status():
    return jsonify({
        "marketplace": MARKETPLACE_ID,
        "environment": ENVIRONMENT.lower(),
        "publishing_ready": all(
            os.getenv(k)
            for k in [
                "EBAY_MERCHANT_LOCATION_KEY",
                "EBAY_PAYMENT_POLICY_ID",
                "EBAY_RETURN_POLICY_ID",
                "EBAY_FULFILLMENT_POLICY_ID"
            ]
        ),
        "scopes_configured": bool(SCOPES)
    })


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False
    )
