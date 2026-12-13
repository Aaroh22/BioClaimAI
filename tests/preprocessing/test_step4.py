"""Check Step 4 sentence records against the cleaned abstracts and Step 2 annotations."""
import json
import unittest
from collections import Counter, defaultdict

from scripts.preprocessing import step2, step4


class StepFour(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        first = step4.DATA / "step1"
        second = step4.DATA / "step2"
        cls.out = step4.DATA / "step4"
        cls.report = json.loads((cls.out / "report.json").read_text())
        cls.docs = {r["doc_id"]: r["abstract"] for r in step2.read_lines(first / "corpus.jsonl")}
        cls.groups = {r["claim_id"]: r["group_id"] for r in step2.read_lines(first / "claim_groups.jsonl")}
        cls.decisions = {step2.key(r): r for r in step2.read_lines(second / "decisions.jsonl")}
        cls.pairs = {}
        cls.rows = {}
        for version in ("baseline", "audited"):
            pairs = step2.read_lines(second / f"{version}.jsonl")
            cls.pairs[version] = {step2.key(pair): pair for pair in pairs}
            cls.rows[version] = step2.read_lines(cls.out / f"{version}_evidence_extraction.jsonl")

    def test_complete_sentence_coverage_and_labels(self):
        for version, rows in self.rows.items():
            by_pair = defaultdict(list)
            for row in rows:
                by_pair[step2.key(row)].append(row)
            self.assertEqual(by_pair.keys(), self.pairs[version].keys())
            for key, pair in self.pairs[version].items():
                abstract = self.docs[pair["doc_id"]]
                records = by_pair[key]
                self.assertEqual([r["sentence_index"] for r in records], list(range(len(abstract))))
                self.assertEqual([r["sentence"] for r in records], abstract)
                for i, row in enumerate(records):
                    annotated = any(i in alternative for alternative in pair["evidence_sets"])
                    self.assertIs(type(row["label"]), int)
                    self.assertEqual(row["label"], int(annotated))
                    self.assertIs(row["metadata"]["provisional_negative"], not annotated)

    def test_provenance_and_group_ids(self):
        for version, rows in self.rows.items():
            for row in rows:
                key = step2.key(row)
                pair = self.pairs[version][key]
                decision = self.decisions[key]
                meta = row["metadata"]
                self.assertEqual(row["claim"], pair["claim"])
                self.assertEqual(row["source_ids"], pair["source_ids"])
                self.assertEqual(row["group_id"], self.groups[row["claim_id"]])
                self.assertEqual(meta["version"], version)
                self.assertEqual(meta["annotation_label"], pair["label"])
                self.assertEqual(meta["official_label"], pair["official_label"])
                self.assertEqual(meta["open_flag"], pair.get("open_flag"))
                self.assertEqual(meta["audit_pair_ids"], decision["pair_ids"])
                self.assertEqual(meta["evidence_sets"], pair["evidence_sets"])
                self.assertEqual(meta["original_evidence_sets"], decision["before"][1])
                action = decision["action"] if version == "audited" else "baseline"
                self.assertEqual(meta["annotation_action"], action)

    def test_nei_has_only_provisional_negatives(self):
        for version, label, expected in [("baseline", "NEI_CANDIDATE", 2901), ("audited", "NEI", 2775)]:
            rows = [r for r in self.rows[version] if r["metadata"]["annotation_label"] == label]
            self.assertEqual(len(rows), expected)
            for row in rows:
                self.assertEqual(row["label"], 0)
                self.assertEqual(row["metadata"]["evidence_sets"], [])
                self.assertEqual(row["metadata"]["provisional"], version == "baseline")
            if version == "audited":
                # Even the old evidence for a pair corrected to NEI must receive label 0.
                self.assertTrue(any(r["metadata"]["original_evidence_sets"] for r in rows))

    def test_shared_indices_and_joint_evidence(self):
        for key, expected in [((432, 8002887), [3, 5]), ((2, 13734012), [2, 4]),
                              ((98, 6540064), [12, 16])]:
            positives = [r["sentence_index"] for r in self.rows["audited"]
                         if step2.key(r) == key and r["label"] == 1]
            self.assertEqual(positives, expected)

    def test_equal_sentence_text_at_different_positions(self):
        pair = self.pairs["baseline"][2, 13734012]
        group = {"group_id": 2, "source_ids": [2]}
        decision = self.decisions[2, 13734012]
        rows = list(step4.sentence_records(pair, ["Same."] * 5, group, decision, "baseline"))
        self.assertEqual([r["label"] for r in rows], [0, 0, 0, 0, 1])
        with self.assertRaisesRegex(ValueError, "Invalid sentence set"):
            list(step4.sentence_records(pair, ["Same."] * 4, group, decision, "baseline"))

    def test_report_and_deterministic_rebuild(self):
        files, report = step4.build()
        self.assertEqual(set(files), {"baseline_evidence_extraction.jsonl",
                                      "audited_evidence_extraction.jsonl"})
        self.assertEqual({p.name for p in self.out.iterdir() if not p.name.startswith(".")},
                         set(files) | {"report.json"})
        self.assertEqual(report, self.report)
        for version, pairs, positive, negative in [("baseline", 912, 1022, 7354),
                                                   ("audited", 833, 958, 6697)]:
            rows = self.rows[version]
            self.assertEqual(files[f"{version}_evidence_extraction.jsonl"], rows)
            self.assertEqual(Counter(r["label"] for r in rows), {0: negative, 1: positive})
            stats = report[version]
            self.assertEqual(stats["records"], positive + negative)
            self.assertEqual(stats["positive"], positive)
            self.assertEqual(stats["negative"], negative)
            self.assertEqual(stats["negatives_per_positive"], round(negative / positive, 2))
            self.assertEqual(stats["covered_pairs"], pairs)
            self.assertEqual(stats["pair_coverage_percent"], 100)
