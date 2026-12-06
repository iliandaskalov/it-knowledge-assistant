"""Ask the knowledge base a question from the command line.

Usage:
    python query.py "how did we fix the TPM sign-in error?"
    python query.py "printer offline" --retrieve-only     (no API call, shows matched chunks)
"""
import argparse

import config
import rag


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("question")
    ap.add_argument("-k", type=int, default=config.TOP_K, help="number of chunks to retrieve")
    ap.add_argument("--retrieve-only", action="store_true", help="show retrieved chunks, skip Claude")
    ap.add_argument("--show-chunks", action="store_true", help="also print the retrieved chunks")
    args = ap.parse_args()

    if args.retrieve_only:
        hits = rag.retrieve(args.question, args.k)
        if not hits:
            print(rag.NOT_FOUND)
        for n, h in enumerate(hits, 1):
            m = h["metadata"]
            sim = h["similarity"] if h["similarity"] is not None else "added"
            print(f"[{n}] sim={sim}  {m['doc_title']} ({m['doc_date']}) / {m['section']}")
        return

    result = rag.answer(args.question, args.k)
    print(result["answer"])
    print()
    print(rag.format_sources(result["sources"]))
    if args.show_chunks:
        for n, h in enumerate(result["hits"], 1):
            print(f"\n--- [{n}] sim={h['similarity']} ---\n{h['text']}")


if __name__ == "__main__":
    main()
