"""Loads policy_params.json once. Rule values live in that file, each with its source document."""
import json
from datetime import date, timedelta
from pathlib import Path

PARAMS_PATH = Path(__file__).resolve().parent / "policy_params.json"

with open(PARAMS_PATH, encoding="utf-8") as _f:
    P = json.load(_f)

REFERENCE_DATE = date.fromisoformat(P["reference_date"])


def region_of_hub(hub):
    return P["regions"]["hubs"].get(hub)


def is_after_reference(iso_date, days=0):
    return date.fromisoformat(iso_date) > REFERENCE_DATE + timedelta(days=days) if iso_date else False


def at_least_days_after_reference(iso_date, days):
    return date.fromisoformat(iso_date) >= REFERENCE_DATE + timedelta(days=days) if iso_date else False
