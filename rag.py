"""Shared retrieval and grounded-answer logic used by query.py, eval.py, and app.py."""
import re

import config
from ingest import get_collection

FIX_SECTION = "Actions Completed"
NOT_FOUND ="Not found in the records. No indexed write-up is close enough to this question to answer it."

SYSTEM_PROMPT = """You are an IT knowledge assistant for an internal IT team. You answer troubleshooting questions using only the numbered incident records provided in the user message.

Rules:
- Answer only from the provided records. Do not use outside knowledge to fill gaps, even if you know the answer.
- Cite every fact with the record number in square brackets, like [1] or [2][3]. Every sentence that states a fact needs a citation.
- If the records do not contain the answer, say "The records don't cover this." and suggest what to check next. Do not guess.
- If the records only partly answer the question, answer the covered part and say plainly what is missing.
- Prefer the exact steps, commands, settings, and error codes from the records. Keep commands verbatim.
- Be concise. Use short numbered steps for procedures.
- Do not write a sources list. The application adds one."""


def retrieve(question: str, k: int = config.TOP_K, min_similarity: float = config.MIN_SIMILARITY) -> list[dict]:
    """Return top-k chunks as dicts with text, metadata, and cosine similarity, dropping weak matches."""
    collection = get_collection()
    if collection.count() == 0:
        raise SystemExit("The vector store is empty. Run ingest.py first.")
    res = collection.query(query_texts=[question], n_results=k)
    hits = []
    for text, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
        similarity = 1 - dist  # collection uses cosine distance
        if similarity >= min_similarity:
            hits.append({"text": text, "metadata": meta, "similarity": round(similarity, 3)})
    return add_fix_sections(collection, hits)


def add_fix_sections(collection, hits: list[dict], max_docs: int = 3) -> list[dict]:
    """For the top matching docs, make sure their fix-step sections (config.FIX_MARKERS) are included.
    'How did we fix X' questions match the summary and findings best, but the answer is in the fix steps."""
    have = {h["metadata"]["source_file"] for h in hits if h["metadata"].get("is_fix")}
    top_docs = list(dict.fromkeys(h["metadata"]["source_file"] for h in hits))[:max_docs]
    for source_file in top_docs:
        if source_file in have:
            continue
        extra = collection.get(where={"$and": [{"source_file": source_file}, {"is_fix": True}]})
        for text, meta in sorted(zip(extra["documents"], extra["metadatas"]), key=lambda x: x[1]["chunk_index"]):
            hits.append({"text": text, "metadata": meta, "similarity": None})  # None = added, not ranked
    return hits


def build_user_message(question: str, hits: list[dict]) -> str:
    blocks = []
    for n, h in enumerate(hits, 1):
        m = h["metadata"]
        blocks.append(
            f"<record n=\"{n}\" title=\"{m['doc_title']}\" date=\"{m['doc_date']}\" section=\"{m['section']}\">\n"
            f"{h['text']}\n</record>"
        )
    return "Records:\n\n" + "\n\n".join(blocks) + f"\n\nQuestion: {question}"


def cited_sources(answer_text: str, hits: list[dict]) -> list[tuple[int, dict]]:
    """Sources the answer actually cited, in citation-number order. Falls back to all hits."""
    cited = sorted({int(n) for n in re.findall(r"\[(\d+)\]", answer_text) if 1 <= int(n) <= len(hits)})
    numbers = cited or range(1, len(hits) + 1)
    return [(n, hits[n - 1]["metadata"]) for n in numbers]


def answer(question: str, k: int = config.TOP_K) -> dict:
    """Retrieve, then ask Claude. Returns {answer, sources, hits}. Skips the API call when nothing matches."""
    hits = retrieve(question, k)
    if not hits:
        return {"answer": NOT_FOUND, "sources": [], "hits": []}

    import anthropic

    client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment / .env
    response = client.messages.create(
        model=config.ANTHROPIC_MODEL,
        max_tokens=config.MAX_TOKENS,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": build_user_message(question, hits)}],
    )
    text = "".join(block.text for block in response.content if block.type == "text")
    return {"answer": text, "sources": cited_sources(text, hits), "hits": hits}


def format_sources(sources: list[tuple[int, dict]]) -> str:
    if not sources:
        return ""
    lines = ["Sources:"]
    for n, m in sources:
        lines.append(f"  [{n}] {m['doc_title']} ({m['doc_date']}), section: {m['section']}  <{m['source_file']}>")
    return "\n".join(lines)
