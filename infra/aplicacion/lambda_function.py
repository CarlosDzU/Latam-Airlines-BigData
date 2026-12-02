"""Read-only API for LATAM Flight Intelligence.

Only fixed, aggregate queries are exposed. The browser never receives AWS
credentials and cannot submit arbitrary SQL.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import boto3


REGION = os.environ.get("AWS_REGION", "us-east-1")
DATABASE = os.environ.get("ATHENA_DATABASE", "latam_bigdata")
WORKGROUP = os.environ.get("ATHENA_WORKGROUP", "latam-bigdata")
OUTPUT = os.environ["ATHENA_OUTPUT"]
ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "*")
AIRPORTS = {
    "SBGR": "São Paulo–Guarulhos",
    "SBSP": "São Paulo–Congonhas",
}

athena = boto3.client("athena", region_name=REGION)
glue = boto3.client("glue", region_name=REGION)
s3 = boto3.client("s3", region_name=REGION)


def response(status: int, body: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json; charset=utf-8",
            "Access-Control-Allow-Origin": ALLOWED_ORIGIN,
            "Access-Control-Allow-Methods": "GET,OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
            "Cache-Control": "no-store" if status >= 400 else "public, max-age=60",
        },
        "body": json.dumps(body, ensure_ascii=False, default=str),
    }


def run_query(sql: str) -> list[dict]:
    execution = athena.start_query_execution(
        QueryString=sql,
        QueryExecutionContext={"Database": DATABASE},
        ResultConfiguration={"OutputLocation": OUTPUT},
        WorkGroup=WORKGROUP,
    )
    query_id = execution["QueryExecutionId"]
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        state = athena.get_query_execution(QueryExecutionId=query_id)["QueryExecution"]["Status"]
        if state["State"] == "SUCCEEDED":
            break
        if state["State"] in {"FAILED", "CANCELLED"}:
            raise RuntimeError(state.get("StateChangeReason", state["State"]))
        time.sleep(0.4)
    else:
        athena.stop_query_execution(QueryExecutionId=query_id)
        raise TimeoutError("Athena superó el tiempo máximo de respuesta")

    paginator = athena.get_paginator("get_query_results")
    headers = None
    output: list[dict] = []
    for page in paginator.paginate(QueryExecutionId=query_id):
        for row in page["ResultSet"]["Rows"]:
            values = [cell.get("VarCharValue") for cell in row["Data"]]
            if headers is None:
                headers = values
                continue
            output.append(dict(zip(headers, values)))
    return output


def dashboard(period: str) -> dict:
    if not re.fullmatch(r"20\d{2}|all", period):
        raise ValueError("Periodo no válido")
    where = "" if period == "all" else f"WHERE year = {int(period)}"
    rows = run_query(
        f"""
        SELECT year, month, origen,
               SUM(salidas_operadas) AS salidas_operadas,
               SUM(salidas_puntuales) AS salidas_puntuales,
               SUM(k2_alertas_ambar) AS alertas_ambar,
               SUM(k2_alertas_rojas) AS alertas_rojas,
               AVG(k3_indice_propagacion) AS indice_propagacion
        FROM kpi_diario
        {where}
        GROUP BY year, month, origen
        ORDER BY year, month, origen
        """
    )
    return {"source": "athena", "period": period, "items": rows}


def latest_alerts() -> dict:
    rows = run_query(
        """
        SELECT numero_vuelo, origen, destino, salida_prog_utc, nivel_alerta,
               prob_demora15, prob_demora60, o_categoria_vuelo,
               minutos_antes_de_salida
        FROM alertas_tiempo_real
        WHERE run = (
          SELECT MAX(run) FROM alertas_tiempo_real
          WHERE run NOT LIKE '%replay' AND run NOT LIKE '%contraste'
        )
        ORDER BY salida_prog_utc
        LIMIT 1000
        """
    )
    return {
        "source": "athena",
        "scope": "latest_recorded_stream_run",
        "is_current_flight_feed": False,
        "items": rows,
    }


def predictions(query: dict) -> dict:
    date = query.get("date", "2025-01-30")
    origin = query.get("origin", "SBGR").upper()
    level = query.get("level", "all").lower()
    if not re.fullmatch(r"202[3-5]-\d{2}-\d{2}", date):
        raise ValueError("Fecha fuera del periodo histórico 2023–2025")
    if not re.fullmatch(r"[A-Z]{4}", origin):
        raise ValueError("Aeropuerto no válido")
    if level not in {"all", "verde", "ambar", "rojo"}:
        raise ValueError("Nivel de alerta no válido")
    date_key = int(date.replace("-", ""))
    level_filter = "" if level == "all" else f"AND nivel_alerta = '{level}'"
    rows = run_query(
        f"""
        SELECT id_vuelo, numero_vuelo, origen_key AS origen,
               destino_key AS destino, salida_prog_utc,
               prob_demora15, prob_demora60, nivel_alerta,
               version_modelo, demora_salida_min, es_demora15
        FROM fact_vuelo
        WHERE fecha_key = {date_key}
          AND origen_key = '{origin}'
          AND nivel_alerta <> 'sin_prediccion'
          {level_filter}
        ORDER BY prob_demora15 DESC
        LIMIT 200
        """
    )
    return {
        "source": "athena.fact_vuelo",
        "scope": "historical_model_output",
        "is_live_inference": False,
        "date": date,
        "origin": origin,
        "level": level,
        "items": rows,
    }


def flight_category(visibility_miles: float | None, ceiling_ft: int | None) -> str:
    if visibility_miles is None and ceiling_ft is None:
        return "N/D"
    visibility = visibility_miles if visibility_miles is not None else 99
    ceiling = ceiling_ft if ceiling_ft is not None else 99999
    if visibility < 1 or ceiling < 500:
        return "LIFR"
    if visibility < 3 or ceiling < 1000:
        return "IFR"
    if visibility <= 5 or ceiling <= 3000:
        return "MVFR"
    return "VFR"


def as_float(value: str | None) -> float | None:
    try:
        return float(value) if value not in (None, "", "M") else None
    except ValueError:
        return None


def fetch_metar(airport: str) -> dict:
    now = datetime.now(timezone.utc)
    start = now - timedelta(hours=8)
    params = {
        "station": airport,
        "data": "all",
        "year1": start.year,
        "month1": start.month,
        "day1": start.day,
        "year2": now.year,
        "month2": now.month,
        "day2": now.day,
        "tz": "UTC",
        "format": "onlycomma",
        "latlon": "no",
        "elev": "no",
        "missing": "empty",
        "trace": "empty",
        "direct": "no",
        "report_type": [1, 2],
    }
    query = urllib.parse.urlencode(params, doseq=True)
    request = urllib.request.Request(
        f"https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?{query}",
        headers={"User-Agent": "latam-bigdata-academico/1.0"},
    )
    with urllib.request.urlopen(request, timeout=12) as result:
        text = result.read().decode("utf-8", errors="replace")
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        raise RuntimeError(f"Sin METAR reciente para {airport}")
    row = rows[-1]
    temperature_f = as_float(row.get("tmpf"))
    visibility_miles = as_float(row.get("vsby"))
    ceilings = [
        int(value)
        for key, value in row.items()
        if key.startswith("skyl") and value and value.isdigit()
    ]
    ceiling_ft = min(ceilings) if ceilings else None
    return {
        "airport": airport,
        "name": AIRPORTS[airport],
        "observed_at": row.get("valid"),
        "temperature_c": None if temperature_f is None else (temperature_f - 32) * 5 / 9,
        "wind_kt": as_float(row.get("sknt")),
        "gust_kt": as_float(row.get("gust")),
        "visibility_m": None if visibility_miles is None else visibility_miles * 1609.344,
        "ceiling_ft": ceiling_ft,
        "category": flight_category(visibility_miles, ceiling_ft),
        "raw": row.get("metar"),
    }


def weather(query: dict) -> dict:
    requested = query.get("airports", "SBGR,SBSP").split(",")
    airports = [code.strip().upper() for code in requested if code.strip().upper() in AIRPORTS]
    if not airports or len(airports) > len(AIRPORTS):
        raise ValueError("Aeropuertos no válidos")
    items = []
    errors = []
    for airport in airports:
        try:
            items.append(fetch_metar(airport))
        except Exception as error:  # One failed airport must not hide the others.
            errors.append({"airport": airport, "error": str(error)})
    return {
        "source": "Iowa Environmental Mesonet",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "items": items,
        "errors": errors,
    }


def health() -> dict:
    components = {
        "athena": False,
        "s3": False,
        "metar": False,
        "live_flights": False,
    }
    try:
        glue.get_database(Name=DATABASE)
        components["athena"] = True
    except Exception:
        pass
    try:
        bucket = urllib.parse.urlparse(OUTPUT).netloc
        s3.head_bucket(Bucket=bucket)
        components["s3"] = True
    except Exception:
        pass
    return {
        "status": "ok",
        "service": "latam-flight-intelligence-api",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "components": components,
        "model_scope": "historical_batch_and_recorded_stream",
    }


def handler(event: dict, _context) -> dict:
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    if method == "OPTIONS":
        return response(204, {})
    path = event.get("rawPath", "/").rstrip("/") or "/"
    query = event.get("queryStringParameters") or {}
    try:
        if path == "/health":
            payload = health()
        elif path == "/weather":
            payload = weather(query)
        elif path == "/dashboard":
            payload = dashboard(query.get("period", "2025"))
        elif path == "/alerts/latest":
            payload = latest_alerts()
        elif path == "/predictions":
            payload = predictions(query)
        else:
            return response(404, {"error": "Ruta no encontrada"})
        return response(200, payload)
    except ValueError as error:
        return response(400, {"error": str(error)})
    except Exception as error:
        print(json.dumps({"path": path, "error": str(error)}))
        return response(502, {"error": "No se pudo consultar la fuente"})
