## Microbenchmarks to test composite resource delegation failure modes and advantages

We will test 4 axes:
- How the varying the size of queried sources and thus the delegated join changes performance characteristics
- Selectivity of the delegated join and how it changes performance
- Spread of data queried (depth / breadth) how many links to traverse untill all query relevant data is found
- How delegation is done: Either star-first or chain-first, where we can have a star - chain query where either
the chain is very selective (of size 3) or one where the star is selective and chain of size 2 attached is not


We want to showcase where delegating composite resources helps and where it doesn't.

For you claude: Please investigate the querying-derived-resources directory. Also check out the /papers or /project/papers
with the correct paper (federated..) to see the draft so far.

Few open questions:
1. Should we use SolidBench.js or the Fedshop-discovery
2. How to create data so it is a quantifiable micro benchmark
3. Should we test speedup of pattern-only vs composite or use composite-only vs default (with adaptive join). We want to isolate
   the impact of delegating sub-queries, pattern queries seems not as interesting.
## Part B: the synthetic generator (`microgen/`)

The plan is [EVALUATION-PLAN.md](EVALUATION-PLAN.md), part B. `microgen` writes one point (one dataset with one
query) at the level of fedshop-discovery's `publish` step: `benchmark/data/discoverable/shops/<pod>.nt`,
`publishers.json` and an empty `placements.nq`. fedshop-discovery's own `fragment`, `load-scripts` and
`serving-plan` steps then write the documents (with each storage root's `.meta`: `pim:Storage` and
`void:sparqlEndpoint`), the Virtuoso loads and the serving plan, so the micro-benchmarks are served exactly as the
FedShop runs. Only Python's standard library is used.

It runs in two steps, as the jbr experiment's `dataGenerationCommand` and `workloadGenerationCommand` run them
(`--out` is jbr's `$GENERATED`; `benchmark/` is written in it):

```bash
python3 -m microgen data b2 --series join --sigma 0.01 --out "$GENERATED"     # the pods
python3 -m microgen data b3 --hop-share 0.25 --out "$GENERATED"
python3 -m microgen workload --out "$GENERATED"                                # the query over them
```

or both at once, for local use:

```bash
python3 -m microgen b2 --series join --sigma 0.01 --out points/b2-join-0.01
python3 -m microgen b3 --hop-share 0.25 --out points/b3-h0.25
python3 -m microgen suite --out points          # all 17 points: B2 join, constant and mixed x 4 sigmas, B3 x 5 shares
python3 -m unittest discover tests              # the invariants below
```

**The data step** writes the pods, `publishers.json`, `placements.nq` and `micro-point.json`: which point it is and
what its construction promises (the answers, the irrelevant triples and extra subjects per pod). It removes the
workload of earlier data in the same directory.

**The workload step** reads `micro-point.json` and the pods' graph files back, evaluates the query over those
triples (a small BGP evaluator) and writes `workload/q01/instance_0/`: the query (`plain.sparql`;
`injected.sparql` is the same), the reference answer (`plain-results.csv`, `results.csv`), and `seeds.txt` (every
pod's storage root: every pod is seeded and has an endpoint, nothing is discovered). It fails when the files give
another number of answers than the data step promises. Its `micro.json` is the characterisation, measured on the
files: matches per pattern, answers, triples, relevant share and documents, per pod and in all, and for B3 the
share of the answers whose hop leaves its pod. `--template` runs another query on the same data.

The reference answer and the relevant share are computed from the files that are served, so they check the
construction rather than repeat it. No triple is written twice: a repeat would vanish from the graph file and make
the counts inexact.

Sizes (defaults, to calibrate): 10 pods of 10,000 star subjects, 50 subjects per document, each star predicate on
50% of the subjects. A point then has about 1.33M triples (138 MB); the data step takes about 6 s and the workload step 8 s, each
under 0.6 GB.
Every size is an option (`--pods`, `--subjects`, `--per-document`, `--coverage`, `--relevant-share`, ...).

### Decisions beyond the plan

* **σ = star solutions ÷ matches of one star pattern.** Every star pattern matches as many triples (coverage ×
  subjects per pod), and σ is the share of them that is in a solution. At σ = 1 the star has as many solutions as
  one pattern has matches: delegating it hardly reduces what is transferred and only saves a cheap join. At
  σ = 0.001 one match in a thousand is in a solution. (The plan's "÷ star subjects" cannot reach 1: with each star
  predicate on 50% of the subjects, at most half of them have all of them.)
* **The constant is a literal** (`?s :c "target"`), not an IRI: traversal follows the IRIs in triples that match a
  pattern, and would fetch an IRI constant. Every other subject has another `:c` value (1,000 of them).
* **The constant series has the same pods at every σ.** B0 sizes the irrelevant triples from the relevant ones,
  and here the `?s :c "target"` triples are relevant and as many as the answers. Applied per point, the rule would
  shrink a pod from 133,333 triples at σ = 1 (20,000 relevant) to 100,033 at σ = 0.001 (15,005 relevant), and the
  arms would fetch and parse less at small σ for a reason other than selectivity. So the irrelevant triples are
  sized for σ = 1 at every σ: the pods have the same documents and triples, and only which subjects have `"target"`
  instead of another `:c` value changes. The relevant share is then 15% at σ = 1 and 11.3% at σ = 0.001, inside
  B0's measured range (11.3–16.6%). The join series needs no such rule: every pattern matches as many triples at
  every σ.
* **The mixed series has the join series' star.** The same subjects have the same predicates at the same σ; only
  `:p4`'s objects are values from a shared pool (`"v<j>"`, by default as many as one star pattern's matches in all
  pods), and each value has exactly one attached subject `?y :w "v<j>"` (`--attached-per-value`), in pod j mod P, so
  most answers join across pods. Answers: those of the join series (times `--attached-per-value`). The attached
  subjects add relevant triples, so a mixed point is a quarter larger than a join point (1.67M triples by default).
* **B3's star** is the join series' with `:p1`, `:p2`, `:ref` at σ = 0.1; every `:ref` leads to its own hop
  subject (with `:q`). Exactly the share h of the answering rows, and of the other refs, cross pods.
* **IRIs:** pods are named and typed as FedShop's shops (`vendor<i>`, kind `vendor`), so fedshop-discovery's later
  steps handle them unchanged. Star subjects are `<base><pod>/d<doc>#s<i>`, hop subjects `<base><pod>/h<doc>#h<j>`,
  extra (never touched) subjects `<doc>#u<j>`. The vocabulary is under `http://micro.invalid/`, which never
  resolves.

### Not done yet

* **Running a point** with the jbr experiment (`@rubeneschauzier/jbr-experiment-fedshop-discovery`), which needs
  two options there: `dataGenerationCommand` (instead of `catalog`, `members` and `publish`) and
  `workloadGenerationCommand` (instead of `build-workload`, with a wait for Virtuoso's load), and a query's
  `seeds.txt` added to its sources. Then a jbr experiment for part B (the arms as combinations) and a driver that
  runs every point.
* **Calibration** (B1): sizes such that pattern-only takes 10–60 s at the middle point.
