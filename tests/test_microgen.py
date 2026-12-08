"""Invariants of the micro-benchmark points (EVALUATION-PLAN.md, part B): python3 -m unittest discover tests"""
import csv
import hashlib
import json
import random
import tempfile
import unittest
from collections import Counter, defaultdict
from pathlib import Path

from microgen import build, model, plan, workload, write
from microgen.__main__ import main, point
from microgen.build import doc_of, matches_any

SIZES = model.Sizes(pods=3, subjects=2000, per_document=50)
BASE = "http://fedshop-proxy:3000/"


def make(series, sigma=None, hop_share=None, sizes=SIZES, **kwargs):
    return point(sizes, series, BASE, 34300, sigma=sigma, hop_share=hop_share, **kwargs)


def template(p):
    return build.TEMPLATES[p["template"]].bind(p["constants"])


def answers(p):
    """The point's answers over its in-memory triples."""
    return build.bgp_answers(template(p), [t for d in p["pods_data"] for t in d.triples])


def by_subject(triples):
    out = defaultdict(dict)
    for s, p, o in triples:
        out[s].setdefault(p, []).append(o)
    return out


class Membership(unittest.TestCase):
    def test_exclusive_sets(self):
        rng = random.Random(1)
        for k in (0, 1, 50, 500):
            sets = model.membership(rng, 2000, 1000, k, 4, exclusive=True)
            self.assertEqual([len(s) for s in sets], [1000] * 4)
            self.assertEqual(len(set.intersection(*sets)), k)

    def test_too_selective_is_refused(self):
        with self.assertRaises(ValueError):
            model.Sizes(subjects=2000).counts(0.0003)   # 0.3 subjects


class JoinSeries(unittest.TestCase):
    def test_same_work_at_every_sigma(self):
        volumes = []
        for sigma in (1, 0.1, 0.01, 0.001):
            p = make("join", sigma)
            m, k = SIZES.counts(sigma)
            for data in p["pods_data"]:
                counts = Counter(t[1] for t in data.triples)
                for name in ("p1", "p2", "p3", "p4"):
                    self.assertEqual(counts[build.v(name)], m, f"sigma {sigma}: {name}")
            self.assertEqual(len(answers(p)), k * SIZES.pods)
            volumes.append(sum(len(d.triples) for d in p["pods_data"]))
        self.assertLess(max(volumes) - min(volumes), 0.001 * max(volumes))

    def test_only_the_answering_subjects_have_all_four(self):
        p = make("join", 0.01)
        star = {build.v(x) for x in ("p1", "p2", "p3", "p4")}
        full = [s for s, ps in by_subject(t for d in p["pods_data"] for t in d.triples).items() if star <= set(ps)]
        self.assertEqual(sorted(s[1:-1] for s in full), sorted(row[0] for row in answers(p)))


class ConstantSeries(unittest.TestCase):
    def test_target_and_volume(self):
        volumes = []
        for sigma in (1, 0.1, 0.01, 0.001):
            p = make("constant", sigma)
            m, k = SIZES.counts(sigma)
            for data in p["pods_data"]:
                subjects = by_subject(data.triples)
                target = [s for s, ps in subjects.items() if build.lit(model.TARGET) in ps.get(build.v("c"), [])]
                self.assertEqual(len(target), k)
                for s in target:   # the target subjects have every star predicate
                    self.assertTrue(all(build.v(x) in subjects[s] for x in ("p1", "p2", "p3")))
            self.assertEqual(len(answers(p)), k * SIZES.pods)
            volumes.append(sum(len(d.triples) for d in p["pods_data"]))
        self.assertLess(max(volumes) - min(volumes), 0.001 * max(volumes))


class MixedSeries(unittest.TestCase):
    def test_the_star_is_the_join_series_star(self):
        for sigma in (1, 0.01):
            mixed, join = make("mixed", sigma), make("join", sigma)
            star = lambda p: sorted((d.name, s, tuple(sorted(ps))) for d, pod in zip(p["pods_data"], model.mixed(SIZES, sigma))
                                    for s, ps in pod.predicates.items())
            self.assertEqual(star(mixed), star(join))
            star_answers = lambda p: sorted(row[0] for row in answers(p))
            self.assertEqual(star_answers(mixed), star_answers(join))

    def test_answers_and_attached_work(self):
        volumes = []
        for sigma in (1, 0.1, 0.01, 0.001):
            p = make("mixed", sigma)
            m, k = SIZES.counts(sigma)
            triples = [t for d in p["pods_data"] for t in d.triples]
            counts = Counter(t[1] for t in triples)
            self.assertEqual(counts[build.v("w")], SIZES.pool())
            self.assertEqual(SIZES.pool(), m * SIZES.pods)
            for name in ("p1", "p2", "p3", "p4"):
                self.assertEqual(counts[build.v(name)], m * SIZES.pods, f"sigma {sigma}: {name}")
            # every pool value is on exactly one attached subject, so every star solution has one answer
            self.assertEqual(Counter(Counter(o for _, pr, o in triples if pr == build.v("w")).values()), {1: SIZES.pool()})
            self.assertEqual(len(answers(p)), k * SIZES.pods)
            volumes.append(len(triples))
        self.assertLess(max(volumes) - min(volumes), 0.001 * max(volumes))

    def test_attached_per_value(self):
        sizes = model.Sizes(pods=3, subjects=2000, per_document=50, attached_per_value=3, attached_values=500)
        p = make("mixed", 0.1, sizes=sizes)
        m, k = sizes.counts(0.1)
        self.assertEqual(len(answers(p)), k * sizes.pods * 3)
        self.assertEqual(p["expected_answers"], k * sizes.pods * 3)

    def test_the_join_crosses_pods(self):
        rows = answers(make("mixed", 0.1))
        crossing = sum(row[0].split("/")[3] != row[5].split("/")[3] for row in rows)
        self.assertGreater(crossing, len(rows) / 2)    # value j's subject is in pod j mod 3


class Hops(unittest.TestCase):
    def test_hop_share_is_exact_among_answers(self):
        for h in (0, 0.25, 0.5, 0.75, 1):
            p = make("hop", 0.1, hop_share=h)
            pod_of_answer = [(row[0].split("/")[3], row[3].split("/")[3]) for row in answers(p)]
            crossing = sum(a != b for a, b in pod_of_answer)
            self.assertEqual(crossing, round(h * len(answers(p)) / SIZES.pods) * SIZES.pods, f"h {h}")

    def test_every_ref_leads_to_a_hop_with_q(self):
        p = make("hop", 0.1, hop_share=0.5)
        triples = [t for d in p["pods_data"] for t in d.triples]
        with_q = {s for s, pr, _ in triples if pr == build.v("q")}
        refs = [o for _, pr, o in triples if pr == build.v("ref")]
        self.assertEqual(len(refs), len(set(refs)))
        self.assertTrue(set(refs) <= with_q)


class IrrelevantData(unittest.TestCase):
    """B0: the relevant share, where the irrelevant triples are, and that they add no links."""

    def test_rules(self):
        for series, kwargs in (("join", {"sigma": 0.01}), ("constant", {"sigma": 1}), ("hop", {"sigma": 0.1, "hop_share": 0.5}),
                               ("mixed", {"sigma": 0.001})):
            p = make(series, **kwargs)
            query = template(p)
            for data in p["pods_data"]:
                relevant = [t for t in data.triples if matches_any(query, t)]
                share = len(relevant) / len(data.triples)
                self.assertAlmostEqual(share, SIZES.relevant_share, delta=0.001, msg=f"{series} {data.name}")
                touched = {t[0] for t in relevant}
                noise = [t for t in data.triples if t[1].startswith(f"<{model.NOISE}")]
                on_touched = sum(t[0] in touched for t in noise) / len(noise)
                self.assertAlmostEqual(on_touched, SIZES.same_subject_share, delta=0.02, msg=f"{series} {data.name}")
                for s, _, o in noise:   # literals, or IRIs in the subject's own document
                    self.assertTrue(o.startswith('"') or doc_of(o) == doc_of(s), (s, o))
                docs_with_relevant = {doc_of(s) for s in touched}
                self.assertEqual(docs_with_relevant, {doc_of(t[0]) for t in data.triples})

    def test_no_triple_twice(self):
        for series, kwargs in (("join", {"sigma": 0.01}), ("constant", {"sigma": 0.001}), ("hop", {"sigma": 0.1, "hop_share": 1}),
                               ("mixed", {"sigma": 1})):
            for data in make(series, **kwargs)["pods_data"]:
                self.assertEqual(len(data.triples), len(set(data.triples)), f"{series} {data.name}")

    def test_noise_predicates_match_no_pattern(self):
        p = make("join", 0.1)
        noise = [t for d in p["pods_data"] for t in d.triples if t[1].startswith(f"<{model.NOISE}")]
        self.assertFalse(any(matches_any(template(p), t) for t in noise))


class Bound(unittest.TestCase):
    """B4a, B4c: <C> :w ?e bound into the join series' star, with :p4's values a permutation of the pool."""

    def test_the_star_is_the_join_series_star_with_distinct_values(self):
        pods, solutions, others = model.pooled(SIZES, 0.1)
        join = model.b2(SIZES, "join", 0.1)
        self.assertEqual([p.predicates for p in pods], [p.predicates for p in join])
        values = [v for pod in pods for v in pod.values.values()]
        m, k = SIZES.counts(0.1)
        self.assertEqual(sorted(values), list(range(m * SIZES.pods)))
        self.assertEqual((len(solutions), len(others)), (k * SIZES.pods, (m - k) * SIZES.pods))

    def test_answers_are_the_hits(self):
        for n, sigma in ((1, 0.01), (10, 0.01), (100, 0.1), (500, 1)):
            p = make("bound", sigma, values=n)
            hits = model.hits_of(n, sigma)
            self.assertEqual(p["params"]["hits"], hits)
            self.assertEqual(len(answers(p)), hits, (n, sigma))
            c = [t for t in p["pods_data"][0].triples if t[0] == p["constants"]["C"]]
            self.assertEqual(len({o for _, _, o in c}), n)

    def test_only_c_changes_with_n(self):
        a, b = make("bound", 0.1, values=10), make("bound", 0.1, values=100)
        C = a["constants"]["C"]
        for x, y in zip(a["pods_data"], b["pods_data"]):
            self.assertEqual([t for t in x.triples if t[0] != C], [t for t in y.triples if t[0] != C])

    def test_too_many_values_are_refused(self):
        m, _ = SIZES.counts(1)
        with self.assertRaises(ValueError):
            make("bound", 1, values=m * SIZES.pods + 1)

    def test_the_query_names_c(self):
        p = make("bound", 0.1, values=10)
        self.assertIn(p["constants"]["C"], template(p).sparql())
        with self.assertRaises(ValueError):
            build.TEMPLATES["bound"].bind({})


class Multiplicity(unittest.TestCase):
    """σ > 1: r values per star predicate (model.py)."""
    R2 = model.Sizes(pods=3, subjects=2000, per_document=50, multiplicity=2)
    R2_LOW = model.Sizes(pods=3, subjects=2000, per_document=50, multiplicity=2, coverage=0.25)

    def test_r1_is_the_default_data(self):
        for series, kwargs in (("join", {}), ("bound", {"values": 10})):
            a = make(series, 0.1, **kwargs)
            b = make(series, 0.1, sizes=model.Sizes(pods=3, subjects=2000, per_document=50, multiplicity=1), **kwargs)
            self.assertEqual([d.triples for d in a["pods_data"]], [d.triples for d in b["pods_data"]])
            self.assertNotIn("multiplicity", a["params"])

    def test_join_solutions_are_sigma_times_the_matches(self):
        for sigma in (2, 4, 8):
            p = make("join", sigma, sizes=self.R2_LOW)
            m, k = self.R2_LOW.counts(sigma)
            triples = [t for d in p["pods_data"] for t in d.triples]
            for name in ("p1", "p2", "p3", "p4"):
                # m * r: the same matches per pattern as the σ <= 1 points at coverage 0.5
                self.assertEqual(sum(t[1] == build.v(name) for t in triples), m * 2 * 3)
                self.assertEqual(m * 2, SIZES.counts(1)[0])
            rows = answers(p)
            self.assertEqual(len(rows), k * 16 * 3)
            self.assertEqual(len(rows), p["expected_answers"])
            self.assertEqual(len(rows), sigma * m * 2 * 3)
            self.assertEqual(p["name"], f"b2-join-{sigma:g}-r2")

    def test_bound_rows_are_n_times_sigma(self):
        for n, sigma in ((100, 2), (100, 4), (40, 8)):
            p = make("bound", sigma, sizes=self.R2, values=n)
            self.assertEqual(p["params"]["hits"], n * sigma // 8)
            self.assertEqual(len(answers(p)), n * sigma)
            self.assertEqual(p["expected_answers"], n * sigma)
            # :p4 keeps one pool value per triple, :p1-:p3 have r = 2
            triples = [t for d in p["pods_data"] for t in d.triples]
            by = by_subject(triples)
            star = [s for s, ps in by.items() if build.v("p4") in ps and len(ps.get(build.v("p1"), [])) > 0]
            self.assertTrue(all(len(by[s][build.v("p4")]) == 1 for s in star))
            self.assertTrue(all(len(by[s][build.v("p1")]) == 2 for s in star))

    def test_trickle_rows_are_n_times_sigma(self):
        p = make("trickle", 4, sizes=self.R2, values=50, seed_documents=5)
        self.assertEqual(len(answers(p)), 200)

    def test_constant_and_mixed_rows(self):
        for series, per in (("constant", 8), ("mixed", 8)):
            for sigma in (2, 4, 8):
                p = make(series, sigma, sizes=self.R2_LOW)
                m, k = self.R2_LOW.counts(sigma)
                rows = answers(p)
                self.assertEqual(len(rows), p["expected_answers"])
                self.assertEqual(len(rows), k * 3 * per)      # k subjects per pod, r^3 = 8 rows each (attached 1)
                self.assertEqual(len(rows), sigma * m * 3)    # σ times the matches of a pattern per pod, in all pods
                self.assertEqual(p["name"], f"b2-{series}-{sigma:g}-r2")

    def test_constant_sized_as_one_sigma(self):
        # The same number of triples at every σ, including with r = 2 at coverage 0.25
        sizes = [sum(len(d.triples) for d in make("constant", s, sizes=self.R2_LOW)["pods_data"]) for s in (2, 4, 8)]
        self.assertEqual(len(set(sizes)), 1)
        self.assertEqual(sizes[0], sum(len(d.triples) for d in make("constant", 1)["pods_data"]))

    def test_only_not_hop(self):
        with self.assertRaisesRegex(ValueError, "multiplicity is for"):
            make("hop", 8, sizes=self.R2, hop_share=0.5)

    def test_k_must_be_whole(self):
        with self.assertRaises(ValueError):
            self.R2_LOW.counts(1)     # 500 / 8


class Trickle(unittest.TestCase):
    """B4b: the seed side in pods without an endpoint, spread over D documents."""

    def test_seed_side(self):
        for documents, pods in ((1, 1), (10, 1), (50, 2)):
            p = make("trickle", 0.1, values=30, seed_documents=documents, seed_pods=pods)
            seeders = [d for d in p["pods_data"] if not d.service]
            self.assertEqual(len(seeders), pods)
            self.assertEqual(sum(len(d.documents) for d in seeders), documents)
            self.assertEqual(len(answers(p)), model.hits_of(30, 0.1))
            targets = [t for d in seeders for t in d.triples if t[1] == build.v("c") and t[2] == build.lit(model.TARGET)]
            self.assertEqual(len(targets), 30)
            self.assertEqual(len({doc_of(t[0]) for t in targets}), min(30, documents))

    def test_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            write.write_data(tmp, make("trickle", 0.1, values=30, seed_documents=10))
            c = workload.generate(tmp)
            b = Path(tmp) / "benchmark"
            publishers = json.loads((b / "publishers.json").read_text())
            seeder = publishers["seeder0"]
            self.assertFalse(seeder["service"])
            self.assertNotIn("endpoint", seeder)
            ports = [i["port"] for i in publishers.values() if i["service"]]
            self.assertEqual(ports, list(range(34300, 34300 + SIZES.pods)))
            seeds = (b / "workload/q01/instance_0/seeds.txt").read_text().split()
            self.assertEqual(seeds, [i["storage"] for i in publishers.values()])
            self.assertEqual(c["answers"], model.hits_of(30, 0.1))


class Discovery(unittest.TestCase):
    """B5: links through ?s :p4 ?e from pod 0 to every pod, and only pod 0 seeded."""

    def test_shapes(self):
        self.assertEqual(model.depths(5, model.links(5, "fan-out")), [0, 1, 1, 1, 1])
        self.assertEqual(model.depths(5, model.links(5, "chain")), [0, 1, 2, 3, 4])
        self.assertEqual(model.depths(7, model.links(7, "tree")), [0, 1, 1, 2, 2, 2, 2])
        for shape in model.SHAPES:
            self.assertEqual(len(model.links(20, shape)), 19)

    def test_answers_stay_those_of_the_seeded_point(self):
        sizes = model.Sizes(pods=5, subjects=2000, per_document=50)
        for series, kwargs in (("join", {}), ("mixed", {}), ("bound", {"values": 10})):
            seeded = make(series, 0.1, sizes=sizes, **kwargs)
            for shape in model.SHAPES:
                p = make(series, 0.1, sizes=sizes, discovery=shape, **kwargs)
                self.assertEqual(answers(p), answers(seeded), (series, shape))
                self.assertEqual(p["seeded"], ["vendor0"])
                edges = model.links(5, shape)
                triples = [t for d in p["pods_data"] for t in d.triples]
                links = [(s, o) for s, pr, o in triples if pr == build.v("p4") and o.startswith("<")]
                self.assertEqual(len(links), len(edges))
                for (a, b), (s, o) in zip(sorted(edges), sorted(links)):
                    self.assertEqual((s.split("/")[3], o.split("/")[3]), (f"vendor{a}", f"vendor{b}"))

    def test_only_series_with_p4(self):
        for series, kwargs in (("constant", {"sigma": 0.1}), ("hop", {"sigma": 0.1, "hop_share": 0})):
            with self.assertRaises(ValueError):
                make(series, discovery="chain", **kwargs)

    def test_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            write.write_data(tmp, make("join", 0.1, discovery="chain"))
            c = workload.generate(tmp)
            seeds = (Path(tmp) / "benchmark/workload/q01/instance_0/seeds.txt").read_text().split()
            self.assertEqual(seeds, [f"{BASE}vendor0/"])
            self.assertEqual(c["discovery"]["depth"], {"vendor0": 0, "vendor1": 1, "vendor2": 2})


class Plan(unittest.TestCase):
    def test_points(self):
        points = plan.points()
        labels = [p["label"] for p in points]
        self.assertEqual(len(labels), len(set(labels)))
        counts = Counter(p["block"] for p in points)
        self.assertEqual(counts, {"b2": 21, "b3": 5, "b4a": 12, "b4b": 24, "b4c": 16, "b5": 108})
        self.assertEqual([p["block"] for p in plan.points(["b4c"])], ["b4c"] * 16)
        # σ > 1 only with multiplicity, and every point's σ, r and coverage give whole m and k at the default sizes
        for entry in points:
            args = entry["args"]
            sigma = float(args[args.index("--sigma") + 1]) if "--sigma" in args else plan.B3_SIGMA
            r = int(args[args.index("--multiplicity") + 1]) if "--multiplicity" in args else 1
            coverage = float(args[args.index("--coverage") + 1]) if "--coverage" in args else 0.5
            self.assertEqual(sigma > 1, r > 1, entry["label"])
            model.Sizes(multiplicity=r, coverage=coverage).counts(sigma)

    def test_every_point_generates_and_records_its_command(self):
        # One point of each kind, small: the plan's arguments parse and the data step records them
        small = ["--subjects", "2000"]
        seen = set()
        with tempfile.TemporaryDirectory() as tmp:
            for entry in plan.points():
                kind = (entry["block"], entry["args"][0])
                if kind in seen or "50000" in entry["args"]:
                    continue
                seen.add(kind)
                args = entry["args"] + (small if "--pods" in entry["args"] else small + ["--pods", "3"])
                out = Path(tmp) / entry["label"]
                main(["data", *args, "--out", str(out)])
                spec = json.loads((out / "benchmark" / workload.POINT).read_text())
                self.assertEqual(spec["command"], args)
                main(["workload", "--out", str(out)])


class Answers(unittest.TestCase):
    def test_bgp_answers_toy(self):
        t = build.Template([("?s", "<p>", "?a"), ("?s", "<q>", '"x"')], ["s", "a"])
        triples = [("<s1>", "<p>", '"1"'), ("<s1>", "<q>", '"x"'), ("<s2>", "<p>", '"2"'), ("<s2>", "<q>", '"y"')]
        self.assertEqual(build.bgp_answers(t, triples), [("s1", "1")])


class Files(unittest.TestCase):
    """The two steps: the data step writes the pods, the workload step reads them back."""

    def run_point(self, out, series="join", **kwargs):
        p = make(series, **kwargs)
        write.write_data(out, p)
        return p, workload.generate(out)

    def test_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, c = self.run_point(tmp, sigma=0.01)
            b = Path(tmp) / "benchmark"
            publishers = json.loads((b / "publishers.json").read_text())
            self.assertEqual(len(publishers), SIZES.pods)
            for name, info in publishers.items():
                self.assertTrue((b / "data" / info["file"]).exists())
                self.assertEqual(info["storage"], f"{BASE}{name}/")
                self.assertTrue(info["service"] and not info["known"])
            instance = b / "workload" / "q01" / "instance_0"
            with open(instance / "plain-results.csv") as f:
                rows = list(csv.reader(f))
            self.assertEqual(rows[0], ["s", "a", "b", "d", "e"])
            self.assertEqual(len(rows) - 1, c["answers"])
            self.assertEqual((instance / "seeds.txt").read_text().split(), [i["storage"] for i in publishers.values()])

    def test_reference_from_the_files_equals_the_one_in_memory(self):
        for series, kwargs in (("join", {"sigma": 0.1}), ("constant", {"sigma": 0.01}), ("hop", {"sigma": 0.1, "hop_share": 0.5}),
                               ("mixed", {"sigma": 0.01})):
            with tempfile.TemporaryDirectory() as tmp:
                p, c = self.run_point(tmp, series, **kwargs)
                with open(Path(tmp) / "benchmark/workload/q01/instance_0/plain-results.csv") as f:
                    from_files = [tuple(row) for row in list(csv.reader(f))[1:]]
                self.assertEqual(from_files, answers(p), series)
                if series == "hop":
                    self.assertEqual(c["hopShareOfAnswers"], 0.5)

    def test_a_broken_promise_is_caught(self):
        with tempfile.TemporaryDirectory() as tmp:
            write.write_data(tmp, make("join", sigma=0.1))
            spec_file = Path(tmp) / "benchmark" / workload.POINT
            spec = json.loads(spec_file.read_text())
            spec["expectedAnswers"] += 1
            spec_file.write_text(json.dumps(spec))
            with self.assertRaises(RuntimeError):
                workload.generate(tmp)

    def test_new_data_drops_the_old_workload(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.run_point(tmp, sigma=0.1)
            write.write_data(tmp, make("join", sigma=0.01))
            self.assertFalse((Path(tmp) / "benchmark" / "workload").exists())
            self.assertFalse((Path(tmp) / "benchmark" / "micro.json").exists())

    def test_two_steps_equal_one_and_are_deterministic(self):
        size = ["--pods", "3", "--subjects", "2000"]
        with tempfile.TemporaryDirectory() as tmp:
            main(["data", "b3", "--hop-share", "0.25", "--out", f"{tmp}/a", *size])
            main(["workload", "--out", f"{tmp}/a"])
            main(["b3", "--hop-share", "0.25", "--out", f"{tmp}/b", *size])
            digests = []
            for run in ("a", "b"):
                b = Path(tmp) / run / "benchmark"
                digests.append(hashlib.sha256(b"".join(f.read_bytes() for f in sorted(b.rglob("*")) if f.is_file())).hexdigest())
            self.assertEqual(digests[0], digests[1])


if __name__ == "__main__":
    unittest.main()
