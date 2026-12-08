"""Checks the business glossary: SKOS hygiene, links to the ontology, data-code mapping, ticket coverage.

    python knowledge/glossary/check_glossary.py [tickets.jsonl]      # from the repo root
Also imported by tests/test_glossary.py.
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from rdflib import OWL, RDF, RDFS, Graph
from rdflib.namespace import SH, SKOS

ROOT = Path(__file__).resolve().parents[2]
GLOSSARY_PATH = Path(__file__).resolve().parent / "glossary.ttl"
ONTOLOGY_PATH = ROOT / "knowledge" / "ontology" / "northstar.ttl"
SHAPES_PATH = ROOT / "knowledge" / "ontology" / "shapes.ttl"
TICKETS_PATH = ROOT / "backoffice" / "data" / "client_data" / "incoming_tickets" / "tickets_sample_inbox.jsonl"
NSGL = "https://northstar-bio.example/glossary#"
NSONT = "https://northstar-bio.example/ontology#"


def load(path=GLOSSARY_PATH):
    g = Graph()
    g.parse(path)
    return g


def local(uri):
    return str(uri).split("#")[-1]


def concepts(g):
    return set(g.subjects(RDF.type, SKOS.Concept))


def is_code(label):
    """System codes are written field:CODE (e.g. lot_status:QUARANTINE, verdict:WITHIN_BUDGET)."""
    return ":" in label


def label_index(g, include_codes=False):
    """label (lower case) -> local names of the concepts carrying it."""
    out = defaultdict(set)
    for c in concepts(g):
        for p in (SKOS.prefLabel, SKOS.altLabel, SKOS.hiddenLabel):
            for lab in g.objects(c, p):
                text = str(lab)
                if is_code(text) != include_codes and p == SKOS.hiddenLabel:
                    continue
                out[text if include_codes else text.lower()].add(local(c))
    return out


def code_index(g):
    """field:CODE -> local names of the concepts carrying that code."""
    return {k: v for k, v in label_index(g, include_codes=True).items() if is_code(k)}


def ontology_refs(g):
    classes, constraints = set(), set()
    for c in concepts(g):
        for p in (SKOS.exactMatch, SKOS.closeMatch):
            classes |= {local(t) for t in g.objects(c, p) if str(t).startswith(NSONT)}
        constraints |= {local(t) for t in g.objects(c, RDFS.seeAlso) if str(t).startswith(NSONT)}
    return classes, constraints


def ontology_terms():
    """(classes, constraints) defined in knowledge/ontology: OWL classes and SHACL node shapes in nsont:."""
    if not ONTOLOGY_PATH.exists():
        return None
    o = load(ONTOLOGY_PATH)
    classes = {local(c) for c in o.subjects(RDF.type, OWL.Class) if str(c).startswith(NSONT)}
    constraints = set()
    if SHAPES_PATH.exists():
        s = load(SHAPES_PATH)
        constraints = {local(c) for c in s.subjects(RDF.type, SH.NodeShape) if str(c).startswith(NSONT)}
    return classes, constraints


def hygiene(g, ontology=None):
    problems = []
    cs = concepts(g)
    pref = defaultdict(list)
    for c in cs:
        name = local(c)
        labels = list(g.objects(c, SKOS.prefLabel))
        if len(labels) != 1:
            problems.append(f"{name} has {len(labels)} prefLabels")
        for lab in labels:
            pref[str(lab).lower()].append(name)
        if (c, SKOS.inScheme, None) not in g:
            problems.append(f"{name} not in scheme")
        if not list(g.objects(c, SKOS.definition)):
            problems.append(f"{name} has no definition")
        for t in list(g.objects(c, SKOS.broader)) + list(g.objects(c, SKOS.narrower)) + list(g.objects(c, SKOS.related)):
            if t not in cs:
                problems.append(f"{name} -> missing concept {local(t)}")
        for t in g.objects(c, SKOS.broader):
            if (t, SKOS.narrower, c) not in g:
                problems.append(f"{name} broader {local(t)} without matching narrower")
        for t in g.objects(c, SKOS.narrower):
            if (t, SKOS.broader, c) not in g:
                problems.append(f"{name} narrower {local(t)} without matching broader")
    problems += [f"duplicate prefLabel '{k}' on {v}" for k, v in pref.items() if len(v) > 1]
    for index in (label_index(g), code_index(g)):
        problems += [f"label '{k}' on {len(v)} concepts: {sorted(v)}" for k, v in index.items() if len(v) > 1]
    if ontology is not None:
        defined_classes, defined_constraints = ontology
        classes, constraints = ontology_refs(g)
        problems += [f"unknown ontology class {c}" for c in sorted(classes - defined_classes)]
        problems += [f"unknown ontology constraint {c}" for c in sorted(constraints - defined_constraints)]
    return problems


def match(text, labels):
    """Concepts whose labels appear as whole words in text. A hit is a candidate, never a fact."""
    t = " " + re.sub(r"[^a-z0-9\-\. ]", " ", text.lower()) + " "
    t = re.sub(r"\s+", " ", t)
    hits = set()
    for lab, cs in labels.items():
        if re.search(r"(?<![a-z0-9])" + re.escape(lab) + r"(?![a-z0-9])", t):
            hits |= cs
    return hits


def intents(g):
    root = next(c for c in concepts(g) if local(c) == "Term_Intent")
    return {local(c) for c in g.objects(root, SKOS.narrower)}


def read_tickets(path=TICKETS_PATH):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    g = load()
    ontology = ontology_terms()
    problems = hygiene(g, ontology)
    labels, codes = label_index(g), code_index(g)
    classes, constraints = ontology_refs(g)
    print(f"concepts: {len(concepts(g))} · text labels: {len(labels)} · system codes: {len(codes)}")
    print(f"ontology references: {len(classes)} classes, {len(constraints)} constraints"
          + ("" if ontology else " (ontology not built yet: not checked)"))
    print("problems:", problems or "none")
    intent_names = intents(g)
    print("\nTicket coverage (intent | other concepts):")
    no_intent = 0
    for tk in read_tickets(Path(argv[1]) if len(argv) > 1 else TICKETS_PATH):
        hits = match(tk["subject"] + " " + tk["body"], labels)
        found = sorted(h.replace("Term_", "") for h in hits & intent_names)
        rest = sorted(h.replace("Term_", "") for h in hits - intent_names)
        no_intent += not found
        print(f"  {tk['ticket_id']}: {', '.join(found) or 'NO INTENT'} | {', '.join(rest) or '-'}")
    print("tickets with no intent:", no_intent)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
