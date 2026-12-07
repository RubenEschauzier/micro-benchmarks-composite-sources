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
(`--out` is jbr's `$GENERATED`; `benchmark/` is written in it). The jbr experiment runs them in the image the
`Dockerfile` here builds, so rebuild it after changing `microgen`: `docker build -t rubeneschauzier/microgen:dev .`

```bash
python3 -m microgen data b2 --series join --sigma 0.01 --out "$GENERATED"     # the pods
python3 -m microgen data b3 --hop-share 0.25 --out "$GENERATED"
python3 -m microgen data b4 --values 100 --sigma 0.1 --out "$GENERATED"                        # B4a, B4c
python3 -m microgen data b4 --values 100 --sigma 0.1 --seed-documents 10 --out "$GENERATED"    # B4b
python3 -m microgen data b2 --series join --sigma 0.1 --discovery chain --pods 5 --out "$GENERATED"   # B5
python3 -m microgen workload --out "$GENERATED"                                # the query over them
```

or both at once, for local use:

```bash
python3 -m microgen b2 --series join --sigma 0.01 --out points/b2-join-0.01
python3 -m microgen b3 --hop-share 0.25 --out points/b3-h0.25
python3 -m microgen suite --out points          # B2 join, constant and mixed x 4 sigmas, B3 x 5 shares (--block for others)
python3 -m microgen points --block b4a          # the plan's points and the arms that run them, as JSON
python3 -m unittest discover tests              # the invariants below
```

**The plan's points** are in `microgen/plan.py`: 177 points (B2 15, B3 5, B4a 12, B4c 13, B4b 24, B5 108), each with
its data arguments, the arms (the jbr experiment's `alg` values) that its block compares, and settings it needs.
The jbr experiment's driver (`npm run points`) runs them from there.

**The data step** writes the pods, `publishers.json`, `placements.nq` and `micro-point.json`: which point it is and
what its construction promises (the answers, the irrelevant triples and extra subjects per pod). It removes the
workload of earlier data in the same directory.

**The workload step** reads `micro-point.json` and the pods' graph files back, evaluates the query over those
triples (a small BGP evaluator) and writes `workload/q01/instance_0/`: the query (`plain.sparql`;
`injected.sparql` is the same), the reference answer (`plain-results.csv`, `results.csv`), and `seeds.txt` (every
pod's storage root: every pod is seeded and has an endpoint, nothing is discovered). It fails when the files give
another number of answers than the data step promises. In B5 only pod 0 is in `seeds.txt`; the engine also starts
at the documents of the query's own IRIs (B4's C). Its `micro.json` is the characterisation, measured on the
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
* **σ > 1 needs multiplicity** (`--multiplicity r`, join series and B4; added 2026-12-07). With one value per
  predicate a subject gives one solution, so the star never has more solutions than one pattern has matches. With r
  values per star predicate a subject with all of them gives r³ solutions per `:p4` triple (r⁴ in the join series,
  whose `:p4` has r values too), so k = σ·m/r³. B4's `:p4` keeps one pool value per triple, so a bound value still
  hits one subject, which gives r³ rows: n values hit n·σ/r³ subjects and give n·σ rows. At r = 1 the data is that
  of before, byte for byte (only `micro.json` lists `multiplicity` among the sizes). The plan's σ > 1 points use
  r = 2; B2's run at coverage 0.25, so one pattern matches m·r = 5,000 triples per pod, as at σ ≤ 1.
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
* **B4's star has distinct values.** It is the join series' star at the same σ, but `:p4`'s objects are a
  permutation of a pool of m × P values (50,000 by default): every value is on exactly one `:p4` triple, so a bound
  value hits at most one star solution and the answers are exact. (The mixed series draws its values with
  repeats.) Of C's n values, exactly `max(1, round(n × σ))` are values of star solutions and the rest values of
  other `:p4` triples: they match `?s :p4 ?e` but give no solution. The plan leaves the hit share out on purpose;
  this fixes it at σ, with at least one answer so that every point has a first answer (n = 1 and n = 10 at
  σ = 0.01 have one hit).
* **C** is `<base>vendor0/seed#C`, in a document of its own in pod 0 (a pod with an endpoint). Its n `:w`
  triples are added after the irrelevant triples, which are sized for the star alone: the pods are then the same at
  every n but for C's document, and pod 0's relevant share rises with n (18% over all pods at n = 50,000). The
  query names C, so the engine starts at C's document as well as at the storage roots.
* **B4b's seed side** lies in pods without an endpoint (`seeder<i>`, `service: false`: no port, no Virtuoso
  service, no `void:sparqlEndpoint` in `.meta`), whose storage roots are seeded. Seed value t's subject
  (`:c "target"`, `:w` its value) is in document t mod D; each document has at least `--seed-per-document`
  subjects (default 1), filled with subjects of another `:c` value. With the plan's n = 100 (below the 500 known
  values at which the threshold rule requests whole, so only the trickling rule acts), D = 1, 10, 100 hold the 100
  seed subjects only, and at D = 1000, 900 documents hold one filler each: traversal must still fetch them before
  the seed is complete. The star is B4's at σ = 0.1 (10 answers).
* **B5's links** go through `?s :p4 ?e`: a linking pod holds, per pod it links to, a subject `<pod>d0#k<t>` with
  only `:p4 <target pod>d0#s0`, in its first star document. That subject has no other star predicate, so it is no
  answer; the link IRI matches no `:w` value either, so the mixed and bound answers stay those of the seeded point
  (the tests check this). `?s :p4 ?e` matches P − 1 more triples. Shapes: fan-out (0 → every pod), chain
  (i → i + 1), tree (i → 2i + 1, 2i + 2). `micro.json` gives each pod's depth.
* **IRIs:** pods are named and typed as FedShop's shops (`vendor<i>`, kind `vendor`), so fedshop-discovery's later
  steps handle them unchanged. Star subjects are `<base><pod>/d<doc>#s<i>`, hop subjects `<base><pod>/h<doc>#h<j>`,
  extra (never touched) subjects `<doc>#u<j>`. The vocabulary is under `http://micro.invalid/`, which never
  resolves.

### Running

The points run in `jbr-experiment-fedshop-discovery-micro` (next to this directory), with the arms as combinations;
its driver runs every point of `plan.py`. Calibrated on 2026-12-01 (B1): pattern-only takes about 12 s at B2's
middle point.

Generation at the largest points: B4c n = 50,000 takes 22 s and 0.7 GB; B5 mixed at P = 20 (3.3M triples, 350 MB)
55 s and 1.5 GB; B2 join σ = 8 (400,000 answers) 16 s and 0.85 GB; B4b at σ = 2, 4 (r = 2: 2.35M triples, as
`:p1`–`:p3` have twice the triples and B0 sizes the rest from them) 30 s and 1.0 GB.
