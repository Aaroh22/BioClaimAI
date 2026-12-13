# Step 3 · NLI training examples

Natural language inference (NLI) compares a passage from a paper (the
`premise`) with a claim (the `hypothesis`). The target label describes
how the passage relates to the claim.

Run from the repository root with Python 3.10+ after completing Steps 1 and 2.

```sh
python3 scripts/preprocessing/step3.py
python3 -m unittest tests.preprocessing.test_step3 -v
```

## Output files

The script writes four datasets and `report.json` inside the Git-ignored
`data/processed/scifact/step3/` folder. Each JSONL line contains one example.

| Dataset | CONTRADICT (0) | NEI (1) | SUPPORT (2) | Rows | Pairs |
| --- | ---: | ---: | ---: | ---: | ---: |
| baseline_full_abstract.jsonl | 194 | 351 | 367 | 912 | 912 |
| baseline_evidence_only.jsonl | 341 | 351 | 613 | 1,305 | 912 |
| audited_full_abstract.jsonl | 178 | 326 | 329 | 833 | 833 |
| audited_evidence_only.jsonl | 298 | 326 | 550 | 1,174 | 833 |

## How the examples work

**Full abstract.** Each claim and paper appear together once. The premise
includes every sentence in the Step 1 abstract, in order. Each row weighs 1.

**Evidence only.** For SUPPORT and CONTRADICT, the script copies the exact
evidence sets from the corresponding Step 2 version. For audited claim 98,
`[[12], [16]]` means either sentence can justify the verdict. Each gets a
separate row with weight 0.5. For audited claim 2, `[[2, 4]]` means both
sentences belong together in one row with weight 1.

Each of a pair's alternatives receives weight 1 divided by the number of
alternatives. The weights sum to one per pair. Use the row weights when
calculating a future training loss so that pairs with many alternatives
have the same influence as other pairs.

**NEI (not enough information).** Each NEI pair contributes one evidence-only
row of weight 1. The script picks the sentence with the greatest overlap in
wording with the claim. It ignores case and extra whitespace for scoring
and compares distinct groups of three consecutive characters. The Dice score
is twice the number of shared groups divided by the sum of the two group
counts. The earliest sentence wins a tie, including when all scores are zero.
The original sentence text goes into the premise. It provides context and
the list of annotated evidence stays empty.

The baseline uses label 1 for all 351 provisional citations and records
`annotation_label = NEI_CANDIDATE` and `provisional = true` in metadata.
The audited dataset has 326 reviewed NEI pairs.

## Tracing a row

- `claim_id`, `doc_id`, `source_ids` and `group_id` link the example back
  to the cleaned pair, its original claim IDs and its Step 1 group.
- `sentence_indices` lists the original zero-based positions in the paper.
  Metadata keeps the Step 2 evidence sets, original and current labels,
  audit pair IDs, review action, audit source and any open flag.
- `selection_method` identifies the full abstract, annotated evidence or
  lexical NEI selection. Metadata adds the alternative number and count
  for annotated rows or the Dice score for NEI selections.
- For future model inputs, use the premise and hypothesis only. The metadata
  includes label information. The evidence-only version supplies known
  evidence for SUPPORT and CONTRADICT, so evaluation on it assumes that
  evidence is already available.

## Input lengths

Length counts characters in the original passage and claim plus one space.
The report includes minimum, mean, median, 95th percentile and maximum,
alongside label and selection counts and total weights.

| Version | Passage | Mean characters | Median | 95th percentile | Maximum |
| --- | --- | ---: | ---: | ---: | ---: |
| Baseline | Full abstract | 1,632.64 | 1,346 | 2,978 | 4,579 |
| Baseline | Evidence only | 296.97 | 281 | 478 | 947 |
| Audited | Full abstract | 1,642.59 | 1,361 | 2,978 | 4,579 |
| Audited | Evidence only | 306.41 | 286 | 531 | 1,279 |
