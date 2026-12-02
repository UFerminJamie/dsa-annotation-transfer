#!/usr/bin/env python3
"""Create an Excel report of selected annotations on Athena WSI items."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import sys
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from hpg_athena_transfer.api import APIError, AthenaClient


ANNOTATION_COLUMNS = ("IFS", "cortical heatmap", "medullary heatmap")
GREEN_FILL = PatternFill(fill_type="solid", fgColor="C6EFCE")
RED_FILL = PatternFill(fill_type="solid", fgColor="FFC7CE")


def api_key() -> str:
    """Read the Athena key from the environment or the local ignored .env file."""
    if os.environ.get("ATHENA_API_KEY"):
        return os.environ["ATHENA_API_KEY"]
    env_file = Path.cwd() / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, separator, value = line.partition("=")
            if separator and key.strip() == "ATHENA_API_KEY":
                return value.strip().strip("\"'")
    return ""


def normalized_name(record: dict[str, Any]) -> str:
    annotation = record.get("annotation")
    name = annotation.get("name") if isinstance(annotation, dict) else record.get("name")
    return name.strip().casefold() if isinstance(name, str) else ""


def batch_filename(batch_name: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", batch_name).strip("._") or "batch"
    return f"{safe}_annotation_report.xlsx"


def write_report(client: AthenaClient, destination: str, batch_name: str,
                 output: Path) -> int:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Annotation status"
    headers = ["sample_name", "batch", "folder_name", *ANNOTATION_COLUMNS]
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True)

    slides = client.slides(destination)
    svs_slides = [slide for slide in slides if slide.name.lower().endswith(".svs")]
    for slide in svs_slides:
        folder_name = client.item_folder_name(slide.id)
        annotation_names = {
            normalized_name(record)
            for record in client.annotations(slide.id)
            if record.get("_active") is not False
        }
        row = [slide.name, batch_name, folder_name]
        for annotation in ANNOTATION_COLUMNS:
            row.append("Present" if annotation.casefold() in annotation_names else "Missing")
        sheet.append(row)
        for column, value in enumerate(row[3:], start=4):
            sheet.cell(row=sheet.max_row, column=column).fill = (
                GREEN_FILL if value == "Present" else RED_FILL
            )

    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    sheet.column_dimensions["A"].width = max(
        24, min(60, max((len(str(row[0])) for row in sheet.iter_rows(min_row=2, values_only=True)), default=0) + 2)
    )
    sheet.column_dimensions["B"].width = max(16, min(32, len(batch_name) + 2))
    sheet.column_dimensions["C"].width = 28
    for column in "DEF":
        sheet.column_dimensions[column].width = 22
    workbook.properties.title = f"{batch_name} annotation report"
    workbook.save(output)
    return len(svs_slides)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch_name", help="Batch label used in the output filename")
    parser.add_argument("url", help="Athena collection or folder URL")
    parser.add_argument("--output", type=Path,
                        help="Output .xlsx path (default: <batch>_annotation_report.xlsx)")
    parser.add_argument("--api-url", default="https://athena.rc.ufl.edu/api/v1")
    args = parser.parse_args(argv)

    key = api_key()
    if not key:
        print("ATHENA_API_KEY is missing from the environment or ignored .env file", file=sys.stderr)
        return 2
    output = args.output or Path(batch_filename(args.batch_name))
    try:
        client = AthenaClient(args.api_url, key)
        user = client.check_connection()
        count = write_report(client, args.url, args.batch_name, output)
    except (APIError, ValueError, OSError) as exc:
        message = str(exc) if isinstance(exc, (APIError, ValueError)) else type(exc).__name__
        print("Error: " + message, file=sys.stderr)
        return 2
    print(f"Athena user: {user.get('login') or user['id']}; WSI items: {count}; report: {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
