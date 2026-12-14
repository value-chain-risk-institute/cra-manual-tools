#!/usr/bin/env python3
"""Export a Cyber Manual (vcri.cybermanual/v1) as a CycloneDX 2.0 document (JSON), using blueprints.

CycloneDX 2.0 is NOT RELEASED. This targets the 2.0-dev branch of CycloneDX/specification as of
14 December 2026 (commit f267ebd). Field names may still change; re-validate before sharing.

Usage:
  python3 cybermanual_to_cyclonedx2.py MANUAL.cybermanual.json OUT.cdx.json
          [--product-type device|application|firmware|...] [--component-type ...] [--no-embed]

Where 1.7 had to carry most of the manual as properties, 2.0 has a home for nearly all of it:

  product, pc[], cc[], pp[]   inventories[0]: the product is the subject; product components, context
                              components (isExternal) and the protocols it offers (type service)
  the secure-use model        blueprints[0] ("architecture"):
      product boundary, cz[]    zones (the product boundary is a trust zone)
      product, pc[], cc[]       assets, linked to their components; context components are out of scope
      pi[] + pp[]               interfaces on the product asset, each with the protocols on it
      cp[]                      actors (personas, with the skill level)
      cu[]                      assumptions owned by the product user, related to the assets they affect
      fc[]                      use cases, with the conditions of use as preconditions
  sp[]                        controls (status implemented), applying to the product or the PC they name,
                              satisfying the Annex I points they cite
  ri[]                        abuse cases (foreseeable misuse), targeting the product
  Annex I                     definitions.standards, labels only
  self-assessment             declarations: one claim per control, one attestation mapping Annex I points
                              to claims, with the conditions of use each depends on
  the whole manual            embedded as a base64 attachment (--no-embed to leave it out)

Joshua Marpet and Cairn Viktor, The Value Chain Risk Institute, 2026. Apache-2.0.
"""
import argparse
import base64
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from manual_common import (ANNEX1_P1_POINTS, ids_in, iso_date, known, load_manual,  # noqa: E402
                           make_uuid, namespace_for, rows, split_refs)
from cybermanual_to_cyclonedx import EMAIL, EURLEX, PRODUCT_TYPES, contact_url, first_url, prop  # noqa: E402

TARGET = "CycloneDX 2.0-dev, commit f267ebd (14 December 2026)"
ZONE_TYPES = {"physical": "physical", "communication": "network", "network": "network", "logical": "logical"}


def build(manual, product_type="device", component_type="device", embed=True, manual_filename=None):
    ns = namespace_for(manual)
    p, mfr, meta = manual["product"], manual.get("mfr") or {}, manual.get("meta") or {}
    upd, vuln, doc = manual.get("updates") or {}, manual.get("vuln") or {}, manual.get("doc") or {}
    name = p.get("name") or "Product"
    edition = meta.get("version") or "0"
    R = lambda s: "cm-" + s  # noqa: E731
    PRODUCT, MFR, USER = R("product"), R("party-manufacturer"), R("party-product-user")

    pc, pi, pp, sp, cc, cp, cz, fc, cu, ri = (rows(manual, k) for k in
                                              ("pc", "pi", "pp", "sp", "cc", "cp", "cz", "fc", "cu", "ri"))
    er1 = {k.lower(): v for k, v in (manual.get("er1") or {}).items() if known(v)}
    er2 = {k: v for k, v in (manual.get("er2") or {}).items() if known(v)}
    mfr_name = mfr.get("name") if known(mfr.get("name")) else "Manufacturer (not stated in the manual)"

    # ---------- parties ----------
    org = {"name": mfr_name}
    if first_url(mfr.get("website")):
        org["url"] = [{"name": "homepage", "url": first_url(mfr["website"])}]
    parties = [{"refId": MFR, "roles": [{"role": "manufacturer"}], "organization": org},
               {"refId": USER, "roles": [{"role": "operator"}],
                "persona": {"label": "Product user", "archetype": "operator", "scope": "external",
                            "description": "The user or operator who deploys the product; bears the conditions of use."}}]

    # ---------- inventory ----------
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
    for key, val in [("tmv", p.get("tmv")), ("idguide", p.get("idguide")), ("support-end", upd.get("end")),
                     ("updates", upd.get("note")), ("updates-disable-auto", upd.get("disableAuto")),
                     ("commissioning", manual.get("commissioning")), ("decommission", manual.get("decommission"))]:
        if known(val):
            pprops.append(prop(key, val))
    subject = {"refId": PRODUCT, "type": product_type, "name": name,
               "parties": [{"ref": MFR}], "externalReferences": ext}
    if known(p.get("additional")):
        subject["description"] = p["additional"]
    if pprops:
        subject["properties"] = pprops

    inv_components = [{"refId": R(r["id"]), "type": component_type, "name": r.get("title") or r["id"],
                       **({"description": r["desc"]} if known(r.get("desc")) else {}),
                       "properties": [prop("id", r["id"])]} for r in pc]
    inv_components += [{"refId": R(r["id"]), "type": component_type, "name": r.get("title") or r["id"],
                        "isExternal": True,
                        **({"description": r["desc"]} if known(r.get("desc")) else {}),
                        "properties": [prop("id", r["id"]), prop("kind", "context-component")]} for r in cc]
    services = []
    for r in pp:
        props = [prop("id", r["id"])] + [prop(k, r[k]) for k in ("pi", "port", "enabled", "fc")
                                         if known(str(r.get(k) or ""))]
        services.append({"refId": R(r["id"]), "type": "service", "name": r.get("proto") or r["id"], "properties": props})
    inv_components += services
    if embed:
        raw = json.dumps(manual, ensure_ascii=False).encode("utf-8")
        inv_components.append({
            "refId": R("cybermanual"), "type": "data", "name": "Cyber Manual (vcri.cybermanual)", "version": edition,
            "data": [{"type": "other", "name": manual_filename or "manual.cybermanual.json",
                      "contents": {"attachment": {"mediaType": "application/json", "encoding": "base64",
                                                  "content": base64.b64encode(raw).decode("ascii")}}}],
            "properties": [prop("schema", manual.get("schema") or "vcri.cybermanual/v1.0"), prop("tpl", manual.get("tpl"))]})

    dep = {"ref": PRODUCT}
    if pc or cc:
        dep["dependsOn"] = [R(r["id"]) for r in pc + cc]
    if services:
        dep["provides"] = [s["refId"] for s in services]
    dependencies = [dep] + [{"ref": R(r["id"])} for r in pc + cc] + [{"ref": s["refId"]} for s in services]

    # ---------- blueprint ----------
    BOUNDARY = R("zone-product")
    zones = [{"refId": BOUNDARY, "name": f"{name}: product boundary", "type": "trust",
              "description": "Inside: the manufacturer's responsibility. Outside: the product user's."}]
    for r in cz:
        kind = (r.get("type") or "").lower()
        ztype = next((ZONE_TYPES[w] for w in ZONE_TYPES if w in kind), "trust")
        z = {"refId": R(r["id"]), "name": r.get("title") or r["id"], "type": ztype, "inScope": False}
        if known(r.get("desc")):
            z["description"] = r["desc"]
        chars = [f"{k}: {r[k]}" for k in ("type", "access") if known(r.get(k))]
        if chars:
            z["characteristics"] = chars
        zones.append(z)

    proto_by_pi = {}
    for r in pp:
        for i in ids_in(r.get("pi"), "PI"):
            proto_by_pi.setdefault(i, []).append(r)
    interfaces = []
    for r in pi:
        iface = {"name": f"{r['id']} {r.get('title', '')}".strip(), "type": {"name": "product-interface"}}
        protos = proto_by_pi.get(r["id"], [])
        if protos:
            iface["protocol"] = ", ".join(f"{x.get('proto')}" + (f" port {x['port']}" if known(str(x.get('port') or '')) else "")
                                          for x in protos)
        interfaces.append(iface)

    # An asset that references a component carries no type or name of its own (2.0-dev asset oneOf).
    product_asset = {"refId": R("asset-product"), "componentRef": PRODUCT, "inScope": True, "zone": BOUNDARY}
    if interfaces:
        product_asset["interfaces"] = interfaces
    if fc:
        product_asset["useCases"] = [R(r["id"]) for r in fc]
    assets = [product_asset]
    assets += [{"refId": R("asset-" + r["id"]), "componentRef": R(r["id"]), "inScope": True, "zone": BOUNDARY}
               for r in pc]
    asset_of = {r["id"]: R("asset-" + r["id"]) for r in pc + cc}
    asset_of.update({r["id"]: R(r["id"]) for r in cz})
    for r in cc:
        assets.append({"refId": R("asset-" + r["id"]), "componentRef": R(r["id"]), "inScope": False})

    actors = []
    for r in cp:
        skill = (r.get("skill") or "").lower()
        archetype = "administrator" if "skill" in skill or "expert" in skill else "end-user"
        actors.append({"refId": R(r["id"]), "inScope": False,
                       "party": {"roles": [{"role": "operator" if archetype == "administrator" else "end-user"}],
                                 "persona": {"label": r.get("title") or r["id"], "archetype": archetype, "scope": "external",
                                             **({"description": r["desc"]} if known(r.get("desc")) else {})}},
                       **({"description": f"Skill level: {r['skill']}"} if known(r.get("skill")) else {}),
                       "properties": [prop("id", r["id"])]})
        asset_of[r["id"]] = R(r["id"])

    assumptions = []
    for r in cu:
        a = {"refId": R(r["id"]), "description": f"{r['id']} {r.get('title', '')}: {r.get('desc', '')}".strip(),
             "topic": "security", "validity": "unverified", "owner": {"ref": USER}}
        related = [asset_of[i] for pfx in ("CC", "CZ", "CP", "PC") for i in ids_in(r.get("affected"), pfx) if i in asset_of]
        if related:
            a["relatedAssets"] = related
        refs = split_refs(r.get("refs"))
        if refs:
            a["impact"] = "If not met, these CRA Annex I, Part I points may not hold: " + ", ".join(f"(2)({x[1]})" for x in refs)
        assumptions.append(a)

    cu_title = {r["id"]: f"{r['id']} {r.get('title', '')}".strip() for r in cu}
    use_cases = []
    for r in fc:
        uc = {"refId": R(r["id"]), "name": r.get("title") or r["id"]}
        if known(r.get("desc")):
            uc["description"] = r["desc"]
        pre = [cu_title[c] for c in ids_in(r.get("cus"), "CU") if c in cu_title]
        if pre:
            uc["preconditions"] = pre
        notes = []
        if known(r.get("rfu")):
            notes.append(f"Reasonably foreseeable use: {r['rfu']}")
        if notes:
            uc["notes"] = notes
        uc["properties"] = [prop("id", r["id"])] + ([prop("kind", r["kind"])] if known(r.get("kind")) else [])
        use_cases.append(uc)

    blueprint = {"refId": R("blueprint"), "name": f"Secure use model: {name}",
                 "description": "The Cyber Manual's model of the product in its context: what the manufacturer "
                                "provides inside the product boundary, and what it assumes of the user outside it.",
                 "modelTypes": ["architecture"],
                 "metadata": {"timestamp": iso_date(manual) + "T00:00:00Z"},
                 "scope": {"name": name, "description": "The product with digital elements, as drawn in the Cyber Manual.",
                           "includedComponents": [PRODUCT] + [R(r["id"]) for r in pc],
                           **({"excludedComponents": [R(r["id"]) for r in cc]} if cc else {})},
                 "zones": zones, "assets": assets}
    rel = {"ref": R("asset-product")}
    if pc:
        rel["composes"] = [R("asset-" + r["id"]) for r in pc]
    if len(rel) > 1:
        blueprint["relationships"] = [rel]
    if actors:
        blueprint["actors"] = actors
    if assumptions:
        blueprint["assumptions"] = assumptions
    if use_cases:
        blueprint["useCases"] = [{"ref": uc["refId"], "assets": [R("asset-product")]} for uc in use_cases]

    # ---------- standards, controls, misuse ----------
    annex = {"refId": R("cra-annex-i"), "name": "Regulation (EU) 2024/2847 (Cyber Resilience Act), Annex I",
             "version": "2024-10-23", "owner": "European Union",
             "description": "Requirement labels only. Read the requirement text in the Official Journal.",
             "externalReferences": [{"type": "website", "url": EURLEX}],
             "requirements": [{"refId": R("cra-I-2"), "identifier": "Part I (2)", "title": "Annex I, Part I, point (2)"}]
             + [{"refId": R(f"cra-I-2{pt}"), "identifier": f"Part I (2)({pt})", "parent": R("cra-I-2"),
                 "title": f"Annex I, Part I, point (2)({pt})"} for pt in ANNEX1_P1_POINTS]
             + [{"refId": R("cra-II"), "identifier": "Part II", "title": "Annex I, Part II"}]}

    pc_ids = {r["id"] for r in pc}
    controls = []
    for r in sp:
        target = next((R(i) for i in ids_in(r.get("comp"), "PC") if i in pc_ids), PRODUCT)
        c = {"refId": R(r["id"]), "name": r.get("title") or r["id"], "category": "preventive",
             "status": "implemented", "appliesTo": [target], "owner": {"ref": MFR},
             "properties": [prop("id", r["id"])] + ([prop("component", r["comp"])] if known(r.get("comp")) else [])}
        if known(r.get("desc")):
            c["description"] = r["desc"]
        sat = [R(f"cra-I-{x}") for x in split_refs(r.get("refs"))]
        if sat:
            c["satisfies"] = sat
        controls.append(c)

    abuse = []
    for r in ri:
        violated = [cu_title[c] for c in ids_in(r.get("cu"), "CU") if c in cu_title]
        desc = (r.get("desc") or "").strip()
        if known(r.get("risk")):
            desc += f" Potential risk: {r['risk'].strip()}"
        if known(r.get("fc")):
            desc += f" Functions: {r['fc']}."
        a = {"refId": R(r["id"]), "name": r.get("title") or r["id"], "description": desc.strip(), "targets": [PRODUCT]}
        if violated:
            a["preconditions"] = [f"The user does not meet {v}" for v in violated]
        abuse.append(a)

    # ---------- declarations ----------
    claims, claims_by_pt, cus_by_pt = [], {}, {}
    for r in sp:
        claims.append({"refId": R("claim-" + r["id"]), "target": R(r["id"]),
                       "predicate": f"{r.get('title', '').strip()}. {r.get('desc', '').strip()}".strip(),
                       "reasoning": f"Security property {r['id']} of the Cyber Manual."})
        for pt in split_refs(r.get("refs")):
            claims_by_pt.setdefault(pt, []).append(R("claim-" + r["id"]))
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
            reasons.append("Holds when the user meets " + ", ".join(cus_by_pt[key]) + " (blueprint assumptions).")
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
        print("warning: these rows cite no Annex I point: " + ", ".join(unmapped), file=sys.stderr)
    declarations = {"assessors": [{"refId": R("assessor-manufacturer"), "thirdParty": False,
                                   "organization": {"name": mfr_name}}]}
    if claims:
        declarations["claims"] = claims
    if amap:
        declarations["attestations"] = [{
            "summary": "Manufacturer self-assessment against CRA Annex I, as stated in the Cyber Manual. Conformance "
                       "depends on the blueprint's assumptions (the conditions of use). This is not the EU declaration "
                       "of conformity.",
            "assessor": R("assessor-manufacturer"), "map": amap}]

    manufacturer = {"name": mfr_name}
    if first_url(mfr.get("website")):
        manufacturer["url"] = [first_url(mfr["website"])]
    m = EMAIL.search(mfr.get("email") or "")
    if m:
        manufacturer["contact"] = [{"email": m.group(0)}]

    out = {"specFormat": "CycloneDX", "specVersion": "2.0",
           "serialNumber": "urn:uuid:" + make_uuid(ns, "cyclonedx2-" + edition), "version": 1,
           "metadata": {"timestamp": iso_date(manual) + "T00:00:00Z", "lifecycles": [{"phase": "operations"}],
                        "tools": {"components": [{"type": "application", "name": "VCRI cybermanual_to_cyclonedx2",
                                                  "version": "0.1"}]},
                        "manufacturer": manufacturer,
                        "properties": [prop("cyclonedx-target", TARGET)]},
           "inventories": [{"subject": subject, "components": inv_components}],
           "dependencies": dependencies,
           "blueprints": [blueprint]}
    if controls:
        out["controls"] = controls
    if abuse:
        out["threats"] = {"abuseCases": abuse}
    out["declarations"] = declarations
    out["definitions"] = {"parties": parties, "standards": [annex]}
    if use_cases:
        out["definitions"]["useCases"] = use_cases
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manual")
    ap.add_argument("out")
    ap.add_argument("--product-type", default="device", choices=PRODUCT_TYPES)
    ap.add_argument("--component-type", default="device", choices=PRODUCT_TYPES)
    ap.add_argument("--no-embed", action="store_true")
    a = ap.parse_args()
    doc = build(load_manual(a.manual), a.product_type, a.component_type, not a.no_embed, os.path.basename(a.manual))
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(a.out)


if __name__ == "__main__":
    main()
