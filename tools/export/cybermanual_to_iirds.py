#!/usr/bin/env python3
"""Export a Cyber Manual (vcri.cybermanual/v1) as an iiRDS 1.3 package (unrestricted iiRDS).

Usage:
  python3 cybermanual_to_iirds.py MANUAL.cybermanual.json OUT.iirds [--pdf MANUAL.pdf] [--lang en]

The package holds:
  - one iirds:Document, the whole Cyber Manual, with an HTML rendition, the manual's own JSON
    (vcri.cybermanual/v1) and, with --pdf, the printed manual
  - one iirds:Topic per chapter (identification, manufacturer, intended use, security properties,
    conditions of use, foreseeable misuse, commissioning, security updates, vulnerability handling,
    decommissioning), each with its own HTML rendition, so a content delivery portal can answer
    "how do I commission this securely?" without opening the whole manual
  - the product variant, the manufacturer as a party, and the secure-use diagrams as image files

Container rules followed (iiRDS 1.3, sections "iiRDS Container" and "iiRDS ZIP Archive"): .iirds
extension; "mimetype" first, stored, containing exactly application/iirds+zip; metadata in
META-INF/metadata.rdf as RDF/XML; content only in subdirectories; no encryption.

This is NOT an iiRDS/H (handover) package: iiRDS/H needs a PDF/A rendition, an index.html content
list, JSON-LD metadata and the handover vocabulary. See README.md.

Joshua Marpet and Cairn Viktor, The Value Chain Risk Institute, 2026. Apache-2.0.
"""
import argparse
import base64
import html
import json
import os
import re
import sys
import zipfile
from xml.sax.saxutils import escape as xesc, quoteattr

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from manual_common import iso_date, known, load_manual, make_uuid, namespace_for, rows  # noqa: E402

IIRDS = "http://iirds.tekom.de/iirds#"
IIRDS_VERSION = "1.3"
MIMETYPE = "application/iirds+zip"


# ---------------------------------------------------------------- HTML renditions
CSS = ("body{font-family:system-ui,Helvetica,Arial,sans-serif;max-width:52rem;margin:2rem auto;padding:0 1rem;"
       "line-height:1.5;color:#16212b}table{border-collapse:collapse;width:100%;margin:1rem 0}"
       "th,td{border:1px solid #ccc;padding:.4rem;text-align:left;vertical-align:top}th{background:#f2f2ee}"
       "img{max-width:100%}code{font-family:ui-monospace,Menlo,monospace}")


def e(text):
    return html.escape(str(text or ""), quote=True)


def para(text):
    return "".join(f"<p>{e(p)}</p>" for p in str(text or "").split("\n") if p.strip())


def table(cols, data):
    head = "".join(f"<th>{e(c)}</th>" for c, _ in cols)
    body = "".join("<tr>" + "".join(f"<td>{e(r.get(k, ''))}</td>" for _, k in cols) + "</tr>" for r in data)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def page(title, body, lang):
    return (f'<!DOCTYPE html>\n<html lang="{e(lang)}"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{e(title)}</title><style>{CSS}</style></head><body>{body}</body></html>\n")


def chapters(m, images):
    """(key, title, html_body, iiRDS classification) for each chapter that has content."""
    p, mfr, upd, vuln = m["product"], m.get("mfr") or {}, m.get("updates") or {}, m.get("vuln") or {}
    sp, cu, ri, fc = rows(m, "sp"), rows(m, "cu"), rows(m, "ri"), rows(m, "fc")
    er1 = {k: v for k, v in (m.get("er1") or {}).items() if known(v)}
    er2 = {k: v for k, v in (m.get("er2") or {}).items() if known(v)}
    out = []

    body = f"<p>Product: {e(p.get('name'))}</p><p>Type, model or version: {e(p.get('tmv'))}</p>"
    body += f"<p>How to identify the product: {e(p.get('idguide'))}</p>" + para(p.get("additional"))
    out.append(("identification", "Product identification", body,
                {"topic": "GenericReference", "subjects": ["ProductIdentification", "ProductName"]}))

    body = "".join(f"<p>{e(lbl)}: {e(mfr.get(k))}</p>" for lbl, k in [
        ("Manufacturer", "name"), ("Address", "address"), ("Email", "email"), ("Website", "website"),
        ("Security updates", "updatesUrl"), ("Security advisories", "advisoriesUrl")] if known(mfr.get(k)))
    if body:
        out.append(("manufacturer", "Manufacturer and contact", body,
                    {"topic": "GenericReference", "subjects": ["ManufacturerInformation", "ContactInformation"]}))

    if fc:
        body = table([("ID", "id"), ("Function", "title"), ("Description", "desc"),
                      ("Reasonably foreseeable use", "rfu"), ("Conditions of use", "cus")], fc)
        for r in fc:
            if r["id"] in images:
                body += f'<figure><img src="../images/{e(os.path.basename(images[r["id"]]))}" alt="Secure use diagram for {e(r["id"])}">' \
                        f"<figcaption>{e(r['id'])} {e(r.get('title'))}</figcaption></figure>"
        out.append(("intended-use", "Intended use and functions", body,
                    {"topic": "GenericConcept", "subjects": ["IntendedUse"]}))

    if sp or er1:
        body = table([("ID", "id"), ("Component", "comp"), ("Security property", "title"),
                      ("Description", "desc"), ("Annex I points", "refs")], sp)
        body += "".join(f"<p>Annex I, Part I, ({e(k[0])})({e(k[1:])}): {e(v)}</p>" for k, v in er1.items())
        out.append(("security-properties", "Security properties of the product", body,
                    {"topic": "GenericConcept", "subjects": []}))

    if cu:
        body = table([("ID", "id"), ("Affects", "affected"), ("Condition of use", "title"),
                      ("What the user must do", "desc"), ("Annex I points", "refs")], cu)
        out.append(("conditions-of-use", "Conditions of use: what the user must do", body,
                    {"topic": "GenericTask", "subjects": ["RestrictionOnUse"], "phases": ["Operation"]}))

    if ri:
        body = table([("ID", "id"), ("Misuse", "title"), ("Description", "desc"), ("Functions", "fc"),
                      ("Violates", "cu"), ("Potential risk", "risk")], ri)
        out.append(("foreseeable-misuse", "Foreseeable misuse and remaining risks", body,
                    {"topic": "GenericConcept", "subjects": ["ForeseeableMisuse"]}))

    if known(m.get("commissioning")):
        out.append(("commissioning", "Secure commissioning", para(m["commissioning"]),
                    {"topic": "GenericTask", "subjects": [], "phases": ["Configuration"]}))

    body = "".join(f"<p>{e(lbl)}: {e(upd.get(k))}</p>" for lbl, k in [
        ("How updates are installed", "note"), ("Turning off automatic updates", "disableAuto"),
        ("Security updates are provided until", "end")] if known(upd.get(k)))
    if body:
        out.append(("security-updates", "Security updates", body,
                    {"topic": "GenericTask", "subjects": [], "phases": ["Maintenance"]}))

    sbom, doc = m.get("sbom") or {}, m.get("doc") or {}
    body = "".join(f"<p>{e(lbl)}: {e(v)}</p>" for lbl, v in [
        ("Report a vulnerability", vuln.get("contact")), ("Disclosure policy", vuln.get("policy")),
        ("Software bill of materials", sbom.get("access")), ("SBOM format", sbom.get("format")),
        ("EU declaration of conformity", doc.get("link"))] if known(v))
    body += "".join(f"<p>{e(k)}: {e(v)}</p>" for k, v in er2.items())
    if body:
        out.append(("vulnerability-handling", "Vulnerability handling, SBOM and conformity", body,
                    {"topic": "GenericReference", "subjects": ["ContactInformation", "DeclarationOfConformity"]}))

    if known(m.get("decommission")):
        out.append(("decommissioning", "Secure decommissioning", para(m["decommission"]),
                    {"topic": "GenericTask", "subjects": [], "phases": ["Decommissioning"]}))
    return out


# ---------------------------------------------------------------- RDF/XML
class Graph:
    """Typed node elements, one per resource, in insertion order."""

    def __init__(self):
        self.nodes = []

    def add(self, cls, iri, props):
        self.nodes.append((cls, iri, props))

    def serialize(self):
        out = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"',
               '         xmlns:iirds="http://iirds.tekom.de/iirds#"',
               '         xmlns:vcard="http://www.w3.org/2006/vcard/ns#">']
        for cls, iri, props in self.nodes:
            out.append(f"  <{cls} rdf:about={quoteattr(iri)}>")
            for name, value in props:
                if isinstance(value, tuple) and value[0] == "ref":
                    out.append(f"    <{name} rdf:resource={quoteattr(value[1])}/>")
                elif isinstance(value, tuple) and value[0] == "typed":
                    out.append(f"    <{name} rdf:datatype={quoteattr(value[2])}>{xesc(value[1])}</{name}>")
                else:
                    out.append(f"    <{name}>{xesc(str(value))}</{name}>")
            out.append(f"  </{cls}>")
        out.append("</rdf:RDF>")
        return "\n".join(out) + "\n"


def ref(iri):
    return ("ref", iri)


def build(manual, pdf_path=None, lang="en"):
    ns = namespace_for(manual)
    U = lambda name: "urn:uuid:" + make_uuid(ns, "iirds-" + name)  # noqa: E731
    p, mfr, meta = manual["product"], manual.get("mfr") or {}, manual.get("meta") or {}
    name = p.get("name") or "Product"
    created = ("typed", iso_date(manual) + "T00:00:00Z", "http://www.w3.org/2001/XMLSchema#dateTimeStamp")
    revision = meta.get("version") or "1"
    files = {}  # path in package -> bytes

    # diagrams (the builder stores them as data: URIs)
    images = {}
    for r in rows(manual, "fc"):
        mt = re.match(r"data:image/svg\+xml;base64,(.+)$", r.get("dia") or "", re.S)
        if mt:
            path = f"content/images/{r['id']}-secure-use.svg"
            files[path] = base64.b64decode(mt.group(1))
            images[r["id"]] = path

    g = Graph()
    pkg, party, vcard = U("package"), U("party-manufacturer"), U("vcard-manufacturer")
    dom, ident, variant = U("identity-domain-type"), U("identity-type"), U("product-variant")
    io_doc, doc = U("information-object-manual"), U("document-manual")
    mfr_name = mfr.get("name") if known(mfr.get("name")) else "Manufacturer (not stated in the manual)"

    g.add("iirds:Package", pkg, [("iirds:title", f"Cyber Manual: {name}"),
                                 ("iirds:iiRDSVersion", IIRDS_VERSION),
                                 ("iirds:relates-to-party", ref(party)),
                                 ("iirds:relates-to-product-variant", ref(variant))])
    g.add("vcard:Organization", vcard, [("vcard:fn", mfr_name), ("vcard:organization-name", mfr_name)])
    g.add("iirds:Party", party, [("iirds:relates-to-vcard", ref(vcard)),
                                 ("iirds:has-party-role", ref(IIRDS + "Manufacturer")),
                                 ("iirds:has-party-role", ref(IIRDS + "Author")),
                                 ("iirds:has-party-role", ref(IIRDS + "Creator"))])
    g.add("iirds:IdentityDomain", dom, [("iirds:has-identity-type", ref(IIRDS + "ProductType")),
                                        ("iirds:relates-to-party", ref(party))])
    g.add("iirds:Identity", ident, [("iirds:identifier", p.get("tmv") if known(p.get("tmv")) else name),
                                    ("iirds:has-identity-domain", ref(dom))])
    g.add("iirds:ProductVariant", variant, [("iirds:has-identity", ref(ident))])
    g.add("iirds:InformationObject", io_doc, [])

    # the whole manual: HTML + JSON (+ PDF)
    chs = chapters(manual, images)
    toc = "".join(f'<li><a href="#{e(k)}">{e(t)}</a></li>' for k, t, _, _ in chs)
    full = f"<h1>Cyber Manual: {e(name)}</h1><p>Version {e(revision)}, {e(iso_date(manual))}</p><ol>{toc}</ol>"
    full += "".join(f'<section id="{e(k)}"><h2>{e(t)}</h2>{b.replace('src="../images/', 'src="images/')}</section>'
                    for k, t, b, _ in chs)
    files["content/manual.html"] = page(f"Cyber Manual: {name}", full, lang).encode()
    files["content/manual.cybermanual.json"] = json.dumps(manual, ensure_ascii=False, indent=2).encode()
    renditions = [("content/manual.html", "text/html"), ("content/manual.cybermanual.json", "application/json")]
    if pdf_path:
        with open(pdf_path, "rb") as f:
            files["content/manual.pdf"] = f.read()
        renditions.insert(0, ("content/manual.pdf", "application/pdf"))
    doc_props = [("iirds:title", f"Cyber Manual: {name}"), ("iirds:language", lang),
                 ("iirds:revision", revision), ("iirds:dateOfCreation", created),
                 ("iirds:is-version-of", ref(io_doc)), ("iirds:is-part-of-package", ref(pkg)),
                 ("iirds:has-document-type", ref(IIRDS + "OperatingInstructions")),
                 ("iirds:has-document-type", ref(IIRDS + "SafetyInstructions")),
                 ("iirds:relates-to-product-variant", ref(variant)),
                 ("iirds:relates-to-party", ref(party))]
    for i, (src, fmt) in enumerate(renditions):
        rid = U(f"rendition-manual-{i}")
        g.add("iirds:Rendition", rid, [("iirds:format", fmt), ("iirds:source", src)])
        doc_props.append(("iirds:has-rendition", ref(rid)))
    g.add("iirds:Document", doc, doc_props)

    # one topic per chapter
    for key, title, body, cls in chs:
        src = f"content/topics/{key}.html"
        files[src] = page(f"{title}: {name}", f"<h1>{e(title)}</h1>{body}", lang).encode()
        rid, tid, ioid = U(f"rendition-{key}"), U(f"topic-{key}"), U(f"information-object-{key}")
        g.add("iirds:Rendition", rid, [("iirds:format", "text/html"), ("iirds:source", src)])
        g.add("iirds:InformationObject", ioid, [])
        props = [("iirds:title", title), ("iirds:language", lang), ("iirds:revision", revision),
                 ("iirds:dateOfCreation", created), ("iirds:is-version-of", ref(ioid)),
                 ("iirds:is-part-of-package", ref(pkg)), ("iirds:has-rendition", ref(rid)),
                 ("iirds:has-topic-type", ref(IIRDS + cls["topic"])),
                 ("iirds:is-applicable-for-document-type", ref(IIRDS + "OperatingInstructions")),
                 ("iirds:relates-to-product-variant", ref(variant))]
        props += [("iirds:has-subject", ref(IIRDS + s)) for s in cls.get("subjects", [])]
        props += [("iirds:relates-to-product-lifecycle-phase", ref(IIRDS + ph)) for ph in cls.get("phases", [])]
        g.add("iirds:Topic", tid, props)

    # the image files are content too: give each a rendition on the intended-use topic
    if images:
        tid = U("topic-intended-use")
        for cls_, iri, props in g.nodes:
            if iri == tid:
                for fid, path in images.items():
                    rid = U(f"rendition-image-{fid}")
                    g.nodes.append(("iirds:Rendition", rid, [("iirds:format", "image/svg+xml"),
                                                              ("iirds:source", path)]))
                    props.append(("iirds:has-rendition", ref(rid)))
                break

    files["META-INF/metadata.rdf"] = g.serialize().encode()
    return files


def write_package(files, out_path):
    if not out_path.endswith(".iirds"):
        raise SystemExit("the package file name must end in .iirds (iiRDS 1.3, iiRDS ZIP archive)")
    with zipfile.ZipFile(out_path, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), MIMETYPE, compress_type=zipfile.ZIP_STORED)
        for path in sorted(files):
            info = zipfile.ZipInfo(path, date_time=(2026, 1, 1, 0, 0, 0))
            z.writestr(info, files[path], compress_type=zipfile.ZIP_DEFLATED)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manual")
    ap.add_argument("out", help="output file, must end in .iirds")
    ap.add_argument("--pdf", help="the printed manual, added as a PDF rendition of the document")
    ap.add_argument("--lang", default="en", help="language of the manual (BCP 47), default en")
    a = ap.parse_args()
    files = build(load_manual(a.manual), a.pdf, a.lang)
    write_package(files, a.out)
    print(a.out)


if __name__ == "__main__":
    main()
