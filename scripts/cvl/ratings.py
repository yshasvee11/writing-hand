"""Aggregate blinded A/B/tie votes, giving each writer equal weight."""

import argparse
import csv
import json
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean


def score(key, ratings):
    pairs = {str(r["pair"]): r for r in key["rows"]}
    rng = random.Random(730)
    scores = {}
    for question in ("resemblance", "legibility", "preference"):
        groups = defaultdict(list)
        for record in ratings:
            vote = record[question + " A/B/tie"].strip().lower()
            if not vote:
                continue
            if vote not in ("a", "b", "tie"):
                raise ValueError("Enter A, B or tie on pair " + record["pair"])
            pair = pairs[record["pair"]]
            personal = (pair["A"] == "personal") == (vote == "a")
            groups[pair["writer"]].append(0 if vote == "tie" else 1 if personal else -1)
        if groups:
            writers = {w: mean(v) for w, v in groups.items()}
            values = list(writers.values())
            boot = sorted(mean(rng.choices(values, k=len(values))) for _ in range(2000))
            scores[question] = {
                "writers": writers,
                "net_personal_preference": mean(values),
                "ties": sum(v.count(0) for v in groups.values()),
                "ci95": [boot[49], boot[1949]] if len(groups) > 1 else None,
            }
    return scores


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("ratings", nargs="+", type=Path)
    args = parser.parse_args()
    rows = []
    for path in args.ratings:
        with path.open(encoding="utf-8-sig", newline="") as source:
            rows.extend(csv.DictReader(source))
    result = score(json.loads((args.study / "key.json").read_text()), rows)
    print(json.dumps(result, indent=2) if result else "No votes yet.")
