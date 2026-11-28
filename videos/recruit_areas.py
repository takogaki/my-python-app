import json
from pathlib import Path

from django.core.exceptions import ValidationError


# Digital Agency Address Base Registry, active municipality rows as of 2026-11-29.
# https://www.digital.go.jp/policies/base_registry_address
# Only the local government code, prefecture and municipality label are retained.
MUNICIPALITIES = json.loads(
    (Path(__file__).parent / "static/videos/data/municipalities.json").read_text(encoding="utf-8")
)


def municipality_label(code, prefecture):
    area = MUNICIPALITIES.get(code)
    return area[1] if area and area[0] == prefecture else ""


def checked_municipality(code, prefecture):
    if code and not municipality_label(code, prefecture):
        raise ValidationError("都道府県に対応する市区町村を選択してください。")
    return code
