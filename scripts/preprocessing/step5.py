# Step 5: Split all six datasets into training and internal validation.
# Keep claims that share a paper or belong to the same Step 1 group together.
# Use the same group assignment for every dataset so a model never trains
# on one version of a claim and sees another version in internal validation.
# Keep every row, including all evidence alternatives and individual sentences.

import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from . import step1, step2
else:
    import step1
    import step2

DATA = step2.ROOT / "data/processed/scifact"
SEED = 42
VALIDATION_SHARE = 0.20
PARTS = ("train", "validation")
INPUTS = {
    "step3/baseline_full_abstract.jsonl": 912,
    "step3/baseline_evidence_only.jsonl": 1305,
    "step3/audited_full_abstract.jsonl": 833,
    "step3/audited_evidence_only.jsonl": 1174,
    "step4/baseline_evidence_extraction.jsonl": 8376,
    "step4/audited_evidence_extraction.jsonl": 7655,
}


def load_inputs(data):
    groups = step2.unique(step2.read_lines(data / "step1/claim_groups.jsonl"),
                          lambda row: row["claim_id"])
    datasets = {}
    for path, expected in INPUTS.items():
        rows = step2.read_lines(data / path)
        step2.check(len(rows) == expected, f"Expected {expected} rows in {path}")
        for row in rows:
            claim = row["claim_id"]
            group = groups[claim]
            step2.check(row["group_id"] == group["group_id"], f"Wrong group for claim {claim}")
            step2.check(set(row["source_ids"]) <= set(group["source_ids"]), f"Wrong source for {claim}")
        datasets[Path(path).name] = rows

    baseline = datasets["baseline_full_abstract.jsonl"]
    step2.check({r["claim_id"] for r in baseline} == groups.keys(), "Step 1 claim coverage changed")
    return groups, datasets


def assign_groups(groups, datasets):
    # Count the rows of each class that would move together in each group.
    counts = defaultdict(Counter)
    totals = Counter()
    for name, rows in datasets.items():
        for row in rows:
            key = (name, row["label"])
            counts[row["group_id"]][key] += 1
            totals[key] += 1

    # Groups have different sizes. Try 500 ways to pick 20% of the groups
    # and keep the one closest to 20% of each class in all six datasets.
    group_ids = sorted({g["group_id"] for g in groups.values()})
    size = round(len(group_ids) * VALIDATION_SHARE)
    rng = random.Random(SEED)
    best_error = float("inf")
    validation = set()
    for _ in range(500):
        candidate = rng.sample(group_ids, size)
        selected = Counter()
        for group in candidate:
            selected.update(counts[group])
        error = sum((selected[k] / totals[k] - VALIDATION_SHARE) ** 2 for k in totals)
        if error < best_error:
            best_error = error
            validation = set(candidate)

    return {g: "validation" if g in validation else "train" for g in group_ids}


def validate(splits, groups, assignment):
    # Check all files together. A paper used in any training file must stay
    # out of every validation file, including the other dataset version.
    seen = {part: defaultdict(set) for part in PARTS}
    for part, files in splits.items():
        ids = seen[part]
        for rows in files.values():
            for row in rows:
                claim = row["claim_id"]
                group = groups[claim]
                step2.check(assignment[group["group_id"]] == part, f"Wrong split for claim {claim}")
                text = row["hypothesis"] if "hypothesis" in row else row["claim"]
                ids["group_ids"].add(row["group_id"])
                ids["claim_ids"].add(claim)
                ids["normalized_claim_texts"].add(step1.normalize(text))
                ids["source_ids"].update(group["source_ids"])
                ids["document_ids"].add(row["doc_id"])
                ids["claim_document_pairs"].add(step2.key(row))

    overlap = {}
    for key, values in seen["train"].items():
        shared = values & seen["validation"][key]
        overlap[key] = len(shared)
        step2.check(not shared, f"Training and validation share {key}")
    return overlap


def summarize(rows, total):
    return {
        "records": len(rows),
        "percent": round(100 * len(rows) / total, 2),
        "classes": dict(Counter(row["label"] for row in rows)),
    }


def build(data=DATA):
    groups, datasets = load_inputs(data)
    assignment = assign_groups(groups, datasets)
    splits = {part: {} for part in PARTS}
    stats = {}
    for name, rows in datasets.items():
        # Append each original row once, without changing its contents.
        by_part = {part: [] for part in PARTS}
        for row in rows:
            part = assignment[row["group_id"]]
            by_part[part].append(row)

        total = len(rows)
        step2.check(sum(map(len, by_part.values())) == total, f"Count mismatch in {name}")
        stats[name] = {"input": total}
        for part, records in by_part.items():
            splits[part][name] = records
            stats[name][part] = summarize(records, total)

    overlap = validate(splits, groups, assignment)
    report = {
        "seed": SEED,
        "target_validation_percent": 100 * VALIDATION_SHARE,
        "groups": dict(Counter(assignment.values())),
        "datasets": stats,
        "internal_overlap": overlap,
        "consistent_group_assignments": True,
        "official_evaluation": (
            "All input rows were kept. Similar claims may still overlap with official dev or test. "
            "Step 1 match records remain available for future analysis."
        ),
    }
    return splits, assignment, report


def run(data=DATA):
    splits, assignment, report = build(data)
    out = data / "step5"
    out.mkdir(parents=True, exist_ok=True)
    # Prepare all files before replacing the results of an earlier run.
    with TemporaryDirectory(dir=out) as temp:
        stage = Path(temp)
        for part, files in splits.items():
            (stage / part).mkdir()
            for name, rows in files.items():
                with (stage / part / name).open("w", encoding="utf-8", newline="\n") as stream:
                    for row in rows:
                        print(json.dumps(row, ensure_ascii=False, sort_keys=True), file=stream)
        for name, content in [("group_assignments.json", assignment), ("report.json", report)]:
            text = json.dumps(content, indent=2, sort_keys=True)
            (stage / name).write_text(text + "\n", encoding="utf-8", newline="\n")
        for part in PARTS:
            (out / part).mkdir(exist_ok=True)
        for path in stage.rglob("*"):
            if path.is_file():
                path.replace(out / path.relative_to(stage))
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
