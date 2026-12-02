#!/usr/bin/env python3
"""Create the Lambda ZIP that can be uploaded through the AWS console."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "infra" / "aplicacion" / "lambda_function.py"
OUTPUT = ROOT / "dist" / "latam-flight-intelligence-api.zip"

OUTPUT.parent.mkdir(parents=True, exist_ok=True)
with ZipFile(OUTPUT, "w", ZIP_DEFLATED) as archive:
    archive.write(SOURCE, "lambda_function.py")

print(OUTPUT)
