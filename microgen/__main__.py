"""Generate micro-benchmark points (EVALUATION-PLAN.md, part B), in two steps as the jbr experiment runs them:

  python -m microgen data b2 --series join --sigma 0.01 --out DIR    # the pods (DIR/benchmark/...)
  python -m microgen data b3 --hop-share 0.25 --out DIR
  python -m microgen workload --out DIR                               # the query over them, and its answer

or both at once:

  python -m microgen b2 --series join --sigma 0.01 --out DIR
  python -m microgen b3 --hop-share 0.25 --out DIR
  python -m microgen suite --out DIR                                  # every point of the plan, DIR/<point>/
Series of b2: join, constant, mixed (the join series' star with an object-object join attached).
Sizes: --pods, --subjects, --per-document, --coverage, --relevant-share, ...; defaults in model.Sizes.
"""
import argparse
import sys
import time
from dataclasses import fields
from pathlib import Path

from . import build, model, workload, write

SIGMAS = [1, 0.1, 0.01, 0.001]
HOP_SHARES = [0, 0.25, 0.5, 0.75, 1]
B3_SIGMA = 0.1


def point(sizes, series, base_url, first_port, sigma=None, hop_share=None):
    """One point's pods, in memory: the relevant triples of the series and the irrelevant ones (B0)."""
    if series in ("constant", "join", "mixed"):
        pods = model.mixed(sizes, sigma) if series == "mixed" else model.b2(sizes, series, sigma)
        template = series
        name = f"b2-{series}-{sigma:g}"
        params = {"sigma": sigma}
    else:
        pods = model.b3(sizes, hop_share, sigma)
        template = "hop"
        name = f"b3-h{hop_share:g}"
        params = {"hopShare": hop_share, "sigma": sigma}
    m, k = sizes.counts(sigma)
    data = build.relevant_triples(sizes, base_url, pods, series)
    # The constant series keeps its pods at every σ: sized as σ = 1 (m "target" triples instead of k)
    build.add_noise(sizes, build.TEMPLATES[template], data, series, budget_extra=m - k if series == "constant" else 0)
    return {"name": name, "series": series, "template": template, "params": params, "sizes": sizes,
            "base_url": base_url, "first_port": first_port, "pods_data": data,
            "expected_answers": k * sizes.pods * (sizes.attached_per_value if series == "mixed" else 1)}


def run_data(out, sizes, args, job):
    start = time.time()
    p = point(sizes, base_url=args.base_url, first_port=args.first_port, **job)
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
    else:
        parser.add_argument("--hop-share", type=float, required=True, help="the share h of hops into another pod")
        parser.add_argument("--sigma", type=float, default=B3_SIGMA, help=f"the star's selectivity (default {B3_SIGMA})")


def add_data_args(parser):
    parser.add_argument("--base-url", default="http://fedshop-proxy:3000/", help="where the documents are served")
    parser.add_argument("--first-port", type=int, default=34300,
                        help="the first pod's endpoint port (fedshop-discovery's virtuoso.first_service_port)")
    for f in fields(model.Sizes):
        parser.add_argument(f"--{f.name.replace('_', '-')}", type=type(f.default), default=f.default)


def job_of(kind, args):
    if kind == "b2":
        return dict(series=args.series, sigma=args.sigma)
    return dict(series="hop", hop_share=args.hop_share, sigma=args.sigma)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="microgen", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    data = commands.add_parser("data", help="write a point's pods")
    kinds = data.add_subparsers(dest="kind", required=True)
    for kind in ("b2", "b3"):
        p = kinds.add_parser(kind)
        add_point_args(p, kind)
        add_data_args(p)
        p.add_argument("--out", required=True, help="the directory to write benchmark/ in (jbr: $GENERATED)")

    w = commands.add_parser("workload", help="write the query of the point in --out, and its reference answer")
    w.add_argument("--out", required=True, help="the directory the data step wrote benchmark/ in (jbr: $GENERATED)")
    w.add_argument("--template", choices=sorted(build.TEMPLATES), help="another query than the point's own")

    for kind in ("b2", "b3"):
        p = commands.add_parser(kind, help=f"data and workload of one {kind.upper()} point")
        add_point_args(p, kind)
        add_data_args(p)
        p.add_argument("--out", required=True)

    s = commands.add_parser("suite", help="data and workload of every point of the plan, in <out>/<point>/")
    add_data_args(s)
    s.add_argument("--out", required=True)

    args = parser.parse_args(argv)
    sizes = (model.Sizes(**{f.name: getattr(args, f.name) for f in fields(model.Sizes)})
             if args.command != "workload" else None)

    if args.command == "data":
        run_data(Path(args.out), sizes, args, job_of(args.kind, args))
    elif args.command == "workload":
        run_workload(Path(args.out), args.template)
    elif args.command in ("b2", "b3"):
        run_data(Path(args.out), sizes, args, job_of(args.command, args))
        run_workload(Path(args.out))
    else:
        jobs = [dict(series=x, sigma=y) for x in ("join", "constant", "mixed") for y in SIGMAS]
        jobs += [dict(series="hop", hop_share=h, sigma=B3_SIGMA) for h in HOP_SHARES]
        for job in jobs:
            name = point_name(job)
            run_data(Path(args.out) / name, sizes, args, job)
            run_workload(Path(args.out) / name)
    return 0


def point_name(job):
    if job["series"] == "hop":
        return f"b3-h{job['hop_share']:g}"
    return f"b2-{job['series']}-{job['sigma']:g}"


if __name__ == "__main__":
    sys.exit(main())
