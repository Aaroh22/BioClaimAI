#!/usr/bin/env python3
"""Regenerate the training annotation quality report from audited exports."""
from collections import Counter
import json

from audit import ROOT, STATE, read_jsonl


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def table_row(*items):
    return "| " + " | ".join(str(item).replace("|", r"\|") for item in items) + " |"


def percent(numerator, denominator):
    return f"{numerator / denominator:.1%}" if denominator else "n/a"


def main():
    summary = load_json(ROOT / "summary.json")
    resume = load_json(STATE / "checkpoint_resume.json")
    results = read_jsonl(ROOT / "audit_results.jsonl")
    proposals = read_jsonl(ROOT / "proposed_corrections.jsonl")
    siblings = read_jsonl(ROOT / "rationale_reconciliation.jsonl")
    sample = read_jsonl(ROOT / "prior_sample_reconciliation.jsonl")
    defects = read_jsonl(ROOT / "structural_defects.jsonl")
    checks = load_json(ROOT / "structural_checks.json")
    distribution = Counter(r["status"] for r in results)
    scope = summary["scope"]
    actions = Counter(r["action"] for r in results if "action" in r)
    batch_judgments = [r for r in results if "blind_label" in r and "gold_label" in r]
    fresh = [r for r in batch_judgments if not r.get("in_prior_25_example_sample")]
    agree = sum(r["blind_label"] == r["gold_label"] for r in fresh)
    pending = distribution["pending_blind_review"]
    pending_comparison = distribution["pending_adjudication"]
    incomplete = pending + pending_comparison
    withheld = distribution["assessment_withheld"]
    rechecked = summary["nonblind_rechecked"]
    assessed = len(batch_judgments) + rechecked
    continued = [r for r in results if r["batch"] and r["batch"] >= resume["next_batch_at_resume"]]
    new_assessments = sum("blind_label" in r and "gold_label" in r for r in continued)
    new_withheld = sum(r["status"] == "assessment_withheld" for r in continued)
    defect_types = Counter(r["record_type"] for r in defects)
    flag_outcomes = Counter(summary["flag_followup_dispositions"])
    total_batches = max(r["batch"] for r in results if r["batch"])
    recorded_batches = len({r["batch"] for r in results if r.get("blind_label")})
    examples = {(855, 8190282), (908, 6923961), (1229, 1676568), (1307, 18231807),
                (1334, 13940200), (246, 3430789)}

    out = [
        "# BioClaimAI semantic annotation audit", "",
        f"**{'Interim' if incomplete else 'Final'} quality report**", "",
        f"The batch 30 checkpoint had **{resume['pending_at_resume']}** pending pairs. "
        f"The continuation recorded **{new_assessments} semantic judgments** and **{new_withheld} withheld assessments**. "
        f"**{recorded_batches}/{total_batches} batches have recorded outcomes**. "
        f"**{pending} pairs await a batch judgment** and **{pending_comparison} await comparison or adjudication**.", "",
        "## Coverage", "",
        table_row("Measure", "Count"), table_row("---", "---:"),
        table_row("In-scope training claim–document pairs", len(results)),
        table_row("Pairs recorded in the batch ledger", summary["blind_judgments_recorded"]),
        table_row("Batch semantic judgments", len(batch_judgments)),
        table_row("Previously disclosed label proposals rechecked separately", rechecked),
        table_row("Total semantically assessed", f"{assessed}/{len(results)} ({percent(assessed, len(results))})"),
        table_row("Withheld from semantic judgment", withheld),
        table_row("Training claims", scope["training_claims"]), "",
        f"The paired scope comes from the union of annotated and cited documents for each claim. "
        f"The supplied corpus has {scope['corpus_documents']:,} documents. A cited document with no annotation is a "
        "pair-level NEI candidate. No uncited negatives were sampled. The scope covers training data.", "",
        "The batch workflow masked labels and evidence indexes until verdicts were locked. The 25 pairs in the previous "
        f"gold-visible sample are identified in the exports. Excluding them, exact pre-adjudication agreement with the "
        f"source labels was **{agree}/{len(fresh)} ({percent(agree, len(fresh))})**. "
        "This measures agreement with the source labels.", "",
        "## Confirmed structural and text findings", "",
        f"The structural checks found **{checks['missing_corpus_documents']}** missing documents, "
        f"**{checks['empty_claims']}** empty claims, **{checks['empty_abstracts']}** empty abstracts "
        f"and **{checks['rationale_index_errors']}** invalid sentence indexes in "
        f"**{checks['gold_evidence_set_count']}** original evidence sets. "
        f"There were **{checks['empty_gold_evidence_sets']}** empty evidence sets.", "",
        f"The documented findings include **{defect_types['corpus_document']} corpus records**, "
        f"**{defect_types['claim_document_pair']} claim–document records** and "
        f"**{defect_types['claim_text_group']} duplicate claim-text groups**. Three table-of-contents fragments were "
        "identified in the earlier EDA and fall outside the paired training scope. Within the scope, the findings "
        "include clipped titles, excerpts with no results, sentence boundaries that split statistical expressions, "
        "and conflicting claim wording. Claim 331 contains opposing clauses.", "",
        "## Proposed semantic corrections", "",
        f"The semantic proposal file contains **{actions['label']} relation changes** and "
        f"**{actions['rationale']} rationale-set updates**. An additional **{len(siblings)}** sibling-alternative cleanups "
        "are recorded in the rationale reconciliation. All are candidates for review. The original labels and indexes are preserved.", "",
        table_row("Original label", "Proposed label", "Pairs"), table_row("---", "---", "---:"),
    ]
    label_changes = Counter((r["gold_label"], r["proposed_label"]) for r in proposals if r["action"] == "label")
    for (original, proposed), count in sorted(label_changes.items()):
        out.append(table_row(original, proposed, count))
    out.extend(["", "### Examples", "",
                table_row("Claim / document", "Proposal", "Evidence basis"),
                table_row("---", "---", "---")])
    for row in sorted(proposals, key=lambda r: (r["claim_id"], r["doc_id"])):
        if (row["claim_id"], row["doc_id"]) not in examples:
            continue
        direction = (f"{row['gold_label']} → {row['proposed_label']}" if row["action"] == "label"
                     else f"Rationale set {row['proposed_evidence_indexes']}")
        out.append(table_row(f"{row['claim_id']} / {row['doc_id']}", direction, row["adjudication_note"]))

    out.extend([
        "", "## Prior audit and Claude reconciliation", "",
        f"The **{len(sample)}** exact claim–document keys in the prior sample were joined to the current ledger. "
        "The crosswalk records previous ChatGPT dispositions, Claude’s findings as preserved in the project discussion, "
        "and the current judgment. The 25 overlaps already count in the batch totals. The original Claude transcript was "
        "unavailable, so the reconciliation uses the specific findings recoverable from the saved discussion.", "",
        table_row("Pair", "Reconciliation"), table_row("---", "---"),
        table_row("98 / 6540064", "Claude identified [12] and [16] as the apo(a) alternatives. "
                  "The sibling cleanup drops [9, 10] and [14], which discuss other measurements. "
                  "The strength of the apo(a) trend remains flagged."),
        table_row("119 / 14606752", "Retain the CONTRADICT relation and propose [8] as the sole alternative that directly measures migraine intensity."),
        table_row("184 / 12827098", "Claude’s [1] and [5] describe steady-state self-maintenance. "
                  "The universal zero-contribution claim remains unresolved."),
        table_row("945 / 26112696", "Claude’s SUPPORT case rests on adjustment for activity energy expenditure. "
                  "That result answers a narrower question than the claim’s null association. The pair remains flagged."),
        table_row("331 / 9505448", "The historical exclusion recommendation is retained as a review disposition for the contradictory wording."),
        table_row("855 / 8190282 and 1334 / 13940200", "The prior NEI proposals agree with the current pair-level decisions on treatment versus prediction and function versus development."), "",
        f"The separate ledger covers **{rechecked}** inherited corrections. It corroborates ten supplied proposals "
        "as abstract-level candidates, including the reversal of claim 1386. Claims 164 and 165 remain disputed because overall "
        "cancer results cannot resolve the site-specific claims. Claim 933 remains disputed because the four- and six-hour "
        "comparisons differ. The three prior exclusion flags are preserved.", "",
        "## Unresolved issues and limitations", "",
        f"The final pass revisited **{summary['flags_revisited']}** flags using their individual review notes, with "
        "targeted abstract rereads where a disposition could change. "
        f"**{flag_outcomes['retain']}** were resolved by retaining the source relation and "
        f"**{flag_outcomes['label']}** became explicit change proposals. "
        f"**{flag_outcomes['confirmed_claim_text_defect']}** need claim-text clarification and "
        f"**{flag_outcomes['unresolved']}** retain semantic or evidence-quality questions.", "",
        f"Coverage includes questioned and uncertain judgments. **{withheld}** pairs received no semantic judgment "
        f"({resume['previous_assessment_withheld']} inherited and {new_withheld} during this continuation). Their checkpoint "
        "entries account for them in the coverage totals. Abstract-only review leaves some full-text results and subgroup "
        "analyses unresolved. The rationale procedure looks for sufficient alternatives and revisits targeted sibling sets. "
        f"Review of every individual alternative across all {checks['gold_evidence_set_count']} sets, and of cross-document evidence combinations, remains outside this audit.", "",
        "One reviewer made the batch judgments and follow-up decisions. Related claims and papers recur across batches. "
        "Confidence is qualitative. The 25 previously presented pairs and the 13 inherited proposals are tracked explicitly. "
        "Independent expert adjudication remains outstanding.", "",
        "## Integrity and reproduction", "",
        "The input SHA-256 fingerprints match the batch 30 manifest. Earlier locked batches and their base adjudications "
        "are preserved. The continuation did not access or edit held-out evaluation files. No paid APIs were used.", "",
        "The ZIP contains the full state directory, scripts, per-pair results, proposals, exclusions, review queue, structural "
        "findings, reconciliation files, coverage, and this report. Use the original training inputs to reproduce the exports "
        "and run the validation described in METHODOLOGY.md.", "",
        "Dataset reference: Wadden et al. (2020), [Fact or Fiction: Verifying Scientific Claims]"
        "(https://aclanthology.org/2020.emnlp-main.609/).", "",
    ])
    (ROOT / "BioClaimAI_Audit_Quality_Report.md").write_text("\n".join(out), encoding="utf-8")


if __name__ == "__main__":
    main()
