# Step 2: Make two versions of the cleaned claim and paper pairs(baseline and audited).

# Keep original labels and evidence in the baseline.
# Mark cited papers without evidence annotations as NEI in baseline.

# Apply all reviewed changes from the earlier semantic dataset audit to the audited copy 
# Exclude claim-document pairs from the audited dataset when the audit
# could not confirm whether a cited paper contains enough evidence or not.

# Save the reasons for each decision and count labels and evidence in both files.

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = "NEI_CANDIDATE"
OFFICIAL = {"SUPPORT", "CONTRADICT"}
# Approval covers these specific audit exports. Changed proposals require fresh review.
EXPORTS = ("audit_results", "exclusions", "previous_decisions", "prior_sample_reconciliation",
           "proposed_corrections", "rationale_reconciliation", "review_queue", "structural_defects")
REVIEWED_SHA256 = "4350c1dcbab852c83212022406e0bb7604c05f522b10f172348f58b4114da095"

# These original alternatives also directly state the result in context.
# Elsewhere the reviewed set replaces incomplete or irrelevant evidence.
KEEP_ALSO = {
    (432, 8002887): [[3]],      # Foxk2, both cell types and autophagy repression
    (854, 12206390): [[5]],     # lifetime risk at age 55
    (1205, 5558754): [[10]],    # change in diagnostic performance after adding CRP
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def read_lines(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def key(row):
    return row["claim_id"], row["doc_id"]


def unique(rows, get_key):
    result = {}
    for row in rows:
        k = get_key(row)
        check(k not in result, f"Duplicate record {k}")
        result[k] = row
    return result


def validate(row, size):
    sets = row["evidence_sets"]
    if row["label"] in ("NEI", CANDIDATE):
        check(not sets, f"Unexpected NEI evidence at {key(row)}")
        return
    check(row["label"] in OFFICIAL and sets, f"Missing label or evidence at {key(row)}")
    check(len({tuple(s) for s in sets}) == len(sets), f"Duplicate alternatives at {key(row)}")
    for s in sets:
        check(s and len(s) == len(set(s)) and all(type(i) is int and 0 <= i < size for i in s),
              f"Invalid sentence set at {key(row)}")


def load_audit(folder):
    digest = hashlib.sha256()
    tables = {}
    for name in EXPORTS:
        content = (folder / f"{name}.jsonl").read_bytes().replace(b"\r\n", b"\n")
        digest.update(content)
        rows = [json.loads(line) for line in content.splitlines()]
        tables[name] = unique((r for r in rows if "claim_id" in r), key)
    check(digest.hexdigest() == REVIEWED_SHA256, "Audit exports changed. Review before applying.")
    results = tables["audit_results"]
    for name in EXPORTS[1:]:
        for k, row in tables[name].items():
            check(row["pair_id"] == results[k]["pair_id"], f"Audit key mismatch in {name}: {k}")
    return tables


def make_baseline(step, raw, audit):
    report = json.loads((step / "report.json").read_text())
    groups = unique(read_lines(step / "claim_groups.jsonl"), lambda g: g["claim_id"])
    claims = unique(read_lines(step / "claims_train.jsonl"), lambda r: r["id"])
    check(groups.keys() == claims.keys(), "Missing Step 1 claim or group")
    owners = {}
    for cid, group in groups.items():
        for source in group["source_ids"]:
            check(source not in owners, f"Source claim {source} mapped twice")
            owners[source] = cid

    # Validate actual source membership even where the audit withheld its gold fields.
    removed = set(report["removed_train_overlap_ids"])
    check(set(raw) - owners.keys() == removed and owners.keys() <= raw.keys(), "Source ID mismatch")
    sources = defaultdict(list)
    skipped = []
    for source, original in raw.items():
        documents = set(original["cited_doc_ids"]) | set(map(int, original["evidence"]))
        for doc in sorted(documents):
            r = audit[source, doc]
            if source in removed:
                skipped.append(dict(claim_id=source, doc_id=doc, pair_ids=[r["pair_id"]],
                                    action="skip_removed", reason="Step 1 evaluation overlap",
                                    source_action=r.get("action", r["status"])))
                continue
            cid = owners[source]
            check(original["claim"] == claims[cid]["claim"], f"Unexpected source text {source}")
            gold = original["evidence"].get(str(doc), [])
            check(r.get("gold", gold) == gold, f"Audit annotation mismatch {(source, doc)}")
            sources[cid, doc].append(source)

    baseline = []
    for cid, claim in sorted(claims.items()):
        for doc in sorted(set(claim["cited_doc_ids"]) | set(map(int, claim["evidence"]))):
            ids = sorted(sources.pop((cid, doc)))
            gold = claim["evidence"].get(str(doc), [])
            expected = []
            for source in ids:
                for g in raw[source]["evidence"].get(str(doc), []):
                    if g not in expected:
                        expected.append(g)
            check(gold == expected, f"Step 1 evidence mismatch {(cid, doc)}")
            label = gold[0]["label"] if gold else None
            check(all(g["label"] == label for g in gold), f"Mixed labels {(cid, doc)}")
            baseline.append(dict(claim_id=cid, doc_id=doc, source_ids=ids, claim=claim["claim"],
                                 official_label=label, label=label or CANDIDATE,
                                 evidence_sets=[g["sentences"] for g in gold]))
    check(not sources and len(baseline) == report["after"]["train_claim_doc_pairs"] == 912,
          "Incomplete Step 1 pair coverage")
    return baseline, skipped


def decision(row, tables):
    doc = row["doc_id"]
    keys = [(cid, doc) for cid in row["source_ids"]]
    records = [tables["audit_results"][k] for k in keys]
    log = dict(claim_id=row["claim_id"], doc_id=doc, source_ids=row["source_ids"],
               pair_ids=[r["pair_id"] for r in records],
               before=[row["label"], row["evidence_sets"]])
    if any(k in tables["review_queue"] for k in keys):
        log["open_flag"] = True

    def finish(action, reason, label=None, sets=None):
        log.update(action=action, reason=reason)
        if action == "exclude":
            log["after"] = None
            return None, log
        result = dict(row, label=label or row["label"],
                      evidence_sets=row["evidence_sets"] if sets is None else sets,
                      open_flag=log.get("open_flag", False))
        log["after"] = [result["label"], result["evidence_sets"]]
        return result, log

    edits = [(name, tables[name][k]) for k in keys for name in
             ("previous_decisions", "proposed_corrections", "rationale_reconciliation")
             if k in tables[name]]
    check(len(edits) <= 1, f"Competing corrections for {key(row)}")
    if edits:
        name, edit = edits[0]
        log.update(source=name, source_claim_id=edit["claim_id"])
    for k, r in zip(keys, records):
        sample = tables["prior_sample_reconciliation"].get(k)
        if sample:
            log["prior_sample"] = sample["initial_disposition"]
            log["prior_comparison"] = sample["claude_disposition"]
            if sample["claude_disposition"] in ("proposed_SUPPORT_and_fragmented_sentences",
                                                "borderline_and_alternative_rationale"):
                log["skipped_proposal"] = sample["claude_disposition"]
        if k in tables["exclusions"]:
            log["category"] = tables["exclusions"][k]["reason"]
            if r["status"] == "prior_review":
                log["skipped_proposal"] = r["supplied_proposal"]["corrected_label"]
                return finish("exclude", r["nonblind_recheck"]["note"])
            return finish("exclude", "Audit withheld assessment for this pair.")
        if sample and sample["initial_disposition"] == "recommend_exclusion":
            log["category"] = "prior_sample_deferral"
            return finish("exclude", sample["current_note"])
        if r.get("flag_followup", {}).get("disposition") == "confirmed_claim_text_defect":
            log["category"] = "confirmed_claim_text_defect"
            return finish("exclude", tables["structural_defects"][k]["note"])
        if k == (788, 4740447):
            log["category"] = "eda_exclusion"
            return finish("exclude", "EDA section 17 deferred this pair. " + r["adjudication_note"])
    if row["label"] == CANDIDATE and log.get("open_flag"):
        log["category"] = "unresolved_candidate"
        return finish("exclude", next(r["flag_followup"]["note"] for r in records
                                      if r.get("action") == "flag"))

    if edits:
        if name == "previous_decisions":
            review = edit["nonblind_recheck"]
            label = edit["prior_discussion_disposition"]
            check(review["disposition"] == "corroborate_supplied_proposal" and
                  label == review["review_label"] == edit["supplied_proposal"]["corrected_label"],
                  f"Disputed published decision {key(row)}")
            return finish("label", review["note"], label, [] if label == "NEI" else [review["indexes"]])
        if name == "rationale_reconciliation":
            keep = edit["proposed_keep_sets"]
            check(sorted(keep + edit["proposed_remove_sets"]) == sorted(row["evidence_sets"]),
                  f"Sibling alternatives mismatch {key(row)}")
            return finish("rationale", edit["note"], sets=keep)

        label = edit["proposed_label"]
        check(edit["gold_label"] == (row["official_label"] or "NEI") and
              label == edit["adjudicated_label"] and
              edit["proposed_evidence_indexes"] == edit["adjudicated_indexes"],
              f"Proposal mismatch {key(row)}")
        sets = [] if label == "NEI" else [edit["proposed_evidence_indexes"]]
        if edit["action"] == "rationale":
            log["evidence_operation"] = "replace_incomplete_sets"
            keep = KEEP_ALSO.get(key(edit), [])
            check(all(s in row["evidence_sets"] for s in keep), "Unknown original alternative")
            if keep:
                log["evidence_operation"] = "keep_sufficient_and_add"
            sets = keep + sets
        return finish(edit["action"], edit["adjudication_note"], label, sets)

    if row["label"] == CANDIDATE:
        confirmed = all((r["status"] == "concordant" and r["blind_label"] == "NEI") or
                        (r.get("action") == "retain" and r["adjudicated_label"] == "NEI")
                        for r in records)
        if not confirmed:
            log["category"] = "unconfirmed_candidate"
            return finish("exclude", "No consistent NEI decision across source pairs.")
        return finish("confirm_nei", "All cited source pairs reviewed as insufficient evidence.", "NEI")
    if log.get("open_flag"):
        return finish("retain", "Keep official annotation pending review. " +
                      next(r["flag_followup"]["note"] for r in records if r.get("action") == "flag"))
    if key(row) == (787, 4740447):
        log["skipped_proposal"] = "EDA exclusion"
        return finish("retain", "Later audit resolved the EDA concern. " + records[0]["adjudication_note"])
    return finish("retain", "Audit agreed with the original annotation.")


def counts(rows):
    return {
        "claims": len({r["claim_id"] for r in rows}),
        "pairs": len(rows),
        "labels": dict(Counter(r["label"] for r in rows)),
        "pairs_with_evidence": sum(bool(r["evidence_sets"]) for r in rows),
        "evidence_sets": sum(len(r["evidence_sets"]) for r in rows),
        "sentence_references": sum(len(s) for r in rows for s in r["evidence_sets"]),
        "pairs_with_multiple_sets": sum(len(r["evidence_sets"]) > 1 for r in rows),

    }


def build(root=ROOT):
    folder = root / "bioclaimai_audit"
    step = root / "data/processed/scifact/step1"
    tables = load_audit(folder)
    manifest = json.loads((folder / "summary.json").read_text())["input_sha256"]
    raw_path = root / "data/raw/scifact/claims_train.jsonl"
    check(hashlib.sha256(raw_path.read_bytes()).hexdigest() == manifest["claims_train.jsonl"],
          "Training file differs from audit input")
    raw = unique(read_lines(raw_path), lambda r: r["id"])
    corpus_hash = hashlib.sha256((step / "corpus.jsonl").read_bytes().replace(b"\r\n", b"\n"))
    check(corpus_hash.hexdigest() == "4c8d6d4cb64e098d2f41673d2ea95f71bd997c2911052cc93f07da438bc8ef5b",
          "Step 1 corpus changed. Recheck sentence references.")
    sizes = {d["doc_id"]: len(d["abstract"]) for d in read_lines(step / "corpus.jsonl")}
    baseline, ledger = make_baseline(step, raw, tables["audit_results"])
    audited = []
    for row in baseline:
        size = sizes[row["doc_id"]]
        validate(row, size)
        result, entry = decision(row, tables)
        if result:
            validate(result, size)
            audited.append(result)
        ledger.append(entry)

    ids = [pid for entry in ledger for pid in entry["pair_ids"]]
    check(len(set(ids)) == len(ids) == len(tables["audit_results"]), "Audit coverage mismatch")
    report = {
        "baseline": counts(baseline),
        "audited": dict(counts(audited), open_flags=sum(r["open_flag"] for r in audited)),
        "transitions": dict(Counter(
            entry["before"][0] + " -> " + (entry["after"][0] if entry["after"] else "excluded")
            for entry in ledger if "before" in entry)),
        "actions": dict(Counter(e["action"] for e in ledger)),
        "exclusions": dict(Counter(e["category"] for e in ledger if e["action"] == "exclude")),
        "skipped_proposals": sum("skipped_proposal" in e for e in ledger),
        "reviewed_exports_sha256": REVIEWED_SHA256,
        "step1_sha256": {name: hashlib.sha256((step / name).read_bytes()).hexdigest()
                         for name in ("claims_train.jsonl", "corpus.jsonl", "claim_groups.jsonl",
                                      "report.json")},
    }
    return baseline, audited, ledger, report


def run(root=ROOT):
    baseline, audited, ledger, report = build(root)
    out = root / "data/processed/scifact/step2"
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as tmp:
        stage = Path(tmp)
        for name, rows in (("baseline", baseline), ("audited", audited), ("decisions", ledger)):
            with (stage / f"{name}.jsonl").open("w", encoding="utf-8") as stream:
                for row in rows:
                    print(json.dumps(row, ensure_ascii=False, sort_keys=True), file=stream)
        (stage / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                                           encoding="utf-8")
        for path in sorted(stage.iterdir()):
            path.replace(out / path.name)
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
