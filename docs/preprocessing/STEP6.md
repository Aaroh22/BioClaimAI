# Step 6 · Final validation and export

Step 6 checks all six datasets and copies the saved Step 5 training and
internal validation files into `data/processed/scifact/final/`. Each file
keeps its original bytes, including row order, whitespace and metadata.

## Run and verify

Run from the repository root after generating Steps 1–5. Python 3.10+ and
the standard library are enough.

```sh
python3 scripts/preprocessing/step6.py
python3 -m unittest discover -s tests -v
```

The script checks the inputs before replacing any previous export. If a check
fails, inspect the named source file or record. A previous export may still
be present. Only a successful run verifies it against the current inputs.

## Files to use

- `final/train/` contains the six training files.
- `final/validation/` contains the six internal validation files.
- `final/manifest.json` lists each relative filename, task, row count,
  class counts and SHA-256 fingerprint. It also records both label mappings,
  the total row count and the Step 5 split seed of 42. A fingerprint changes
  if the file contents change.
- `final/validation_report.json` summarizes the checks, raw input fingerprints,
  internal overlap counts and remaining limitations.

The existing Git ignore rule covers all 14 output files. The export has no
timestamps or machine-specific paths. The tests rebuild it in a temporary
folder and compare all 14 files byte for byte.

## Verified record counts

| Dataset | Training | Internal validation | Total |
| --- | ---: | ---: | ---: |
| Baseline full abstract | 733 | 179 | 912 |
| Baseline evidence only | 1,043 | 262 | 1,305 |
| Audited full abstract | 670 | 163 | 833 |
| Audited evidence only | 942 | 232 | 1,174 |
| Baseline evidence extraction | 6,719 | 1,657 | 8,376 |
| Audited evidence extraction | 6,155 | 1,500 | 7,655 |
| **All six** | **16,262** | **3,993** | **20,255** |

These are rows across six versions of the data. One claim can appear with
several papers, evidence alternatives or individual sentences.

## What Step 6 checks

1. Compare the raw corpus and all three raw claim files with the SHA-256
   fingerprints saved in Step 1. Official dev and test only need a byte
   comparison. Check Step 1 files against the fingerprints in Step 2.
2. Check every retained abstract against the raw paper. Verify the original
   claim text and exactly which source IDs reference each paper, including
   merged claims.
3. Use the Step 3 and 4 functions in memory to reconstruct the expected
   rows from the saved Step 2 pairs and decisions. Check every field against
   both the earlier datasets and the combined Step 5 partitions.
4. Check that each full abstract occurs once per claim and paper. For
   evidence-only NLI, each independent alternative gets its own row. Joint
   sentences stay together. For example, two alternatives each weigh 0.5,
   so the pair still contributes a total weight of one.
5. Verify the NLI labels CONTRADICT (0), NEI (1) and SUPPORT (2). For
   evidence extraction, a sentence receives 1 if its original index occurs
   in any annotated evidence set for that pair. Otherwise it receives 0.
   Repeated text at different sentence indices is valid.
6. Compare each row with the saved group assignment. Across all six datasets,
   the 392 training groups and 98 validation groups share zero group IDs,
   claim IDs, normalized claim texts, source IDs, document IDs or claim–paper
   pairs. The script found no missing or duplicate records.
7. Copy all 12 dataset files directly from Step 5 and verify their bytes.
   Step 6 does not choose a new split or change any annotations.

## Limitations

- **Official evaluation overlap.** The internal checks cannot rule out
  paraphrases or closely related claims in official dev or test. Step 5
  preserved all training rows. Step 1 match records remain available for
  future analysis.
- **Audit quality.** The Step 2 corrections were AI-assisted and have no
  independent expert verification. Matching those annotations confirms
  consistency, not scientific correctness.
- **Baseline NEI.** A citation without annotated evidence became a provisional
  NEI training example. The metadata keeps its `NEI_CANDIDATE` status.
- **Provisional negatives.** An unmarked sentence can still contain useful
  evidence that a reviewer missed.
- **Shortcut learning.** Evidence-only NLI supplies annotated sentences for
  SUPPORT and CONTRADICT but selects NEI context by wording. A model might
  learn differences in passage length or wording instead of reasoning about
  the claim. Scores on these inputs assume evidence is already available and
  cannot measure end-to-end evidence finding. Keep annotation metadata out of
  model inputs.
