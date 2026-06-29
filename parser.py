#!/usr/bin/env python3
"""
parser.py — Strict order payload parser for the n8n self-healing pipeline.
Usage:
  python3 parser.py '<json_string>'
  echo '<json>' | python3 parser.py --stdin

Exit codes: 0=success  1=parse/validation error  2=invocation/unexpected error
Stdout:     Always a single JSON object (never plain text)
"""

import sys
import json
import re
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone


def emit(success: bool, data: dict) -> None:
    ts = datetime.now(timezone.utc).isoformat()
    print(json.dumps({"success": success, "timestamp": ts, **data}))
    sys.stdout.flush()


def validate_order_id(value) -> str:
    if not isinstance(value, str):
        raise ValueError(f"order_id must be a string, got {type(value).__name__!r}")
    if not re.match(r"^ORD-\d{6,}$", value):
        raise ValueError(
            f"order_id '{value}' must match 'ORD-XXXXXX' (min 6 digits), e.g. ORD-100001"
        )
    return value


def validate_customer_name(value) -> str:
    if not isinstance(value, str):
        raise ValueError(f"customer_name must be a string, got {type(value).__name__!r}")
    stripped = value.strip()
    if len(stripped) < 2:
        raise ValueError(f"customer_name '{value}' too short (min 2 chars after strip)")
    return stripped


def validate_total_price(value) -> float:
    try:
        converted = float(Decimal(str(value)))
    except (InvalidOperation, TypeError) as exc:
        raise ValueError(
            f"total_price '{value}' cannot be converted to a number: {exc}"
        ) from exc
    if converted < 0:
        raise ValueError(f"total_price must be >= 0, got {converted}")
    return round(converted, 2)


VALIDATORS = {
    "order_id":      validate_order_id,
    "customer_name": validate_customer_name,
    "total_price":   validate_total_price,
}


def parse_payload(raw_json: str) -> dict:
    # Step 1: JSON decode
    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"PARSE_ERROR::JSON_DECODE | {exc.msg} at line {exc.lineno} col {exc.colno}"
        ) from exc

    if not isinstance(data, dict):
        raise RuntimeError(
            f"PARSE_ERROR::WRONG_ROOT_TYPE | Expected JSON object, got {type(data).__name__}"
        )

    # Step 2: Check all required keys exist
    missing = [f for f in VALIDATORS if f not in data]
    if missing:
        raise RuntimeError(
            f"PARSE_ERROR::MISSING_KEYS | Missing fields: {json.dumps(missing)}. "
            f"Payload has: {json.dumps(list(data.keys()))}"
        )

    # Step 3: Validate each field
    errors = {}
    for field, validator in VALIDATORS.items():
        try:
            data[field] = validator(data[field])
        except ValueError as exc:
            errors[field] = str(exc)

    if errors:
        raise RuntimeError(
            f"PARSE_ERROR::VALIDATION_FAILED | {json.dumps(errors)}"
        )

    return {
        "order_id":      data["order_id"],
        "customer_name": data["customer_name"],
        "total_price":   data["total_price"],
        "extra_fields":  {k: v for k, v in data.items() if k not in VALIDATORS},
    }


def main():
    if "--stdin" in sys.argv:
        raw_json = sys.stdin.read().strip()
    elif len(sys.argv) >= 2 and sys.argv[1] != "--stdin":
        raw_json = sys.argv[1]
    else:
        emit(False, {
            "error_type": "INVOCATION_ERROR",
            "error_code": "NO_INPUT",
            "error_detail": "Provide JSON as argv[1] or pipe with --stdin flag",
        })
        sys.exit(2)

    try:
        result = parse_payload(raw_json)
        emit(True, {"result": result})
        sys.exit(0)

    except RuntimeError as exc:
        parts = str(exc).split("|", 1)
        error_code   = parts[0].strip()
        error_detail = parts[1].strip() if len(parts) > 1 else str(exc)
        emit(False, {
            "error_type":   "PARSE_ERROR",
            "error_code":   error_code,
            "error_detail": error_detail,
            "raw_payload":  raw_json,
        })
        sys.exit(1)

    except Exception as exc:  # noqa: BLE001
        emit(False, {
            "error_type":   "UNEXPECTED_ERROR",
            "error_code":   type(exc).__name__,
            "error_detail": str(exc),
            "raw_payload":  raw_json,
        })
        sys.exit(2)


if __name__ == "__main__":
    main()
