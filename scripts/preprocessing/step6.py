# Step 6: Check the training and validation files before exporting them.
# Look up the original claims, papers and annotations to check every example.
# Keep the split chosen in Step 5. Copy the files without rewriting their rows.
# Save the counts and fingerprints so we can check the export again later.

import hashlib
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from . import step1, step2, step3, step4, step5
else:
    import step1
    import step2
    import step3
    import step4
    import step5

DATA = step5.DATA
# Each tuple gives the expected training count followed by the validation count.
EXPECTED = {
    "baseline_full_abstract.jsonl": (733, 179),
    "baseline_evidence_only.jsonl": (1043, 262),
    "audited_full_abstract.jsonl": (670, 163),
    "audited_evidence_only.jsonl": (942, 232),
    "baseline_evidence_extraction.jsonl": (6719, 1657),
    "audited_evidence_extraction.jsonl": (6155, 1500),
}
LABELS = {
    "nli": {"CONTRADICT": 0, "NEI": 1, "SUPPORT": 2},
    "evidence_extraction": {"non_annotated": 0, "annotated_evidence": 1},
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def fingerprint(content):
    return hashlib.sha256(content).hexdigest()


def check_sources(data, raw, groups):
    first = data / "step1"
    second = data / "step2"
    # Step 2 recorded the Step 1 fingerprints, including its report.
    for name, digest in read_json(second / "report.json")["step1_sha256"].items():
        step2.check(fingerprint((first / name).read_bytes()) == digest, f"Step 1 changed: {name}")

    # For official dev and test we only need to compare file fingerprints.
    hashes = read_json(first / "report.json")["input_sha256"]
    original = {"corpus.jsonl", "claims_train.jsonl", "claims_dev.jsonl", "claims_test.jsonl"}
    step2.check(hashes.keys() == original, "Incomplete raw file fingerprints")
    for name, digest in hashes.items():
        step2.check(fingerprint((raw / name).read_bytes()) == digest, f"Raw file changed: {name}")

    claims = step2.unique(step2.read_lines(raw / "claims_train.jsonl"), lambda r: r["id"])
    papers = step2.unique(step2.read_lines(raw / "corpus.jsonl"), lambda r: r["doc_id"])
    for paper in step2.read_lines(first / "corpus.jsonl"):
        doc = paper["doc_id"]
        step2.check(paper["abstract"] == papers[doc]["abstract"], f"Abstract changed for {doc}")

    # Two merged claims can cite different papers. Check the original IDs
    # separately for each paper instead of assuming they all cited it.
    for version in ("baseline", "audited"):
        for pair in step2.read_lines(second / f"{version}.jsonl"):
            cid, doc = step2.key(pair)
            sources = groups[cid]["source_ids"]
            expected = [s for s in sources if doc in step1.documents(claims[s])]
            step2.check(expected and pair["source_ids"] == expected, f"Bad sources for {(cid, doc)}")
            step2.check(pair["claim"] == claims[cid]["claim"] and pair["claim"].strip()
                        and all(claims[s]["claim"] == pair["claim"] for s in expected),
                        f"Claim text changed for {(cid, doc)}")
    return hashes


def record_key(row):
    # A full abstract appears once. For the same claim and paper we can also
    # have separate evidence alternatives or one row per sentence.
    if "sentence_index" in row:
        return step2.key(row), row["sentence_index"]
    return step2.key(row), row["metadata"].get("alternative_number")


def compare_rows(expected, rows, name):
    # Checking keys catches a missing row replaced by a duplicate even when
    # the file still has the right length. Then check every field and type.
    actual = step2.unique(rows, record_key)
    step2.check(len(actual) == len(expected), f"Wrong record count in {name}")
    for row in expected:
        key = record_key(row)
        step2.check(key in actual, f"Missing record {key} in {name}")
        step2.check(json.dumps(row, sort_keys=True) == json.dumps(actual[key], sort_keys=True),
                    f"Record {key} differs from its source in {name}")


def validate(data=DATA, raw=step1.DATA / "raw/scifact"):
    groups = step2.unique(step2.read_lines(data / "step1/claim_groups.jsonl"), lambda r: r["claim_id"])
    hashes = check_sources(data, raw, groups)
    source = data / "step5"
    previous = read_json(source / "report.json")
    mapping = read_json(source / "group_assignments.json")
    assignment = {int(group): part for group, part in mapping.items()}
    step2.check(previous["seed"] == 42, "Unexpected Step 5 seed")
    step2.check(set(assignment) == {g["group_id"] for g in groups.values()}
                and Counter(assignment.values()) == {"train": 392, "validation": 98},
                "Wrong Step 5 group assignments")

    # These functions only build references in memory. They check the Step 2
    # decisions and recreate each passage, alternative, weight and sentence label.
    step2.check(step3.LABELS == LABELS["nli"], "NLI label mapping changed")
    references = step3.build(data)
    references.update(step4.build(data)[0])
    splits = {part: {} for part in step5.PARTS}
    files = {}
    totals = Counter()
    for name, counts in EXPECTED.items():
        extraction = name.endswith("_evidence_extraction.jsonl")
        task = "evidence_extraction" if extraction else "nli"
        original = data / ("step4" if extraction else "step3") / name
        compare_rows(references[name], step2.read_lines(original), str(original))
        combined = []
        for part, count in zip(step5.PARTS, counts):
            path = f"{part}/{name}"
            content = (source / path).read_bytes()
            rows = [json.loads(line) for line in content.splitlines()]
            step2.check(len(rows) == count, f"Expected {count} records in {path}")
            splits[part][name] = rows
            combined.extend(rows)
            totals[part] += len(rows)
            files[path] = {
                "task": task, "records": len(rows),
                "class_distribution": dict(Counter(r["label"] for r in rows)),
                "sha256": fingerprint(content),
            }
        compare_rows(references[name], combined, name)

    # Check the saved split across all six datasets together. No groups move.
    overlap = step5.validate(splits, groups, assignment)
    total = sum(totals.values())
    step2.check(total == 20255, "Expected 20,255 records")
    manifest = {"split_seed": previous["seed"], "label_mappings": LABELS,
                "total_records": total, "files": files}
    report = {
        "status": "passed", "records_checked": total, "records_by_split": dict(totals),
        "raw_sha256_verified": hashes, "groups_by_split": dict(Counter(assignment.values())),
        "internal_overlap": overlap, "missing_records": 0, "duplicate_records": 0,
        "checks_passed": [
            "Original claim text, paper sentences, source IDs and group IDs",
            "Step 2 labels, evidence sets and annotation metadata",
            "NLI passages, sentence indices, alternatives and weights",
            "Sentence coverage and binary evidence labels",
            "Step 3 and 4 row coverage and Step 5 split assignments",
        ],
        "limitations": [
            "Semantic overlap with official dev or test claims may remain.",
            "AI-assisted audit corrections lack independent expert verification.",
            "Baseline NEI candidates are provisional.",
            "Unannotated sentences are provisional negatives.",
            "Evidence-only NLI provides annotated evidence for SUPPORT and CONTRADICT. "
            "Different input selection for NEI may allow shortcut learning.",
        ],
    }
    return manifest, report


def run(data=DATA, raw=step1.DATA / "raw/scifact"):
    manifest, report = validate(data, raw)
    out = data / "final"
    # Prepare the entire export before replacing any files from a previous run.
    with TemporaryDirectory(dir=data) as temp:
        stage = Path(temp)
        for part in step5.PARTS:
            (stage / part).mkdir()
        for path, info in manifest["files"].items():
            content = (data / "step5" / path).read_bytes()
            step2.check(fingerprint(content) == info["sha256"], f"Input changed during export: {path}")
            (stage / path).write_bytes(content)
            step2.check((stage / path).read_bytes() == content, f"Copy failed: {path}")

        report["identical_files_verified"] = len(manifest["files"])
        for name, result in [("manifest.json", manifest), ("validation_report.json", report)]:
            text = json.dumps(result, indent=2, sort_keys=True)
            (stage / name).write_text(text + "\n", encoding="utf-8", newline="\n")
        for part in step5.PARTS:
            (out / part).mkdir(parents=True, exist_ok=True)
        for path in [*manifest["files"], "manifest.json", "validation_report.json"]:
            (stage / path).replace(out / path)
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
