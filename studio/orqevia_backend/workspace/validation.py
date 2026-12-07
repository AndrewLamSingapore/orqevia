import json
import math

MAX_APPLICATION_FILE_BYTES = 512 * 1024
# ECMAScript trim characters, not Python's broader whitespace classification.
TRIM = "\u0009\u000a\u000b\u000c\u000d\u0020\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"

TEMPLATES = {
    "inventory": [("name", "text"), ("quantity", "integer"), ("minimum", "integer")],
    "tasks": [("name", "text"), ("owner", "text"), ("done", "boolean")],
    "contacts": [("name", "text"), ("company", "text"), ("email", "text")],
}


def string(value, limit):
    if (
        not isinstance(value, str)
        or not value.strip(TRIM)
        or "\x00" in value
        or len(value.encode("utf-16-le")) // 2 > limit
    ):
        raise ValueError("invalid text")
    return value.strip(TRIM)


def whole(value, lower, upper):
    return (type(value) is int and lower <= value <= upper) or (
        type(value) is float and math.isfinite(value) and value.is_integer() and lower <= value <= upper
    )


def validate(value):
    if not isinstance(value, dict):
        raise ValueError("invalid application")
    spec, records = value.get("spec"), value.get("records")
    if not isinstance(spec, dict) or not whole(spec.get("version"), 1, 1):
        raise ValueError("invalid specification")
    template = spec.get("template")
    if not isinstance(template, str) or template not in TEMPLATES:
        raise ValueError("invalid template")
    fields = spec.get("fields")
    expected = TEMPLATES[template]
    if not isinstance(fields, list) or len(fields) != len(expected):
        raise ValueError("invalid fields")
    clean_fields = []
    for field, (key, kind) in zip(fields, expected):
        if not isinstance(field, dict) or field.get("id") != key or field.get("type") != kind:
            raise ValueError("invalid field")
        clean_fields.append({"id": key, "type": kind, "label": string(field.get("label"), 40)})
    if not isinstance(records, list) or len(records) > 100:
        raise ValueError("invalid records")
    clean_records, ids = [], set()
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("invalid record")
        record_id = record.get("id")
        string(record_id, 80)
        if record_id in ids:
            raise ValueError("duplicate record")
        ids.add(record_id)
        clean = {"id": record_id}
        for key, kind in expected:
            item = record.get(key)
            if kind == "text":
                item = string(item, 200)
            elif kind == "integer":
                if not whole(item, 0, 1000000000):
                    raise ValueError("invalid integer")
                item = int(item)
            elif kind == "boolean" and type(item) is not bool:
                raise ValueError("invalid boolean")
            clean[key] = item
        clean_records.append(clean)
    return {
        "spec": {
            "version": 1,
            "template": template,
            "title": string(spec.get("title"), 80),
            "record": string(spec.get("record"), 40),
            "fields": clean_fields,
        },
        "records": clean_records,
    }


def import_application(raw):
    """Accept only bounded declarative exports, including the legacy wrapper."""
    if not isinstance(raw, bytes) or len(raw) > MAX_APPLICATION_FILE_BYTES:
        raise ValueError("application file exceeds the size limit")
    parsed = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
    if not isinstance(parsed, dict):
        raise ValueError("invalid application envelope")
    if parsed.get("schema") == "orqevia.application.v1" and not {"format", "application"} & parsed.keys():
        payload = parsed
    elif (
        parsed.get("format") == "orqevia-application-v1"
        and not {"schema", "spec", "records"} & parsed.keys()
        and isinstance(parsed.get("application"), dict)
    ):
        payload = parsed["application"]
    else:
        raise ValueError("unsupported application envelope")
    return validate(payload)


def _reject_constant(value):
    raise ValueError("invalid JSON number")
