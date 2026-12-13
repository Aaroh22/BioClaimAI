"""Check the four Step 3 files against the Step 1 abstracts and Step 2 pairs."""
import json
import unittest
from collections import Counter, defaultdict

from scripts.preprocessing import step2, step3


class StepThree(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        first = step3.DATA / "step1"
        second = step3.DATA / "step2"
        cls.output = step3.DATA / "step3"
        cls.report = json.loads((cls.output / "report.json").read_text())
        cls.docs = {r["doc_id"]: r["abstract"] for r in step2.read_lines(first / "corpus.jsonl")}
        cls.groups = {r["claim_id"]: r["group_id"] for r in step2.read_lines(first / "claim_groups.jsonl")}
        cls.decisions = {step2.key(r): r for r in step2.read_lines(second / "decisions.jsonl")}
        cls.pairs = {}
        cls.files = {}
        for version in ("baseline", "audited"):
            rows = step2.read_lines(second / f"{version}.jsonl")
            cls.pairs[version] = {step2.key(r): r for r in rows}
            for kind in ("full_abstract", "evidence_only"):
                name = f"{version}_{kind}.jsonl"
                cls.files[name] = step2.read_lines(cls.output / name)

    def test_exactly_four_files_and_expected_labels(self):
        expected = {
            "baseline_full_abstract.jsonl": (912, [194, 351, 367]),
            "baseline_evidence_only.jsonl": (1305, [341, 351, 613]),
            "audited_full_abstract.jsonl": (833, [178, 326, 329]),
            "audited_evidence_only.jsonl": (1174, [298, 326, 550]),
        }
        self.assertEqual({p.name for p in self.output.glob("*.jsonl")}, set(expected))
        self.assertEqual(set(self.report["datasets"]), set(expected))
        for name, (count, labels) in expected.items():
            rows = self.files[name]
            self.assertEqual(len(rows), count)
            self.assertEqual(Counter(r["label"] for r in rows), dict(enumerate(labels)))

    def test_full_abstracts(self):
        for version, pairs in self.pairs.items():
            rows = self.files[f"{version}_full_abstract.jsonl"]
            self.assertCountEqual(map(step2.key, rows), pairs.keys())
            for row in rows:
                abstract = self.docs[row["doc_id"]]
                self.assertEqual(row["sentence_indices"], list(range(len(abstract))))
                self.assertEqual(row["premise"], " ".join(abstract))
                self.assertEqual(row["metadata"]["selection_method"], "full_abstract")
                self.assertEqual(row["weight"], 1)

    def test_all_annotated_alternatives_and_weights(self):
        for version, pairs in self.pairs.items():
            by_pair = defaultdict(list)
            for row in self.files[f"{version}_evidence_only.jsonl"]:
                by_pair[step2.key(row)].append(row)
            self.assertEqual(by_pair.keys(), pairs.keys())
            for key, rows in by_pair.items():
                sets = pairs[key]["evidence_sets"]
                self.assertAlmostEqual(sum(row["weight"] for row in rows), 1)
                if sets:
                    self.assertEqual([r["sentence_indices"] for r in rows], sets)
                    for number, row in enumerate(rows, start=1):
                        meta = row["metadata"]
                        self.assertEqual(meta["selection_method"], "annotated")
                        self.assertEqual(meta["alternative_number"], number)
                        self.assertEqual(meta["alternative_count"], len(sets))
                        self.assertAlmostEqual(row["weight"], 1 / len(sets))
                else:
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(rows[0]["label"], 1)

    def test_nei_selection(self):
        self.assertEqual(step3.select_nei("Red Fox", ["fox", "red  FOX", "Red Fox"]), (1, 1))
        self.assertEqual(step3.select_nei("abc", ["xxx", "yyy"]), (0, 0))
        for version in self.pairs:
            for row in self.files[f"{version}_evidence_only.jsonl"]:
                if row["label"] == 1:
                    index, score = step3.select_nei(row["hypothesis"], self.docs[row["doc_id"]])
                    self.assertEqual(row["sentence_indices"], [index])
                    self.assertEqual(row["metadata"]["dice_score"], score)
                    self.assertEqual(row["metadata"]["selection_method"], "lexical_nei")
                    self.assertEqual(row["metadata"]["evidence_sets"], [])

    def test_text_labels_and_provenance(self):
        mapping = {"CONTRADICT": 0, "NEI": 1, "NEI_CANDIDATE": 1, "SUPPORT": 2}
        for name, rows in self.files.items():
            version = name.split("_")[0]
            for row in rows:
                key = step2.key(row)
                pair = self.pairs[version][key]
                meta = row["metadata"]
                abstract = self.docs[row["doc_id"]]
                self.assertEqual(row["hypothesis"], pair["claim"])
                self.assertEqual(row["premise"], " ".join(abstract[i] for i in row["sentence_indices"]))
                self.assertEqual(row["group_id"], self.groups[row["claim_id"]])
                self.assertEqual(row["source_ids"], pair["source_ids"])
                self.assertEqual(row["label"], mapping[pair["label"]])
                self.assertEqual(meta["provisional"], pair["label"] == "NEI_CANDIDATE")
                self.assertEqual(meta["version"], version)
                self.assertEqual(meta["annotation_label"], pair["label"])
                self.assertEqual(meta["official_label"], pair["official_label"])
                self.assertEqual(meta["open_flag"], pair.get("open_flag"))
                self.assertEqual(meta["evidence_sets"], pair["evidence_sets"])
                self.assertEqual(meta["audit_pair_ids"], self.decisions[key]["pair_ids"])
                action = self.decisions[key]["action"] if version == "audited" else "baseline"
                self.assertEqual(meta["annotation_action"], action)

    def test_lengths_report_and_rebuild(self):
        self.assertEqual(step3.build(), self.files)
        for name, rows in self.files.items():
            stats = self.report["datasets"][name]
            lengths = [len(r["premise"]) + 1 + len(r["hypothesis"]) for r in rows]
            self.assertEqual(lengths, [r["metadata"]["input_characters"] for r in rows])
            self.assertEqual(stats["records"], len(rows))
            self.assertEqual(stats["total_weight"], len({step2.key(r) for r in rows}))
            self.assertEqual(stats["input_characters"]["max"], max(lengths))
            self.assertEqual(stats["input_characters"]["mean"], round(sum(lengths) / len(rows), 2))
