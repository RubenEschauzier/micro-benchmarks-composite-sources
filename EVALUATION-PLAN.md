# Evaluation plan: FedShop axes and micro-benchmarks

Status: agreed 2026-11-25. Replaces [DESIGN.md](DESIGN.md) and [PLAN.md](PLAN.md) of 2026-11-19. Since then the
engine gained:
* the store drop (claimed triples are dropped from the store after link extraction);
* extended blocks (a star together with the star hanging off it), now sent as the star and the star with its hops;
* bound composites for constant-subject seeds.

The measured gains also came mostly from earlier answers rather than from saved join work. The section
[What changed](#what-changed-from-the-2026-11-19-design) lists which old axes were kept, merged or dropped.

## Configurations

| name | what it is | where it runs |
|---|---|---|
| **traversal only** | link traversal, no delegation | FedShop: the default point and coverage 0 only, as the floor |
| **pattern-only** | traversal + every triple pattern delegated to the pod's endpoint | everywhere: the baseline |
| **derived full** | traversal + composite sources (stars and chains of 2, star-first), whole composites | micro-benchmarks |
| **derived full + extended blocks** | as derived full, with extended blocks | micro-benchmark B3 only |
| **derived full + bound composites** | as derived full, with bound composites (no extended blocks) | micro-benchmarks B4 and B5 |
| **… with a rule off** | derived full + bound composites, binding where a rule would request the block whole: trickling seeds (B4b), or more than 500 known values, in batches of 500 (B4c) | micro-benchmarks B4b and B4c only |
| **derived full + extended blocks + bound composites** | the final configuration | FedShop axes, if the full instance-0 run of 2026-11-25 confirms it; otherwise derived full |

Every configuration is an engine config: since 2026-12-01 `extendBlocks`, `boundComposites` and the rules of bound
composites (`boundCompositeBindTrickling`, `boundCompositeMaxKnownValues`, `boundCompositeBatchSize`) are config
options, and the arms share one engine image and one Dockerfile.

## Part A: FedShop axes

Each axis varies its knob around the **default point** of the instance-0 experiment
(`~/jbr-experiment-fedshop-discovery-instance0` on the VM, `input/discovery-overrides.yaml`):

| setting | default |
|---|---|
| `members.shops`, `members.review_sites` | 20, 20 |
| `members.offers` (per shop), `members.reviews` (per site), `members.reviews_per_reviewer` | 1,000, 5,000, 100 |
| `members.pool` (products sold by shops) | 10,000 |
| `brands.count`, `brands.products` (over all brands), `brands.min_products` | 400, 30,000, 20 |
| `services.brands`, `services.shops`, `services.review_sites` | 1, 1, 1 |
| `known.ratio` | 0.5 |
| queries | instance 0 of the 16 templates |

### A1. Coverage

* **Knob:** the share f of *all discoverable* endpoints: `services.brands = services.shops = services.review_sites = f`,
  with `services.select: data` (a seeded random order per kind, so a larger share keeps every endpoint of a smaller
  one, and 25% is a random quarter of the data, not the largest pods).
* **Values:** f ∈ {0, 0.25, 0.5, 0.75, 1}.
* **The known members** (half the shops and review sites) always keep their endpoint: they are the federation the
  query starts from (`publishing.py`: `service = known or chosen`). So f = 0 is "known federation + traversal", not
  pure traversal. Pure traversal at 0 would need a generator change, which is not planned.
* **Expectation:** at f = 0 the derived configuration is as fast as pattern-only (the overhead, which is the number to
  report); the gain grows with f.
* **Generator work:** none; the shares exist.

### A2. Federation size

* **Knob:** the number of pods, with every pod the same size: scale `members.shops`, `members.review_sites` and
  `brands.count` together.
* **Values:** ×0.5, ×1, ×2, and ×4 only if ×2 stays within the timeouts and memory. Shops 10/20/40/80, brands
  200/400/800/1,600.
* **Scaled along**, so that the data per pod and the links between pods stay the same:
  * `members.pool` and `brands.products`, so shops per product and products per brand stay constant;
  * nothing per pod: `members.offers`, `members.reviews`, `members.reviews_per_reviewer` and `brands.min_products`
    stay at their defaults.
* **What it stresses:** composite requests (one per pod per block), discovery, data volume.
* **Note:** brands are about 95% of the pods, so pod count and shop data grow together. This is the realistic "the
  federation grows" question, as in FedShop's own batches.

### A3. Pod size

* **Knob:** the data per pod, with the number of pods fixed.
* **Values:** ×0.5, ×1, ×2, (×4) of `members.offers`, `members.reviews` and `brands.products` (products per brand).
* **Scaled along:**
  * `members.reviews_per_reviewer`, so the number of reviewer pods (reviews ÷ reviews per reviewer) stays the same;
  * `brands.min_products`, so the spread over brands keeps its shape.
* **Fixed:** the number of shops, review sites and brands; `members.pool`.
* **What it stresses:** rows per composite (q12 already gets 30,000 rows for 1 answer), documents per pod, what the
  store drop saves.

### Running and comparing

* **One jbr experiment per dataset** (a copy of the instance-0 experiment with its own overrides), with the
  configurations as combinations. Combinations share one generated data set (`commonGenerated`), datasets do not.
* **Replications:** 3 measured + 1 warm-up (the default point keeps its 6).
* **Timeouts:** raise the query timeout from 180 s at ×2 and ×4, and watch Virtuoso memory and disk there.
* **Queries are regenerated per dataset.** The constants differ per point, so speedups are compared within a point
  (against pattern-only), per template, with the result counts recorded.
* **Datasets:**
  * A1: 4 new;
  * A2 and A3: 2 new each, plus 1 each at ×4;
  * so 8–10 datasets, the default point shared. About 2–7 hours each at 2 configurations, so 2–3 days of VM time.

## Part B: micro-benchmarks on synthetic data

### B0. Irrelevant data, measured on FedShop

The engine parses and indexes every triple of every fetched document, not only the triples matching a query
pattern. So synthetic data without irrelevant triples would make ingesting unrealistically cheap and the relative
gain too large.

**Measured** with `analyse-derived-resource-data/notes/composite-investigation/scripts/measure_relevant_share.py`, on
the instance-0 data and the documents each run of the bound experiment fetched. A triple is relevant when it matches
at least one pattern of the query.

| query | fetched documents | triples | relevant | share |
|---|---|---|---|---|
| q12 | 5,282 | 202,788 | 23,118 | 11.3% |
| q13 | 4,578 | 203,018 | 23,661 | 12.0% |
| q14 | 3,304 | 161,572 | 27,309 | 16.6% |
| q16 | 3,136 | 166,081 | 27,402 | 16.4% |

Over all 16 templates (static: the documents holding a relevant triple), the median share is 15.3%. Two lookups are
lower (q02 4.1%, q09 2.7%) and two are higher (q08 63%, q10 35%).

Where the irrelevant triples are:

| query | of the irrelevant triples: same subject as a relevant triple | other subjects |
|---|---|---|
| q12 | 59% | 41% |
| q13 | 64% | 36% |
| q14 | 92% | 8% |
| q16 | 97% | 3% |

Almost no fetched document lacks a relevant triple (at most 2 of about 3,000 per run): broad patterns such as
`rdfs:label` and `rdf:type` touch nearly every document.

**Rule for the synthetic data:**
* **15% relevant triples**: the triples the query's patterns match, and that the composite and pattern-only arms
  ask the endpoint for.
* **85% irrelevant**: about three quarters extra properties of the subjects the query touches, and one quarter
  subjects it never touches, both in the documents that hold the relevant triples. No documents with only
  irrelevant data.
* **Irrelevant triples add no links:** their objects are literals, or IRIs in the same document. That keeps them from
  changing what traversal fetches; they only cost parsing, indexing and memory.
* **Their predicates** come from a vocabulary of their own, so they match no query pattern.

The share can be checked once at 5% and 50% on one point of B1, to see how much it moves the result.

### B1. Data and serving

* **Generator:** `microgen` (in this directory) writes the pods at the level of fedshop-discovery's `publish` step;
  fedshop-discovery's own steps write the documents, the Virtuoso loads and the serving plan. It runs as the data
  and workload commands of the jbr experiment (`jbr-experiment-fedshop-discovery-micro`), which serves the points as
  FedShop is served (Solid server, Virtuoso, counting proxy) and runs them with the FedShop runner.
* **The generator also writes** the reference answer of every query, and the characterisation: matches per pattern,
  the composite's rows, the relevant share.
* **Pods:** P pods, each with N star subjects, grouped into documents of a fixed number of subjects (as FedShop's
  product pages). Every pod has an endpoint. Every pod is seeded, except in B5 (discovery), where one is.
* **Sizes:** P = 10 pods of N = 10,000 star subjects, 50 per document (1.33M triples at a B2 join point).
  Calibrated on 2026-12-01: pattern-only takes about 12 s at the middle point (B2 join, σ = 0.01), inside the
  10–60 s aimed at; derived full about 5 s.
* **Replications:** 5 measured + 1 warm-up per cell.

### B2. Selectivity: by a constant, by the join, and with an attached join

Three series over the same selectivities σ (star solutions ÷ matches of one star pattern), σ ∈ {1, 10⁻¹, 10⁻², 10⁻³}.
Arms: pattern-only and derived full.

| series | template | how σ is set | held fixed |
|---|---|---|---|
| **constant** | `?s :c <v> . ?s :p1 ?a . ?s :p2 ?b . ?s :p3 ?d` | `<v>` is a value held by σN subjects | `:p1`–`:p3` on 50% of the subjects each, including all those with `<v>` |
| **join** | `?s :p1 ?a . ?s :p2 ?b . ?s :p3 ?d . ?s :p4 ?e` (no constants) | the overlap of the four predicates: σN subjects have all four, no other subject has all four | each predicate on 50% of the subjects, at every σ |
| **mixed** | the join series' star `. ?y :w ?e` | as the join series (the same star) | `:p4`'s objects from a shared pool; per pool value one subject with `:w`, in a pod of its own choosing; `:w` matches as many triples as one star pattern |

* **Why two series:** with a constant, one pattern returns few rows on its own, so the adaptive join can start from
  it, and pattern-only's local work stays moderate. With join selectivity no single pattern shows it: pattern-only
  fetches, indexes and joins every match of every pattern, at every σ.
* **Join series, construction:** since every pattern's match count is the same at every point, pattern-only does the
  same work (triples, documents, requests) at every σ, and only the composite's result size changes. The difference
  between the arms is then the join alone.
* **Mixed series:** a query a composite covers only in part. `?y :w ?e` joins the star on an object (`?e`), so it is no
  star or chain with it and always goes out as a pattern; the composite answers the star only. Every star solution
  has exactly one answer, so the answers are those of the join series, and the attached part costs both arms the
  same at every σ. The difference to the join series is what partial coverage costs the gain.
* **σ > 1 (join series, added 2026-12-07):** σ ∈ {2, 4, 8}, where the star gives more rows than one pattern has
  matches, so the composite transfers more than one pattern would. A subject then has r = 2 values of each star
  predicate, and each of the k subjects with all four gives r⁴ = 16 solutions: σ = k·r³/m. Coverage is 0.25 at these
  points, so one pattern matches m·r = 5,000 triples per pod, as at σ ≤ 1: pattern-only fetches the same at every σ,
  and the answers are 100,000, 200,000 and 400,000.
* **Expectation:**
  * no gain at σ = 1;
  * a loss above σ = 1, growing with σ: the composite transfers more rows than pattern-only fetches triples;
  * the gain grows as σ shrinks, in first and median answers;
  * clearly larger for the join series than for the constant series at equal σ;
  * for the mixed series, the same direction as the join series but smaller: the attached pattern's transfer and
    join are a floor both arms pay.

### B3. Hop locality

* **Template:** a star plus the hop hanging off its object:
  `?o :p1 ?a . ?o :p2 ?b . ?o :ref ?l . ?l :q ?x`.
* **Knob:** the share h of `?l` that lies in another pod than `?o`.
* **Values:** h ∈ {0, 0.25, 0.5, 0.75, 1}.
* **Arms:** pattern-only, derived full, derived full + extended blocks.
* **What it tests:** the star / star + hop split. A row whose hop leaves the pod falls back to the plain star.
* **Expectation:**
  * extended blocks are never worse than derived full;
  * the gain is largest at h = 0 and gone at h = 1.
  * FedShop sits at h = 0, which is why this could not be seen there.

### B4. Bound composites: the gain, and what the rules prevent

The query of all three: a one-shot seed bound into the join star. `<C> :w ?e` names n values (C is one subject in
one pod, so its values settle at once), and the star `?s :p1 ?a . ?s :p2 ?b . ?s :p3 ?d . ?s :p4 ?e` shares `?e` with
it: with bound composites, every pod's star is asked for those n values instead of whole. Data as the mixed series
(`:p4`'s objects from a shared pool), with `<C>`'s values drawn from the pool.

**B4a. The gain when it binds.**
* **Knobs:** n ∈ {1, 10, 100, 500} (all within one request) × the star's σ ∈ {1, 0.1, 0.01}.
* **Arms:** pattern-only, derived full, derived full + bound composites: binding against whole composites, and both
  against the baseline.
* **Expectation:** binding gains most at σ = 1 with small n (the whole star is large, the bound one small). At low σ
  the whole star is already small and the bound request waits for the seed, so binding may lose; if it does, that is
  a missing rule (binding only where the whole star is not already small).

**B4b. Rule: a trickling seed is requested whole.**
* **Query:** `?x :c "target" . ?x :w ?e .` and the star. The constant is an object, so `?x`, and with it `?e`, is a
  trickling seed: its values keep coming as long as traversal runs. The seed side (the `?x` subjects) lies in
  documents of pods without an endpoint, D documents in all, so its values arrive at the pace of traversal.
* **Knobs (2026-12-07; were n = 100 at σ = 0.1 over D ∈ {1, 10, 100, 1000}):** D ∈ {1, 10, 50, 100, 500, 2000}:
  how spread out, and so how late, the seed values come; × the star's σ ∈ {0.1, 1, 2, 4}, from a whole star smaller
  than its seed side's rows to one larger (σ = 2, 4 with r = 2 values of `:p1`–`:p3`, as in B2; `:p4` keeps one pool
  value per triple). n = 500 values, no more than the threshold, so B4c's rule does not decide; they give n·σ
  answers. At σ = 0.1 the earlier run showed the rule hardly matters: the whole star is small anyway.
* **Arms:** derived full, derived full + bound composites (the rule on: requested whole), and the same with the rule
  off (bound as the values come).
* **Expectation:** with the rule off, requests grow with D (a request per late batch per pod) and traversal is held
  open; with it on, the cost is that of derived full.

**B4c. Rule: more than 500 known values are requested whole.**
* **Query:** as B4a, at σ = 1: the whole star is then largest (5,000 rows per pod), binding's best case, so where
  binding loses here it loses at every σ.
* **Knob:** n, the values `<C> :w ?e` matches and binding sends: n ∈ {250, 500, 1000, 2000, 5000, 10000, 20000,
  50000} (10,000 added 2026-12-07). 250 and 500 are below and at the threshold (every bound arm binds); 50,000 is the
  whole pool, so binding asks for every value and is pure overhead.
* **And at σ = 0.1 (added 2026-12-07):** n ∈ {1000, 2000, 5000, 10000, 20000}, the same arms. With B4a's σ = 0.1
  points (n ≤ 500) this is an n series at a small whole star, next to the σ = 1 series: how the effect of the seed's
  size depends on the size of the whole star.
* **Arms:**
  * derived full (whole, no binding);
  * derived full + bound composites as it is (binds up to 500 known values, whole above). Since the engine fix of
    2026-12-07 this also holds for a pod bound before the seed outgrew 500: the seed's values reach the coordinator
    through the join, so a pod found early was bound with the few values known then and kept binding in batches
    (the first runs: n = 20,000 sent about 42 batches per pod). It now switches to whole after its request underway,
    and the whole answer leaves out the rows of the values already answered;
  * the threshold off, in batches of 500: ⌈n/500⌉ requests per pod, one after the other (binding without the rule,
    as the engine would do it).
* **What it answers:** batches against whole is whether binding n values pays at all: where it starts to lose is
  where the threshold belongs.
* **Expectation:** binding many values does not pay: the bound answer shrinks only as n / 50,000 of the whole one
  while the requests grow with n, and the crossing lies near the threshold.
* **Not measured: all n values in one request.** The batch limit of 500 stays on in every arm. Above a few thousand
  values one request mostly measures the endpoint's limits, not binding: Virtuoso rejects it (SP030, too many
  arguments), and in a smoke run at n = 5,000 one request failed in 1 of 5 executions and took 31.2 s against
  17.3 s for batches of 500, which never failed. 500 is below that limit at every n run so far.

**Left out, on purpose:**
* the share of the bind values that hit a star solution: a miss adds a value to the same request (no extra request)
  and returns nothing, so n and σ already span its effect;
* the number of pods as a binding axis: every value goes to every pod, so the cost grows with n × P, but the axis
  multiplies the data at every point; A2 scales the federation on FedShop, and B5 varies P with discovery;
* retry-then-whole and no-seed-then-whole: one is robustness under failures (needing fault injection), the other
  prevents a hang (a timeout at every point); both are covered by the engine's tests.

### B5. Discovery: pods found from a seed

Every point so far seeds every pod. Here one pod is seeded and the others are found through the query's own links,
so the composites can only go to a pod once it is found (one of its documents, its storage root, `.meta`, then its
endpoint).

* **Queries:** the three shapes of the seeded runs: the B2 join star, the B2 mixed star (with the object join), and
  the B4a bound star.
* **Links:** through the query, the same for every arm. A linking pod holds, per pod it links to, one `:p4` triple
  whose object is a subject in a document of that pod, on a subject that is no answer (the answers stay those of the
  seeded point). `?s :p4 ?e` is a query pattern, so the pattern requests return it, and the engine follows it: links
  come from pattern answers, not from composite answers, and both arms send the pattern requests.
* **Knobs:**
  * the shape of the links: *fan-out* (the seed links to every other pod: 1 hop), *chain* (pod i links to pod i + 1:
    up to P − 1 hops, each pod found only after the previous one) and *tree* (binary: about log₂ P hops);
  * the number of pods P ∈ {5, 10, 20} (each pod of the B1 size, so the data grows with P).
* **Query points:** σ ∈ {1, 0.1, 0.01} for the join and mixed stars; n ∈ {10, 500} × σ ∈ {1, 0.1, 0.01} for the
  bound star. The full σ and n series stay in B2 and B4a (seeded); B5 asks how discovery changes them, which three σ
  show.
* **Arms:** pattern-only and derived full; + derived full + bound composites for the bound star.
* **Measured besides the usual:** per pod, when it was found and when its composite (or bound request) went out.
* **Expectation:** discovery delays every arm equally per pod, but a composite then needs one request where
  pattern-only needs one per pattern, so the gain should hold in fan-out and grow with depth in the chain, where each
  pod's requests stand between the engine and the next pod. First answers come later with depth for every arm.
* **Size:** 12 query points × 3 shapes × 3 pod counts = 108 points, 270 runs of (point, arm); roughly 13 hours of VM
  time at about 7 minutes per point. The full σ and n series instead would be 180 points (about a day).

### Metrics (every part)

| metric | source |
|---|---|
| first, median and last answer, total time, answers, correctness against the reference | runner (jbr, with the generator's reference for the micro-benchmarks) |
| requests and bytes per kind (document, storage root, SPARQL) | counting proxy |
| engine CPU time and peak memory | container stats |
| composite rows, blocks, whole/bound decisions | engine trace (`boundCompositeTrace` in the engine config) |

## Order of work

1. **A1 coverage:** overrides only, on the VM.
2. **A3 pod size, then A2 federation size:** overrides only (×0.5, ×2 first; ×4 last).
3. **The micro generator** (B1), calibrated on the middle point of B2.
4. **B2, join series first, then the constant series, then the mixed series.**
5. **B3 hop locality.**
6. **B4a, then B4c, then B4b** (B4b needs pods without an endpoint, and the rule switches in the engine).
7. **B5 discovery**, after B2 and B4a, whose seeded points it is compared with.

## What changed from the 2026-11-19 design

| old axis | now | why |
|---|---|---|
| S2 join work / gain | kept as B2, in two series | still the cleanest test of how selective a composite must be |
| M2 coverage | kept as A1, on FedShop itself | the generator has the shares; no extraction needed |
| S1 size at fixed documents | merged into A3 | A3 is the realistic version |
| M1 number of storages | merged into A2 | same question |
| S3 latency, depth, breadth | dropped | latency judged the least informative; layouts measure traversal, not composites |
| M4 hops between storages | dropped | measures traversal depth |
| S4 star-first vs chain-first | dropped | with an endpoint, the S4 template now becomes one extended composite |
| M3 star + chain across storages | replaced by B3 | anchors, base dedup and the split now answer its open question |
| "no pattern-only arm" | reversed | pattern-only is the strongest baseline |
| CPU model (composites only save join work) | replaced | they also save indexing and memory (store drop), and mostly bring answers earlier |
| raw-build extraction (`micro instantiate`) | replaced by a direct generator | hop locality and join selectivity need data that varies, not only constants |

### Added 2026-12-07, after the first runs

* B2: σ > 1 (2, 4, 8) in the join series, with multiplicity r = 2 (the generator's `--multiplicity`): the first runs
  stopped at σ = 1, where a composite has no gain; above it a composite should lose.
* B4b: n = 500 at σ ∈ {0.1, 1, 2, 4} over D ∈ {1, 10, 50, 100, 500, 2000}, replacing n = 100 at σ = 0.1: at σ = 0.1
  the whole star was too small for the rule to matter.
* B4c: n = 10,000 at σ = 1, between 5,000 and 20,000 where binding and whole cross, and an n series at σ = 0.1.
  B4a's n ≤ 500 fits in one request, so it showed no effect of n; the B4c series (rule off as one arm) does.
* The bound arm of B4c is rerun on the engine with the switch to whole (above).

Still open from the old design: the `constantCount` tie-break in `ActorDerivedResourceProposeStars.ts` is still
always 1 (operator precedence); fix it before the runs.
