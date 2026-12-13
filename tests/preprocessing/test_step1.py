"""Run from the repository root after generating Step 1 outputs."""
import hashlib
import json
import unittest

from scripts.preprocessing import step1


def read(folder, name):
    with (folder / f"{name}.jsonl").open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


class Rules(unittest.TestCase):
    def test_only_normalized_matches_removed(self):
        rows = [{"id": 1, "claim": "  A   rises. "}, {"id": 2, "claim": "A falls."}]
        kept, _, removed = step1.clean_train(rows, {"a rises."})
        self.assertEqual(removed, [1])
        self.assertEqual(kept, rows[1:])

    def test_union_preserves_disjoint_citations_and_alternatives(self):
        a = {"sentences": [0], "label": "SUPPORT"}
        b = {"sentences": [2], "label": "SUPPORT"}
        rows = [
            dict(id=2, claim="Same", cited_doc_ids=[4], evidence={"3": [a]}),
            dict(id=1, claim="Same", cited_doc_ids=[5], evidence={"3": [a, b], "6": [b]}),
        ]
        kept, sources, _ = step1.clean_train(rows, set())
        self.assertEqual(sources, {1: [1, 2]})
        self.assertEqual(kept[0]["cited_doc_ids"], [4, 5])
        self.assertEqual(kept[0]["evidence"], {"3": [a, b], "6": [b]})
        rows[0]["evidence"]["3"] = [dict(a, label="CONTRADICT")]
        with self.assertRaisesRegex(ValueError, "Conflicting labels"):
            step1.clean_train(rows, set())

    def test_near_and_document_links_are_transitive(self):
        rows = [
            dict(id=1, claim="Exposure increases the measured outcome.", cited_doc_ids=[1], evidence={}),
            dict(id=2, claim="Exposure decreases the measured outcome.", cited_doc_ids=[2], evidence={}),
            dict(id=3, claim="Other text", cited_doc_ids=[], evidence={"2": []}),
            dict(id=4, claim="Independent", cited_doc_ids=[3], evidence={}),
        ]
        pairs = step1.compare({"train": rows})
        self.assertEqual([p["kind"] for p in pairs], ["near"])
        kept, sources, _ = step1.clean_train(rows, set())
        groups = step1.claim_groups(kept, sources, pairs)
        self.assertEqual([g["group_id"] for g in groups], [1, 1, 1, 4])


class SciFact(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = step1.DATA / "raw/scifact"
        cls.out = step1.DATA / "processed/scifact/step1"
        cls.before = read(cls.raw, "claims_train")
        cls.after = read(cls.out, "claims_train")
        cls.report = json.loads((cls.out / "report.json").read_text())

    def test_corpus_and_indices(self):
        docs = read(self.raw, "corpus")
        kept = read(self.out, "corpus")
        self.assertEqual((len(docs), len(kept)), (5183, 5180))
        self.assertEqual(kept, [r for r in docs if r["doc_id"] not in {12207167, 36271512, 86217760}])
        step1.validate(self.after, {d["doc_id"]: d for d in kept})

    def test_original_records_and_all_nonoverlapping_pairs(self):
        held = {" ".join(r["claim"].lower().split()) for split in ("dev", "test")
                for r in read(self.raw, "claims_" + split)}
        safe = [r for r in self.before if " ".join(r["claim"].lower().split()) not in held]
        self.assertEqual({r["id"] for r in self.before if r not in safe}, {88, 871, 1291})
        self.assertEqual(self.after, [r for r in safe if r["id"] not in {86, 90}])
        self.assertEqual(len({r["claim"] for r in self.after}), 804)

        def relationships(rows):
            return {(r["claim"], d) for r in rows
                    for d in set(r["cited_doc_ids"]) | set(map(int, r["evidence"]))}

        self.assertEqual(relationships(safe), relationships(self.after))
        self.assertEqual(len(relationships(self.after)), 912)

    def test_matches_and_group_coverage(self):
        groups = read(self.out, "claim_groups")
        group = {g["claim_id"]: g["group_id"] for g in groups}
        self.assertEqual(set(group), {r["id"] for r in self.after})
        self.assertEqual(len(set(group.values())), 490)
        self.assertEqual([g["source_ids"] for g in groups if len(g["source_ids"]) > 1],
                         [[85, 86], [89, 90]])
        owner = {}
        for row in self.after:
            for doc in step1.documents(row):
                gid = group[row["id"]]
                self.assertEqual(owner.setdefault(doc, gid), gid)
        pairs = read(self.out, "claim_matches")
        self.assertEqual(pairs, step1.compare({s: read(self.raw, "claims_" + s)
                                              for s in step1.SPLITS}))
        for p in pairs:
            if p["left_split"] == p["right_split"] == "train":
                a, b = p["left_id"], p["right_id"]
                if a in group and b in group:
                    self.assertEqual(group[a], group[b])

    def test_report_and_input_integrity(self):
        for name, digest in self.report["input_sha256"].items():
            self.assertEqual(hashlib.sha256((self.raw / name).read_bytes()).hexdigest(), digest)
        self.assertEqual(self.report["remaining_exact_train_eval_matches"], 0)
        self.assertEqual(self.report["before"]["train_claim_doc_pairs"], 919)
        self.assertEqual(self.report["after"]["train_claim_doc_pairs"], 912)
        for split in ("dev", "test"):
            self.assertEqual(len(read(self.raw, "claims_" + split)), 300)
            self.assertFalse((self.out / f"claims_{split}.jsonl").exists())
