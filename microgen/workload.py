"""The workload step: the query of a point, over the data the data step wrote.

Reads <out>/benchmark/micro-point.json (what the data step generated) and every pod's graph file, evaluates the
query over those triples and writes workload/q01/instance_0/ (the query, its reference answer, the seeds) and
micro.json (the characterisation). The reference is computed from the files that are served, not from the
generator's memory, and must give as many answers as the data step's construction promises.
"""
import csv
import json
from collections import Counter
from pathlib import Path

from .build import TEMPLATES, bgp_answers, doc_of, matches, matches_any
from .model import depths

POINT = "micro-point.json"


def read_triples(path):
    """(s, p, o) of an N-Triples file as the data step writes it: s and p are IRIs, o the rest of the line."""
    triples = []
    with open(path) as f:
        for line in f:
            line = line.rstrip("\n")
            if not line:
                continue
            s, p, rest = line.split(" ", 2)
            if not rest.endswith(" ."):
                raise ValueError(f"{path}: not an N-Triples line: {line[:120]}")
            triples.append((s, p, rest[:-2]))
    return triples


def generate(out, template_name=None):
    """Write the workload of the point in <out>/benchmark; returns its characterisation."""
    benchmark = Path(out) / "benchmark"
    spec = json.loads((benchmark / POINT).read_text())
    publishers = json.loads((benchmark / "publishers.json").read_text())
    template_name = template_name or spec["template"]
    template = TEMPLATES[template_name].bind(spec.get("constants", {}))

    pods = {name: read_triples(benchmark / "data" / info["file"]) for name, info in publishers.items()}
    answers = bgp_answers(template, [t for triples in pods.values() for t in triples])
    if template_name == spec["template"] and len(answers) != spec["expectedAnswers"]:
        raise RuntimeError(f"{spec['name']}: {len(answers)} answers over the files, the data step promises "
                           f"{spec['expectedAnswers']}")

    instance = benchmark / "workload" / "q01" / "instance_0"
    instance.mkdir(parents=True, exist_ok=True)
    query = template.sparql()
    for name in ("plain.sparql", "injected.sparql"):       # no SERVICE clauses: both forms are the same query
        (instance / name).write_text(query)
    for name in ("plain-results.csv", "results.csv"):
        with open(instance / name, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(template.select)
            writer.writerows(answers)
    # Every pod is seeded (the engine starts at every storage root, nothing is discovered), but in B5, where only
    # the pods in `seeded` are and the others are found through the links. The engine also starts at the
    # documents of the query's own IRIs (B4's C).
    seeded = spec.get("seeded") or list(publishers)
    (instance / "seeds.txt").write_text("".join(f"{publishers[name]['storage']}\n" for name in seeded))

    characterisation = characterise(spec, template_name, template, publishers, pods, answers)
    (benchmark / "micro.json").write_text(json.dumps(characterisation, indent=2))
    return characterisation


def characterise(spec, template_name, template, publishers, pods, answers):
    """What the point is, measured on the files: per pattern the matching triples, the answers, the relevant
    share and the documents, per pod and in all."""
    noise = {p["pod"]: p for p in spec["pods"]}
    per_pattern = Counter()
    rows = []
    for name, triples in pods.items():
        counts = [sum(matches(p, t) for t in triples) for p in template.patterns]
        per_pattern.update(dict(enumerate(counts)))
        relevant = sum(matches_any(template, t) for t in triples)
        docs = Counter(doc_of(t[0]) for t in triples)
        rows.append({
            "pod": name,
            "service": publishers[name]["service"],
            "triples": len(triples),
            "relevant": relevant,
            "relevantShare": round(relevant / len(triples), 4),
            "irrelevantAdded": noise[name]["irrelevantAdded"],
            "extraSubjects": noise[name]["extraSubjects"],
            "documents": len(docs),
            "triplesPerDocument": round(len(triples) / len(docs), 1),
            "matchesPerPattern": counts,
        })
    triples = sum(r["triples"] for r in rows)
    relevant = sum(r["relevant"] for r in rows)
    out = {
        "name": spec["name"],
        "series": spec["series"],
        "params": spec["params"],
        "sizes": spec["sizes"],
        "template": template_name,
        "query": template.sparql(),
        "answers": len(answers),
        "matchesPerPattern": [per_pattern[i] for i in range(len(template.patterns))],
        "triples": triples,
        "relevant": relevant,
        "relevantShare": round(relevant / triples, 4),
        "documents": sum(r["documents"] for r in rows),
        "pods": rows,
    }
    if spec.get("constants"):
        out["constants"] = spec["constants"]
    if spec.get("links"):
        names = list(publishers)
        star = [n for n in names if publishers[n]["service"]]
        out["discovery"] = {
            "seeded": spec["seeded"],
            "links": [[names[a], names[b]] for a, b in spec["links"]],
            "depth": dict(zip(star, depths(len(star), spec["links"]))),
        }
    if template_name == "hop":
        # The answers' hops into another pod than their ?o, measured on the answers: <base><pod>/...
        crossing = sum(1 for row in answers if row[0].split("/")[3] != row[3].split("/")[3])
        out.update({"answersCrossingPods": crossing,
                    "hopShareOfAnswers": round(crossing / len(answers), 4) if answers else 0})
    return out
