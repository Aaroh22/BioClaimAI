# Step 4: This step will prepare data to teach an evidence extraction model
# which sentences in a cited research paper contain evidence for a particular claim.

# Pair each claim with every sentence in its paper's abstract.

# Give a sentence label 1 if any evidence set from datasets created in step 2 includes its position.
# Give all other sentences label 0. They may still contain useful information
# because the annotations can miss evidence.

# Keep the baseline and audited versions separate and save the original sets.

import hashlib
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from . import step2
else:
    import step2

DATA = step2.ROOT / "data/processed/scifact"


def sentence_records(pair, abstract, group, decision, version):
    key = step2.key(pair)
    audited = version == "audited"
    sets = pair["evidence_sets"]
    step2.check(abstract, f"Empty abstract for {key}")
    step2.validate(pair, len(abstract))
    step2.check(decision["after" if audited else "before"] == [pair["label"], sets],
                f"Step 2 annotation mismatch for {key}")
    step2.check(pair["source_ids"] == decision["source_ids"] and
                set(pair["source_ids"]) <= set(group["source_ids"]), f"Source mismatch for {key}")

    # A sentence can appear in several alternatives. Collect its index once.
    # NEI and NEI_CANDIDATE have empty evidence sets, so every index gets 0.
    evidence_indices = {i for alternative in sets for i in alternative}
    metadata = {
        "version": version,
        "annotation_label": pair["label"],
        "official_label": pair["official_label"],
        "provisional": pair["label"] == step2.CANDIDATE,
        "open_flag": pair.get("open_flag"),
        "evidence_sets": sets,
        "original_evidence_sets": decision["before"][1],
        "audit_pair_ids": decision["pair_ids"],
        "annotation_action": decision["action"] if audited else "baseline",
        "audit_source": decision.get("source") if audited else None,
    }

    # Walk through the original list so identical text at two different
    # positions still produces two records with the correct sentence numbers.
    for index, sentence in enumerate(abstract):
        label = int(index in evidence_indices)
        yield {
            "claim_id": pair["claim_id"],
            "doc_id": pair["doc_id"],
            "source_ids": pair["source_ids"],
            "group_id": group["group_id"],
            "claim": pair["claim"],
            "sentence_index": index,
            "sentence": sentence,
            "label": label,
            "metadata": {**metadata, "provisional_negative": label == 0},
        }


def summarize(rows, pairs):
    total = len(rows)
    positives = sum(r["label"] for r in rows)
    negatives = total - positives
    covered = {step2.key(r) for r in rows}
    step2.check(covered == pairs.keys(), "Missing claim-document pairs")
    return {
        "records": total,
        "positive": positives,
        "negative": negatives,
        "positive_percent": round(100 * positives / total, 2),
        "negative_percent": round(100 * negatives / total, 2),
        "negatives_per_positive": round(negatives / positives, 2) if positives else None,
        "input_pairs": len(pairs),
        "covered_pairs": len(covered),
        "pair_coverage_percent": round(100 * len(covered) / len(pairs), 2),
        "pairs_with_evidence": sum(bool(pair["evidence_sets"]) for pair in pairs.values()),
        "claims": len({r["claim_id"] for r in rows}),
        "documents": len({r["doc_id"] for r in rows}),
        "groups": len({r["group_id"] for r in rows}),
        "records_by_annotation": dict(Counter(r["metadata"]["annotation_label"] for r in rows)),
    }


def build(data=DATA):
    first = data / "step1"
    second = data / "step2"
    previous = json.loads((second / "report.json").read_text(encoding="utf-8"))

    # Sentence indices only work with the same corpus and group mapping used in Step 2.
    for name in ("corpus.jsonl", "claim_groups.jsonl"):
        digest = hashlib.sha256((first / name).read_bytes()).hexdigest()
        step2.check(digest == previous["step1_sha256"][name], f"Step 1 file changed: {name}")

    corpus = step2.unique(step2.read_lines(first / "corpus.jsonl"), lambda r: r["doc_id"])
    groups = step2.unique(step2.read_lines(first / "claim_groups.jsonl"), lambda r: r["claim_id"])
    decisions = step2.unique((d for d in step2.read_lines(second / "decisions.jsonl")
                              if d["action"] != "skip_removed"), step2.key)

    files = {}
    report = {}
    for version in ("baseline", "audited"):
        pairs = step2.unique(step2.read_lines(second / f"{version}.jsonl"), step2.key)
        expected = {key for key, d in decisions.items() if version == "baseline" or d["after"] is not None}
        step2.check(pairs.keys() == expected and len(pairs) == previous[version]["pairs"],
                    f"Unexpected Step 2 pair coverage for {version}")

        rows = []
        for key, pair in sorted(pairs.items()):
            claim_id, doc_id = key
            abstract = corpus[doc_id]["abstract"]
            rows.extend(sentence_records(pair, abstract, groups[claim_id], decisions[key], version))
        files[f"{version}_evidence_extraction.jsonl"] = rows
        report[version] = summarize(rows, pairs)
    return files, report


def run(data=DATA):
    files, report = build(data)
    out = data / "step4"
    out.mkdir(parents=True, exist_ok=True)
    # Finish writing both datasets and the report before replacing an earlier run.
    with TemporaryDirectory(dir=out) as temp:
        stage = Path(temp)
        for name, rows in files.items():
            with (stage / name).open("w", encoding="utf-8", newline="\n") as stream:
                for row in rows:
                    print(json.dumps(row, ensure_ascii=False, sort_keys=True), file=stream)
        summary = json.dumps(report, indent=2, sort_keys=True)
        (stage / "report.json").write_text(summary + "\n", encoding="utf-8", newline="\n")
        for name in [*files, "report.json"]:
            (stage / name).replace(out / name)
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
