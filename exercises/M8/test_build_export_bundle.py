"""Tests for the M8 exercise. By default they run against YOUR file
(my_build_export_bundle.py). CI sets SOLUTION=reference to run the same tests
against api/app/services/export_bundle.py, which proves the tests are right.
"""

import io
import json
import os
import sys
import uuid
import zipfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "api"))

if os.environ.get("SOLUTION") == "reference":
    from app.services.export_bundle import build_export_bundle
else:
    from my_build_export_bundle import build_export_bundle  # type: ignore[no-redef]

ME, OTHER = uuid.uuid4(), uuid.uuid4()


def data(**extra: Any) -> dict[str, Any]:
    return {
        "user_id": ME,
        "accounts": [
            {"user_id": ME, "id": "a1", "nickname": "Checking", "password_hash": "LEAK"},
            {"user_id": OTHER, "id": "a2", "nickname": "Theirs"},
        ],
        "categories": [
            {"user_id": ME, "id": "c1", "name": "Groceries", "kind": "expense", "builtin": True},
        ],
        "transactions": [
            {
                "user_id": ME,
                "id": "t1",
                "account_id": "a1",
                "category_id": "c1",
                "posted_on": "2026-10-01",
                "description": "KEY FOOD #212",
                "amount_cents": -4218,
                "is_cash": False,
                "dedupe_hash": "LEAK",
            },
            {
                "user_id": ME,
                "id": "t2",
                "account_id": "a1",
                "category_id": None,
                "posted_on": "2026-10-02",
                "description": "Lunch, with comma",
                "amount_cents": 1000,
                "is_cash": True,
            },
            {
                "user_id": OTHER,
                "id": "t3",
                "account_id": "a2",
                "posted_on": "2026-10-03",
                "description": "SOMEONE ELSE",
                "amount_cents": -999,
                "is_cash": False,
            },
        ],
        **extra,
    }


def unzip(body: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        return {name: z.read(name).decode() for name in z.namelist()}


def test_zip_holds_json_and_csv() -> None:
    assert sorted(unzip(build_export_bundle(data()))) == ["data.json", "transactions.csv"]


def test_json_has_my_rows_with_integer_cents() -> None:
    doc = json.loads(unzip(build_export_bundle(data()))["data.json"])
    assert [t["id"] for t in doc["transactions"]] == ["t1", "t2"]
    assert [t["amount_cents"] for t in doc["transactions"]] == [-4218, 1000]
    assert all(isinstance(t["amount_cents"], int) for t in doc["transactions"])
    assert [a["id"] for a in doc["accounts"]] == ["a1"]
    assert doc["categories"][0]["name"] == "Groceries"


def test_csv_has_the_header_names_and_cents() -> None:
    lines = unzip(build_export_bundle(data()))["transactions.csv"].lstrip("﻿").splitlines()
    assert lines[0] == "posted_on,description,amount_cents,category,account,is_cash"
    assert lines[1] == "2026-10-01,KEY FOOD #212,-4218,Groceries,Checking,false"
    assert lines[2] == '2026-10-02,"Lunch, with comma",1000,,Checking,true'
    assert len(lines) == 3


def test_another_users_rows_appear_nowhere() -> None:
    files = unzip(build_export_bundle(data()))
    everything = files["data.json"] + files["transactions.csv"]
    for leaked in ("Theirs", "SOMEONE ELSE", "-999", "a2", "t3"):
        assert leaked not in everything


def test_only_allowed_fields_are_exported() -> None:
    files = unzip(build_export_bundle(data()))
    assert "LEAK" not in files["data.json"] + files["transactions.csv"]
    assert "password_hash" not in files["data.json"]


def test_formula_looking_cells_are_made_safe() -> None:
    d = data()
    d["transactions"][1]["description"] = "=HYPERLINK(1)"
    d["transactions"][0]["description"] = "@SUM(A1)"
    csv_text = unzip(build_export_bundle(d))["transactions.csv"]
    assert "'=HYPERLINK(1)" in csv_text and "'@SUM(A1)" in csv_text
    # The JSON keeps the original text: it isn't opened in a spreadsheet.
    assert "=HYPERLINK(1)" in unzip(build_export_bundle(d))["data.json"]


def test_a_user_with_no_data_gets_two_valid_files() -> None:
    files = unzip(build_export_bundle({"user_id": ME}))
    doc = json.loads(files["data.json"])
    assert doc["transactions"] == [] and doc["accounts"] == []
    assert files["transactions.csv"].lstrip("﻿").splitlines() == [
        "posted_on,description,amount_cents,category,account,is_cash"
    ]
