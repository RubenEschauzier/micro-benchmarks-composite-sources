"""The synthetic pods of the micro-benchmarks (EVALUATION-PLAN.md, part B): which subject has which triple.

Every pod holds `subjects` star subjects, grouped into documents of `per_document` subjects (as FedShop's
product pages), with IRIs <base><pod>/d<doc>#s<i>. The series differ in which star predicates a subject has:

- B2 constant: `?s :c "target" . ?s :p1 ?a . ?s :p2 ?b . ?s :p3 ?d`. "target" is the :c value of k subjects;
  :p1-:p3 are each on m subjects, including all k. Every other subject has another :c value.
- B2 join: `?s :p1 ?a . ?s :p2 ?b . ?s :p3 ?d . ?s :p4 ?e`. Each predicate is on m subjects; k subjects have
  all four and no other subject has all four. Every pattern matches m triples at every σ.
- B2 mixed: the join series' star with an object-object join attached to it:
  `?s :p1 ?a . ?s :p2 ?b . ?s :p3 ?d . ?s :p4 ?e . ?y :w ?e`. The star is the join series' at the same σ (the same
  subjects have the same predicates); only :p4's objects differ: values from a shared pool ("v<j>") instead of one
  literal per subject. Attached subjects ?y (`<base><pod>/w<doc>#y<j>`, spread over the pods) have :w with a pool
  value, exactly `attached_per_value` of them per value, so every star solution has exactly that many answers. The
  attached pattern is no star or chain with the star (?e is an object on both sides), so it is never part of a
  composite: a composite helps with the star only.
- B3 hop locality: `?o :p1 ?a . ?o :p2 ?b . ?o :ref ?l . ?l :q ?x`. :p1, :p2 and :ref as the join series
  (k subjects with all three); every :ref leads to its own hop subject, which has :q. A share h of the hop
  subjects lies in another pod than its ?o, the same share among the answering rows and the others.

m = coverage * subjects and k = σ * m: σ is star solutions / matches of one star pattern. At σ = 1 the star has as
many solutions as one pattern has matches (delegating it hardly reduces the transfer, it only saves a cheap join);
at σ = 0.001 one match in a thousand is in a solution.

This module decides membership only; noise.py adds the irrelevant triples and write.py the files.
"""
import random
from dataclasses import dataclass, field

VOCAB = "http://micro.invalid/vocab#"       # .invalid never resolves (RFC 2606): no IRI here is ever fetched
NOISE = "http://micro.invalid/noise#"
RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
TARGET = "target"


@dataclass
class Sizes:
    pods: int = 10
    subjects: int = 10000          # star subjects per pod
    per_document: int = 50         # star subjects per document
    coverage: float = 0.5          # share of the subjects each star predicate is on
    relevant_share: float = 0.15   # B0: share of a pod's triples that match a query pattern
    same_subject_share: float = 0.75   # B0: share of the irrelevant triples on subjects the query touches
    noise_predicates: int = 20     # B0: predicates of the irrelevant triples (their own vocabulary)
    noise_link_share: float = 0.2  # B0: share of the irrelevant triples whose object is an IRI in the same document
    constant_values: int = 1000    # B2 constant: distinct :c values besides "target"
    attached_values: int = 0       # B2 mixed: the pool of :p4 values; 0 is as many as one star pattern's matches in all pods
    attached_per_value: int = 1    # B2 mixed: attached subjects (:w) per pool value
    seed: int = 42

    def counts(self, sigma):
        """m (subjects per star predicate) and k (answering subjects) per pod; both must be whole numbers."""
        m = self.coverage * self.subjects
        k = sigma * m
        for name, value in (("coverage * subjects", m), ("sigma * coverage * subjects", k)):
            if abs(value - round(value)) > 1e-9:
                raise ValueError(f"{name} = {value} is not a whole number: change subjects, coverage or sigma")
        m, k = round(m), round(k)
        if not 0 <= k <= m <= self.subjects:
            raise ValueError(f"need 0 <= k ({k}) <= m ({m}) <= subjects ({self.subjects})")
        return m, k

    def pool(self):
        """B2 mixed: the number of pool values."""
        return self.attached_values or round(self.coverage * self.subjects) * self.pods


@dataclass
class Pod:
    name: str
    index: int
    # subject index -> set of star predicates (local names, e.g. "p1")
    predicates: dict = field(default_factory=dict)
    constant: dict = field(default_factory=dict)       # B2 constant: subject index -> :c value
    refs: dict = field(default_factory=dict)           # B3: subject index -> (pod index, hop index)
    hops: list = field(default_factory=list)           # B3: hop subjects of this pod, by hop index (their :ref source)
    values: dict = field(default_factory=dict)         # B2 mixed: subject index -> pool value of its :p4
    attached: list = field(default_factory=list)       # B2 mixed: the pool value of every attached subject of this pod


def membership(rng, n, m, k, count, exclusive):
    """`count` sets over range(n), each of exactly m members, all containing the same k members. With
    exclusive, no other member is in all of them (it is moved out of one set, for one that has at most
    count - 2 of the others, so every set keeps m members)."""
    core = set(rng.sample(range(n), k))
    rest = [i for i in range(n) if i not in core]
    if m - k > len(rest):
        raise ValueError(f"cannot put {m - k} more subjects in a set from {len(rest)}")
    sets = [core | set(rng.sample(rest, m - k)) for _ in range(count)]
    if not exclusive or m == k:
        return sets
    if count < 2:
        raise ValueError("a single exclusive set must have m == k")
    have = {i: sum(i in s for s in sets) for i in rest}
    violators = [i for i in rest if have[i] == count]
    order = rest[:]
    rng.shuffle(order)
    for v in violators:
        j = rng.randrange(count)
        for w in order:
            if w not in sets[j] and have[w] <= count - 2:
                sets[j].discard(v)
                sets[j].add(w)
                have[v] -= 1
                have[w] += 1
                break
        else:
            raise ValueError("cannot place the star predicates without extra solutions: lower coverage")
    return sets


def pod_names(sizes):
    # Named and typed as FedShop's shops (kind vendor), so fedshop-discovery's later steps handle them unchanged
    return [f"vendor{i}" for i in range(sizes.pods)]


def b2(sizes, series, sigma):
    """The pods of one B2 point."""
    if series not in ("constant", "join"):
        raise ValueError(f"series must be constant or join, not {series}")
    m, k = sizes.counts(sigma)
    pods = []
    for i, name in enumerate(pod_names(sizes)):
        rng = random.Random(f"{sizes.seed}|b2|{series}|{i}")
        pod = Pod(name, i)
        if series == "join":
            sets = membership(rng, sizes.subjects, m, k, 4, exclusive=True)
            names = ["p1", "p2", "p3", "p4"]
        else:
            # Other subjects may have all three star predicates: only "target" makes a solution
            core, sets = b2_constant_sets(rng, sizes, m, k)
            names = ["p1", "p2", "p3"]
            for s in range(sizes.subjects):
                pod.constant[s] = TARGET if s in core else f"c{rng.randrange(1, sizes.constant_values + 1)}"
        for s in range(sizes.subjects):
            pod.predicates[s] = {names[j] for j, members in enumerate(sets) if s in members}
        pods.append(pod)
    return pods


def mixed(sizes, sigma):
    """The pods of one B2 mixed point: the join series' star, its :p4 values from the pool, and the attached
    subjects. Value j's attached subjects are in pod j mod pods."""
    if sizes.attached_per_value < 1:
        raise ValueError("attached_per_value must be at least 1")
    pods = b2(sizes, "join", sigma)
    pool = sizes.pool()
    for pod in pods:
        rng = random.Random(f"{sizes.seed}|mixed|values|{pod.index}")
        for s in sorted(pod.predicates):
            if "p4" in pod.predicates[s]:
                pod.values[s] = rng.randrange(pool)
    for j in range(pool):
        pods[j % len(pods)].attached.extend([j] * sizes.attached_per_value)
    return pods


def b2_constant_sets(rng, sizes, m, k):
    """B2 constant: the k "target" subjects, and :p1-:p3 each on m subjects including them."""
    core = set(rng.sample(range(sizes.subjects), k))
    rest = [i for i in range(sizes.subjects) if i not in core]
    return core, [core | set(rng.sample(rest, m - k)) for _ in range(3)]


def b3(sizes, hop_share, sigma):
    """The pods of one B3 point: the star as the join series with :p1, :p2, :ref, and the hops."""
    if not 0 <= hop_share <= 1:
        raise ValueError("hop_share must be between 0 and 1")
    if hop_share > 0 and sizes.pods < 2:
        raise ValueError("hops to another pod need at least 2 pods")
    m, k = sizes.counts(sigma)
    pods = []
    for i, name in enumerate(pod_names(sizes)):
        rng = random.Random(f"{sizes.seed}|b3|{i}")
        sets = membership(rng, sizes.subjects, m, k, 3, exclusive=True)
        pod = Pod(name, i)
        for s in range(sizes.subjects):
            pod.predicates[s] = {n for n, members in zip(("p1", "p2", "ref"), sets) if s in members}
        pods.append(pod)
    # Where every :ref leads: exactly round(h * n) of the answering refs and of the others cross pods
    for pod in pods:
        rng = random.Random(f"{sizes.seed}|b3|hops|{pod.index}")
        refs = sorted(s for s, ps in pod.predicates.items() if "ref" in ps)
        answering = [s for s in refs if pod.predicates[s] == {"p1", "p2", "ref"}]
        others = [s for s in refs if pod.predicates[s] != {"p1", "p2", "ref"}]
        for group in (answering, others):
            crossing = set(rng.sample(group, round(hop_share * len(group))))
            for s in group:
                target = pod.index
                if s in crossing:
                    target = rng.choice([p.index for p in pods if p.index != pod.index])
                hop = len(pods[target].hops)
                pods[target].hops.append((pod.index, s))
                pod.refs[s] = (target, hop)
    return pods
