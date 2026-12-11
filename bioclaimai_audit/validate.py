#!/usr/bin/env python3
"""Verify the final audit against source files and the locked batch state."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from audit import BATCH_SIZE, LABELS, ROOT, SCHEME, STATE, load_inputs, read_jsonl
from report import load_json


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def index(rows, field):
    keyed = {row[field]: row for row in rows}
    require(len(rows) == len(keyed), f"Duplicate {field} in result ledger")
    return keyed


def check_indexes(values, document, context):
    require(all(type(n) is int and 0 <= n < len(document["abstract"]) for n in values)
            and values == sorted(set(values)), f"Invalid sentence indexes in {context}: {values}")


def validate(source):
    claims, docs, hashes, cases, batches = load_inputs(source)
    manifest = load_json(STATE / "input_manifest.json")
    resume = load_json(STATE / "checkpoint_resume.json")
    summary = load_json(ROOT / "summary.json")
    require(manifest == {"batch_size": BATCH_SIZE, "scheme": SCHEME, "input_sha256": hashes},
            "Input or queue fingerprint differs from the checkpoint")
    require(hashes == summary["input_sha256"], "Summary has different source hashes")
    for name, digest in resume["previous_state_sha256"].items():
        require(sha256((STATE / name).read_bytes()) == digest, f"Checkpoint file changed: {name}")

    truth = index(cases, "pair_id")
    results = index(read_jsonl(ROOT / "audit_results.jsonl"), "pair_id")
    require(results.keys() == truth.keys(), "Results do not cover the original pair keys")
    decisions = index(read_jsonl(STATE / "adjudication.jsonl"), "pair_id")
    batch_rows = {}
    assigned_batches = {}
    batch_counts = []
    for n, batch in enumerate(batches, 1):
        judgments = read_jsonl(STATE / f"blind_{n:02d}.jsonl")
        require(len(judgments) == len(batch), f"Batch {n} is incomplete")
        counters = Counter()
        for position, (case, entry) in enumerate(zip(batch, judgments), 1):
            key = case["pair_id"]
            require(key not in batch_rows and (entry["pair_id"], entry["batch"], entry["ordinal"])
                    == (key, n, position), f"Unexpected pair or order in batch {n}")
            batch_rows[key] = entry
            assigned_batches[key] = n
            row = results[key]
            require(all(row.get(name) == value for name, value in entry.items()),
                    f"Locked judgment altered in export: {key}")
            label = entry["blind_label"]
            require(label in LABELS.values() and entry["confidence"] in ("H", "M", "L")
                    and entry["blind_note"], f"Invalid blind judgment: {key}")
            check_indexes(entry["blind_indexes"], case["doc"], key)
            if label in ("SUPPORT", "CONTRADICT"):
                require(bool(entry["blind_indexes"]), f"Missing rationale for {key}")
            counters[row["status"]] += 1
        withheld = counters["assessment_withheld"]
        resolved = counters["adjudicated"] + counters["concordant"]
        require(resolved + withheld == len(batch), f"Adjudications incomplete in batch {n}")
        batch_counts.append({"batch": n, "pairs": len(batch), "blind_reviewed": len(batch) - withheld,
                             "resolved": resolved, "pending_blind": 0, "pending_adjudication": 0,
                             "assessment_withheld": withheld})

    require(set(STATE.glob("blind_*.jsonl")) ==
            {STATE / f"blind_{n:02d}.jsonl" for n in range(1, len(batches)+1)},
            "Unexpected locked batch files")
    require(decisions.keys() <= batch_rows.keys(), "Unknown base adjudication IDs")
    old = [row for key, row in decisions.items() if assigned_batches[key] < resume["next_batch_at_resume"]]
    require(len(old) == resume["previous_adjudication_rows"] and
            sha256(json.dumps(old, sort_keys=True, ensure_ascii=False).encode()) ==
            resume["previous_adjudication_sha256"], "Prior base adjudications changed")
    masked = {key for key, row in results.items() if row["status"] == "assessment_withheld"}
    require(masked == {key for key, row in batch_rows.items() if row["blind_label"] == "EXCLUDED"},
            "Withheld counts do not match the ledger")
    continued = set(batch_rows) - {key for key, n in assigned_batches.items()
                                  if n < resume["next_batch_at_resume"]}
    require(len(continued) == resume["pending_at_resume"], "Continuation coverage mismatch")
    require(len(masked - continued) == resume["previous_assessment_withheld"]
            and len(batch_rows) - len(continued) - len(masked - continued)
            == resume["previous_blind_reviewed"], "Checkpoint coverage mismatch")
    for key, row in results.items():
        case = truth[key]
        for field in ("claim_id", "doc_id"):
            require(row[field] == case[field], f"Original identifier altered: {key}")
        if key in masked:
            require(not ({"claim", "gold", "gold_label"} & row.keys()), f"Withheld fields exported: {key}")
            require(decisions[key]["action"] == "exclude", f"Withholding decision absent: {key}")
            continue
        require(all(row[field] == case[field] for field in ("claim", "gold", "gold_label")),
                f"Original annotation altered: {key}")
        if key in decisions:
            check_indexes(decisions[key]["adjudicated_indexes"], case["doc"], key)

    followups = index(read_jsonl(STATE / "flag_followup.jsonl"), "pair_id")
    require(set(followups) == {k for k,v in decisions.items() if v["action"] == "flag"},
            "A base review flag is missing a follow-up")
    require(len(followups) == summary["flags_revisited"], "Flag count differs from summary")
    require(Counter(v["disposition"] for v in followups.values()) == summary["flag_followup_dispositions"],
            "Flag dispositions differ from summary")
    for key, followup in followups.items():
        require(followup == results[key]["flag_followup"], f"Missing review follow-up: {key}")
        if "indexes" in followup:
            check_indexes(followup["indexes"], truth[key]["doc"], key)

    proposals = index(read_jsonl(ROOT / "proposed_corrections.jsonl"), "pair_id")
    require(set(proposals) == {k for k, r in results.items() if r.get("action") in ("label", "rationale")},
            "Proposal export differs from final adjudication")
    for key, row in proposals.items():
        original, label, indexes = row["gold_label"], row["proposed_label"], row["proposed_evidence_indexes"]
        require((label != original) == (row["action"] == "label"), f"Invalid amendment type: {key}")
        require(label in ("SUPPORT", "CONTRADICT", "NEI") and bool(indexes) == (label != "NEI"),
                f"Invalid proposed label/evidence in {key}")
        check_indexes(indexes, truth[key]["doc"], key)

    prior = index(read_jsonl(ROOT / "previous_decisions.jsonl"), "pair_id")
    require(set(prior) == {r["pair_id"] for r in cases if r["known"]}
            and all(prior[k] == results[k] for k in prior), "Inherited decisions mismatch")
    for key, row in prior.items():
        check_indexes(row["nonblind_recheck"]["indexes"], truth[key]["doc"], key)
    sample = index(read_jsonl(ROOT / "prior_sample_reconciliation.jsonl"), "pair_id")
    require(len(sample) == 25 and set(sample) ==
            {k for k, r in results.items() if r.get("in_prior_25_example_sample")},
            "Prior-sample crosswalk mismatch")
    for key, item in sample.items():
        row = results[key]
        require(row["gold_label"] == item["original_label"] and row["doc_id"] == item["doc_id"]
                and row["claim_id"] == item["claim_id"], f"Wrong sample identity/label: {key}")
        for indexes in item.get("claude_index_sets", []):
            check_indexes(indexes, truth[key]["doc"], key)
    for key, item in index(read_jsonl(ROOT / "rationale_reconciliation.jsonl"), "pair_id").items():
        kept = {tuple(indexes) for indexes in item["proposed_keep_sets"]}
        removed = {tuple(indexes) for indexes in item["proposed_remove_sets"]}
        originals = {tuple(entry["sentences"]) for entry in truth[key]["gold"]}
        require(kept and removed and kept.isdisjoint(removed) and kept | removed == originals,
                f"Sibling rationale sets do not partition the originals: {key}")

    defects = read_jsonl(ROOT / "structural_defects.jsonl")
    for row in defects:
        if row["record_type"] == "corpus_document":
            doc = docs[str(row["doc_id"])]
            check_indexes(row["sentence_indexes"], doc, row["doc_id"])
            require(row["in_paired_scope"] == any(r["doc_id"] == row["doc_id"] for r in cases),
                    "Corpus defect has incorrect scope")
        elif row["record_type"] == "claim_document_pair":
            require(all(row[field] == truth[row["pair_id"]][field] for field in ("claim_id", "doc_id")),
                    "Structural defect identity differs from source")

    with (ROOT / "coverage.csv").open(newline="", encoding="utf-8") as file:
        actual = [{key: int(value) for key, value in r.items()} for r in csv.DictReader(file)]
    require(actual == batch_counts, "CSV batch coverage does not reconcile")
    statuses = Counter(r["status"] for r in results.values())
    require(statuses == summary["statuses"] and summary["next_blind_batch"] is None,
            "Summary coverage does not reconcile")
    require(len(batch_rows) == summary["blind_judgments_recorded"] and
            len(batch_rows)-len(masked) == summary["blind_reviewed"], "Semantic coverage does not reconcile")
    require(Counter(r["action"] for r in results.values() if "action" in r) ==
            summary["adjudication_actions"], "Summary action totals do not reconcile")
    require(len(prior) == summary["nonblind_rechecked"], "Prior coverage does not reconcile")
    queue = index(read_jsonl(ROOT / "review_queue.jsonl"), "pair_id")
    require(queue == {k: r for k,r in results.items() if r.get("action") == "flag"},
            "The review queue differs from the final open flags")
    exclusions = read_jsonl(ROOT / "exclusions.jsonl")
    require(len(exclusions) == summary["exclusion_records"], "Exclusion count does not reconcile")
    require(masked == {r["pair_id"] for r in exclusions if r["reason"] == "semantic_assessment_withheld"},
            "The exclusion export does not match withheld pairs")

    with TemporaryDirectory() as tmp:
        clone = Path(tmp) / ROOT.name
        shutil.copytree(ROOT, clone, ignore=shutil.ignore_patterns("__pycache__", "validation.json"))
        subprocess.run([sys.executable, str(clone / "audit.py"), "export", "--source", str(source)],
                       check=True, stdout=subprocess.DEVNULL)
        subprocess.run([sys.executable, str(clone / "report.py")], check=True)
        for path in clone.iterdir():
            if path.suffix in (".csv", ".json", ".jsonl", ".md"):
                require(path.read_bytes() == (ROOT / path.name).read_bytes(),
                        f"Reproduced export differs: {path.name}")
    return {
        "validation": "passed",
        "input_hashes_match_checkpoint": True,
        "original_batch_state_preserved": True,
        "original_gold_preserved": True,
        "deterministic_export_and_report_reproduction": True,
        "training_claims": len(claims),
        "pairs": len(results),
        "batches": len(batches),
        "pending_blind": 0,
        "pending_adjudication": 0,
        "semantically_assessed": len(results) - len(masked),
        "withheld": len(masked),
        "continuation_assessed": len(continued - masked),
        "continuation_withheld": len(continued & masked),
        "proposal_rows": len(proposals),
        "open_flags": len(queue),
        "prior_sample_matches": len(sample),
        "structural_records": len(defects),
    }


def package_members():
    return {str(file.relative_to(ROOT.parent)): file for file in ROOT.rglob("*")
            if file.is_file() and "__pycache__" not in file.parts}


def check_archive(path):
    with ZipFile(path) as archive:
        require(archive.testzip() is None, "The archive failed its CRC check")
        members = package_members()
        names = archive.namelist()
        require(len(names) == len(members) and set(names) == set(members), "ZIP members differ from deliverables")
        require(all(archive.read(name) == file.read_bytes() for name, file in members.items()),
                "A ZIP member differs from its validated file")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--zip", type=Path)
    parser.add_argument("--write-receipt", action="store_true")
    args = parser.parse_args()
    receipt = validate(args.source.resolve())
    if args.write_receipt:
        (ROOT / "validation.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    if args.zip:
        check_archive(args.zip)
        receipt["zip_members_and_bytes_verified"] = len(package_members())
    print(json.dumps(receipt, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
