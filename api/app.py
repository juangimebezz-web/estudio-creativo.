"""Private server-side bridge between Estudio Creativo and LLOS.

The browser never receives the LLOS bearer token. Configure all secrets as
Render environment variables; do not commit credentials.
"""
from __future__ import annotations

import hmac
import ipaddress
import os
import re
import time
from collections import defaultdict, deque
from threading import Lock

import requests
from flask import Flask, jsonify, make_response, request

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024
MAX_FIELD = 1800
WINDOW_SECONDS = 60
PER_IP_PER_MINUTE = 5
GLOBAL_PER_MINUTE = 20
GLOBAL_PER_HOUR = 120
_lock = Lock()
_by_ip: dict[str, deque] = defaultdict(deque)
_global_minute: deque = deque()
_global_hour: deque = deque()

ALLOWED_FIELDS = {
    "marca", "canal", "producto", "oferta", "objetivo",
    "audiencia", "etapa", "formato", "detalles",
}
ALLOWED_BRANDS = {"CONEXIA", "LLOS"}
ALLOWED_CHANNELS = {"INSTAGRAM", "TIKTOK", "FACEBOOK", "TELEGRAM"}


def _allowed_origins() -> set[str]:
    raw = os.environ.get(
        "ALLOWED_ORIGINS",
        "https://estudio-creativo-y0gv.onrender.com",
    )
    return {x.strip().rstrip("/") for x in raw.split(",") if x.strip()}


def _origin() -> str:
    return request.headers.get("Origin", "").strip().rstrip("/")


def _cors(response):
    origin = _origin()
    if origin and origin in _allowed_origins():
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = (
            "Content-Type, X-Estudio-Access-Code"
        )
        response.headers["Access-Control-Max-Age"] = "600"
        response.headers["Vary"] = "Origin"
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.after_request
def add_headers(response):
    return _cors(response)


def _valid_access_code() -> bool:
    expected = os.environ.get("ESTUDIO_ACCESS_CODE", "")
    supplied = request.headers.get("X-Estudio-Access-Code", "")
    return bool(expected and supplied and hmac.compare_digest(expected, supplied))


def _rate_limit() -> int:
    now = time.monotonic()
    minute = now - WINDOW_SECONDS
    hour = now - 3600
    try:
        ip = str(ipaddress.ip_address(request.remote_addr or "0.0.0.0"))
    except ValueError:
        ip = "unknown"
    with _lock:
        while _global_minute and _global_minute[0] <= minute:
            _global_minute.popleft()
        while _global_hour and _global_hour[0] <= hour:
            _global_hour.popleft()
        queue = _by_ip[ip]
        while queue and queue[0] <= minute:
            queue.popleft()
        if len(queue) >= PER_IP_PER_MINUTE:
            return max(1, int(queue[0] + WINDOW_SECONDS - now + 0.999))
        if len(_global_minute) >= GLOBAL_PER_MINUTE:
            return max(1, int(_global_minute[0] + WINDOW_SECONDS - now + 0.999))
        if len(_global_hour) >= GLOBAL_PER_HOUR:
            return max(1, int(_global_hour[0] + 3600 - now + 0.999))
        queue.append(now)
        _global_minute.append(now)
        _global_hour.append(now)
    return 0


def _contains_secret(value: str) -> bool:
    patterns = (
        r"(?i)(api[_-]?key|access[_-]?token|secret|password)\s*[:=]",
        r"(?i)bearer\s+[a-z0-9._-]{12,}",
        r"\bsk-[A-Za-z0-9_-]{16,}\b",
    )
    return any(re.search(pattern, value) for pattern in patterns)


@app.route("/health", methods=["GET"])
def health():
    # Does not reveal whether secrets are configured.
    return jsonify(service="estudio-creativo-proxy", status="ok")


@app.route("/api/estudio-creativo/generar", methods=["POST", "OPTIONS"])
def generate():
    if request.method == "OPTIONS":
        if _origin() not in _allowed_origins():
            return jsonify(error="Origen no permitido."), 403
        return make_response("", 204)

    if _origin() not in _allowed_origins():
        return jsonify(error="Origen no permitido."), 403

    if not _valid_access_code():
        return jsonify(error="Acceso no autorizado. Revisá la clave de acceso."), 401

    retry = _rate_limit()
    if retry:
        response = jsonify(error="Límite temporal alcanzado. Intentá más tarde.")
        response.headers["Retry-After"] = str(retry)
        return response, 429

    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) - ALLOWED_FIELDS:
        return jsonify(error="El brief no tiene un formato válido."), 400

    cleaned = {}
    for key in ALLOWED_FIELDS:
        value = data.get(key, "")
        if not isinstance(value, str):
            return jsonify(error=f"El campo {key} debe ser texto."), 400
        value = value.strip()
        if len(value) > MAX_FIELD:
            return jsonify(error=f"El campo {key} supera el tamaño permitido."), 400
        if _contains_secret(value):
            return jsonify(error="Quitá claves o credenciales del brief."), 400
        cleaned[key] = value

    if cleaned["marca"].upper() not in ALLOWED_BRANDS:
        return jsonify(error="La marca debe ser CONEXIA o LLOS."), 400
    if cleaned["canal"].upper() not in ALLOWED_CHANNELS:
        return jsonify(error="Canal no válido."), 400
    for key in ("producto", "objetivo"):
        if not cleaned[key]:
            return jsonify(error=f"Completá el campo {key}."), 400

    ll_url = os.environ.get(
        "LLOS_API_URL",
        "https://llos-personal.onrender.com/api/estudio-creativo/generar",
    ).strip()
    ll_token = os.environ.get("ESTUDIO_CREATIVO_LLOS_TOKEN", "").strip()
    if not ll_token or not ll_url.startswith("https://"):
        return jsonify(error="La conexión privada con LLOS todavía no está configurada."), 503

    try:
        upstream = requests.post(
            ll_url,
            json=cleaned,
            headers={
                "Authorization": "Bearer " + ll_token,
                "Origin": _origin(),
                "Content-Type": "application/json",
            },
            timeout=(8, 75),
        )
    except requests.RequestException:
        app.logger.warning("No se pudo contactar el servicio creativo de LLOS.")
        return jsonify(error="No se pudo conectar con LLOS. Intentá nuevamente."), 502

    if upstream.status_code == 401:
        return jsonify(error="La conexión privada con LLOS requiere configuración."), 503
    if upstream.status_code == 429:
        return jsonify(error="LLOS alcanzó su límite temporal. Esperá un momento."), 429
    if upstream.status_code >= 500:
        return jsonify(error="El motor de IA de LLOS no está disponible ahora."), 502
    if upstream.status_code != 200:
        return jsonify(error="LLOS rechazó el brief. Revisá los datos."), 400

    try:
        result = upstream.json()
    except ValueError:
        return jsonify(error="LLOS devolvió una respuesta no válida."), 502
    content = result.get("contenido") if isinstance(result, dict) else None
    if not isinstance(content, str) or not content.strip():
        return jsonify(error="LLOS no devolvió una propuesta utilizable."), 502

    return jsonify(ok=True, motor="LLOS", contenido=content[:12000]), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))
