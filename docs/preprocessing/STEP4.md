# Step 4 · Evidence extraction training data

Each example pairs a claim with one sentence from a research abstract.
The target answers one question. Did the annotations mark this sentence
as evidence for this claim?

- **1** means the sentence appears in at least one evidence set for the
  claim and paper. Both supporting and contradicting evidence count.
- **0** means the sentence has no evidence annotation for this pair.
  We treat it as a provisional negative because reviewers may have missed
  useful evidence.

## Run and verify

Run these commands from the repository root after Steps 1 and 2.
Python 3.10+ and the standard library are sufficient.

```sh
python3 scripts/preprocessing/step4.py
python3 -m unittest tests.preprocessing.test_step4 -v
```

Step 4 reads the cleaned corpus and claim groups from Step 1 and the two
pair files, decisions and report from Step 2. Step 3 selects a sentence for
each NEI example to provide context for NLI. Step 4 works independently of
that selection and gives every NEI and NEI_CANDIDATE sentence label 0.

The script writes three files under the Git-ignored
`data/processed/scifact/step4/` directory.

- `baseline_evidence_extraction.jsonl` uses the original Step 2 baseline labels.
- `audited_evidence_extraction.jsonl` uses the retained pairs and reviewed
  evidence from Step 2.
- `report.json` records counts, class percentages, coverage and the number
  of negative rows per positive row.

## How sentences become rows

For audited claim 432 and paper 8002887, the two evidence sets are
`[[3], [3, 5]]`. Sentence 3 appears twice in the annotations. Step 4 walks
through the abstract once, so sentences 3 and 5 each get one positive row.
The metadata keeps both alternatives. A positive label identifies membership
in an evidence set. Some sentences need other sentences in that set to
justify the full verdict.

Rows follow claim ID, document ID and zero-based sentence index in ascending
order. Identical text at different positions keeps separate indices. The
same paper can have different evidence for different claims.

Use `claim` and `sentence` as the text inputs and `label` as the binary target.
Keep metadata out of model inputs because it contains the answers.

- `claim_id`, `doc_id`, `sentence_index`, `source_ids` and `group_id` identify
  the original sentence, merged claim sources and group for future splitting.
- `metadata.evidence_sets` preserves the complete sets for this version.
  `original_evidence_sets` preserves the baseline sets for comparison. Only
  this version's annotations determine the target.
- `provisional` marks a baseline NEI candidate at the pair level.
  `provisional_negative` marks every sentence with label 0 in either version.
- The metadata also keeps the version, official and Step 2 labels, review
  flag, audit pair IDs, action and source. The audit IDs link to the reasons
  in the Step 2 decision log.

## Coverage and class imbalance

| Measure | Baseline | Audited |
| --- | ---: | ---: |
| Step 2 pairs covered | 912 / 912 | 833 / 833 |
| Unique claims | 804 | 736 |
| Unique papers | 565 | 526 |
| Claim groups | 490 | 458 |
| Pairs with annotated evidence | 561 | 507 |
| Sentence records | 8,376 | 7,655 |
| Positive rows | 1,022 (12.20%) | 958 (12.51%) |
| Provisional negative rows | 7,354 (87.80%) | 6,697 (87.49%) |
| Negatives per positive | 7.20 | 6.99 |

Coverage counts every Step 2 pair with all its abstract sentences. The
audited evidence sets contain 961 sentence references. Three repeated
indices within pairs leave 958 distinct positive rows. Both files preserve
the original class distribution for balancing decisions during training.
