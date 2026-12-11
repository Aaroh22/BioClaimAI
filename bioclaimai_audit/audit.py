#!/usr/bin/env python3
"""Rebuild the training audit queue, record reviews, and export audited coverage."""
import argparse
import collections
import csv
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "state"
BATCH_SIZE = 20
SCHEME = "bioclaimai-audit-2026-12-11-v1"
EDA_DOCS = {"12207167", "36271512", "86217760"}
PRIOR_PAIR_EXCLUSIONS = {164, 165, 933}
FILES = ("claims_train.jsonl", "corpus.jsonl", "train_corrections.json")
LABELS = {"S": "SUPPORT", "C": "CONTRADICT", "N": "NEI", "U": "UNCERTAIN", "X": "EXCLUDED"}


def read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write_jsonl(path, rows):
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    temporary.replace(path)


def load_inputs(source):
    paths = [source / filename for filename in FILES]
    hashes = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    claims, corpus = map(read_jsonl, paths[:2])
    previous = json.loads(paths[2].read_text(encoding="utf-8"))["corrections"]
    docs = {str(row["doc_id"]): row for row in corpus}
    by_claim = {row["id"]: row for row in claims}
    assert len(docs) == len(corpus) and len(by_claim) == len(claims)
    inherited = {}
    for item in previous:
        claim = by_claim[item["claim_id"]]
        matching = [
            key for key, sets in claim["evidence"].items()
            if sets and {row["label"] for row in sets} == {item["original_label"]}
        ]
        if len(matching) != 1:
            raise ValueError(f"Prior correction cannot be mapped uniquely: {item['claim_id']}")
        inherited[(item["claim_id"], matching[0])] = item
    cases = []
    for claim in claims:
        cited = set(map(str, claim["cited_doc_ids"]))
        for key in cited | claim["evidence"].keys():
            doc = docs.get(key)
            gold = claim["evidence"].get(key, [])
            labels = {row["label"] for row in gold}
            if gold and len(labels) != 1:
                raise ValueError(f"Conflicting gold labels: {claim['id']} / {key}")
            identity = hashlib.sha256(f"{SCHEME}:{claim['id']}:{key}".encode()).hexdigest()[:12]
            exclusion = None
            if key in EDA_DOCS:
                exclusion = "prior_eda_malformed_document"
            elif not doc or not doc["abstract"] or not claim["claim"].strip():
                exclusion = "missing_claim_or_abstract"
            if gold and doc:
                assert all(type(i) is int and 0 <= i < len(doc["abstract"])
                           for evidence_set in gold for i in evidence_set["sentences"])
            cases.append(dict(pair_id=identity, claim_id=claim["id"], doc_id=int(key),
                              claim=claim["claim"], doc=doc, gold=gold,
                              gold_label=next(iter(labels), "NEI"), exclusion=exclusion,
                              known=inherited.get((claim["id"], key))))
    cases.sort(key=lambda case: case["pair_id"])
    assert len({case["pair_id"] for case in cases}) == len(cases)
    fresh = [case for case in cases if not case["known"] and not case["exclusion"]]
    batches = [fresh[start:start + BATCH_SIZE] for start in range(0, len(fresh), BATCH_SIZE)]
    return claims, docs, hashes, cases, batches


def show_case(case, ordinal):
    print(f"\n{ordinal} {case['claim']}")
    print(f"TITLE {case['doc']['title']}")
    for i, sentence in enumerate(case["doc"]["abstract"]):
        print(f"{i} {sentence}")


def stored(path):
    return {row["pair_id"]: row for row in read_jsonl(path)} if path.exists() else {}


def parse_indexes(raw, count):
    indexes = [] if raw == "-" else [int(n) for n in raw.split(",")]
    if any(not 0 <= i < count for i in indexes) or indexes != sorted(set(indexes)):
        raise ValueError(f"Invalid sentence indexes: {raw}")
    return indexes


def save_blind(batch, number):
    path = STATE / f"blind_{number:02d}.jsonl"
    if path.exists():
        raise ValueError(f"Blind batch {number} is already locked")
    parsed = {}
    for line in sys.stdin:
        if not line.strip():
            continue
        ordinal, label, confidence, raw_indexes, note = line.rstrip("\n").split("|", 4)
        ordinal = int(ordinal)
        if ordinal in parsed or not 1 <= ordinal <= len(batch):
            raise ValueError(f"Duplicate or invalid ordinal: {ordinal}")
        case = batch[ordinal - 1]
        indexes = parse_indexes(raw_indexes, len(case["doc"]["abstract"]))
        if label not in LABELS or confidence not in ("H", "M", "L") or not note.strip():
            raise ValueError(f"Invalid judgment: {line}")
        if label in ("S", "C") and not indexes:
            raise ValueError(f"Decisive judgment requires evidence: {line}")
        parsed[ordinal] = dict(pair_id=case["pair_id"], batch=number, ordinal=ordinal,
                               blind_label=LABELS[label], confidence=confidence,
                               blind_indexes=indexes, blind_note=note.strip())
    if len(parsed) != len(batch):
        raise ValueError(f"Expected {len(batch)} judgments, got {len(parsed)}")
    write_jsonl(path, [parsed[i] for i in sorted(parsed)])


def reveal(batch, number):
    blind = stored(STATE / f"blind_{number:02d}.jsonl")
    if len(blind) != len(batch):
        raise ValueError("Lock the complete blind batch before revealing any gold fields")
    for i, case in enumerate(batch, 1):
        judgment = blind[case["pair_id"]]
        if judgment["blind_label"] == "EXCLUDED":
            print(f"\n{i} excluded from semantic judgment | {judgment['blind_note']}")
            continue
        indexes = set(judgment["blind_indexes"])
        gold = [row["sentences"] for row in case["gold"]]
        sufficient_match = bool(indexes) and bool(gold) and any(indexes <= set(r) for r in gold)
        if (judgment["blind_label"] == case["gold_label"]
                and judgment["confidence"] == "H"
                and (case["gold_label"] == "NEI" or sufficient_match)):
            continue
        print(f"\n{i} #{case['claim_id']} / {case['doc_id']} {case['claim']}")
        print(f"GOLD {case['gold_label']} {gold} | BLIND {judgment['blind_label']} "
              f"{judgment['confidence']} {sorted(indexes)} {judgment['blind_note']}")
        for j in sorted(indexes | {j for evidence_set in gold for j in evidence_set}):
            print(f"{j} {case['doc']['abstract'][j]}")


def adjudicate(batch, number):
    blind = stored(STATE / f"blind_{number:02d}.jsonl")
    path = STATE / "adjudication.jsonl"
    verdicts = stored(path)
    if len(blind) != len(batch):
        raise ValueError("Lock the blind batch before adjudication")
    options = {"retain", "flag", "label", "rationale", "exclude"}
    seen = set()
    for line in sys.stdin:
        if not line.strip():
            continue
        ordinal, action, label, raw_indexes, issue, note = line.rstrip("\n").split("|", 5)
        ordinal = int(ordinal)
        if ordinal in seen or not 1 <= ordinal <= len(batch):
            raise ValueError(f"Duplicate or invalid ordinal: {ordinal}")
        seen.add(ordinal)
        case = batch[ordinal - 1]
        if case["pair_id"] in verdicts:
            raise ValueError(f"Pair already adjudicated: {case['pair_id']}")
        indexes = parse_indexes(raw_indexes, len(case["doc"]["abstract"]))
        if action not in options or label not in LABELS or not issue or not note:
            raise ValueError(f"Invalid adjudication: {line}")
        if action in ("label", "rationale") and label in ("S", "C") and not indexes:
            raise ValueError(f"Proposed decisive edit requires rationale indexes: {line}")
        if action == "label" and (LABELS[label] == case["gold_label"] or label not in ("S", "C", "N")):
            raise ValueError(f"Invalid proposed label change: {line}")
        if action == "rationale" and LABELS[label] != case["gold_label"]:
            raise ValueError(f"Rationale-only decision must retain the gold label: {line}")
        verdicts[case["pair_id"]] = dict(pair_id=case["pair_id"], action=action,
                                        adjudicated_label=LABELS[label], adjudicated_indexes=indexes,
                                        issue=issue, adjudication_note=note)
    write_jsonl(path, sorted(verdicts.values(), key=lambda row: row["pair_id"]))


def export(data):
    claims, docs, hashes, cases, batches = data
    blind = {}
    for path in sorted(STATE.glob("blind_*.jsonl")):
        rows = stored(path)
        assert not blind.keys() & rows.keys()
        blind.update(rows)
    verdicts = stored(STATE / "adjudication.jsonl")
    followups = stored(STATE / "flag_followup.jsonl")
    assert all(key in verdicts and verdicts[key]["action"] == "flag"
               for key in followups)
    prior_sample = STATE / "prior_sample.json"
    sample_pairs = (json.loads(prior_sample.read_text(encoding="utf-8"))["pairs"]
                    if prior_sample.exists() else [])
    sample_keys = {(item["claim_id"], item["doc_id"]) for item in sample_pairs}
    prior_file = STATE / "prior_recheck.jsonl"
    prior_checks = (
        {r["claim_id"]: r for r in read_jsonl(prior_file)}
        if prior_file.exists() else {}
    )
    assert prior_checks.keys() <= {c["claim_id"] for c in cases if c["known"]}
    assert verdicts.keys() <= blind.keys()
    queue = {case["pair_id"]: (i, j) for i, batch in enumerate(batches, 1)
             for j, case in enumerate(batch, 1)}
    rows, proposals, exclusions, previous = [], [], [], []
    for case in cases:
        key = case["pair_id"]
        blind_row = blind.get(key)
        verdict = verdicts.get(key)
        row = {name: case[name] for name in ("pair_id", "claim_id", "doc_id", "claim", "gold_label", "gold")}
        row["batch"], row["ordinal"] = queue.get(key, (None, None))
        if (case["claim_id"], case["doc_id"]) in sample_keys:
            row["in_prior_25_example_sample"] = True
        if case["known"]:
            excluded = case["claim_id"] in PRIOR_PAIR_EXCLUSIONS
            row.update(status="prior_review", supplied_proposal=case["known"],
                       prior_discussion_disposition=("EXCLUDE" if excluded else case["known"]["corrected_label"]))
            if case["claim_id"] in prior_checks:
                check = prior_checks[case["claim_id"]]
                assert all(0 <= j < len(case["doc"]["abstract"]) for j in check["indexes"])
                row["nonblind_recheck"] = check
            previous.append(row)
            if excluded:
                exclusions.append({**row, "reason": "prior_discussion_pair_exclusion_pending_human_review",
                                   "record_type": "claim_document_pair"})
        elif case["exclusion"]:
            row.update(status="structural_exclusion")
            exclusions.append({**row, "reason": case["exclusion"]})
        elif not blind_row:
            row.update(status="pending_blind_review")
        else:
            row.update(blind_row)
            if blind_row["blind_label"] == "EXCLUDED":
                row.pop("claim")
                row.pop("gold")
                row.pop("gold_label")
                row.update(status="assessment_withheld")
                if verdict:
                    row.update(verdict)
                exclusions.append({**row, "reason": "semantic_assessment_withheld",
                                   "record_type": "claim_document_pair"})
            elif verdict:
                row.update(status="adjudicated", **verdict)
                followup = followups.get(key)
                if followup:
                    row["flag_followup"] = followup
                    if followup["disposition"] in ("label", "retain"):
                        row.update(action=followup["disposition"],
                                   adjudicated_label=followup["label"],
                                   adjudicated_indexes=followup["indexes"],
                                   adjudication_note=followup["note"])
                if row["action"] in ("label", "rationale"):
                    proposals.append({**row, "proposed_label": row["adjudicated_label"],
                                      "proposed_evidence_indexes": row["adjudicated_indexes"]})
                if verdict["action"] == "exclude":
                    exclusions.append({**row, "reason": verdict["issue"]})
            else:
                indexes = set(blind_row["blind_indexes"])
                gold = [set(item["sentences"]) for item in case["gold"]]
                same_label = blind_row["blind_label"] == case["gold_label"]
                auto = (same_label and blind_row["confidence"] == "H" and
                        (case["gold_label"] == "NEI" or (indexes and any(indexes <= r for r in gold))))
                row.update(status="concordant" if auto else "pending_adjudication")
        rows.append(row)
    for doc_id in sorted(EDA_DOCS):
        exclusions.append(dict(doc_id=int(doc_id), in_training_pair_scope=any(
            case["doc_id"] == int(doc_id) for case in cases), reason="prior_eda_malformed_document",
            record_type="corpus_document"))
    write_jsonl(ROOT / "audit_results.jsonl", rows)
    write_jsonl(ROOT / "proposed_corrections.jsonl", proposals)
    write_jsonl(ROOT / "exclusions.jsonl", exclusions)
    write_jsonl(ROOT / "previous_decisions.jsonl", previous)
    by_pair = {(r["claim_id"], r["doc_id"]): r for r in rows}
    sample_reconciliation = []
    for item in sample_pairs:
        row = by_pair[item["claim_id"], item["doc_id"]]
        sample_reconciliation.append({
            **item,
            "pair_id": row["pair_id"],
            "original_label": row["gold_label"],
            "original_evidence_sets": [alternative["sentences"] for alternative in row["gold"]],
            "current_disposition": row.get("action", row["status"]),
            "current_label": row.get("adjudicated_label", row.get("blind_label")),
            "current_indexes": row.get("adjudicated_indexes", row.get("blind_indexes")),
            "current_note": row.get("flag_followup", {}).get(
                "note", row.get("adjudication_note", row.get("blind_note"))
            ),
        })
    write_jsonl(ROOT / "prior_sample_reconciliation.jsonl", sample_reconciliation)
    write_jsonl(ROOT / "rationale_reconciliation.jsonl",
                stored(STATE / "sibling_rationale_review.jsonl").values())
    write_jsonl(ROOT / "structural_defects.jsonl",
                read_jsonl(STATE / "structural_review.jsonl")
                if (STATE / "structural_review.jsonl").exists() else [])
    attention = [r for r in rows if r["status"] == "pending_adjudication" or r.get("action") == "flag"]
    write_jsonl(ROOT / "review_queue.jsonl", attention)
    with (ROOT / "coverage.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["batch", "pairs", "blind_reviewed", "resolved", "pending_blind", "pending_adjudication", "assessment_withheld"])
        for i, batch in enumerate(batches, 1):
            selected = [r for r in rows if r["batch"] == i]
            statuses = collections.Counter(r["status"] for r in selected)
            writer.writerow([i, len(batch), len(batch) - statuses["pending_blind_review"] - statuses["assessment_withheld"],
                             statuses["concordant"] + statuses["adjudicated"],
                             statuses["pending_blind_review"], statuses["pending_adjudication"],
                             statuses["assessment_withheld"]])
    claim_texts = collections.defaultdict(list)
    for claim in claims:
        claim_texts[claim["claim"].strip()].append(claim["id"])
    structural = {
        "total_unique_claim_doc_pairs": len(cases),
        "missing_corpus_documents": sum(c["doc"] is None for c in cases),
        "empty_abstracts": sum(c["doc"] is not None and not c["doc"]["abstract"] for c in cases),
        "empty_claims": sum(not c["claim"].strip() for c in claims),
        "gold_evidence_set_count": sum(len(c["gold"]) for c in cases),
        "empty_gold_evidence_sets": sum(not item["sentences"] for c in cases for item in c["gold"]),
        "rationale_index_errors": sum(
            c["doc"] is not None and (
                type(i) is not int or not 0 <= i < len(c["doc"]["abstract"])
            )
            for c in cases for item in c["gold"] for i in item["sentences"]
        ),
        "duplicate_claim_text_groups": sorted(
            sorted(ids) for ids in claim_texts.values() if len(ids) > 1
        ),
    }
    (ROOT / "structural_checks.json").write_text(
        json.dumps(structural, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    matrix = {}
    for row in rows:
        if "blind_label" in row and row["status"] != "assessment_withheld":
            matrix.setdefault(row["gold_label"], collections.Counter())[row["blind_label"]] += 1
    summary = dict(scheme=SCHEME, input_sha256=hashes,
                   scope=dict(training_claims=len(claims), corpus_documents=len(docs), total_pairs=len(cases),
                              pairs_by_gold_label=dict(collections.Counter(c["gold_label"] for c in cases)),
                              fresh_blind_eligible=sum(map(len, batches)), prior_reviews=len(previous)),
                   statuses=dict(collections.Counter(row["status"] for row in rows)),
                   blind_reviewed=sum(sum(row.values()) for row in matrix.values()),
                   blind_reviewed_claims=len({r["claim_id"] for r in rows if "gold_label" in r and "blind_label" in r}),
                   nonblind_rechecked=len(prior_checks),
                   blind_judgments_recorded=len(blind),
                   confusion_matrix_gold_then_blind=matrix,
                   adjudication_actions=dict(collections.Counter(r["action"] for r in rows if "action" in r)),
                   flags_revisited=len(followups),
                   flag_followup_dispositions=dict(collections.Counter(
                       entry["disposition"] for entry in followups.values()
                   )),
                   prior_sample_pairs=len(sample_reconciliation),
                   reviewed_pairs_outside_prior_sample=sum(
                       "blind_label" in r and "gold_label" in r and not r.get("in_prior_25_example_sample")
                       for r in rows
                   ),
                   proposed_corrections=len(proposals), exclusion_records=len(exclusions),
                   next_blind_batch=next((i for i, batch in enumerate(batches, 1)
                                          if batch[0]["pair_id"] not in blind), None))
    (ROOT / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("show", "lock", "reveal", "adjudicate", "export"))
    parser.add_argument("batch", type=int, nargs="?")
    parser.add_argument("--source", type=Path, default=ROOT.parent / "upload")
    args = parser.parse_args()
    STATE.mkdir(exist_ok=True)
    data = load_inputs(args.source)
    manifest_path = STATE / "input_manifest.json"
    identity = dict(scheme=SCHEME, input_sha256=data[2], batch_size=BATCH_SIZE)
    if manifest_path.exists():
        if json.loads(manifest_path.read_text(encoding="utf-8")) != identity:
            raise ValueError("Inputs or queue scheme differ from the checkpoint")
    else:
        manifest_path.write_text(json.dumps(identity, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if args.action == "export":
        print(json.dumps(export(data), indent=2, sort_keys=True))
        return
    batches = data[-1]
    if args.batch is None or not 1 <= args.batch <= len(batches):
        parser.error(f"The batch must be between 1 and {len(batches)}")
    batch = batches[args.batch - 1]
    if args.action == "show":
        for ordinal, case in enumerate(batch, 1):
            show_case(case, ordinal)
    elif args.action == "lock":
        save_blind(batch, args.batch)
    elif args.action == "reveal":
        reveal(batch, args.batch)
    else:
        adjudicate(batch, args.batch)


if __name__ == "__main__":
    main()
