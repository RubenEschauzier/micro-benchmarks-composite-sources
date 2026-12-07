"""Triples, irrelevant data (B0), queries and reference answers of one micro-benchmark point.

Terms are N-Triples strings (<iri>, "literal"); a triple is (s, p, o). The reference answer and the relevant share
are computed from the generated triples (bgp_answers, matches_any), not from the construction, so they check it.
"""
import math
import random
from collections import defaultdict
from dataclasses import dataclass, field

from .model import NOISE, RDF_TYPE, TARGET, VOCAB

WORDS = ("alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november oscar papa "
         "quebec romeo sierra tango uniform victor whiskey xray yankee zulu").split()


def iri(value):
    return f"<{value}>"


def lit(value):
    if '"' in value or "\\" in value or "\n" in value:
        raise ValueError(f"literal needs escaping: {value!r}")
    return f'"{value}"'


def value_of(term):
    """A term's value as engines report it: an IRI without brackets, a literal's lexical form."""
    return term[1:-1]


def v(name):
    return iri(VOCAB + name)


@dataclass
class Template:
    patterns: list           # (s, p, o) with ?variables, N-Triples terms and $constants (bind)
    select: list             # variable names, without ?

    def bind(self, constants):
        """The template with its $constants replaced by N-Triples terms (B4's $C is an IRI of the point's data)."""
        def term(t):
            if not t.startswith("$"):
                return t
            if t[1:] not in constants:
                raise ValueError(f"the template needs the constant {t}, the point has {sorted(constants)}")
            return constants[t[1:]]
        return Template([tuple(term(t) for t in pattern) for pattern in self.patterns], self.select)

    def sparql(self):
        def term(t):
            if t.startswith("?"):
                return t
            if t.startswith(f"<{VOCAB}"):
                return "m:" + t[len(VOCAB) + 1:-1]
            return t
        body = "\n".join(f"  {term(s)} {term(p)} {term(o)} ." for s, p, o in self.patterns)
        return f"PREFIX m: <{VOCAB}>\nSELECT {' '.join('?' + x for x in self.select)} WHERE {{\n{body}\n}}\n"


TEMPLATES = {
    "constant": Template([("?s", v("c"), lit(TARGET)), ("?s", v("p1"), "?a"), ("?s", v("p2"), "?b"),
                          ("?s", v("p3"), "?d")], ["s", "a", "b", "d"]),
    "join": Template([("?s", v("p1"), "?a"), ("?s", v("p2"), "?b"), ("?s", v("p3"), "?d"), ("?s", v("p4"), "?e")],
                     ["s", "a", "b", "d", "e"]),
    "mixed": Template([("?s", v("p1"), "?a"), ("?s", v("p2"), "?b"), ("?s", v("p3"), "?d"), ("?s", v("p4"), "?e"),
                       ("?y", v("w"), "?e")], ["s", "a", "b", "d", "e", "y"]),
    "hop": Template([("?o", v("p1"), "?a"), ("?o", v("p2"), "?b"), ("?o", v("ref"), "?l"), ("?l", v("q"), "?x")],
                    ["o", "a", "b", "l", "x"]),
    "bound": Template([("$C", v("w"), "?e"), ("?s", v("p1"), "?a"), ("?s", v("p2"), "?b"), ("?s", v("p3"), "?d"),
                       ("?s", v("p4"), "?e")], ["s", "a", "b", "d", "e"]),
    "trickle": Template([("?x", v("c"), lit(TARGET)), ("?x", v("w"), "?e"), ("?s", v("p1"), "?a"),
                         ("?s", v("p2"), "?b"), ("?s", v("p3"), "?d"), ("?s", v("p4"), "?e")],
                        ["x", "s", "a", "b", "d", "e"]),
}


@dataclass
class PodData:
    name: str
    storage: str
    triples: list = field(default_factory=list)
    # document IRI -> subject IRIs in it, for the irrelevant triples' links and the extra subjects
    documents: dict = field(default_factory=lambda: defaultdict(list))
    relevant: int = 0
    noise: int = 0
    extra_subjects: int = 0
    service: bool = True     # whether the pod has an endpoint


def doc_of(subject):
    return subject[1:-1].split("#")[0]


def star_iri(storage, i, per_document):
    return iri(f"{storage}d{i // per_document}#s{i}")


def hop_iri(storage, j, per_document):
    return iri(f"{storage}h{j // per_document}#h{j}")


def attached_iri(storage, j, per_document):
    return iri(f"{storage}w{j // per_document}#y{j}")


def seed_iri(storage, document, j):
    return iri(f"{storage}x{document}#x{j}")


def link_iri(storage, t):
    # In the pod's first star document: no document of its own
    return iri(f"{storage}d0#k{t}")


def constant_iri(base, pod):
    """B4: the one-shot seed subject C, in a document of its own in its pod."""
    return iri(f"{base}{pod}/seed#C")


def relevant_triples(sizes, base, pods, series):
    """Per pod: the star subjects' (and hops' and attached subjects') triples the series gives them, with one rdf:type per subject."""
    out = []
    storages = [f"{base}{pod.name}/" for pod in pods]
    for pod in pods:
        data = PodData(pod.name, storages[pod.index], service=pod.service)
        for s in sorted(pod.predicates):
            subject = star_iri(data.storage, s, sizes.per_document)
            data.documents[doc_of(subject)].append(subject)
            data.triples.append((subject, iri(RDF_TYPE), v("Item")))
            if s in pod.constant:
                data.triples.append((subject, v("c"), lit(pod.constant[s])))
            for p in sorted(pod.predicates[s]):
                if p == "ref":
                    target, hop = pod.refs[s]
                    data.triples.append((subject, v("ref"), hop_iri(storages[target], hop, sizes.per_document)))
                elif p == "p4" and s in pod.values:
                    data.triples.append((subject, v("p4"), lit(f"v{pod.values[s]}")))
                else:
                    # r values (multiplicity); the first is the literal of r = 1, so r = 1 points are unchanged
                    data.triples.extend((subject, v(p), lit(f"{p}-{pod.index}-{s}" + (f"-{t}" if t else "")))
                                        for t in range(sizes.multiplicity))
        for j, _source in enumerate(pod.hops):
            subject = hop_iri(data.storage, j, sizes.per_document)
            data.documents[doc_of(subject)].append(subject)
            data.triples.append((subject, iri(RDF_TYPE), v("Hop")))
            data.triples.append((subject, v("q"), lit(f"q-{pod.index}-{j}")))
        for j, value in enumerate(pod.attached):
            subject = attached_iri(data.storage, j, sizes.per_document)
            data.documents[doc_of(subject)].append(subject)
            data.triples.append((subject, iri(RDF_TYPE), v("Attached")))
            data.triples.append((subject, v("w"), lit(f"v{value}")))
        for document, j, c, w in pod.seeds:
            subject = seed_iri(data.storage, document, j)
            data.documents[doc_of(subject)].append(subject)
            data.triples.append((subject, iri(RDF_TYPE), v("Seed")))
            data.triples.append((subject, v("c"), lit(c)))
            data.triples.append((subject, v("w"), lit(f"v{w}")))
        for t, target in enumerate(pod.links):
            subject = link_iri(data.storage, t)
            data.documents[doc_of(subject)].append(subject)
            data.triples.append((subject, v("p4"), star_iri(storages[target], 0, sizes.per_document)))
        out.append(data)
    return out


def add_constant_subject(data, subject, values):
    """B4: C's `:w` triples, one per bound value, in C's own document. Added after the irrelevant triples: they
    are sized for the star alone, so the pods are the same at every n but for C's document."""
    data.documents[doc_of(subject)].append(subject)
    data.triples.extend((subject, v("w"), lit(f"v{value}")) for value in values)


def matches(pattern, triple):
    return all(p.startswith("?") or p == t for p, t in zip(pattern, triple))


def matches_any(template, triple):
    return any(matches(p, triple) for p in template.patterns)


def add_noise(sizes, template, pods_data, series, budget_extra=0):
    """B0: fill every pod up to `relevant_share` relevant triples. Of the irrelevant triples (beyond the rdf:type
    and other already irrelevant ones), `same_subject_share` describe subjects the query touches, the rest
    subjects it never touches: star subjects without a relevant triple, then extra subjects in the same
    documents. Their predicates are the noise vocabulary's; their objects literals, or IRIs in the same document.

    budget_extra: relevant triples to size the pod for beyond those it has, so that every point of a series has the
    same number of triples (the constant series sizes every point as σ = 1, where every covered subject is "target")."""
    for data in pods_data:
        rng = random.Random(f"{sizes.seed}|noise|{series}|{data.name}")
        relevant = [t for t in data.triples if matches_any(template, t)]
        data.relevant = len(relevant)
        total = math.ceil((data.relevant + budget_extra) / sizes.relevant_share)
        needed = total - len(data.triples)
        if needed < 0:
            raise ValueError(f"{data.name}: already {len(data.triples) - data.relevant} irrelevant triples, more than "
                             f"relevant_share {sizes.relevant_share} leaves room for: raise relevant_share")
        touched = sorted({t[0] for t in relevant})
        touched_set = set(touched)
        untouched = sorted({t[0] for t in data.triples if t[0] not in touched_set})
        # Every document must hold a relevant triple
        empty = [d for d, subjects in data.documents.items() if not any(s in touched_set for s in subjects)]
        if empty:
            raise ValueError(f"{data.name}: {len(empty)} documents without a relevant triple, e.g. {empty[0]}: "
                             "raise coverage or per_document")
        same = round(needed * sizes.same_subject_share)
        other = needed - same
        rate = same / len(touched) if touched else 1
        want = math.ceil(other / rate) if other > 0 else 0
        docs = sorted(data.documents)
        for j in range(max(0, want - len(untouched))):
            doc = docs[j % len(docs)]
            subject = iri(f"{doc}#u{j}")
            data.documents[doc].append(subject)
            untouched.append(subject)
            data.extra_subjects += 1
        # Every irrelevant triple is new: a repeat would vanish from the graph file and make the counts inexact
        seen = set(data.triples)
        for count, subjects in ((same, touched), (other, untouched)):
            if count > 0 and not subjects:
                raise ValueError(f"{data.name}: no subjects for {count} irrelevant triples")
            order = subjects[:]
            rng.shuffle(order)
            for n in range(count):
                subject = order[n % len(order)]
                while True:
                    predicate = iri(f"{NOISE}x{rng.randrange(sizes.noise_predicates)}")
                    if rng.random() < sizes.noise_link_share:
                        obj = rng.choice(data.documents[doc_of(subject)])
                    else:
                        obj = lit(" ".join(rng.choice(WORDS) for _ in range(rng.randint(1, 6))))
                    if (subject, predicate, obj) not in seen:
                        break
                seen.add((subject, predicate, obj))
                data.triples.append((subject, predicate, obj))
        data.noise = needed


def bgp_answers(template, triples):
    """The solutions of the template's basic graph pattern over the triples (hash joins, most selective first),
    as rows of values in the template's select order, sorted."""
    by_predicate = defaultdict(list)
    for s, p, o in triples:
        by_predicate[p].append((s, o))

    def bindings_of(pattern):
        s, p, o = pattern
        out = []
        for ts, to in by_predicate.get(p, ()):
            row = {}
            ok = True
            for var, term in ((s, ts), (o, to)):
                if var.startswith("?"):
                    if row.get(var, term) != term:
                        ok = False
                    row[var] = term
                elif var != term:
                    ok = False
            if ok:
                out.append(row)
        return out

    tables = sorted((bindings_of(p) for p in template.patterns), key=len)
    result = tables[0]
    remaining = tables[1:]
    while remaining:
        bound = set(result[0]) if result else set()
        # Next: a table sharing a variable with what is bound (all templates are connected)
        index = next((i for i, t in enumerate(remaining) if t and bound & set(t[0])), 0)
        table = remaining.pop(index)
        if not result or not table:
            return []
        shared = sorted(bound & set(table[0]))
        lookup = defaultdict(list)
        for row in table:
            lookup[tuple(row[x] for x in shared)].append(row)
        result = [{**left, **right} for left in result for right in lookup.get(tuple(left[x] for x in shared), ())]
    return sorted(tuple(value_of(row["?" + x]) for x in template.select) for row in result)
