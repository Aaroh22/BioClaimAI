# Step 3: Prepare two NLI datasets for each version of the Step 2 data.

# The full abstract version pairs every claim with the entire research abstract.

# The evidence  only version keeps sentences that explain the verdict together.

# For NEI training examples of evidence only version, 
# we choose one relevant sentence because there is no annotated evidence.

# Therefore after this we will have 4 datasets in total

import json
import math
import re
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from . import step2
else:
    import step2

DATA = Path(__file__).resolve().parents[2] / "data/processed/scifact"
LABELS = {"CONTRADICT": 0, "NEI": 1, "SUPPORT": 2}
EXPECTED = {"baseline": (912, 1305), "audited": (833, 1174)}


def trigrams(text):
    # For example, "claim" gives us "cla", "lai" and "aim".
    text = re.sub(r"\s+", " ", text.casefold()).strip()
    return {text[i:i + 3] for i in range(len(text) - 2)} or {text}


def select_nei(claim, abstract):
    # Compare the wording of the claim with each sentence using the Dice score.
    # Updating only on a higher score keeps the earliest sentence in a tie.
    query = trigrams(claim)
    best_index = 0
    best_score = -1
    for index, sentence in enumerate(abstract):
        grams = trigrams(sentence)
        score = 2 * len(query & grams) / (len(query) + len(grams))
        if score > best_score:
            best_index = index
            best_score = score
    return best_index, round(best_score, 6)


def make_examples(pair, version, abstract, group, decision):
    step2.validate(pair, len(abstract))
    key = step2.key(pair)
    step2.check(abstract and all(s.strip() for s in abstract), f"Empty abstract sentence at {key}")
    step2.check(pair["source_ids"] == decision["source_ids"] and
                set(pair["source_ids"]) <= set(group["source_ids"]), f"Source mismatch at {key}")

    # The baseline treats an unannotated citation as provisional NEI.
    # Keep its original status so it can still be identified later.
    audited = version == "audited"
    provisional = pair["label"] == step2.CANDIDATE
    step2.check(not (audited and provisional), f"Unexpected provisional label at {key}")
    verdict = "NEI" if provisional else pair["label"]
    sets = pair["evidence_sets"]
    expected = decision["after" if audited else "before"]
    step2.check(expected == [pair["label"], sets], f"Step 2 decision mismatch at {key}")

    def record(indices, method, weight=1, **details):
        premise = " ".join(abstract[i] for i in indices)
        claim = pair["claim"]
        return {
            "claim_id": pair["claim_id"],
            "doc_id": pair["doc_id"],
            "source_ids": pair["source_ids"],
            "group_id": group["group_id"],
            "hypothesis": claim,
            "premise": premise,
            "sentence_indices": indices,
            "label": LABELS[verdict],
            "weight": weight,
            "metadata": {
                "version": version,
                "official_label": pair["official_label"],
                "annotation_label": pair["label"],
                "provisional": provisional,
                "open_flag": pair.get("open_flag"),
                "audit_pair_ids": decision["pair_ids"],
                "annotation_action": decision["action"] if audited else "baseline",
                "audit_source": decision.get("source") if audited else None,
                "evidence_sets": sets,
                "selection_method": method,
                "premise_characters": len(premise),
                "claim_characters": len(claim),
                "input_characters": len(premise) + 1 + len(claim),
                **details,
            },
        }

    full = record(list(range(len(abstract))), "full_abstract")
    if verdict == "NEI":
        index, score = select_nei(pair["claim"], abstract)
        evidence = [record([index], "lexical_nei", dice_score=score)]
    else:
        # Sentences inside one set work together. Each alternative gets its own
        # row and a share of the pair's total weight of one.
        evidence = []
        for number, indices in enumerate(sets, start=1):
            evidence.append(record(indices, "annotated", weight=1 / len(sets),
                                   alternative_number=number, alternative_count=len(sets)))
    return full, evidence


def summarize(rows):
    lengths = sorted(r["metadata"]["input_characters"] for r in rows)
    return {
        "records": len(rows),
        "pairs": len({step2.key(r) for r in rows}),
        "labels": dict(Counter(r["label"] for r in rows)),
        "selection_methods": dict(Counter(r["metadata"]["selection_method"] for r in rows)),
        "provisional_nei": sum(r["metadata"]["provisional"] for r in rows),
        "total_weight": math.fsum(r["weight"] for r in rows),
        "input_characters": {
            "min": lengths[0],
            "mean": round(sum(lengths) / len(lengths), 2),
            "p50": lengths[math.ceil(len(lengths) * 0.50) - 1],
            "p95": lengths[math.ceil(len(lengths) * 0.95) - 1],
            "max": lengths[-1],
        },
    }


def build(data=DATA):
    first = data / "step1"
    second = data / "step2"
    corpus = step2.unique(step2.read_lines(first / "corpus.jsonl"), lambda r: r["doc_id"])
    groups = step2.unique(step2.read_lines(first / "claim_groups.jsonl"), lambda r: r["claim_id"])
    decisions = step2.unique(step2.read_lines(second / "decisions.jsonl"), step2.key)
    files = {}
    for version, counts in EXPECTED.items():
        pairs = step2.unique(step2.read_lines(second / f"{version}.jsonl"), step2.key)
        full_rows = []
        evidence_rows = []
        for key, pair in sorted(pairs.items()):
            abstract = corpus[pair["doc_id"]]["abstract"]
            group = groups[pair["claim_id"]]
            full, evidence = make_examples(pair, version, abstract, group, decisions[key])
            full_rows.append(full)
            evidence_rows.extend(evidence)
        step2.check((len(full_rows), len(evidence_rows)) == counts, f"Unexpected {version} counts")
        files[f"{version}_full_abstract.jsonl"] = full_rows
        files[f"{version}_evidence_only.jsonl"] = evidence_rows
    return files


def run(data=DATA):
    files = build(data)
    report = {
        "label_mapping": LABELS,
        "nei_selection": "Highest character trigram Dice score, earliest sentence on ties",
        "input_length": "Premise and claim characters plus one separating space",
        "datasets": {name: summarize(rows) for name, rows in files.items()},
    }
    out = data / "step3"
    out.mkdir(parents=True, exist_ok=True)
    # Finish all four datasets before replacing the files from an earlier run.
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
    for name, stats in run()["datasets"].items():
        print(name, stats["records"])
