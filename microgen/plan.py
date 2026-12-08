"""Every point of part B of EVALUATION-PLAN.md, with the arms that run it.

A point is {"label", "block", "args", "arms", "settings"}:
- args: the arguments of `python -m microgen data` (without --out), which the jbr experiment's
  dataGenerationCommand runs;
- arms: the jbr experiment's `alg` values (its combinations) that the block compares;
- settings: experiment settings the point needs besides the defaults (B5 logs every proxied request, for when
  each pod was found and when its composite went out).

The points are in the plan's order of work: B2 (join, constant, mixed), B3, B4a, B4c, B4b, B5.
Added 2026-12-08: B4c at σ = 0.1 now has the same n as at σ = 1 (250, 500, 50,000 added), and B2 constant and
mixed at σ = 2, 4, 8 as the join series.
Added 2026-12-07: B2 join at σ = 2, 4, 8; B4c at n = 10,000 and an n series at σ = 0.1; B4b replaced by n = 500 at
σ = 0.1, 1, 2, 4 over D = 1-2000 documents.
"""

SIGMAS = [1, 0.1, 0.01, 0.001]
# σ > 1 (2026-12-07): the join series with r = 2 values per star predicate, at coverage 0.25 so that one pattern
# matches m * r = 5,000 triples per pod, as at σ <= 1 (model.py). k = σ * m / r^3 = 625, 1,250, 2,500 per pod.
MULTIPLICITY = 2
B2_HIGH_SIGMAS = [2, 4, 8]
B2_HIGH_COVERAGE = 0.25
HOP_SHARES = [0, 0.25, 0.5, 0.75, 1]
B3_SIGMA = 0.1
B4A_VALUES = [1, 10, 100, 500]
B4A_SIGMAS = [1, 0.1, 0.01]
# B4b (2026-12-07, was n = 100 at σ = 0.1 over D = 1-1000): n = 500 values (no more than the 500 known values of
# the threshold rule, one batch) over D documents, the star from selective to larger than its input (σ = 2, 4 with
# r = 2 at the default coverage: :p4 keeps one pool value per triple, n * σ rows).
B4B_DOCUMENTS = [1, 10, 50, 100, 500, 2000]
B4B_VALUES = 500
B4B_SIGMAS = [0.1, 1, 2, 4]
# B4c: n around the threshold at σ = 1 (n = 10,000 added 2026-12-07, where binding and the whole star cross), and
# (2026-12-07) at σ = 0.1, where the whole star is small: with B4a's σ = 0.1 points (n <= 500) one n series per σ.
B4C_VALUES = [250, 500, 1000, 2000, 5000, 10000, 20000, 50000]
B4C_SIGMA = 1
B4C_LOW_VALUES = [250, 500, 1000, 2000, 5000, 10000, 20000, 50000]
B4C_LOW_SIGMA = 0.1
B5_SHAPES = ["fan-out", "chain", "tree"]
B5_PODS = [5, 10, 20]
B5_SIGMAS = [1, 0.1, 0.01]
B5_VALUES = [10, 500]

PATTERN_ONLY = "derived-pattern-only"
DERIVED = "derived"
EXTENDED = "derived-extended"
BOUND = "derived-bound"
BIND_TRICKLING = "derived-bound-bind-trickling"
NO_THRESHOLD = "derived-bound-no-threshold"

ARMS = {
    "b2": [PATTERN_ONLY, DERIVED],
    "b3": [PATTERN_ONLY, DERIVED, EXTENDED],
    "b4a": [PATTERN_ONLY, DERIVED, BOUND],
    "b4b": [DERIVED, BOUND, BIND_TRICKLING],
    "b4c": [DERIVED, BOUND, NO_THRESHOLD],
    "b5": [PATTERN_ONLY, DERIVED],
}
BLOCKS = list(ARMS)


def g(x):
    return f"{x:g}"


def multiplicity(sigma):
    """The data arguments for σ > 1: r values per star predicate (model.py), none at σ <= 1."""
    return ["--multiplicity", MULTIPLICITY] if sigma > 1 else []


def points(blocks=None):
    """The plan's points, in its order of work; only those of `blocks` if given."""
    out = []

    def add(block, label, args, arms=None, settings=None):
        if blocks and block not in blocks:
            return
        out.append({"label": label, "block": block, "args": [str(a) for a in args],
                    "arms": arms or ARMS[block], "settings": settings or {}})

    for series in ("join", "constant", "mixed"):
        for sigma in SIGMAS:
            add("b2", f"b2-{series}-{g(sigma)}", ["b2", "--series", series, "--sigma", g(sigma)])
        for sigma in B2_HIGH_SIGMAS:
            add("b2", f"b2-{series}-{g(sigma)}", ["b2", "--series", series, "--sigma", g(sigma), *multiplicity(sigma),
                                                  "--coverage", g(B2_HIGH_COVERAGE)])
    for h in HOP_SHARES:
        add("b3", f"b3-h{g(h)}", ["b3", "--hop-share", g(h), "--sigma", g(B3_SIGMA)])
    for sigma in B4A_SIGMAS:
        for n in B4A_VALUES:
            add("b4a", f"b4a-n{n}-s{g(sigma)}", ["b4", "--values", n, "--sigma", g(sigma)])
    for n in B4C_VALUES:
        add("b4c", f"b4c-n{n}", ["b4", "--values", n, "--sigma", g(B4C_SIGMA)])
    for n in B4C_LOW_VALUES:
        add("b4c", f"b4c-n{n}-s{g(B4C_LOW_SIGMA)}", ["b4", "--values", n, "--sigma", g(B4C_LOW_SIGMA)])
    for sigma in B4B_SIGMAS:
        for d in B4B_DOCUMENTS:
            add("b4b", f"b4b-d{d}-s{g(sigma)}", ["b4", "--values", B4B_VALUES, "--sigma", g(sigma),
                                                 *multiplicity(sigma), "--seed-documents", d])
    for shape in B5_SHAPES:
        for pods in B5_PODS:
            common = ["--discovery", shape, "--pods", pods]
            prefix = f"b5-{shape}-p{pods}"
            settings = {"proxyRequestLog": True}
            for series in ("join", "mixed"):
                for sigma in B5_SIGMAS:
                    add("b5", f"{prefix}-{series}-{g(sigma)}",
                        ["b2", "--series", series, "--sigma", g(sigma), *common], settings=settings)
            for sigma in B5_SIGMAS:
                for n in B5_VALUES:
                    add("b5", f"{prefix}-bound-n{n}-{g(sigma)}", ["b4", "--values", n, "--sigma", g(sigma), *common],
                        arms=ARMS["b5"] + [BOUND], settings=settings)
    return out
