"""Generate micro-benchmark points (EVALUATION-PLAN.md, part B), in two steps as the jbr experiment runs them:

  python -m microgen data b2 --series join --sigma 0.01 --out DIR    # the pods (DIR/benchmark/...)
  python -m microgen data b3 --hop-share 0.25 --out DIR
  python -m microgen data b4 --values 100 --sigma 0.1 --out DIR      # B4a, B4c: <C> :w ?e bound into the star
  python -m microgen data b4 --values 100 --sigma 0.1 --seed-documents 10 --out DIR   # B4b: a trickling seed
  python -m microgen data b2 --series join --sigma 0.1 --discovery chain --out DIR    # B5: only pod 0 seeded
  python -m microgen workload --out DIR                               # the query over them, and its answer

or both at once:

  python -m microgen b2 --series join --sigma 0.01 --out DIR
  python -m microgen b3 --hop-share 0.25 --out DIR
  python -m microgen suite --out DIR                                  # the points of B2 and B3, DIR/<point>/
  python -m microgen points [--block b4a]                             # the plan's points and arms, as JSON
Series of b2: join, constant, mixed (the join series' star with an object-object join attached).
Sizes: --pods, --subjects, --per-document, --coverage, --relevant-share, ...; defaults in model.Sizes.
σ > 1 needs --multiplicity (b2, b4; not b3): e.g. data b2 --series join --sigma 8 --multiplicity 2 --coverage 0.25.
"""
import argparse
import json
import sys
import time
from dataclasses import fields
from pathlib import Path

from . import build, model, plan, workload, write

SIGMAS = plan.SIGMAS
HOP_SHARES = plan.HOP_SHARES
B3_SIGMA = plan.B3_SIGMA
B4B_VALUES = plan.B4B_VALUES
DISCOVERABLE = ("join", "mixed", "bound")     # B5: the series whose template has the pattern ?s :p4 ?e
MULTIPLE = ("constant", "join", "mixed", "bound", "trickle")       # the series with multiplicity (σ > 1): model.Sizes.multiplicity


def point(sizes, series, base_url, first_port, sigma=None, hop_share=None, values=None, seed_documents=None,
          seed_pods=1, seed_per_document=1, discovery=None):
    """One point's pods, in memory: the relevant triples of the series and the irrelevant ones (B0).

    series: constant, join, mixed (B2), hop (B3), bound (B4a, B4c: `values` bound by C), trickle (B4b: `values`
    from seed pods without an endpoint, in `seed_documents` documents). discovery (B5): links between the pods,
    in one of model.SHAPES; only pod 0 is then seeded."""
    m, k = sizes.counts(sigma)
    r = sizes.multiplicity
    if r > 1 and series not in MULTIPLE:
        raise ValueError(f"multiplicity is for the series {', '.join(MULTIPLE)}, not {series}")
    suffix = f"-r{r}" if r > 1 else ""
    constants = {}
    bound = None
    if series in ("constant", "join", "mixed"):
        pods = model.mixed(sizes, sigma) if series == "mixed" else model.b2(sizes, series, sigma)
        template = series
        name = f"b2-{series}-{sigma:g}{suffix}"
        params = {"sigma": sigma}
        # A subject with all of the star has r values of each of :p1-:p3 (and of :p4 in the join series, one pool
        # value in mixed, whose attached subjects multiply the rows): r^4 solutions in join, r^3 in constant and mixed
        solutions = {"join": r ** 4, "constant": r ** 3, "mixed": r ** 3 * sizes.attached_per_value}[series]
        expected = k * sizes.pods * solutions
    elif series == "hop":
        pods = model.b3(sizes, hop_share, sigma)
        template = "hop"
        name = f"b3-h{hop_share:g}"
        params = {"hopShare": hop_share, "sigma": sigma}
        expected = k * sizes.pods
    elif series in ("bound", "trickle"):
        if not values or values < 1:
            raise ValueError(f"the {series} series needs --values of at least 1")
        pods, solutions, others = model.pooled(sizes, sigma)
        bound, hits = model.bound_values(sizes, solutions, others, values, sigma)
        template = series
        params = {"sigma": sigma, "values": values, "hits": hits}
        # Every hit has one :p4 triple and r values of :p1-:p3
        expected = hits * r ** 3
        if series == "bound":
            name = f"b4-n{values}-s{sigma:g}{suffix}"
            constants = {"C": build.constant_iri(base_url, pods[0].name)}
        else:
            if not seed_documents:
                raise ValueError("the trickle series needs --seed-documents")
            pods += model.seeders(sizes, bound, seed_documents, seed_pods, seed_per_document, len(pods))
            name = f"b4-trickle-d{seed_documents}-n{values}-s{sigma:g}{suffix}"
            params.update({"seedDocuments": seed_documents, "seedPods": seed_pods,
                           "seedPerDocument": seed_per_document})
    else:
        raise ValueError(f"unknown series {series}")
    if r > 1:
        params["multiplicity"] = r
    seeded = None
    edges = []
    if discovery:
        if series not in DISCOVERABLE:
            raise ValueError(f"discovery needs a series with ?s :p4 ?e ({', '.join(DISCOVERABLE)}), not {series}")
        edges = model.links(sizes.pods, discovery)
        for a, b in edges:
            pods[a].links.append(b)
        name += f"-{discovery}-p{sizes.pods}"
        params.update({"discovery": discovery, "pods": sizes.pods})
        seeded = [pods[0].name]
    query = build.TEMPLATES[template].bind(constants)
    data = build.relevant_triples(sizes, base_url, pods, series)
    # The constant series keeps its pods at every σ: sized as σ = 1 (m * r "target" triples instead of k)
    build.add_noise(sizes, query, data, series, budget_extra=m * r - k if series == "constant" else 0)
    if series == "bound":
        build.add_constant_subject(data[0], constants["C"], bound)
    return {"name": name, "series": series, "template": template, "params": params, "sizes": sizes,
            "base_url": base_url, "first_port": first_port, "pods_data": data, "expected_answers": expected,
            "constants": constants, "seeded": seeded, "links": edges}


def run_data(out, sizes, args, job, command=None):
    start = time.time()
    p = point(sizes, base_url=args.base_url, first_port=args.first_port, **job)
    p["command"] = command
    write.write_data(out, p)
    triples = sum(len(d.triples) for d in p["pods_data"])
    print(f"{p['name']} data: {triples} triples in {len(p['pods_data'])} pods -> {out} ({time.time() - start:.1f} s)",
          file=sys.stderr)
    return p["name"]


def run_workload(out, template=None):
    start = time.time()
    c = workload.generate(out, template)
    print(f"{c['name']} workload ({c['template']}): {c['answers']} answers, {c['triples']} triples "
          f"({c['relevantShare'] * 100:.1f}% relevant), {c['documents']} documents, matches per pattern "
          f"{c['matchesPerPattern']} -> {out} ({time.time() - start:.1f} s)", file=sys.stderr)
    return c


def add_point_args(parser, kind):
    if kind == "b2":
        parser.add_argument("--series", choices=["constant", "join", "mixed"], required=True)
        parser.add_argument("--sigma", type=float, required=True, help="star solutions / matches of one star pattern")
    elif kind == "b3":
        parser.add_argument("--hop-share", type=float, required=True, help="the share h of hops into another pod")
        parser.add_argument("--sigma", type=float, default=B3_SIGMA, help=f"the star's selectivity (default {B3_SIGMA})")
    else:
        parser.add_argument("--values", type=int, required=True, help="n: the values the seed binds")
        parser.add_argument("--sigma", type=float, required=True, help="the star's selectivity")
        parser.add_argument("--seed-documents", type=int,
                            help="B4b: a trickling seed (?x :c \"target\") in this many documents of pods without "
                                 "an endpoint; without it the seed is one subject C (B4a, B4c)")
        parser.add_argument("--seed-pods", type=int, default=1, help="B4b: the pods without an endpoint (default 1)")
        parser.add_argument("--seed-per-document", type=int, default=1,
                            help="B4b: seed-side subjects per document at least (default 1)")
    if kind in ("b2", "b4"):
        parser.add_argument("--discovery", choices=model.SHAPES,
                            help="B5: links between the pods in this shape, and only pod 0 seeded")


def add_data_args(parser):
    parser.add_argument("--base-url", default="http://fedshop-proxy:3000/", help="where the documents are served")
    parser.add_argument("--first-port", type=int, default=34300,
                        help="the first pod's endpoint port (fedshop-discovery's virtuoso.first_service_port)")
    for f in fields(model.Sizes):
        parser.add_argument(f"--{f.name.replace('_', '-')}", type=type(f.default), default=f.default)


def job_of(kind, args):
    if kind == "b2":
        return dict(series=args.series, sigma=args.sigma, discovery=args.discovery)
    if kind == "b3":
        return dict(series="hop", hop_share=args.hop_share, sigma=args.sigma)
    if args.seed_documents is not None:
        return dict(series="trickle", sigma=args.sigma, values=args.values, seed_documents=args.seed_documents,
                    seed_pods=args.seed_pods, seed_per_document=args.seed_per_document, discovery=args.discovery)
    return dict(series="bound", sigma=args.sigma, values=args.values, discovery=args.discovery)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="microgen", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    data = commands.add_parser("data", help="write a point's pods")
    kinds = data.add_subparsers(dest="kind", required=True)
    for kind in ("b2", "b3", "b4"):
        p = kinds.add_parser(kind)
        add_point_args(p, kind)
        add_data_args(p)
        p.add_argument("--out", required=True, help="the directory to write benchmark/ in (jbr: $GENERATED)")

    w = commands.add_parser("workload", help="write the query of the point in --out, and its reference answer")
    w.add_argument("--out", required=True, help="the directory the data step wrote benchmark/ in (jbr: $GENERATED)")
    w.add_argument("--template", choices=sorted(build.TEMPLATES), help="another query than the point's own")

    for kind in ("b2", "b3", "b4"):
        p = commands.add_parser(kind, help=f"data and workload of one {kind.upper()} point")
        add_point_args(p, kind)
        add_data_args(p)
        p.add_argument("--out", required=True)

    s = commands.add_parser("suite", help="data and workload of the plan's points, in <out>/<label>/")
    s.add_argument("--block", action="append", choices=plan.BLOCKS,
                   help="only this block's points (may be repeated; default b2 and b3)")
    s.add_argument("--out", required=True)

    ps = commands.add_parser("points", help="the plan's points (label, block, data arguments, arms) as JSON")
    ps.add_argument("--block", action="append", choices=plan.BLOCKS, help="only this block's points (may be repeated)")

    args = parser.parse_args(argv)
    if args.command == "points":
        print(json.dumps(plan.points(args.block), indent=1))
        return 0
    if args.command == "suite":
        for entry in plan.points(args.block or ["b2", "b3"]):
            out = Path(args.out) / entry["label"]
            main(["data", *entry["args"], "--out", str(out)])
            run_workload(out)
        return 0
    sizes = (model.Sizes(**{f.name: getattr(args, f.name) for f in fields(model.Sizes)})
             if args.command != "workload" else None)

    if args.command == "data":
        run_data(Path(args.out), sizes, args, job_of(args.kind, args), command=strip_out(argv))
    elif args.command == "workload":
        run_workload(Path(args.out), args.template)
    else:
        run_data(Path(args.out), sizes, args, job_of(args.command, args), command=strip_out(argv))
        run_workload(Path(args.out))
    return 0


def strip_out(argv):
    """The point's arguments, without the command and --out: what plan.points() gives as a point's args."""
    argv = list(sys.argv[1:] if argv is None else argv)
    out = []
    i = 1 if argv and argv[0] == "data" else 0
    while i < len(argv):
        if argv[i] == "--out":
            i += 2
            continue
        if argv[i].startswith("--out="):
            i += 1
            continue
        out.append(argv[i])
        i += 1
    return out


if __name__ == "__main__":
    sys.exit(main())
