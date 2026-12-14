# Exporters for the Cyber Manual

Version 0.1, 14 December 2026. Joshua Marpet and Cairn Viktor, The Value Chain Risk Institute. Software under Apache-2.0.

Four command-line exporters read a Cyber Manual file (`*.cybermanual.json`, format `vcri.cybermanual/v1`) and write it in a format other tools already read. They need Python 3.8 or later and nothing else.

| Exporter | Writes | For |
|---|---|---|
| `cybermanual_to_cyclonedx.py` | A CycloneDX 1.7 BOM (JSON) | SBOM tooling: the manual can travel next to, or merged into, the product's SBOM |
| `cybermanual_to_cyclonedx2.py` | CycloneDX 2.0 (unreleased, 2.0-dev) with a blueprint | The same, for 2.0, where the manual's model has a native home |
| `cybermanual_to_oscal.py` | OSCAL 1.2.3 JSON: catalog, profile, component definition, system security plan | Auditors, GRC tools and buyers who work in OSCAL |
| `cybermanual_to_iirds.py` | An iiRDS 1.3 package (`.iirds`) | Content delivery portals and documentation systems that read iiRDS, common among European machinery makers |

## OSCAL

```
python3 cybermanual_to_oscal.py examples/keepassxc.cybermanual.json out/
```

What goes where:

- Each Annex I, Part I point a manual row cites (the `refs` column, for example `2d,2j`) becomes one implemented requirement, with control id `cra-a1-p1-2d` and so on.
- Security properties (`sp`) and the manufacturer's statements per point (`er1`) are what the manufacturer provides. In the SSP they are `export/provided`.
- Conditions of use (`cu`) are what the product user must do. In the SSP they are `export/responsibilities`, linked to the context component they affect when the manual names one (for example `CC02`).
- Foreseeable misuse (`ri`) is recorded against Annex II, point (5), with a link to the responsibility each one violates.
- Vulnerability handling statements (`er2`) go against Annex I, Part II.

The catalog carries point numbers and a link to EUR-Lex, never the Regulation's text, so nobody reads a paraphrase as the law. If you keep your own CRA catalog or profile, pass `--catalog-href` and only the component definition and SSP are written. Your control ids must then follow the same pattern.

Tested on 14 December 2026: all four example manuals produce files that validate against NIST's `oscal_complete_schema.json` for OSCAL 1.2.3. Every uuid is unique, every component and role reference resolves, and re-running gives byte-identical files (uuids are derived from the product name and version). Not yet run: NIST's OSCAL CLI, which needs Java, and a round trip through a GRC tool.

## CycloneDX

```
python3 cybermanual_to_cyclonedx.py examples/keepassxc.cybermanual.json out/keepassxc.cdx.json --product-type application
```

The mapping follows `CMM-contributions/2026-11-23-cybermanual-to-cyclonedx-mapping-DRAFT.md` in the VCRI working files:

- The product is `metadata.component`. Its vulnerability contact, advisories, update location and EU declaration of conformity are external references.
- Product components are nested components. Context components are components with `isExternal: true`. Protocols are services the product provides.
- Security properties are CDXA claims.
- Conditions of use are requirements in a manufacturer-owned standard, "Conditions of use: <product>". The circumstances that violate each one are carried as properties on it.
- Annex I is a standard of labels only.
- One attestation maps each Annex I point to the claims that cite it, with a rationale naming the conditions of use it depends on.
- The whole manual is embedded as a base64 attachment, so nothing is lost and a reader can recover the original exactly.
- Interfaces, persons, zones and functions have no home in 1.7 and ride as `vcri:manual:` properties. CycloneDX 2.0's blueprints will give them one.
- No conformance score is written, because the manual states none. The attestation is not the EU declaration of conformity.
- Every bom-ref starts with `cm-`, so the BOM can be merged into an SBOM without collisions.

Tested on 14 December 2026: all four example manuals validate against `bom-1.7.schema.json` from CycloneDX tag 1.7.2 (sha256 73308ede...76ce), with format checking on. Every bom-ref is unique, every reference resolves, the embedded manual decodes back to the original file exactly, and re-running gives byte-identical output. A copy with five planted faults failed on all five. Not yet run: the official CycloneDX CLI.

## CycloneDX 2.0 (unreleased)

```
python3 cybermanual_to_cyclonedx2.py examples/keepassxc.cybermanual.json out/keepassxc.cdx.json --product-type application
```

CycloneDX 2.0 is not released. This exporter targets the `2.0-dev` branch of CycloneDX/specification at commit f267ebd (14 December 2026) and records that in the output's metadata. Field names can still change, so re-validate before sharing anything.

In 2.0 almost every part of the manual has a native home, so far less rides as properties than in 1.7:

- The inventory holds the product as its subject, with its product components, its context components (`isExternal`) and the protocols it offers (type `service`).
- One blueprint, the secure-use model, holds:
  - the product boundary and the context zones;
  - the assets, with the context components out of scope;
  - the product's interfaces, with the protocols on each;
  - the persons, as actors with personas;
  - the conditions of use, as assumptions owned by the product user and related to the assets they affect;
  - the functions, as use cases whose preconditions are the conditions of use.
- Security properties are controls with status `implemented`, which satisfy the Annex I points they cite.
- Foreseeable misuse cases are abuse cases.
- Claims, one per control, and an attestation per Annex I point carry the self-assessment.
- The native manual is embedded, as in 1.7.

Tested on 14 December 2026:

- All four example manuals validate against `cyclonedx-2.0-bundled.schema.json` at that commit (JSON Schema 2020-12, format checking on).
- Every refId is unique and all of the 143 to 175 links per file resolve.
- The embedded manual decodes back to the original exactly, and re-running gives byte-identical output.
- A copy with five planted faults failed on all five.

Observations on 2.0-dev from building this are in `CMM-contributions/2026-12-14-exporters/2026-12-14-cyclonedx-2.0-notes-for-the-WG-Marpet-Viktor.md` in the VCRI working files.

## iiRDS

```
python3 cybermanual_to_iirds.py examples/keepassxc.cybermanual.json out/keepassxc.iirds --pdf examples/keepassxc-example-manual-DRAFT.pdf
```

The package contains one document, the whole manual, with renditions in HTML, the manual's own JSON and, if given, PDF. It also contains one topic per chapter, so a portal can answer "how do I commission this securely?" without opening the whole manual:

| Chapter | iiRDS topic type | iiRDS subject or lifecycle phase |
|---|---|---|
| Product identification | GenericReference | ProductIdentification, ProductName |
| Manufacturer and contact | GenericReference | ManufacturerInformation, ContactInformation |
| Intended use and functions, with the secure-use diagrams | GenericConcept | IntendedUse |
| Security properties | GenericConcept | none fits (see below) |
| Conditions of use | GenericTask | RestrictionOnUse, phase Operation |
| Foreseeable misuse and remaining risks | GenericConcept | ForeseeableMisuse |
| Secure commissioning | GenericTask | phase Configuration |
| Security updates | GenericTask | phase Maintenance |
| Vulnerability handling, SBOM and conformity | GenericReference | ContactInformation, DeclarationOfConformity |
| Secure decommissioning | GenericTask | phase Decommissioning |

The document is typed as both OperatingInstructions and SafetyInstructions. The product variant carries the manual's type, model or version as a ProductType identity, and the manufacturer is the package's party (manufacturer, author and creator).

Tested on 14 December 2026, all four example manuals, with a checker that is in the VCRI working files, not in this repository:

- The container rules: `.iirds` extension; `mimetype` first, stored, exact content; metadata in `META-INF/metadata.rdf`; nothing else in the root or META-INF; path lengths and forbidden characters.
- The metadata parses as RDF/XML.
- Every iiRDS class, property and instance used exists in the published `iirds-core.rdf`.
- Every property's domain and range match the schema, including the class hierarchy. For example, a subject must be an InformationSubject.
- Every rendition has exactly one source and one format, every source is in the package, and every content file is referenced.

A deliberately broken package fails the checker on all five errors put into it.

Not tested: the consortium's own iiRDS Validation Tool, and loading the package into a real content delivery portal. Also note that the public iiRDS schema on GitHub was last updated in April 2025, before iiRDS 1.3 was released, so the vocabulary check ran against that copy.

### What this exporter does not do

It writes unrestricted iiRDS, not iiRDS/H (handover). iiRDS/H also needs a PDF/A rendition of every document, an `index.html` content list in the package root, `metadata.jsonld` alongside the RDF/XML, and the handover document categories. The builder prints ordinary PDF, not PDF/A, so iiRDS/H waits for a PDF/A step.
