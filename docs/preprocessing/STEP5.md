# Step 5 · Training and internal validation

Step 5 puts every row from Steps 3 and 4 into either training or internal
validation. It keeps all 804 cleaned claims in the baseline and preserves
the audited version exactly as it was produced. It makes no new exclusions.
The exact duplicate decisions from Step 1 still apply.

## Run and check

Run these commands from the repository root after generating Steps 1–4.
The script uses the Python standard library.

```sh
python3 scripts/preprocessing/step5.py
python3 -m unittest discover -s tests -v
```

The Git-ignored folder `data/processed/scifact/step5/` contains 14 files.

- `train/` and `validation/` each contain the six original dataset filenames.
- `group_assignments.json` maps each Step 1 group ID to either `train` or `validation`.
- `report.json` records the seed, counts, percentages, class distributions and overlap checks.

## How the split works

Step 1 already grouped claims that share papers or have similar wording.
We keep all 490 groups intact. If one claim in a group goes into training,
every other claim in that group goes there too. The same rule covers all
papers, evidence alternatives and sentences in all six files.

With seed 42, the script tries 500 ways to set aside 98 whole groups for
validation. It picks the one that puts closest to 20% of each class in
validation across the six datasets. It scores each choice by adding the
squared differences from 0.20. The other 392 groups go into training.
This keeps the original class frequencies without adding or dropping rows.

## Record counts

Groups can contain different numbers of papers and sentences. That is why
20% of groups can produce slightly more or less than 20% of rows.

| Dataset | Original | Training | Validation | Train % | Validation % |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline full abstract | 912 | 733 | 179 | 80.37 | 19.63 |
| Baseline evidence only | 1,305 | 1,043 | 262 | 79.92 | 20.08 |
| Audited full abstract | 833 | 670 | 163 | 80.43 | 19.57 |
| Audited evidence only | 1,174 | 942 | 232 | 80.24 | 19.76 |
| Baseline evidence extraction | 8,376 | 6,719 | 1,657 | 80.22 | 19.78 |
| Audited evidence extraction | 7,655 | 6,155 | 1,500 | 80.40 | 19.60 |

## Class counts

For NLI, 0 means CONTRADICT, 1 means NEI and 2 means SUPPORT.
For evidence extraction, 0 means unmarked and 1 means annotated evidence.
Unmarked sentences remain provisional negatives.

| Dataset | Train 0 | Train 1 | Train 2 | Validation 0 | Validation 1 | Validation 2 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline full abstract | 158 | 281 | 294 | 36 | 70 | 73 |
| Baseline evidence only | 270 | 281 | 492 | 71 | 70 | 121 |
| Audited full abstract | 145 | 261 | 264 | 33 | 65 | 65 |
| Audited evidence only | 239 | 261 | 442 | 59 | 65 | 108 |
| Baseline evidence extraction | 5,897 | 822 | — | 1,457 | 200 | — |
| Audited evidence extraction | 5,381 | 774 | — | 1,316 | 184 | — |

## What the checks cover

Across all six datasets, training and internal validation share zero group IDs,
claim IDs, normalized claim texts, original source IDs, document IDs or
claim–document pairs. Step 1 normalizes text by lowercasing it and collapsing
extra whitespace. The tests check each saved row against its group assignment,
compare the combined partitions with the full original records and reproduce
all 14 files byte for byte in a temporary folder.

**Official evaluation remains separate.** We deliberately kept all training
data from Steps 3 and 4. Claims may still express the same idea as an
official dev or test claim, including an opposite version of that idea.
The internal checks cannot rule out this kind of benchmark leakage.
Step 5 leaves the official files and `step1/claim_matches.jsonl` unchanged
for future evaluation analysis.
