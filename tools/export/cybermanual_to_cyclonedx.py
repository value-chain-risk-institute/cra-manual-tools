#!/usr/bin/env python3
"""Export a Cyber Manual (vcri.cybermanual/v1) as a CycloneDX 1.7 BOM (JSON).

Usage:
  python3 cybermanual_to_cyclonedx.py MANUAL.cybermanual.json OUT.cdx.json
          [--product-type device|firmware|application|...] [--component-type device|application|...]
          [--no-embed]

What goes where (mapping: CMM-contributions/2026-11-23-cybermanual-to-cyclonedx-mapping-DRAFT.md):
  product            metadata.component (type from --product-type, default device); tmv, idguide and the
                     support period as properties; vulnerability contact, advisories, update location and
                     the EU declaration of conformity as externalReferences
  manufacturer       metadata.manufacturer
  pc[]               components nested under the product
  cc[]               top-level components with isExternal: true (supplied by the environment)
  pp[]               services the product provides (dependencies[].provides)
  pi[], cp[], cz[], fc[]   properties (CycloneDX 1.7 has no home for them; 2.0 blueprints will)
  sp[]               declarations.claims, targeted at the product or at the PC they name
  cu[]               a manufacturer-owned standard "Conditions of use", one requirement per CU;
                     the circumstances (ri[]) that violate a CU ride on that requirement as properties
  Annex I            a standard with Part I (2)(a) to (m) and Part II, labels only (no paraphrase of the law)
  self-assessment    one attestation: per Annex I point, the claims citing it, and a rationale naming the
                     conditions of use it depends on and the manufacturer's own statement (er1)
  the whole manual   embedded as a base64 attachment on a data component, so nothing is lost
                     (--no-embed leaves it out, for example when diagrams make it large)

No conformance score is written: the manual states none. The attestation is the manufacturer's own
machine-readable statement; it is not the EU declaration of conformity.

All bom-refs carry the prefix "cm-" so the BOM can be merged into a product SBOM without collisions.
Re-exporting the same manual gives the same serial number and refs.

Joshua Marpet and Cairn Viktor, The Value Chain Risk Institute, 2026. Apache-2.0.
"""
import argparse
import base64
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from manual_common import (ANNEX1_P1_POINTS, ids_in, iso_date, known, load_manual,  # noqa: E402
                           make_uuid, namespace_for, rows, split_refs)

NS = "vcri:manual:"
EURLEX = "https://eur-lex.europa.eu/eli/reg/2024/2847/oj"
URLISH = re.compile(r"((?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s,;)]*)?)", re.I)
EMAIL = re.compile(r"[^@\s(),;<>]+@[^@\s(),;<>]+\.[a-z]{2,}", re.I)
PRODUCT_TYPES = ["application", "framework", "library", "container", "platform", "operating-system",
                 "device", "device-driver", "firmware", "file"]


def prop(name, value):
    return {"name": NS + name, "value": str(value)}


def first_url(text):
    """'www.x.com/updates (see ...)' -> 'https://www.x.com/updates'; None if nothing URL-like."""
    if not known(text):
        return None
    m = URLISH.search(text)
    if not m or "@" in text[max(0, m.start() - 1):m.start() + 1]:
        return None
    u = m.group(1).rstrip(".")
    return u if u.lower().startswith("http") else "https://" + u


def contact_url(text):
    if not known(text):
        return None
    m = EMAIL.search(text)
    return "mailto:" + m.group(0) if m else first_url(text)


def build(manual, product_type="device", component_type="device", embed=True, manual_filename=None):
    ns = namespace_for(manual)
    p, mfr, meta = manual["product"], manual.get("mfr") or {}, manual.get("meta") or {}
    upd, vuln, doc = manual.get("updates") or {}, manual.get("vuln") or {}, manual.get("doc") or {}
    name = p.get("name") or "Product"
    edition = meta.get("version") or "0"
    R = lambda s: "cm-" + s  # noqa: E731
    PRODUCT = R("product")

    pc, pi, pp, sp, cc, cp, cz, fc, cu, ri = (rows(manual, k) for k in
                                              ("pc", "pi", "pp", "sp", "cc", "cp", "cz", "fc", "cu", "ri"))
    er1 = {k.lower(): v for k, v in (manual.get("er1") or {}).items() if known(v)}
    er2 = {k: v for k, v in (manual.get("er2") or {}).items() if known(v)}

    # ---------- product ----------
    ext = []
    for kind, url, comment in [
        ("security-contact", contact_url(vuln.get("contact")), "Where to report a vulnerability"),
        ("documentation", first_url(vuln.get("policy")), "Coordinated vulnerability disclosure policy"),
        ("advisories", first_url(mfr.get("advisoriesUrl")), None),
        ("distribution", first_url(mfr.get("updatesUrl")), "Where security updates are published"),
        ("documentation", first_url(doc.get("link")), "EU declaration of conformity"),
        ("website", first_url(mfr.get("website")), None),
    ]:
        if url:
            ext.append({"type": kind, "url": url, **({"comment": comment} if comment else {})})
    ext.append({"type": "documentation", "url": EURLEX, "comment": "Regulation (EU) 2024/2847 (Cyber Resilience Act)"})

    pprops = []
    if known(p.get("tmv")):
        pprops.append(prop("tmv", p["tmv"]))
    if known(p.get("idguide")):
        pprops.append(prop("idguide", p["idguide"]))
    if known(upd.get("end")):
        pprops.append(prop("support-end", upd["end"]))
    for key, label in [("note", "updates"), ("disableAuto", "updates-disable-auto")]:
        if known(upd.get(key)):
            pprops.append(prop(label, upd[key]))
    for key in ("commissioning", "decommission"):
        if known(manual.get(key)):
            pprops.append(prop(key, manual[key]))
    for r in pi:
        pprops.append(prop("pi", f"{r['id']}|{r.get('title', '')}"))
    for r in cp:
        pprops.append(prop("cp", f"{r['id']}|{r.get('title', '')}|{r.get('skill', '')}"))
    for r in cz:
        pprops.append(prop("cz", f"{r['id']}|{r.get('title', '')}|{r.get('type', '')}|{r.get('access', '')}"))
    for r in fc:
        pprops.append(prop("fc", f"{r['id']}|{r.get('title', '')}|{r.get('kind', '')}|CU: {r.get('cus', '')}"))

    product = {"type": product_type, "bom-ref": PRODUCT, "name": name}
    if known(p.get("additional")):
        product["description"] = p["additional"]
    if known(mfr.get("name")):
        product["manufacturer"] = {"name": mfr["name"]}
    product["externalReferences"] = ext
    if pprops:
        product["properties"] = pprops
    if pc:
        product["components"] = [{"type": component_type, "bom-ref": R(r["id"]), "name": r.get("title") or r["id"],
                                  **({"description": r["desc"]} if known(r.get("desc")) else {}),
                                  "properties": [prop("id", r["id"])]} for r in pc]

    manufacturer = None
    if known(mfr.get("name")):
        manufacturer = {"name": mfr["name"]}
        if first_url(mfr.get("website")):
            manufacturer["url"] = [first_url(mfr["website"])]
        m = EMAIL.search(mfr.get("email") or "")
        if m:
            manufacturer["contact"] = [{"email": m.group(0)}]

    # ---------- other components ----------
    components = [{"type": component_type, "bom-ref": R(r["id"]), "name": r.get("title") or r["id"],
                   "isExternal": True,
                   **({"description": r["desc"]} if known(r.get("desc")) else {}),
                   "properties": [prop("id", r["id"]), prop("kind", "context-component")]} for r in cc]
    if embed:
        raw = json.dumps(manual, ensure_ascii=False).encode("utf-8")
        components.append({
            "type": "data", "bom-ref": R("cybermanual"), "name": "Cyber Manual (vcri.cybermanual)",
            "version": edition,
            "data": [{"type": "other", "name": manual_filename or "manual.cybermanual.json",
                      "contents": {"attachment": {"contentType": "application/json", "encoding": "base64",
                                                  "content": base64.b64encode(raw).decode("ascii")}}}],
            "properties": [prop("schema", manual.get("schema") or "vcri.cybermanual/v1.0"),
                           prop("tpl", manual.get("tpl"))]})

    services = []
    for r in pp:
        props = [prop("id", r["id"])]
        for k in ("pi", "port", "enabled", "fc"):
            if known(str(r.get(k) or "")):
                props.append(prop(k, r[k]))
        services.append({"bom-ref": R(r["id"]), "name": r.get("proto") or r["id"], "properties": props})

    dep = {"ref": PRODUCT}
    if pc or cc:
        dep["dependsOn"] = [R(r["id"]) for r in pc + cc]
    if services:
        dep["provides"] = [s["bom-ref"] for s in services]
    dependencies = [dep] + [{"ref": R(r["id"])} for r in pc + cc] + [{"ref": s["bom-ref"]} for s in services]

    # ---------- standards ----------
    annex = {"bom-ref": R("cra-annex-i"),
             "name": "Regulation (EU) 2024/2847 (Cyber Resilience Act), Annex I",
             "version": "2024-10-23", "owner": "European Union",
             "description": "Requirement labels only. Read the requirement text in the Official Journal.",
             "externalReferences": [{"type": "website", "url": EURLEX}],
             "requirements": [{"bom-ref": R("cra-I-2"), "identifier": "Part I (2)", "title": "Annex I, Part I, point (2)"}]
             + [{"bom-ref": R(f"cra-I-2{pt}"), "identifier": f"Part I (2)({pt})", "parent": R("cra-I-2"),
                 "title": f"Annex I, Part I, point (2)({pt})"} for pt in ANNEX1_P1_POINTS]
             + [{"bom-ref": R("cra-II"), "identifier": "Part II", "title": "Annex I, Part II"}]}
    ri_by_cu = {}
    for r in ri:
        for c in ids_in(r.get("cu"), "CU"):
            ri_by_cu.setdefault(c, []).append(r)
    cu_reqs = []
    for r in cu:
        props = [prop("id", r["id"])]
        if known(r.get("affected")):
            props.append(prop("affected", r["affected"]))
        if known(r.get("refs")):
            props.append(prop("refs", r["refs"]))
        for x in ri_by_cu.get(r["id"], []):
            props.append(prop("ri", f"{x['id']}|{x.get('title', '')}|{x.get('desc', '')}|FC: {x.get('fc', '')}"
                                    f"|risk: {x.get('risk', '')}"))
        cu_reqs.append({"bom-ref": R(r["id"]), "identifier": r["id"], "title": r.get("title") or r["id"],
                        "text": r.get("desc") or "", "properties": props})
    standards = [annex]
    if cu_reqs:
        standards.append({"bom-ref": R("conditions-of-use"), "name": f"Conditions of use: {name}",
                          "version": edition, "owner": mfr.get("name") if known(mfr.get("name")) else "Manufacturer",
                          "description": "What the user must do for the security properties to hold "
                                         f"(Cyber Manual, template {manual.get('tpl')}).",
                          "requirements": cu_reqs})

    # ---------- declarations ----------
    pc_refs = {r["id"] for r in pc}
    claims = []
    for r in sp:
        target = next((R(i) for i in ids_in(r.get("comp"), "PC") if i in pc_refs), PRODUCT)
        claims.append({"bom-ref": R(r["id"]), "target": target,
                       "predicate": f"{r.get('title', '').strip()}. {r.get('desc', '').strip()}".strip(),
                       "reasoning": f"Security property {r['id']} of the Cyber Manual, component: "
                                    f"{r.get('comp') or 'the product'}."})
    claims_by_pt, cus_by_pt = {}, {}
    for r in sp:
        for pt in split_refs(r.get("refs")):
            claims_by_pt.setdefault(pt, []).append(R(r["id"]))
    for r in cu:
        for pt in split_refs(r.get("refs")):
            cus_by_pt.setdefault(pt, []).append(r["id"])
    amap = []
    for pt in ANNEX1_P1_POINTS:
        key = "2" + pt
        if key not in claims_by_pt and key not in cus_by_pt and key not in er1:
            continue
        reasons = []
        if er1.get(key):
            reasons.append(f"Manufacturer's statement: {er1[key]}")
        if cus_by_pt.get(key):
            reasons.append("Holds when the user meets " + ", ".join(cus_by_pt[key])
                           + f" (see standard {R('conditions-of-use')}).")
        entry = {"requirement": R(f"cra-I-{key}")}
        if claims_by_pt.get(key):
            entry["claims"] = claims_by_pt[key]
        if reasons:
            entry["conformance"] = {"rationale": " ".join(reasons)}
        amap.append(entry)
    if er2:
        amap.append({"requirement": R("cra-II"),
                     "conformance": {"rationale": " ".join(f"{k}: {v}" for k, v in er2.items())}})
    unmapped = [r["id"] for r in sp + cu if not split_refs(r.get("refs"))]
    if unmapped:
        print("warning: these rows cite no Annex I point and are left out of the attestation map: "
              + ", ".join(unmapped), file=sys.stderr)

    declarations = {"assessors": [{"bom-ref": R("assessor-manufacturer"), "thirdParty": False,
                                   "organization": {"name": mfr.get("name") if known(mfr.get("name")) else "Manufacturer"}}]}
    if claims:
        declarations["claims"] = claims
    if amap:
        declarations["attestations"] = [{
            "summary": "Manufacturer self-assessment against CRA Annex I, as stated in the Cyber Manual. "
                       "Conformance depends on the listed conditions of use. This is not the EU declaration "
                       "of conformity.",
            "assessor": R("assessor-manufacturer"), "map": amap}]

    metadata = {"timestamp": iso_date(manual) + "T00:00:00Z",
                "lifecycles": [{"phase": "operations"}],
                "tools": {"components": [{"type": "application", "name": "VCRI cybermanual_to_cyclonedx",
                                          "version": "0.1"}]},
                "component": product}
    if manufacturer:
        metadata["manufacturer"] = manufacturer

    bom = {"bomFormat": "CycloneDX", "specVersion": "1.7",
           "serialNumber": "urn:uuid:" + make_uuid(ns, "cyclonedx-" + edition),
           "version": 1, "metadata": metadata}
    if components:
        bom["components"] = components
    if services:
        bom["services"] = services
    bom["dependencies"] = dependencies
    bom["definitions"] = {"standards": standards}
    bom["declarations"] = declarations
    return bom


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manual")
    ap.add_argument("out")
    ap.add_argument("--product-type", default="device", choices=PRODUCT_TYPES)
    ap.add_argument("--component-type", default="device", choices=PRODUCT_TYPES,
                    help="type for product components and context components (default device)")
    ap.add_argument("--no-embed", action="store_true", help="do not embed the native manual file")
    a = ap.parse_args()
    bom = build(load_manual(a.manual), a.product_type, a.component_type, not a.no_embed,
                os.path.basename(a.manual))
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(bom, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(a.out)


if __name__ == "__main__":
    main()
