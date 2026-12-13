"""Run after generating Step 1 and Step 2 from the reviewed release."""
import json
import unittest
from collections import Counter

from scripts.preprocessing import step2


def index(rows):
    return {(r["claim_id"], r["doc_id"]): r for r in rows}


class StepTwo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.step = step2.ROOT / "data/processed/scifact/step1"
        out = cls.step.parent / "step2"
        cls.tables = step2.load_audit(step2.ROOT / "bioclaimai_audit")
        cls.files = [step2.read_lines(out / f"{name}.jsonl")
                     for name in ("baseline", "audited", "decisions")]
        cls.report = json.loads((out / "report.json").read_text())
        cls.base, cls.audited, cls.log = map(index, cls.files)

    def test_rebuild_and_counts(self):
        self.assertEqual(step2.build(), (*self.files, self.report))
        for rows, name, counts, sets, refs in [
            (self.base, "baseline", {"SUPPORT": 367, "CONTRADICT": 194, "NEI_CANDIDATE": 351},
             954, 1022),
            (self.audited, "audited", {"SUPPORT": 329, "CONTRADICT": 178, "NEI": 326},
             848, 961),
        ]:
            self.assertEqual(Counter(r["label"] for r in rows.values()), counts)
            self.assertEqual(self.report[name]["labels"], counts)
            self.assertEqual(self.report[name]["pairs"], sum(counts.values()))
            self.assertEqual(sum(len(r["evidence_sets"]) for r in rows.values()), sets)
            self.assertEqual(sum(len(s) for r in rows.values() for s in r["evidence_sets"]), refs)

    def test_baseline_matches_every_original_set(self):
        expected = {}
        for claim in step2.read_lines(self.step / "claims_train.jsonl"):
            for doc in set(claim["cited_doc_ids"]) | set(map(int, claim["evidence"])):
                gold = claim["evidence"].get(str(doc), [])
                expected[claim["id"], doc] = gold
        self.assertEqual(expected.keys(), self.base.keys())
        for k, gold in expected.items():
            row = self.base[k]
            self.assertEqual(row["official_label"], gold[0]["label"] if gold else None)
            self.assertEqual(row["label"], row["official_label"] or "NEI_CANDIDATE")
            self.assertEqual(gold, [dict(label=row["label"], sentences=s)
                                    for s in row["evidence_sets"]])

    def test_source_ids_and_coverage(self):
        self.assertEqual(self.base[89, 7521113]["source_ids"], [89])
        self.assertEqual(self.base[89, 22406695]["source_ids"], [89, 90])
        self.assertEqual(self.audited[85, 7521113]["source_ids"], [85, 86])
        self.assertEqual([len(r) for r in self.files], [912, 833, 916])
        self.assertEqual([len(r) for r in (self.base, self.audited, self.log)], [912, 833, 916])
        ids = [pid for r in self.files[2] for pid in r["pair_ids"]]
        self.assertCountEqual(ids, [r["pair_id"] for r in self.tables["audit_results"].values()])
        self.assertEqual({cid for cid, doc in self.log.keys() - self.base.keys()}, {88, 871, 1291})
        self.assertTrue(self.audited.keys() <= self.base.keys())
        for k, entry in self.log.items():
            self.assertTrue(entry["reason"])
            if k not in self.base:
                self.assertEqual(entry["action"], "skip_removed")
                continue
            self.assertEqual(entry["before"], [self.base[k]["label"], self.base[k]["evidence_sets"]])
            if k not in self.audited:
                self.assertEqual(entry["action"], "exclude")
                self.assertIsNone(entry["after"])
            else:
                row = self.audited[k]
                self.assertEqual(entry["after"], [row["label"], row["evidence_sets"]])

    def test_published_rechecks_and_reconciliations(self):
        for k, r in self.tables["previous_decisions"].items():
            if k[0] in {164, 165, 933}:
                self.assertNotIn(k, self.audited)
                self.assertEqual(self.log[k]["skipped_proposal"], "CONTRADICT")
            else:
                self.assertEqual(self.audited[k]["label"], r["prior_discussion_disposition"])
        self.assertEqual(self.audited[1386, 306006]["evidence_sets"], [[3, 4]])
        self.assertEqual(self.audited[98, 6540064]["evidence_sets"], [[12], [16]])
        self.assertEqual(self.audited[119, 14606752]["evidence_sets"], [[8]])
        self.assertEqual(self.audited[1229, 1676568]["evidence_sets"], [[4, 5, 6]])
        self.assertEqual(self.audited[432, 8002887]["evidence_sets"], [[3], [3, 5]])

    def test_proposal_accounting_and_flags(self):
        for k, p in self.tables["proposed_corrections"].items():
            self.assertEqual(self.log[k]["action"], p["action"])
            self.assertEqual(self.audited[k]["label"], p["proposed_label"])
            if p["proposed_label"] != "NEI":
                self.assertIn(p["proposed_evidence_indexes"], self.audited[k]["evidence_sets"])
        for k in self.tables["exclusions"]:
            self.assertNotIn(k, self.audited)
        for k in self.tables["review_queue"]:
            if self.base[k]["official_label"] is None:
                self.assertNotIn(k, self.audited)
            elif k in self.audited:
                self.assertTrue(self.audited[k]["open_flag"])
                self.assertEqual(self.audited[k]["label"], self.base[k]["label"])
        self.assertNotIn((780, 8246922), self.audited)
        self.assertIn((780, 24338780), self.audited)
        self.assertIn((787, 4740447), self.audited)
        self.assertNotIn((788, 4740447), self.audited)

    def test_evidence_bounds_and_nei(self):
        lengths = {d["doc_id"]: len(d["abstract"])
                   for d in step2.read_lines(self.step / "corpus.jsonl")}
        for row in self.audited.values():
            self.assertEqual(row["label"] == "NEI", not row["evidence_sets"])
            for alternative in row["evidence_sets"]:
                self.assertTrue(alternative)
                for i in alternative:
                    self.assertTrue(0 <= i < lengths[row["doc_id"]])
        for label, sets in [("NEI", [[0]]), ("SUPPORT", [[]]), ("CONTRADICT", [[1]])]:
            with self.assertRaises(ValueError):
                step2.validate(dict(self.base[85, 7521113], label=label, evidence_sets=sets), 1)

    def test_duplicate_or_competing_edits_stop_the_build(self):
        original = self.base[85, 7521113]
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            step2.unique([original, original], step2.key)
        tables = dict(self.tables, proposed_corrections={(85, 7521113): {}, (86, 7521113): {}})
        with self.assertRaisesRegex(ValueError, "Competing"):
            step2.decision(original, tables)
