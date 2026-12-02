#!/usr/bin/env python3
"""Build the public application snapshot from versioned project evidence."""

from __future__ import annotations

import csv
import json
import os
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs" / "evidencias"
OUTPUT = ROOT / "app" / "data" / "snapshot.json"
APP_CONFIG = ROOT / "app" / "config.json"


def read_csv(relative_path: str) -> list[dict[str, str]]:
    with (EVIDENCE / relative_path).open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def read_json(relative_path: str) -> dict:
    return json.loads((EVIDENCE / relative_path).read_text(encoding="utf-8"))


def number(value: str | int | float | None) -> int | float | None:
    if value in (None, ""):
        return None
    parsed = float(value)
    return int(parsed) if parsed.is_integer() else parsed


def numeric_rows(rows: list[dict[str, str]]) -> list[dict]:
    converted: list[dict] = []
    for row in rows:
        parsed_row = {}
        for key, value in row.items():
            try:
                parsed_row[key] = number(value)
            except (TypeError, ValueError):
                parsed_row[key] = value
        converted.append(parsed_row)
    return converted


def select_test_metric(model: dict, score: str) -> dict:
    return next(
        row
        for row in model["latam_brasil_test"]
        if row["segmento"] == "LATAM Brasil" and row["puntaje"] == score
    )


def main() -> None:
    model = read_json("modelo/modelo_final.json")
    finalist = read_json("experimentos/resumen.json")
    quality = read_json("calidad/reporte_calidad.json")
    amber = select_test_metric(model, "final_y_demora15")
    red = select_test_metric(model, "final_y_demora60")

    snapshot = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": {
            "type": "versioned_evidence",
            "repository": "CarlosDzU/Latam-Airlines-BigData",
            "branch": "prod",
        },
        "models": {
            "operational": {
                "version": model["version"],
                "trained_at": model["ejecucion_utc"],
                "algorithm": model["elegidos"]["y_demora15"]["tipo"],
                "status": "published",
                "amber": {
                    "threshold": model["umbrales"]["final_y_demora15"],
                    "auc_roc": amber["auc_roc"],
                    "auc_pr": amber["auc_pr"],
                    "precision": amber["precision"],
                    "recall": amber["recall"],
                },
                "red": {
                    "threshold": model["umbrales"]["final_y_demora60"],
                    "auc_roc": red["auc_roc"],
                    "auc_pr": red["auc_pr"],
                    "precision": red["precision"],
                    "recall": red["recall"],
                },
            },
            "candidate": {
                "status": "experimental_not_deployed",
                "amber": finalist["finalista_ambar"],
                "red": finalist["finalista_roja"],
                "rule_passed": finalist["regla_cumplida"],
                "auc_pr_valid_improvement": finalist["mejora_auc_pr_valid"],
            },
        },
        "monthly_monitoring": numeric_rows(read_csv("monitoreo/aciertos_mensuales.csv")),
        "monthly_hubs": numeric_rows(read_csv("tablero/kpi_mensual_hubs.csv")),
        "model_metrics": numeric_rows(read_csv("modelo/metricas_modelo_final.csv")),
        "risk_findings": read_csv("eda/hallazgos_eda.csv"),
        "quality": {
            "executed_at": quality["ejecucion_utc"],
            "period": quality["periodo"],
            "rules": quality["reglas"],
        },
        "streaming_demo": numeric_rows(read_csv("tiempo_real/resumen_2025-01-30.csv"))[0],
        "scalability": numeric_rows(read_csv("rendimiento/escalabilidad.csv")),
        "weather_demo": [],
    }

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    api_base = os.environ.get("APP_API_BASE", "").rstrip("/")
    APP_CONFIG.write_text(
        json.dumps(
            {"apiBase": api_base, "refreshSeconds": 300},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    print(f"Wrote {APP_CONFIG.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
