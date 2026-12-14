#!/usr/bin/env python3
"""Export a Cyber Manual (vcri.cybermanual/v1) to OSCAL 1.2.3 JSON.

Usage:
  python3 cybermanual_to_oscal.py MANUAL.cybermanual.json OUTDIR [--catalog-href URL] [--component-type software|hardware]

Writes four files to OUTDIR:
  cra-catalog.json             Annex I and Annex II (5) as OSCAL controls, labels and links only
  cra-profile.json             a baseline that imports every control in that catalog
  <product>.component-definition.json   what the manufacturer provides and what the user must do, per control
  <product>.ssp.json           the product as a leveraged system: sp[] -> export/provided,
                               cu[] -> export/responsibilities, ri[] -> Annex II (5)

With --catalog-href, the component definition and SSP point at your own CRA catalog or profile
instead (control ids must follow cra-a1-p1-2a ... cra-a1-p1-2m, cra-a1-p2, cra-a2-5), and the
sample catalog and profile are not written.

The catalog does not reproduce the Regulation's text. Each control carries its point number and a
link to EUR-Lex, so nobody reads a paraphrase as the law.

Mapping: CMM-contributions/2026-11-23-cybermanual-to-oscal-mapping-DRAFT.md (VCRI).
Joshua Marpet and Cairn Viktor, The Value Chain Risk Institute, 2026. Apache-2.0.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from manual_common import (ANNEX1_P1_POINTS, ids_in, iso_date, known, load_manual,  # noqa: E402
                           make_uuid, namespace_for, rows, split_refs)

OSCAL_VERSION = "1.2.3"
VNS = "https://valuechainrisk.org/ns/oscal"
CELEX = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32024R2847"
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def vprop(name, value):
    return {"name": name, "ns": VNS, "value": str(value)}


def slugify(text):
    s = re.sub(r"[^a-z0-9]+", "-", (text or "product").lower()).strip("-")
    return s[:60] or "product"


def ctl_id(point):
    return f"cra-a1-p1-{point}"


def build(manual, catalog_href=None, component_type="software"):
    ns = namespace_for(manual)
    U = lambda name: make_uuid(ns, name)  # noqa: E731
    prod, mfr, meta = manual["product"], manual.get("mfr") or {}, manual.get("meta") or {}
    ts = iso_date(manual) + "T00:00:00Z"
    version = meta.get("version") or "0"
    name = prod.get("name") or "Product"

    roles = [
        {"id": "manufacturer", "title": "Manufacturer",
         "description": "The manufacturer in the sense of Regulation (EU) 2024/2847, Article 3(13)."},
        {"id": "product-user", "title": "Product user",
         "description": "The user or operator who deploys the product with digital elements."},
    ]
    party = {"uuid": U("party-manufacturer"), "type": "organization",
             "name": mfr.get("name") if known(mfr.get("name")) else "Manufacturer (not stated in the manual)"}
    if EMAIL.match((mfr.get("email") or "").strip()):
        party["email-addresses"] = [mfr["email"].strip()]
    if known(mfr.get("address")):
        party["addresses"] = [{"addr-lines": [mfr["address"].strip()]}]

    def metadata(title, with_parties=True):
        md = {"title": title, "last-modified": ts, "version": version, "oscal-version": OSCAL_VERSION,
              "remarks": f"Exported from the Cyber Manual (template {manual.get('tpl')}) by the VCRI "
                         "cybermanual_to_oscal exporter. Not an official text of the Regulation."}
        if with_parties:
            md["roles"] = roles
            md["parties"] = [party]
        return md

    sp, cu, ri, cc, pc = (rows(manual, k) for k in ("sp", "cu", "ri", "cc", "pc"))
    er1 = {k.lower(): v for k, v in (manual.get("er1") or {}).items() if known(v)}
    er2 = {k: v for k, v in (manual.get("er2") or {}).items() if known(v)}

    # ---------- catalog and profile (label-only) ----------
    res_cra = U("res-cra")
    def a1ctl(pt):
        return {"id": ctl_id("2" + pt), "class": "essential-requirement",
                "title": f"Annex I, Part I, point (2)({pt})",
                "props": [{"name": "label", "value": f"Annex I, Part I, (2)({pt})"}, vprop("vcri-code", "2" + pt)],
                "links": [{"href": "#" + res_cra, "rel": "reference"}],
                "parts": [{"id": ctl_id("2" + pt) + "_smt", "name": "statement",
                           "prose": f"See Regulation (EU) 2024/2847, Annex I, Part I, point (2)({pt}). "
                                    "The text is not reproduced here; read it in the Official Journal."}]}
    catalog = {"catalog": {
        "uuid": U("catalog"),
        "metadata": metadata("Regulation (EU) 2024/2847 (Cyber Resilience Act): Annex I and Annex II (5), labels only"),
        "groups": [
            {"id": "cra-a1", "class": "annex", "title": "Annex I: Essential cybersecurity requirements",
             "groups": [{"id": "cra-a1-p1", "class": "annex-part", "title": "Annex I, Part I",
                         "controls": [a1ctl(pt) for pt in ANNEX1_P1_POINTS]},
                        {"id": "cra-a1-p2-group", "class": "annex-part", "title": "Annex I, Part II",
             "controls": [{"id": "cra-a1-p2", "class": "annex-part", "title": "Annex I, Part II: vulnerability handling",
                           "props": [{"name": "label", "value": "Annex I, Part II"}],
                           "links": [{"href": "#" + res_cra, "rel": "reference"}],
                           "parts": [{"id": "cra-a1-p2_smt", "name": "statement",
                                      "prose": "See Regulation (EU) 2024/2847, Annex I, Part II. The text is not reproduced here."}]}]}]},
            {"id": "cra-a2", "class": "annex", "title": "Annex II: Information and instructions to the user",
             "controls": [{"id": "cra-a2-5", "class": "user-information-item", "title": "Annex II, point (5)",
                           "props": [{"name": "label", "value": "Annex II, (5)"}],
                           "links": [{"href": "#" + res_cra, "rel": "reference"}],
                           "parts": [{"id": "cra-a2-5_smt", "name": "statement",
                                      "prose": "See Regulation (EU) 2024/2847, Annex II, point (5). The text is not reproduced here."}]}]},
        ],
        "back-matter": {"resources": [{"uuid": res_cra, "title": "Regulation (EU) 2024/2847 (EUR-Lex)",
                                       "rlinks": [{"href": CELEX}]}]},
    }}
    profile = {"profile": {
        "uuid": U("profile"),
        "metadata": metadata("CRA baseline: every control in the label-only catalog", with_parties=False),
        "imports": [{"href": "cra-catalog.json", "include-all": {}}],
        "merge": {"as-is": True},
    }}
    source = catalog_href or "cra-profile.json"

    # ---------- group manual rows by Annex I point ----------
    by_point = {}
    for r in sp:
        for pt in split_refs(r.get("refs")):
            by_point.setdefault(pt, {"sp": [], "cu": [], "er1": None})["sp"].append(r)
    for r in cu:
        for pt in split_refs(r.get("refs")):
            by_point.setdefault(pt, {"sp": [], "cu": [], "er1": None})["cu"].append(r)
    for pt, text in er1.items():
        if re.fullmatch(r"2[a-m]", pt):
            by_point.setdefault(pt, {"sp": [], "cu": [], "er1": None})["er1"] = text
    points = sorted(by_point)
    unmapped = [r["id"] for r in sp + cu if not split_refs(r.get("refs"))]
    if unmapped:
        print("warning: these rows cite no Annex I point and are left out of OSCAL: " + ", ".join(unmapped),
              file=sys.stderr)

    def line(r, extra=""):
        return f"{r['id']} {r.get('title', '').strip()}: {r.get('desc', '').strip()}{extra}"

    # ---------- component definition ----------
    irs = []
    for pt in points:
        g = by_point[pt]
        parts, props, rr = [], [], []
        if g["er1"]:
            parts.append(f"Manufacturer statement: {g['er1']}")
        parts += [f"Provided by the manufacturer. {line(r)}" for r in g["sp"]]
        parts += [f"Condition of use for the product user. {line(r)}" for r in g["cu"]]
        if not g["sp"] and not g["er1"]:
            parts.insert(0, "Not met by the product alone; it depends on the conditions of use below.")
        for r in g["sp"]:
            props += [vprop("manual-row", r["id"]), vprop("bearer", "manufacturer")]
        for r in g["cu"]:
            props += [vprop("manual-row", r["id"]), vprop("bearer", "user")]
        if g["sp"] or g["er1"]:
            rr.append({"role-id": "manufacturer", "party-uuids": [party["uuid"]]})
        if g["cu"]:
            rr.append({"role-id": "product-user"})
        ir = {"uuid": U(f"cd-ir-{pt}"), "control-id": ctl_id(pt), "description": "\n\n".join(parts),
              "responsible-roles": rr}
        if props:
            ir["props"] = props
        irs.append(ir)
    if er2:
        irs.append({"uuid": U("cd-ir-p2"), "control-id": "cra-a1-p2",
                    "description": "\n\n".join(f"{k}: {v}" for k, v in er2.items()),
                    "props": [vprop("bearer", "manufacturer")],
                    "responsible-roles": [{"role-id": "manufacturer", "party-uuids": [party["uuid"]]}]})
    comp_props = [vprop("cybermanual-tpl", manual.get("tpl"))]
    if known(prod.get("tmv")):
        comp_props.insert(0, vprop("tmv", prod["tmv"]))
    cdef = {"component-definition": {
        "uuid": U("cdef"),
        "metadata": metadata(f"{name}: CRA component definition from the Cyber Manual"),
        "components": [{
            "uuid": U("comp-product"), "type": component_type, "title": name,
            "description": prod.get("additional") or name,
            "props": comp_props,
            "responsible-roles": [{"role-id": "manufacturer", "party-uuids": [party["uuid"]]}],
            "control-implementations": [{
                "uuid": U("ci-cra"), "source": source,
                "description": "Security properties (manufacturer) and conditions of use (product user) from the "
                               "Cyber Manual, keyed to CRA Annex I.",
                "implemented-requirements": irs or [{
                    "uuid": U("cd-ir-none"), "control-id": "cra-a2-5",
                    "description": "The manual references no Annex I point."}],
            }]}],
    }}

    # ---------- SSP ----------
    C_THIS = U("ssp-this")
    comp_uuid = {r["id"]: U("ssp-" + r["id"]) for r in pc + cc}
    components = [{"uuid": C_THIS, "type": "this-system", "title": name,
                   "description": "The whole product.", "status": {"state": "operational"}}]
    for r in pc:
        components.append({"uuid": comp_uuid[r["id"]], "type": component_type,
                           "title": f"{r['id']} {r.get('title', '')}".strip(),
                           "description": r.get("desc") or "Product component.",
                           "props": [vprop("manual-row", r["id"])], "status": {"state": "operational"}})
    for r in cc:
        components.append({"uuid": comp_uuid[r["id"]], "type": "system",
                           "title": f"{r['id']} {r.get('title', '')}".strip(),
                           "description": r.get("desc") or "Context component operated by the product user.",
                           "props": [vprop("manual-row", r["id"]), vprop("context", "outside-product-boundary")],
                           "status": {"state": "other",
                                      "remarks": "Not part of the product; listed so responsibilities can name it."}})

    resp_uuid = {r["id"]: U("resp-" + r["id"]) for r in cu}
    ssp_irs = []
    for pt in points:
        g = by_point[pt]
        by_comp = {}
        def bc(cid):
            if cid not in by_comp:
                by_comp[cid] = {"component-uuid": cid, "uuid": U(f"bc-{pt}-{cid}"), "desc": [],
                                "provided": [], "responsibilities": []}
            return by_comp[cid]
        if g["er1"]:
            b = bc(C_THIS)
            b["desc"].append(f"Manufacturer statement: {g['er1']}")
            b["provided"].append({"uuid": U(f"prov-er1-{pt}"), "description": g["er1"],
                                  "props": [vprop("bearer", "manufacturer")],
                                  "responsible-roles": [{"role-id": "manufacturer"}]})
        for r in g["sp"]:
            target = next((comp_uuid[i] for i in ids_in(r.get("comp"), "PC") if i in comp_uuid), C_THIS)
            b = bc(target)
            b["desc"].append(line(r))
            b["provided"].append({"uuid": U(f"prov-{pt}-{r['id']}"), "description": line(r),
                                  "props": [vprop("manual-row", r["id"]), vprop("bearer", "manufacturer")],
                                  "responsible-roles": [{"role-id": "manufacturer"}]})
        for r in g["cu"]:
            b = bc(C_THIS)
            props = [vprop("manual-row", r["id"]), vprop("bearer", "user")]
            if known(r.get("affected")):
                props.append(vprop("affected-component", r["affected"]))
                for i in ids_in(r["affected"], "CC"):
                    if i in comp_uuid:
                        props.append(vprop("affected-component-uuid", comp_uuid[i]))
            b["responsibilities"].append({"uuid": U(f"resp-{pt}-{r['id']}"), "description": line(r),
                                          "props": props, "responsible-roles": [{"role-id": "product-user"}]})
        by_components = []
        for b in by_comp.values():
            state = "partial" if b["responsibilities"] else "implemented"
            desc = "\n\n".join(b["desc"]) or "Met only together with the product user's conditions of use."
            entry = {"component-uuid": b["component-uuid"], "uuid": b["uuid"], "description": desc,
                     "implementation-status": {"state": state}}
            export = {}
            if b["provided"]:
                export["provided"] = b["provided"]
            if b["responsibilities"]:
                export["responsibilities"] = b["responsibilities"]
            if export:
                entry["export"] = export
            by_components.append(entry)
        ssp_irs.append({"uuid": U(f"ssp-ir-{pt}"), "control-id": ctl_id(pt), "by-components": by_components})

    if er2:
        ssp_irs.append({"uuid": U("ssp-ir-p2"), "control-id": "cra-a1-p2", "by-components": [{
            "component-uuid": C_THIS, "uuid": U("bc-p2"),
            "description": "\n\n".join(f"{k}: {v}" for k, v in er2.items()),
            "implementation-status": {"state": "implemented"}}]})

    # residual risks: Annex II (5); a responsibility uuid per violated condition of use, when it exists
    if ri:
        first_resp = {}
        for pt in points:
            for r in by_point[pt]["cu"]:
                first_resp.setdefault(r["id"], U(f"resp-{pt}-{r['id']}"))
        rbc = []
        for r in ri:
            props = [vprop("manual-row", r["id"])]
            for c in ids_in(r.get("cu"), "CU"):
                props.append(vprop("violates-cu", c))
                if c in first_resp:
                    props.append(vprop("violates-responsibility-uuid", first_resp[c]))
            if known(r.get("fc")):
                props.append(vprop("functions", r["fc"]))
            rbc.append({"component-uuid": C_THIS, "uuid": U(f"bc-a2-5-{r['id']}"),
                        "description": f"{line(r)} Potential risk: {r.get('risk', '').strip()}",
                        "props": props})
        ssp_irs.append({"uuid": U("ssp-ir-a2-5"), "control-id": "cra-a2-5", "by-components": rbc})

    info_desc = er1.get("2g") or "Data processed by the product, as described in the Cyber Manual."
    ssp = {"system-security-plan": {
        "uuid": U("ssp"),
        "metadata": metadata(f"{name}: CRA provided and user responsibilities (SSP from the Cyber Manual)"),
        "import-profile": {"href": source},
        "system-characteristics": {
            "system-ids": [{"identifier-type": VNS, "id": prod.get("tmv") if known(prod.get("tmv")) else name}],
            "system-name": name,
            "description": "The product with digital elements, described as a leveraged system so that its "
                           "security properties can be inherited and its conditions of use handed to the "
                           "deploying organisation.",
            "system-information": {"information-types": [{
                "uuid": U("it-data"), "title": "Data processed by the product", "description": info_desc}]},
            "status": {"state": "operational"},
            "authorization-boundary": {"description": "The product boundary as drawn in the Cyber Manual."},
        },
        "system-implementation": {"components": components},
        "control-implementation": {
            "description": "Generated from vcri.cybermanual/v1 rows: sp[] and er1 become export/provided, "
                           "cu[] become export/responsibilities, ri[] are recorded against Annex II (5).",
            "implemented-requirements": ssp_irs or [{
                "uuid": U("ssp-ir-none"), "control-id": "cra-a2-5",
                "by-components": [{"component-uuid": C_THIS, "uuid": U("bc-none"),
                                   "description": "The manual references no Annex I point."}]}],
        },
    }}
    return catalog, profile, cdef, ssp, slugify(name)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manual")
    ap.add_argument("outdir")
    ap.add_argument("--catalog-href", help="your own CRA catalog/profile; skips writing the label-only ones")
    ap.add_argument("--component-type", default="software", choices=["software", "hardware", "service"])
    a = ap.parse_args()
    manual = load_manual(a.manual)
    catalog, profile, cdef, ssp, slug = build(manual, a.catalog_href, a.component_type)
    os.makedirs(a.outdir, exist_ok=True)
    files = [(f"{slug}.component-definition.json", cdef), (f"{slug}.ssp.json", ssp)]
    if not a.catalog_href:
        files = [("cra-catalog.json", catalog), ("cra-profile.json", profile)] + files
    for fn, doc in files:
        with open(os.path.join(a.outdir, fn), "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print(os.path.join(a.outdir, fn))


if __name__ == "__main__":
    main()
