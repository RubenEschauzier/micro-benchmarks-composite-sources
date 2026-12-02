"""Invariants of the micro-benchmark points (EVALUATION-PLAN.md, part B): python3 -m unittest discover tests"""
import csv
import hashlib
import json
import random
import tempfile
import unittest
from collections import Counter, defaultdict
from pathlib import Path

from microgen import build, model, workload, write
from microgen.__main__ import main, point
from microgen.build import doc_of, matches_any

SIZES = model.Sizes(pods=3, subjects=2000, per_document=50)
BASE = "http://fedshop-proxy:3000/"


def make(series, sigma=None, hop_share=None, sizes=SIZES):
    return point(sizes, series, BASE, 34300, sigma=sigma, hop_share=hop_share)


def template(p):
    return build.TEMPLATES[p["template"]]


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
