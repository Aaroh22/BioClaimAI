"""Check Step 5 against the original Step 1 groups and all six input files."""

import json
import shutil
import unittest
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.preprocessing import step1, step2, step5


class StepFive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = step5.DATA
        cls.out = cls.data / "step5"
        cls.report = json.loads((cls.out / "report.json").read_text())
        mapping = json.loads((cls.out / "group_assignments.json").read_text())
        cls.assignment = {int(group): part for group, part in mapping.items()}
        cls.groups = {r["claim_id"]: r for r in step2.read_lines(cls.data / "step1/claim_groups.jsonl")}
        cls.inputs = {path.name: path for folder in ("step3", "step4")
                      for path in (cls.data / folder).glob("*.jsonl")}

    def test_exact_output_files_and_all_groups(self):
        self.assertEqual(len(self.inputs), 6)
        self.assertEqual({p.name for p in self.out.iterdir()},
                         {"train", "validation", "group_assignments.json", "report.json"})
        for part in ("train", "validation"):
            self.assertEqual({p.name for p in (self.out / part).iterdir()}, set(self.inputs))
        self.assertEqual(set(self.assignment), {g["group_id"] for g in self.groups.values()})
        self.assertEqual(Counter(self.assignment.values()), {"train": 392, "validation": 98})
        self.assertEqual(self.report["groups"], Counter(self.assignment.values()))
        self.assertEqual(self.report["seed"], 42)

    def test_every_input_row_is_preserved_once(self):
        # Compare complete rows, including evidence, metadata and weights.
        # Count repeated rows too, so a duplicate cannot hide a missing record.
        for name, path in self.inputs.items():
            original = path.read_bytes().splitlines()
            train = (self.out / "train" / name).read_bytes().splitlines()
            validation = (self.out / "validation" / name).read_bytes().splitlines()
            self.assertEqual(len(original), step5.INPUTS[str(path.relative_to(self.data))])
            self.assertEqual(len(train) + len(validation), len(original), name)
            self.assertEqual(Counter(train + validation), Counter(original), name)

    def test_consistent_partitions_and_zero_internal_overlap(self):
        seen = {part: defaultdict(set) for part in ("train", "validation")}
        for part, ids in seen.items():
            for name in self.inputs:
                for row in step2.read_lines(self.out / part / name):
                    claim = row["claim_id"]
                    group = self.groups[claim]["group_id"]
                    self.assertEqual(row["group_id"], group)
                    self.assertEqual(self.assignment[group], part)
                    text = row["claim"] if "claim" in row else row["hypothesis"]
                    ids["group_ids"].add(group)
                    ids["claim_ids"].add(claim)
                    ids["normalized_claim_texts"].add(step1.normalize(text))
                    ids["source_ids"].update(row["source_ids"])
                    ids["document_ids"].add(row["doc_id"])
                    ids["claim_document_pairs"].add(step2.key(row))

        for key, values in seen["train"].items():
            self.assertFalse(values & seen["validation"][key], key)
            self.assertEqual(self.report["internal_overlap"][key], 0)
        self.assertEqual(seen["train"]["claim_ids"] | seen["validation"]["claim_ids"], set(self.groups))
        self.assertTrue(self.report["consistent_group_assignments"])

    def test_all_referenced_papers_and_sources_stay_together(self):
        # Check references directly in Step 1, including IDs merged during cleaning.
        owners = {}
        for claim in step2.read_lines(self.data / "step1/claims_train.jsonl"):
            group = self.groups[claim["id"]]
            part = self.assignment[group["group_id"]]
            for paper in step1.documents(claim):
                self.assertEqual(owners.setdefault(("paper", paper), part), part)
            for source in group["source_ids"]:
                self.assertEqual(owners.setdefault(("source", source), part), part)

    def test_report_and_class_proportions(self):
        for name, path in self.inputs.items():
            original = step2.read_lines(path)
            totals = Counter(str(r["label"]) for r in original)
            stats = self.report["datasets"][name]
            self.assertEqual(stats["input"], len(original))
            for part, target in (("train", 0.8), ("validation", 0.2)):
                rows = step2.read_lines(self.out / part / name)
                counts = Counter(str(r["label"]) for r in rows)
                self.assertEqual(stats[part]["records"], len(rows))
                self.assertEqual(stats[part]["classes"], counts)
                self.assertEqual(stats[part]["percent"], round(100 * len(rows) / len(original), 2))
                self.assertAlmostEqual(len(rows) / len(original), target, delta=0.02)
                for label, total in totals.items():
                    self.assertAlmostEqual(counts[label] / total, target, delta=0.05)

    def test_rebuild_without_official_data_or_match_records(self):
        # Rebuild in a temporary folder so the real output files stay untouched.
        with TemporaryDirectory() as temp:
            data = Path(temp)
            for path in [self.data / "step1/claim_groups.jsonl", *self.inputs.values()]:
                target = data / path.relative_to(self.data)
                target.parent.mkdir(exist_ok=True)
                shutil.copyfile(path, target)
            step5.run(data)
            for path in self.out.rglob("*"):
                if path.is_file():
                    rebuilt = data / "step5" / path.relative_to(self.out)
                    self.assertEqual(rebuilt.read_bytes(), path.read_bytes(), path.name)
