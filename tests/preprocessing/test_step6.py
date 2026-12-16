"""Verify the exported files and check that Step 6 catches broken inputs."""

import hashlib
import json
import unittest
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.preprocessing import step1, step2, step6


class StepSix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = step6.DATA
        cls.out = cls.data / "final"
        cls.manifest = step6.read_json(cls.out / "manifest.json")
        cls.report = step6.read_json(cls.out / "validation_report.json")
        cls.groups = step6.read_json(cls.data / "step5/group_assignments.json")
        cls.docs = {r["doc_id"]: r["abstract"] for r in step2.read_lines(step1.DATA / "raw/scifact/corpus.jsonl")}
        cls.pairs = {}
        for version in ("baseline", "audited"):
            rows = step2.read_lines(cls.data / "step2" / f"{version}.jsonl")
            cls.pairs[version] = {step2.key(r): r for r in rows}

    def test_file_layout_counts_and_fingerprints(self):
        files = self.manifest["files"]
        self.assertEqual(set(files), {f"{part}/{name}" for part in ("train", "validation")
                                      for name in step6.EXPECTED})
        # Finder can add .DS_Store when someone opens the export folder on macOS.
        paths = {str(p.relative_to(self.out)) for p in self.out.rglob("*")
                 if p.is_file() and p.name != ".DS_Store"}
        self.assertEqual(paths, set(files) | {"manifest.json", "validation_report.json"})
        self.assertEqual(self.manifest["split_seed"], 42)
        self.assertEqual(self.manifest["total_records"], 20255)
        self.assertEqual(self.manifest["label_mappings"]["nli"], {"CONTRADICT": 0, "NEI": 1, "SUPPORT": 2})
        self.assertEqual(self.manifest["label_mappings"]["evidence_extraction"],
                         {"non_annotated": 0, "annotated_evidence": 1})
        for path, info in files.items():
            content = (self.out / path).read_bytes()
            self.assertEqual(content, (self.data / "step5" / path).read_bytes())
            self.assertEqual(hashlib.sha256(content).hexdigest(), info["sha256"])
            labels = Counter(str(json.loads(line)["label"]) for line in content.splitlines())
            self.assertEqual(labels, info["class_distribution"])
            self.assertEqual(sum(labels.values()), info["records"])
            part, name = path.split("/")
            self.assertEqual(info["records"], step6.EXPECTED[name][0 if part == "train" else 1])

    def test_nli_inputs_alternatives_and_weights(self):
        labels = {"CONTRADICT": 0, "NEI": 1, "NEI_CANDIDATE": 1, "SUPPORT": 2}
        for path in self.manifest["files"]:
            if path.endswith("_extraction.jsonl"):
                continue
            part, name = path.split("/")
            pairs = self.pairs[name.split("_")[0]]
            by_pair = defaultdict(list)
            for row in step2.read_lines(self.out / path):
                key = step2.key(row)
                pair = pairs[key]
                abstract = self.docs[row["doc_id"]]
                indices = row["sentence_indices"]
                self.assertEqual(self.groups[str(row["group_id"])], part)
                self.assertEqual(row["hypothesis"], pair["claim"])
                self.assertEqual(row["source_ids"], pair["source_ids"])
                self.assertEqual(row["label"], labels[pair["label"]])
                self.assertEqual(row["metadata"]["evidence_sets"], pair["evidence_sets"])
                self.assertTrue(indices and all(0 <= i < len(abstract) for i in indices))
                self.assertEqual(row["premise"], " ".join(abstract[i] for i in indices))
                by_pair[key].append(row)

            for key, rows in by_pair.items():
                sets = pairs[key]["evidence_sets"]
                if name.endswith("_full_abstract.jsonl"):
                    self.assertEqual([r["sentence_indices"] for r in rows], [list(range(len(self.docs[key[1]])))])
                elif sets:
                    self.assertCountEqual([r["sentence_indices"] for r in rows], sets)
                else:
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(len(rows[0]["sentence_indices"]), 1)
                for row in rows:
                    self.assertAlmostEqual(row["weight"], 1 / len(rows))
                self.assertAlmostEqual(sum(r["weight"] for r in rows), 1)

    def test_sentence_labels_against_step_two(self):
        for version, pairs in self.pairs.items():
            seen = defaultdict(list)
            for part in ("train", "validation"):
                path = self.out / part / f"{version}_evidence_extraction.jsonl"
                for row in step2.read_lines(path):
                    key = step2.key(row)
                    pair = pairs[key]
                    index = row["sentence_index"]
                    seen[key].append(index)
                    self.assertEqual(self.groups[str(row["group_id"])], part)
                    self.assertEqual(row["claim"], pair["claim"])
                    self.assertEqual(row["sentence"], self.docs[key[1]][index])
                    marked = any(index in s for s in pair["evidence_sets"])
                    self.assertEqual(row["label"], int(marked))
                    self.assertIs(row["metadata"]["provisional_negative"], not marked)
            self.assertEqual(seen.keys(), pairs.keys())
            for key, indices in seen.items():
                self.assertCountEqual(indices, range(len(self.docs[key[1]])))

    def test_validation_summary_and_raw_fingerprints(self):
        self.assertEqual(self.report["records_by_split"], {"train": 16262, "validation": 3993})
        self.assertEqual(self.report["identical_files_verified"], 12)
        self.assertEqual(self.report["records_checked"], 20255)
        self.assertEqual(len(self.report["internal_overlap"]), 6)
        self.assertFalse(any(self.report["internal_overlap"].values()))
        raw = step1.DATA / "raw/scifact"
        hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in raw.glob("*.jsonl")}
        self.assertEqual(self.report["raw_sha256_verified"], hashes)
        self.assertEqual(hashes, step6.read_json(self.data / "step1/report.json")["input_sha256"])

    def test_bad_rows_are_rejected(self):
        rows = step2.read_lines(self.out / "train/baseline_evidence_only.jsonl")[:2]
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            step6.compare_rows(rows, [rows[0], rows[0]], "duplicate")
        with self.assertRaisesRegex(ValueError, "count"):
            step6.compare_rows(rows, rows[:1], "missing")
        for field, value in [("source_ids", []), ("weight", 0), ("label", 7),
                             ("sentence_indices", [-1]), ("premise", ""), ("metadata", {})]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                step6.compare_rows(rows, [dict(rows[0], **{field: value}), rows[1]], field)

    def test_reproducible_export_and_failed_raw_check(self):
        # Use a temporary output folder. The earlier steps are only read.
        with TemporaryDirectory() as temp:
            data = Path(temp)
            for n in range(1, 6):
                folder = f"step{n}"
                (data / folder).symlink_to(self.data / folder, target_is_directory=True)
            step6.run(data)
            for path in self.out.rglob("*"):
                if path.is_file() and path.name != ".DS_Store":
                    other = data / "final" / path.relative_to(self.out)
                    self.assertEqual(other.read_bytes(), path.read_bytes(), path.name)

            # A different dev file must stop the export before any replacement.
            raw = data / "raw"
            raw.mkdir()
            for name in self.report["raw_sha256_verified"]:
                if name == "claims_dev.jsonl":
                    (raw / name).write_bytes(b"changed")
                else:
                    (raw / name).symlink_to(step1.DATA / "raw/scifact" / name)
            with self.assertRaisesRegex(ValueError, "Raw file changed: claims_dev"):
                step6.run(data, raw)
            self.assertEqual(step6.read_json(data / "final/manifest.json"), self.manifest)
