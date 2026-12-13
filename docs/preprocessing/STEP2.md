# Step 2 · Reviewed SciFact claim–document pairs

Run from the BioClaimAI root with Python 3.10+ and the standard library.
The local raw SciFact files and completed Step 1 outputs are prerequisites.

```sh
python3 scripts/preprocessing/step2.py
python3 -m unittest tests.preprocessing.test_step2 -v
```

The script writes four files under `data/processed/scifact/step2/`, covered by
the existing Git ignore rule for data. Each JSONL line is one JSON object.
The two versions share the Step 1 corpus. Look up each paper by `doc_id`.

| Measure | baseline.jsonl | audited.jsonl |
| --- | ---: | ---: |
| Distinct claims | 804 | 736 |
| Claim–document pairs | 912 | 833 |
| SUPPORT | 367 | 329 |
| CONTRADICT | 194 | 178 |
| NEI_CANDIDATE (citation only) | 351 | 0 |
| NEI (reviewed, insufficient evidence) | 0 | 326 |
| Pairs with positive evidence | 561 | 507 |
| Evidence sets | 954 | 848 |
| Pairs with multiple alternative sets | 268 | 233 |
| Sentence references across all sets | 1,022 | 961 |

A paper can address several claims. Each claim can cite several papers.
A label describes the relationship for that one pair. The baseline preserves
Step 1 annotations. Both files carry the original `official_label` (null for a
citation alone), the version's `label`, claim text, Step 1 claim ID, paper ID,
original source IDs and nested `evidence_sets`. Sentence numbers start at zero.
For example, `[[12], [16]]` gives two alternatives. `[[3, 4]]` uses both
sentences together. Each occurrence counts as a sentence reference.

## How decisions were made

1. Match each Step 1 claim to its original IDs using `claim_groups.jsonl`.
   Check membership against the raw training file for each paper. Claim 89
   has sources 89 and 90 for document 22406695 and only 89 for 7521113.
   Four original pairs from claims 88, 871 and 1291 are logged as skipped.
   Three redundant pair records collapse into existing pairs. Every original
   audit pair ID appears once across the decision log.
2. Use the final audit dispositions, including follow-ups. The review covered
   the 53 label and 39 evidence proposals in `proposed_corrections.jsonl`.
   All 92 were accepted for this release after comparing their stated reasons
   with the claims, original annotations and relevant abstract evidence.
   A label change to NEI requires a specific gap such as the wrong population,
   treatment, comparison or outcome. For example, claim 855 concerns prediction
   while the study enrolled people who already had the condition. For 748 the
   abstract attributes recruitment to phosphorylation. For 1289 the estimate
   covers a drug class. These scope distinctions support the final NEI decisions
   despite different initial readings. New SUPPORT and CONTRADICT labels require
   a result or direct inference grounded in the paper. For 1072 mortality fell
   while a combined outcome was stable.
3. The 13 published proposals use `previous_decisions.jsonl`. Nine become NEI,
   1386 becomes SUPPORT with the rechecked set `[3, 4]`, and 164, 165 and 933
   are excluded because their comparisons remain disputed. The earlier
   25-pair sample is a cross-check on existing decisions. Its four suggested
   NEI changes count once within the 53 label changes.
4. For evidence edits, use the adjudicated indices together as one complete
   set. Replace sets that lack a necessary link or address the wrong result.
   Also keep the original direct result for 432, 854 and 1205 alongside the
   fuller set. Leave unrelated pairs' alternatives intact. Apply the separate
   sibling review for 98 (`[[12], [16]]`) and 119 (`[[8]]`). Claim 98's
   label remains flagged. NEI and candidates always carry `[]`, even when
   review notes point to sentences for diagnosis.
5. A citation alone becomes NEI when the audit agrees or explicitly retains
   NEI after review. Among 351 candidates, 278 became NEI, 4 became SUPPORT,
   9 became CONTRADICT and 60 were excluded. Another 48 original annotations
   became NEI. Of the 833 audited pairs, 167 retain an official label with
   `open_flag` set to true. These carry unresolved questions. The audit is
   based on abstracts and has no independent expert sign-off.

## Exclusions and traceability

The 79 exclusions comprise 60 provisional candidates and 19 officially labeled
pairs. Each pair has one primary reason, counted in this order.

| Reason | Pairs |
| --- | ---: |
| Assessment withheld | 12 |
| Disputed published changes | 3 |
| Earlier sample explicitly recommended deferral | 6 |
| Confirmed wording defect after the prior deferrals | 4 |
| EDA exclusion still unresolved (788) | 1 |
| Other flagged NEI candidates | 53 |

The six prior sample deferrals are specific to the documents recorded for
71, 184, 331, 780, 945 and 1394. For 780 the second paper stays. Claim 331
also has a confirmed wording defect. The audit resolved the earlier EDA
concern for 787 and retained its annotation. For 788 the original evidence
still leaves two possible interpretations, so the EDA exclusion stands.

`decisions.jsonl` records 912 pair decisions plus the four skipped source
pairs. Each decision links back to the audit by `pair_ids`. The before and
after values contain the label followed by its evidence sets. A null after
value means exclusion. Six earlier suggestions are marked `skipped_proposal`
with reasons, covering three disputed published reversals, the prior suggestions
for 184 and 945, and the superseded EDA exclusion for 787.

`report.json` gives counts, transitions, and input fingerprints. The script
checks the reviewed audit snapshot (SHA-256 of the eight JSONL exports in
EXPORTS order with LF line endings), original training hash, Step 1 corpus,
pair coverage, and evidence bounds before publishing. Review changed inputs
before updating the fingerprints. Competing proposals stop the build.
Running the same release again regenerates the four files deterministically.
