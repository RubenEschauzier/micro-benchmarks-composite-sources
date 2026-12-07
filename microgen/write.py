"""The data step: one micro-benchmark point's pods, written as fedshop-discovery's `publish` step would:
<out>/benchmark/ with data/discoverable/shops/<pod>.nt, publishers.json and placements.nq. fedshop-discovery's own
`fragment`, `load-scripts` and `serving-plan` steps then write the documents, the Virtuoso loads and the serving
plan.

Also micro-point.json: which point this is and what its construction promises (the answers, the irrelevant
triples and extra subjects per pod), for the workload step (workload.py).
"""
import json
import shutil
from dataclasses import asdict
from pathlib import Path
from urllib.parse import urlparse

from .workload import POINT


def graph_order(triple):
    """By subject, the subject's rdf:type first (as fedshop-discovery's graph files)."""
    s, p, o = triple
    return (s, p != "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>", p, o)


def write_data(out, point):
    """point: dict with name, series, template, params, sizes, base_url, first_port, pods_data, expected_answers."""
    benchmark = Path(out) / "benchmark"
    data_dir = benchmark / "data" / "discoverable" / "shops"
    data_dir.mkdir(parents=True, exist_ok=True)
    for old in data_dir.glob("*.nt"):
        old.unlink()
    # A workload of earlier data would not belong to this data
    shutil.rmtree(benchmark / "workload", ignore_errors=True)
    (benchmark / "micro.json").unlink(missing_ok=True)

    host = urlparse(point["base_url"]).hostname
    publishers = {}
    port = point["first_port"]
    for data in point["pods_data"]:
        lines = sorted(set(data.triples), key=graph_order)
        (data_dir / f"{data.name}.nt").write_text("".join(f"{s} {p} {o} .\n" for s, p, o in lines))
        publishers[data.name] = {
            "kind": "vendor", "known": False, "service": data.service, "layout": "documents",
            "offers": point["sizes"].subjects,
            "storage": data.storage, "file": f"discoverable/shops/{data.name}.nt", "triples": len(lines),
        }
        # As fedshop-discovery: a pod without an endpoint has no port and is not served by Virtuoso or the proxy
        if data.service:
            publishers[data.name].update({"port": port, "endpoint": f"http://{host}:{port}/{data.name}/sparql"})
            port += 1
    (benchmark / "publishers.json").write_text(json.dumps(publishers, indent=2))
    (benchmark / "placements.nq").write_text("")
    spec = {
        "name": point["name"],
        "series": point["series"],
        "template": point["template"],
        "params": point["params"],
        "sizes": asdict(point["sizes"]),
        "baseUrl": point["base_url"],
        "firstPort": point["first_port"],
        "expectedAnswers": point["expected_answers"],
        "command": point.get("command"),
        "constants": point.get("constants") or {},
        "seeded": point.get("seeded"),
        "links": point.get("links") or [],
        "pods": [{"pod": d.name, "irrelevantAdded": d.noise, "extraSubjects": d.extra_subjects}
                 for d in point["pods_data"]],
    }
    (benchmark / POINT).write_text(json.dumps(spec, indent=2))
    return spec
