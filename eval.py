"""Score retrieval against a fixed question set.

Each question lists the source file that should answer it (or any unique piece of its name), or null when
the records should NOT cover it.
  - Covered questions: a hit means a retrieved chunk's file name contains the expected text.
  - Uncovered questions: a pass means nothing was retrieved above the similarity floor,
    or (with --answers) Claude replied that the records don't cover it.

Usage:
    python eval.py                                   (retrieval only, free)
    python eval.py --answers                         (also asks Claude, prints answers for review)
    python eval.py --questions eval/questions_real.json
"""
import argparse
import json
from pathlib import Path

import config
import rag


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--questions", type=Path, default=Path("eval/questions_sample.json"))
    ap.add_argument("-k", type=int, default=config.TOP_K)
    ap.add_argument("--answers", action="store_true", help="also generate answers with Claude (uses API credit)")
    args = ap.parse_args()

    cases = json.loads(args.questions.read_text(encoding="utf-8"))
    covered_hits = covered_total = uncovered_pass = uncovered_total = 0

    for n, case in enumerate(cases, 1):
        q, expected = case["question"], case["expected"]
        if args.answers:
            result = rag.answer(q, args.k)
            hits, answer_text = result["hits"], result["answer"]
        else:
            hits, answer_text = rag.retrieve(q, args.k), ""
        files = list(dict.fromkeys(h["metadata"]["source_file"] for h in hits))

        if expected is not None:
            covered_total += 1
            rank = next((i for i, f in enumerate(files, 1) if expected in f), None)  # substring: labels vary
            ok = rank is not None
            covered_hits += ok
            detail = f"rank {rank} of {len(files)} docs" if ok else f"got {files[:3] or 'nothing'}"
        else:
            uncovered_total += 1
            said_not_covered = "don't cover" in answer_text.lower() or answer_text == rag.NOT_FOUND
            ok = not hits or said_not_covered
            uncovered_pass += ok
            detail = "nothing retrieved" if not hits else ("Claude said not covered" if said_not_covered else f"retrieved {files[:3]}")

        print(f"[{'PASS' if ok else 'MISS'}] Q{n}: {q}\n       {detail}")
        if args.answers:
            print("       " + answer_text.replace("\n", "\n       ") + "\n")

    print()
    if covered_total:
        print(f"Retrieval hit rate (expected doc in top {args.k}): {covered_hits}/{covered_total} = {covered_hits / covered_total:.0%}")
    if uncovered_total:
        print(f"Out-of-scope questions handled as not found:     {uncovered_pass}/{uncovered_total}")
    if uncovered_total and not args.answers:
        print("(Retrieval-only mode. Run with --answers to also check Claude's 'not covered' replies.)")


if __name__ == "__main__":
    main()
