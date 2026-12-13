# SciFact Step 1

Run from the repository root with Python 3.10+ and the standard library.
The integration tests check the generated files against the local SciFact release.

```sh
python3 scripts/preprocessing/step1.py
python3 -m unittest tests.preprocessing.test_step1 -v
```

The script reads the four JSONL files under `data/raw/scifact/`. It replaces
only its five outputs under `data/processed/scifact/step1/`, ignored by Git.
It does not read the semantic audit proposals or create splits.

| Measure | Raw | Clean |
| --- | ---: | ---: |
| Corpus documents | 5,183 | 5,180 |
| Abstract sentences | 45,952 | 45,081 |
| Training records | 809 | 804 |
| Unique normalized training texts | 807 | 804 |
| Claim ID and document pairs | 919 | 912 |
| Unique normalized text and document pairs | 916 | 912 |
| Training evidence sets | 957 | 954 |
| Official dev / test | 300 / 300 | 300 / 300 |

## Files and decisions

- `corpus.jsonl` omits only 12207167, 36271512 and 86217760, the three
  table-of-contents fragments identified in the EDA and structural audit.
  Every retained sentence stays in its original position, including punctuation.
- `claims_train.jsonl` excludes 871 and 1291 (dev matches) and 88 (test match).
  Exact comparison follows the notebook by lowercasing and collapsing whitespace.
  Original text stays intact. For identical training texts the lowest ID represents
  the union of citations and evidence alternatives. Conflicting labels for the
  same document stop the run. Claim 85 covers 86, and 89 covers 90.
  Document counts use both citations and evidence keys, counting each document
  once per claim. Four unique text–document links belonged to removed overlaps.
  The other three dropped links were redundant.
- `claim_matches.jsonl` lists original split names and IDs for every exact or
  near pair within and across splits. For different normalized texts, the
  Dice score is twice the number of shared distinct three-character sequences
  divided by the sum of the two set sizes. The review threshold is 0.80.
  There are 150 near pairs within training, 117 with dev and 113 with test.
  These are review candidates. Even high scores can hide opposite meanings or
  different numbers. This check can miss paraphrases. No near pair triggers
  automatic deletion. Three exact pairs within test are left intact.
- `claim_groups.jsonl` maps each retained training ID to its original source IDs
  and a group ID. Shared cited or evidence documents and near matches connect
  claims transitively. Keep all members of a group together in future splits.
  The smallest retained ID names each group. Of 490 groups, 218 contain multiple
  claims and the largest contains eight. Official evaluation claims do not
  participate in grouping. Review cross-split near matches separately before
  interpreting evaluation results.
- `report.json` records input SHA-256 hashes, counts, removals, merges and
  match statistics. Use the raw official dev and test files for evaluation.
