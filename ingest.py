"""Load IT write-ups (.md / .docx), chunk by section, embed, and upsert into ChromaDB.

Usage:
    python ingest.py --data data/sample
    python ingest.py --data data/sanitized --reset
"""
import argparse
import hashlib
import re
from datetime import datetime
from pathlib import Path

import docx

import config

SUPPORTED = {".md", ".docx"}
MONTH_DATE = re.compile(
    r"(January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+\d{1,2},\s+\d{4}"
)
FILENAME_DATE = re.compile(r"^(\d{1,2})-(\d{1,2})-(\d{4})")


# ---------- Loading ----------

def docx_to_text(path: Path) -> str:
    """Convert a .docx to markdown-like text, keeping paragraphs and tables in document order."""
    lines = []
    for block in docx.Document(path).iter_inner_content():
        if isinstance(block, docx.table.Table):
            for row in block.rows:
                cells = [c.text.strip() for c in row.cells]
                lines.append("| " + " | ".join(cells) + " |")
            continue
        text = block.text.strip()
        if not text:
            continue
        style = (block.style.name or "") if block.style is not None else ""
        if style == "Title":
            lines.append(f"# {text}")
        elif style.startswith("Heading"):
            level = style.replace("Heading", "").strip()
            lines.append("#" * (int(level) + 1 if level.isdigit() else 2) + f" {text}")
        else:
            runs = [r for r in block.runs if r.text.strip()]
            style_bold = bool(block.style is not None and block.style.font.bold)
            all_bold = runs and all(r.bold or (r.bold is None and style_bold) for r in runs)
            # A short, fully bold paragraph is how many Word docs mark headings without heading styles.
            lines.append(f"**{text}**" if all_bold and len(text) < 80 else text)
    return "\n".join(lines)


def load_text(path: Path) -> str:
    if path.suffix.lower() == ".docx":
        return docx_to_text(path)
    return path.read_text(encoding="utf-8", errors="replace")


# ---------- Parsing ----------

def section_heading(line: str) -> str | None:
    """Section name if this line starts a section: a '## ' heading, a line that is entirely bold
    ("**Resolution**"), or a short line that is one of the standard close-out headings."""
    is_h2 = line.startswith("## ")
    is_bold = bool(re.fullmatch(r"\*\*[^*]{2,78}\*\*:?", line.strip()))
    if not (is_h2 or is_bold) and (line.startswith("#") or len(line) >= 40):
        return None
    text = re.sub(r"^\d+(\.\d+)*\.?\s+", "", line.lstrip("#").strip().strip("*:").strip())  # "1. Summary"
    for name in config.SECTIONS:
        if text.lower() == name.lower():
            return name
    return text if (is_h2 or is_bold) and text else None


def parse_date(text: str, filename: str) -> str:
    m = MONTH_DATE.search(text[:500])
    if m:
        return datetime.strptime(m.group(0), "%B %d, %Y").strftime("%Y-%m-%d")
    m = FILENAME_DATE.match(filename)
    if m:
        month, day, year = m.groups()
        return f"{year}-{int(month):02d}-{int(day):02d}"
    return "unknown"


def parse_document(text: str, filename: str) -> dict:
    """Split a write-up into {title, date, sections: [(name, body)]}. Text before the first
    section heading (title, date, status table) becomes the 'Overview' section."""
    title = next((l[2:].strip() for l in text.splitlines() if l.startswith("# ")), Path(filename).stem)
    sections, current, buf, title_seen = [], "Overview", [], False
    for line in text.splitlines():
        is_h1 = line.startswith("# ")
        # The first "# " line is the title. Docs that reuse "# " for every section get those treated as "## ".
        name = section_heading("#" + line) if is_h1 and title_seen else section_heading(line)
        title_seen = title_seen or is_h1
        if name:
            if "\n".join(buf).strip():
                sections.append((current, "\n".join(buf).strip()))
            current, buf = name, []
        else:
            buf.append(line)
    if "\n".join(buf).strip():
        sections.append((current, "\n".join(buf).strip()))
    return {"title": title, "date": parse_date(text, filename), "sections": sections}


def is_fix_section(name: str) -> bool:
    name = name.lower()
    return any(m in name for m in config.FIX_MARKERS) or bool(re.match(r"step\s*\d", name))


def is_writeup(doc: dict) -> bool:
    """True when the doc has real structure: at least MIN_SECTIONS named sections."""
    found = {name for name, _ in doc["sections"] if name != "Overview"}
    return len(found) >= config.MIN_SECTIONS


# ---------- Chunking ----------

def split_long(text: str, size: int = config.CHUNK_SIZE, overlap: int = config.CHUNK_OVERLAP) -> list[str]:
    """Split text into ~size char windows with overlap, breaking at whitespace where possible."""
    if len(text) <= size:
        return [text]
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            space = text.rfind(" ", start + size // 2, end)
            end = space if space != -1 else end
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


def chunk_id(source_file: str, section: str, index: int) -> str:
    return hashlib.sha1(f"{source_file}|{section}|{index}".encode()).hexdigest()


def build_chunks(doc: dict, source_file: str, location: str) -> list[dict]:
    chunks = []
    for s, (section, body) in enumerate(doc["sections"]):
        for i, piece in enumerate(split_long(body)):
            chunks.append({
                # Section position is in the ID so two sections with the same name (two "Notes") don't collide.
                "id": chunk_id(source_file, f"{s}:{section}", i),
                # Title and section are prefixed so they count toward the embedding.
                "text": f"{doc['title']}\n{section}\n{piece}",
                "metadata": {
                    "doc_title": doc["title"],
                    "doc_date": doc["date"],
                    "section": section,
                    "is_fix": is_fix_section(section),
                    "source_file": source_file,
                    "location": location,
                    "chunk_index": i,
                },
            })
    return chunks


# ---------- Store ----------

def get_collection(reset: bool = False):
    import chromadb

    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    if reset:
        try:
            client.delete_collection(config.COLLECTION)
        except Exception:
            pass  # collection did not exist yet
    return client.get_or_create_collection(
        config.COLLECTION, configuration={"hnsw": {"space": "cosine"}}
    )


def ingest(data_dir: Path, reset: bool = False) -> None:
    files = sorted(p for p in data_dir.rglob("*") if p.suffix.lower() in SUPPORTED and not p.name.startswith("~$"))
    if not files:
        raise SystemExit(f"No .md or .docx files found under {data_dir}")

    collection = get_collection(reset)
    seen_hashes = set()
    indexed = skipped_format = skipped_dupe = failed = total_chunks = 0

    for n, path in enumerate(files, 1):
        rel = path.relative_to(data_dir).as_posix()
        try:
            text = load_text(path)
        except Exception as e:
            print(f"  FAILED to read {rel}: {e}")
            failed += 1
            continue

        digest = hashlib.sha1(re.sub(r"\s+", " ", text).strip().encode()).hexdigest()
        if digest in seen_hashes:
            skipped_dupe += 1
            continue
        seen_hashes.add(digest)

        doc = parse_document(text, path.name)
        if not is_writeup(doc):
            skipped_format += 1
            continue

        location = path.parent.relative_to(data_dir).as_posix()
        chunks = build_chunks(doc, rel, location if location != "." else "root")
        # Drop this file's old rows first so a shorter re-export leaves no stale chunks.
        collection.delete(where={"source_file": rel})
        collection.upsert(
            ids=[c["id"] for c in chunks],
            documents=[c["text"] for c in chunks],
            metadatas=[c["metadata"] for c in chunks],
        )
        indexed += 1
        total_chunks += len(chunks)
        if n % 100 == 0:
            print(f"  {n}/{len(files)} files processed")

    print(f"Files found:            {len(files)}")
    print(f"Indexed write-ups:      {indexed}")
    print(f"Skipped (no sections):   {skipped_format}")
    print(f"Skipped (duplicate):     {skipped_dupe}")
    print(f"Failed to read:         {failed}")
    print(f"Chunks added this run:  {total_chunks}")
    print(f"Chunks in collection:   {collection.count()}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=config.DATA_DIR, help="folder of write-ups")
    ap.add_argument("--reset", action="store_true", help="drop the collection and rebuild")
    args = ap.parse_args()
    ingest(args.data, args.reset)
