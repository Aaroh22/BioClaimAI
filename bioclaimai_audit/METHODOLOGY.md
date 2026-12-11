# BioClaimAI training annotation audit

## Scope and review protocol

The unit is a unique claim–document pair from the union of each training claim's explicit evidence-document keys and cited IDs. An explicit evidence key yields the original relation and list of alternative rationale sets. A cited ID without annotated evidence is a provisional pair-level NEI candidate, even when the claim has annotated evidence in a different document. No uncited negatives were sampled. This scope contains 919 pairs on 809 claims. The corpus has 5,183 abstracts. No development labels or full articles are used. The unit of a proposed evidence edit is a complete alternative set of zero-based corpus sentence indexes.

The review uses the supplied claim, title and all indexed abstract sentences in hash order across 20-pair batches. Original labels, rationale sets and case keys are absent from the blind input. The ledger is validated and locked before the comparison command can expose the batch's gold fields. The prior correction discussion exposed 13 pairs; those pairs are tracked in a separate inherited ledger. Relative to the original annotations, record a relation, confidence and short explanation for each fresh judgment. Decisive relations require sentence indexes. NEI or uncertain entries may identify contextual pointers for diagnosis; those pointers are never positive evidence.

- **SUPPORT** requires the abstract to support the material claim, allowing a conventional synonym or direct inference. Carry through the species, population, exposure or intervention, comparator, endpoint, direction, time and quantitative or modality qualifiers that alter the claim.
- **CONTRADICT** requires an incompatible result in sufficient alignment with the claim's scope. For an absence or equivalence claim, evaluate what the paper actually tested and the strength of its null result. Lack of significance alone is generally insufficient to prove no effect; explicit evidence against a claim of a strong association can still contradict that stronger claim.
- **NEI** means insufficient abstract evidence on this pair. Topic overlap, related entities, extrapolation across species, a proxy endpoint, pooled results for a specified subgroup, correlated changes, and proposed mechanisms may fail to establish the claim. Observational data support associations more readily than causation.
- **UNCERTAIN** is an audit state for genuinely competing readings or underspecified scope. Confidence H, M and L means high, moderate and low reviewer confidence. A confidence value is qualitative and uncalibrated.
- A high-confidence label match with at least one gold evidence alternative containing the sufficient blind rationale can be recorded as concordant. For NEI a high-confidence label match is sufficient. This concordance rule checks existence of a sufficient set. It does not certify every alternative gold set or minimality.
- Re-read revealed disagreements, nonmatching rationale selections and lower-confidence judgments. Retain an adequate existing alternative when the blind selection is a different valid rationale. Propose a new evidence set when the existing set lacks a material connection or qualifier that the supplied abstract supplies. A proposal is an auditable candidate, not an applied correction. Flag uncertainty about language, study design, exact scope and interpretation. Record recoverable typos as flags, and reserve exclusion for genuinely unusable text or previously flagged inherited exclusions. Missing evidence refers to the supplied cited abstract(s), not a search across the entire corpus.

## Reproducing the queue and resuming

Use Python 3 and place the three original files together in the source directory. The package omits copies of those files. The scripts use the Python standard library. State files hold completed judgments and adjudications; regenerating exports reproduces the decisions already recorded. Re-running semantic annotation may produce different judgments.

1. Run `python audit.py export --source /absolute/path/to/source`. Consult `summary.json` for the next batch and `coverage.csv` for pending adjudications. The input manifest checks SHA-256 hashes and queue settings on each run.
2. Run `python audit.py show BATCH --source /absolute/path/to/source` and review every row before looking at gold metadata for that batch. When resuming, use the next blind batch directly. The complete results export contains original labels, including pending rows, so use the blind view for prediction.
3. Pipe one row per pair to `python audit.py lock BATCH --source /absolute/path/to/source`. Use `ordinal|S/C/N/U/X|H/M/L|comma-separated_indexes_or_-|note`. Existing blind decisions cannot be overwritten with this command.
4. Run `python audit.py reveal BATCH --source /absolute/path/to/source`. Consult the blind abstract again when the displayed evidence excerpts lack context. Record each follow-up with `python audit.py adjudicate BATCH --source /absolute/path/to/source` using `ordinal|retain/flag/label/rationale/exclude|S/C/N/U/X|comma-separated_indexes_or_-|issue|note`.
5. Regenerate the exports after each completed batch. Read `review_queue.jsonl` for flagged and unfinished adjudications. The fresh blind queue and inherited discussion record use the same stable pair IDs.

Methodological reference: Wadden et al. (2020), [Fact or Fiction: Verifying Scientific Claims](https://aclanthology.org/2020.emnlp-main.609/). The stricter audit rules on modality, population and missing qualifiers are review decisions for this project.

Run `python report.py` after export to validate the coverage totals and regenerate the Markdown report. The structural checks cover the complete training scope, including queued pairs. They validate document presence, nonempty claim and evidence records, sentence-index bounds and repeated exact claim text. They do not detect semantic or phrasing errors in queued pairs.

`state/prior_recheck.jsonl` contains the abstract-based non-blind reconciliation of 13 previously exposed pairs. Newly withheld semantic judgments have status `assessment_withheld`; their source claim text, labels and rationale indexes are omitted from the exported result row. They do not enter the blind agreement matrix.

## Final continuation and verification

The continuation starts at batch 30 and uses the exact source fingerprints and pair assignment from the checkpoint. It preserves the batch 1–29 judgments and base adjudications. The delivered `state` includes the hashes of the prior checkpoints in `checkpoint_resume.json` and all available batch outcomes through batch 46.

The additional 25-example discussion sample is tracked through its original claim and document IDs. This sample overlaps the batch ledger. It is counted once in coverage and omitted from the fresh agreement calculation. The sample crosswalk identifies which Claude findings came from the comparison in the project discussion. The separate thirteen-example recheck uses the supplied published correction candidates.

- `review_queue.jsonl` contains open flags, including items requiring source-text clarification. `state/flag_followup.jsonl` holds the follow-up disposition for every initially flagged pair. Where a disposition changed, the earlier decision remains available in `state/adjudication.jsonl`.
- `proposed_corrections.jsonl` contains candidate relation changes and rationale-set additions or replacements. `rationale_reconciliation.jsonl` contains candidate deletions of sibling alternatives for two prior examples. All evidence indexes are zero-based and point to the original corpus.
- `structural_defects.jsonl` records documented issues in the supplied text and metadata. `structural_checks.json` records the exhaustive checks for missing and empty inputs, exact claim-text duplicates, and invalid indexes. Confirmed text defects do not imply a specific replacement claim or label.
- `prior_sample_reconciliation.jsonl` joins the matching 25 examples to current decisions. `previous_decisions.jsonl` preserves the separate 13 inherited label proposals, rechecks and disputed dispositions.

From the extracted audit directory, regenerate and verify with Python 3. Pass the directory containing the original training files as `--source`.

```sh
python audit.py export --source /absolute/path/to/source
python report.py
python validate.py --source /absolute/path/to/source
```

`validate.py` compares source hashes, locked batches, pair keys, original annotations, sentence bounds, coverage and exports. It regenerates the reports and output files in a temporary copy and compares them byte-for-byte. The included `validation.json` reports the completed check. Pass `--zip /absolute/path/to/BioClaimAI_Semantic_Audit_Final.zip` to additionally check archive members and their contents against the working directory.
