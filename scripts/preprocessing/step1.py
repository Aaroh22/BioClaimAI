# Step 1: Clean the SciFact data and check for repeated claims.

# Skip three damaged papers and keep sentence numbers in the remaining papers.
# Remove training claims that also appear in the dev or test set.
# Delete the duplicate training claims and keep all their paper links and evidence.
# Flag similar wording claims for review and group related training claims for later splitting.
# Save cleaned copies and a summary in data/processed/scifact/step1/.

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data"
EXCLUDED = {12207167, 36271512, 86217760}
NEAR_THRESHOLD = 0.80
SPLITS = ("train", "dev", "test")


def normalize(text):
    return " ".join(text.lower().split())


def documents(row):
    return set(row["cited_doc_ids"]) | set(map(int, row["evidence"]))


def validate(rows, corpus):
    for row in rows:
        if not documents(row) <= corpus.keys():
            raise ValueError(f"Missing referenced document for claim {row['id']}")
        for doc, annotations in row["evidence"].items():
            size = len(corpus[int(doc)]["abstract"])
            for annotation in annotations:
                indices = annotation["sentences"]
                if not indices or any(not 0 <= i < size for i in indices):
                    raise ValueError(f"Invalid evidence for claim {row['id']}, doc {doc}")


def compare(splits):
    """Compare all within- and cross-split pairs using a trigram index."""
    index = defaultdict(list)
    sizes = {}
    texts = {}
    pairs = []
    for split, rows in splits.items():
        for row in rows:
            key = (split, row["id"])
            text = normalize(row["claim"])
            if not text or key in texts:
                raise ValueError(f"Blank text or duplicate ID at {key}")
            texts[key] = text
            grams = {text[i:i+3] for i in range(len(text)-2)} or {text}
            sizes[key] = len(grams)
            shared = Counter(other for gram in grams for other in index[gram])
            for other, overlap in sorted(shared.items()):
                score = 2 * overlap / (sizes[other] + len(grams))
                if score >= NEAR_THRESHOLD:
                    pairs.append({
                        "left_split": other[0], "left_id": other[1],
                        "right_split": split, "right_id": row["id"],
                        "kind": "exact" if texts[other] == text else "near",
                        "dice": round(score, 6),
                    })
            for gram in grams:
                index[gram].append(key)
    return pairs


def clean_train(rows, held_out):
    """Combine only equal text, retaining all original citations and evidence."""
    by_text = defaultdict(list)
    removed = []
    for row in rows:
        text = normalize(row["claim"])
        if text in held_out:
            removed.append(row["id"])
        else:
            by_text[text].append(row)

    cleaned, sources = [], {}
    for duplicates in by_text.values():
        first = min(duplicates, key=lambda r: r["id"])
        sources[first["id"]] = sorted(r["id"] for r in duplicates)
        if len(duplicates) == 1:
            cleaned.append(first)
            continue
        citations = list(dict.fromkeys(d for r in duplicates for d in r["cited_doc_ids"]))
        evidence = {}
        for row in duplicates:
            for doc, annotations in row["evidence"].items():
                alternatives = evidence.setdefault(doc, [])
                for annotation in annotations:
                    if annotation not in alternatives:
                        alternatives.append(annotation)
                if len({a["label"] for a in alternatives}) > 1:
                    raise ValueError(f"Conflicting labels for {sources[first['id']]}, doc {doc}")
        cleaned.append(dict(first, evidence=evidence, cited_doc_ids=citations))
    return cleaned, sources, sorted(removed)


def claim_groups(rows, sources, pairs):
    """Connect retained claims through shared papers or near-matching text."""
    canonical = {source: cid for cid, ids in sources.items() for source in ids}
    parent = {cid: cid for cid in sources}

    def root(cid):
        while parent[cid] != cid:
            parent[cid] = parent[parent[cid]]
            cid = parent[cid]
        return cid

    def connect(a, b):
        a, b = root(a), root(b)
        parent[max(a, b)] = min(a, b)

    owner = {}
    for row in rows:
        cid = row["id"]
        for doc in documents(row):
            connect(cid, owner.setdefault(doc, cid))
    for pair in pairs:
        if pair["left_split"] == pair["right_split"] == "train":
            a, b = pair["left_id"], pair["right_id"]
            if a in canonical and b in canonical:
                connect(canonical[a], canonical[b])
    return [{"claim_id": cid, "group_id": root(cid), "source_ids": sources[cid]}
            for cid in sorted(sources)]


def counts(corpus, rows):
    return {
        "documents": len(corpus),
        "abstract_sentences": sum(len(doc["abstract"]) for doc in corpus.values()),
        "train_claims": len(rows),
        "train_unique_texts": len({normalize(r["claim"]) for r in rows}),
        "train_claim_doc_pairs": sum(len(documents(r)) for r in rows),
        "train_unique_text_doc_pairs": len({(normalize(r["claim"]), d)
                                            for r in rows for d in documents(r)}),
        "train_evidence_sets": sum(len(a) for r in rows for a in r["evidence"].values()),
    }


def run(data=DATA):
    raw = data / "raw/scifact"
    out = data / "processed/scifact/step1"
    hashes = {}

    def read(name):
        content = (raw / name).read_bytes()
        hashes[name] = hashlib.sha256(content).hexdigest()
        return [json.loads(line) for line in content.splitlines()]

    docs = read("corpus.jsonl")
    corpus = {doc["doc_id"]: doc for doc in docs}
    if len(corpus) != len(docs) or not EXCLUDED <= corpus.keys():
        raise ValueError("Duplicate corpus ID or expected exclusions missing")
    kept = {k: v for k, v in corpus.items() if k not in EXCLUDED}
    splits = {s: read(f"claims_{s}.jsonl") for s in SPLITS}
    train = splits["train"]
    validate(train, kept)
    validate(splits["dev"], kept)
    pairs = compare(splits)
    held_out = {normalize(r["claim"]) for s in ("dev", "test") for r in splits[s]}
    cleaned, sources, removed = clean_train(train, held_out)
    groups = claim_groups(cleaned, sources, pairs)
    sizes = Counter(g["group_id"] for g in groups)
    report = {
        "input_sha256": hashes,
        "before": counts(corpus, train),
        "after": counts(kept, cleaned),
        "unchanged": {s: len(splits[s]) for s in ("dev", "test")},
        "excluded_documents": sorted(EXCLUDED),
        "removed_train_overlap_ids": removed,
        "merged_train_ids": [ids for ids in sources.values() if len(ids) > 1],
        "near_dice_threshold": NEAR_THRESHOLD,
        "raw_pair_counts": dict(Counter(
            f"{p['left_split']}-{p['right_split']}-{p['kind']}" for p in pairs)),
        "remaining_exact_train_eval_matches": sum(
            normalize(r["claim"]) in held_out for r in cleaned),
        "groups": len(sizes),
        "multi_claim_groups": sum(n > 1 for n in sizes.values()),
        "largest_group": max(sizes.values(), default=0),
    }
    out.mkdir(parents=True, exist_ok=True)
    for name, records in [("corpus", kept.values()), ("claims_train", cleaned),
                          ("claim_groups", groups), ("claim_matches", pairs)]:
        with (out / f"{name}.jsonl").open("w", encoding="utf-8") as stream:
            for record in records:
                print(json.dumps(record, ensure_ascii=False), file=stream)
    summary = json.dumps(report, indent=2, sort_keys=True)
    (out / "report.json").write_text(summary + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
