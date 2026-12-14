"""Shared helpers for the Cyber Manual exporters (vcri.cybermanual/v1 in, other formats out).

Joshua Marpet and Cairn Viktor, The Value Chain Risk Institute, 2026. Apache-2.0.
Standard library only, so the exporters run anywhere Python 3.8+ runs.
"""
import json
import re
import uuid

# Row lists in the manual and the id prefix the builder shows for them (ids are positional: first row is 01).
PREFIX = {"pc": "PC", "pi": "PI", "pp": "PP", "sp": "SP", "cc": "CC", "cp": "CP",
          "cz": "CZ", "fc": "FC", "cu": "CU", "ri": "CR"}

# CRA Annex I Part I, point (2): sub-points (a) to (m).
ANNEX1_P1_POINTS = list("abcdefghijklm")


def load_manual(path):
    with open(path, encoding="utf-8") as f:
        m = json.load(f)
    for key in ("tpl", "product", "fc", "cu", "ri"):
        if key not in m:
            raise SystemExit(f"{path}: not a Cyber Manual file (missing '{key}')")
    schema = m.get("schema")
    if schema and not re.match(r"^vcri\.cybermanual/v1\.\d+$", schema):
        raise SystemExit(f"{path}: unsupported format {schema!r} (this exporter reads vcri.cybermanual/v1.x)")
    return m


def rows(manual, key):
    """Rows of one list with their display ids added (SP01, CU02, ...)."""
    out = []
    for i, r in enumerate(manual.get(key) or [], start=1):
        r = dict(r)
        r["id"] = r.get("id") or f"{PREFIX[key]}{i:02d}"
        out.append(r)
    return out


def split_refs(refs):
    """'2d,2j' or '2d, 2j' -> ['2d', '2j']; ignores anything that is not an Annex I Part I (2) point."""
    out = []
    for tok in re.split(r"[,\s;]+", refs or ""):
        tok = tok.strip().lower()
        if re.fullmatch(r"2[a-m]", tok) and tok not in out:
            out.append(tok)
    return out


def ids_in(text, prefix):
    """'CU01, CU02' -> ['CU01', 'CU02']; also finds ids at the start of 'CC02 Network'."""
    return re.findall(rf"\b{prefix}\d{{2}}\b", text or "")


def known(value):
    """False for empty values and the builder's NOT FOUND markers."""
    v = (value or "").strip()
    return bool(v) and not v.upper().startswith("NOT FOUND")


def namespace_for(manual):
    """Deterministic UUID namespace per product, so re-exporting the same manual gives the same ids."""
    p = manual["product"]
    seed = "https://valuechainrisk.org/ns/cybermanual/" + (p.get("name", "") + "|" + p.get("tmv", ""))
    return uuid.uuid5(uuid.NAMESPACE_URL, seed)


def make_uuid(ns, name):
    return str(uuid.uuid5(ns, name))


def iso_date(manual, default="1970-01-01"):
    d = (manual.get("meta") or {}).get("date") or default
    return d if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) else default
