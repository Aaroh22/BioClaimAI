# BioClaimAI semantic annotation audit

**Final quality report**

The batch 30 checkpoint had **326** pending pairs. The continuation recorded **318 semantic judgments** and **8 withheld assessments**. **46/46 batches have recorded outcomes**. **0 pairs await a batch judgment** and **0 await comparison or adjudication**.

## Coverage

| Measure | Count |
| --- | ---: |
| In-scope training claim–document pairs | 919 |
| Pairs recorded in the batch ledger | 906 |
| Batch semantic judgments | 894 |
| Previously disclosed label proposals rechecked separately | 13 |
| Total semantically assessed | 907/919 (98.7%) |
| Withheld from semantic judgment | 12 |
| Training claims | 809 |

The paired scope comes from the union of annotated and cited documents for each claim. The supplied corpus has 5,183 documents. A cited document with no annotation is a pair-level NEI candidate. No uncited negatives were sampled. The scope covers training data.

The batch workflow masked labels and evidence indexes until verdicts were locked. The 25 pairs in the previous gold-visible sample are identified in the exports. Excluding them, exact pre-adjudication agreement with the source labels was **706/869 (81.2%)**. This measures agreement with the source labels.

## Confirmed structural and text findings

The structural checks found **0** missing documents, **0** empty claims, **0** empty abstracts and **0** invalid sentence indexes in **957** original evidence sets. There were **0** empty evidence sets.

The documented findings include **18 corpus records**, **11 claim–document records** and **2 duplicate claim-text groups**. Three table-of-contents fragments were identified in the earlier EDA and fall outside the paired training scope. Within the scope, the findings include clipped titles, excerpts with no results, sentence boundaries that split statistical expressions, and conflicting claim wording. Claim 331 contains opposing clauses.

## Proposed semantic corrections

The semantic proposal file contains **53 relation changes** and **39 rationale-set updates**. An additional **2** sibling-alternative cleanups are recorded in the rationale reconciliation. All are candidates for review. The original labels and indexes are preserved.

| Original label | Proposed label | Pairs |
| --- | --- | ---: |
| CONTRADICT | NEI | 21 |
| NEI | CONTRADICT | 9 |
| NEI | SUPPORT | 4 |
| SUPPORT | CONTRADICT | 1 |
| SUPPORT | NEI | 18 |

### Examples

| Claim / document | Proposal | Evidence basis |
| --- | --- | --- |
| 246 / 3430789 | SUPPORT → NEI | Consistent with the prior audit, the result concerns kidney injury in severe cases. The broad no-benefit proposition is unassessed. |
| 855 / 8190282 | CONTRADICT → NEI | All randomized participants already had respiratory failure. Treatment effects on oxygenation and intubation cannot determine whether NIV predicts onset. |
| 908 / 6923961 | NEI → CONTRADICT | PGE2 promotes intestinal tumor growth through silencing the gene classes in the claim, directly reversing the outcome direction. |
| 1229 / 1676568 | Rationale set [4, 5, 6] | Sentence 4 links MMPs to disassembly; sentences 5 and 6 add the delivery and secretion mechanism to the evidentiary set. |
| 1307 / 18231807 | NEI → SUPPORT | Antigen-independent scFv clustering triggers tonic CAR signaling, directly supporting the claim in this system. |
| 1334 / 13940200 | SUPPORT → NEI | Neither the disease association nor the soluble biomarker measures the developmental process of Tregs. |

## Prior audit and Claude reconciliation

The **25** exact claim–document keys in the prior sample were joined to the current ledger. The crosswalk records previous ChatGPT dispositions, Claude’s findings as preserved in the project discussion, and the current judgment. The 25 overlaps already count in the batch totals. The original Claude transcript was unavailable, so the reconciliation uses the specific findings recoverable from the saved discussion.

| Pair | Reconciliation |
| --- | --- |
| 98 / 6540064 | Claude identified [12] and [16] as the apo(a) alternatives. The sibling cleanup drops [9, 10] and [14], which discuss other measurements. The strength of the apo(a) trend remains flagged. |
| 119 / 14606752 | Retain the CONTRADICT relation and propose [8] as the sole alternative that directly measures migraine intensity. |
| 184 / 12827098 | Claude’s [1] and [5] describe steady-state self-maintenance. The universal zero-contribution claim remains unresolved. |
| 945 / 26112696 | Claude’s SUPPORT case rests on adjustment for activity energy expenditure. That result answers a narrower question than the claim’s null association. The pair remains flagged. |
| 331 / 9505448 | The historical exclusion recommendation is retained as a review disposition for the contradictory wording. |
| 855 / 8190282 and 1334 / 13940200 | The prior NEI proposals agree with the current pair-level decisions on treatment versus prediction and function versus development. |

The separate ledger covers **13** inherited corrections. It corroborates ten supplied proposals as abstract-level candidates, including the reversal of claim 1386. Claims 164 and 165 remain disputed because overall cancer results cannot resolve the site-specific claims. Claim 933 remains disputed because the four- and six-hour comparisons differ. The three prior exclusion flags are preserved.

## Unresolved issues and limitations

The final pass revisited **241** flags using their individual review notes, with targeted abstract rereads where a disposition could change. **5** were resolved by retaining the source relation and **5** became explicit change proposals. **5** need claim-text clarification and **226** retain semantic or evidence-quality questions.

Coverage includes questioned and uncertain judgments. **12** pairs received no semantic judgment (4 inherited and 8 during this continuation). Their checkpoint entries account for them in the coverage totals. Abstract-only review leaves some full-text results and subgroup analyses unresolved. The rationale procedure looks for sufficient alternatives and revisits targeted sibling sets. Review of every individual alternative across all 957 sets, and of cross-document evidence combinations, remains outside this audit.

One reviewer made the batch judgments and follow-up decisions. Related claims and papers recur across batches. Confidence is qualitative. The 25 previously presented pairs and the 13 inherited proposals are tracked explicitly. Independent expert adjudication remains outstanding.

## Integrity and reproduction

The input SHA-256 fingerprints match the batch 30 manifest. Earlier locked batches and their base adjudications are preserved. The continuation did not access or edit held-out evaluation files. No paid APIs were used.

The ZIP contains the full state directory, scripts, per-pair results, proposals, exclusions, review queue, structural findings, reconciliation files, coverage, and this report. Use the original training inputs to reproduce the exports and run the validation described in METHODOLOGY.md.

Dataset reference: Wadden et al. (2020), [Fact or Fiction: Verifying Scientific Claims](https://aclanthology.org/2020.emnlp-main.609/).
