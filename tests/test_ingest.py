"""Self-check for section parsing. Run: python tests/test_ingest.py"""
import sys
import tempfile
from pathlib import Path

import docx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ingest import build_chunks, is_fix_section, is_writeup, load_text, parse_document  # noqa: E402


def sections(text: str) -> list[str]:
    return [name for name, _ in parse_document(text, "x.md")["sections"]]


# "## " headings, numbering stripped, "###" stays inside its parent, bold label with text after it is not a heading
md = "# Old Ticket\n## 1. Summary\nPrinter jam.\n## Resolution\nCleared tray 2.\n### Detail\nsub\n**Result:** fixed"
assert sections(md) == ["Overview", "Summary", "Resolution"], sections(md)

# Whole-line bold headings (hand-formatted docs)
bold = "# Ticket\n**Issue**\nVPN drops.\n**Steps Taken**\nReinstalled client.\n"
assert sections(bold) == ["Overview", "Issue", "Steps Taken"], sections(bold)

# Repeated "# " used for every section
h1 = "# Ticket\n# Problem\nSlow PC.\n# Fix\nRemoved startup apps."
assert sections(h1) == ["Overview", "Problem", "Fix"], sections(h1)

doc = parse_document(bold, "x.md")
assert is_writeup(doc)
chunks = build_chunks(doc, "x.md", "root")
assert [c["metadata"]["is_fix"] for c in chunks] == [False, False, True]
assert len({c["id"] for c in chunks}) == len(chunks)

# Word doc whose headings are bold Normal paragraphs, not heading styles
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "t.docx"
    d = docx.Document()
    d.add_paragraph().add_run("Ticket Summary").bold = True
    d.add_paragraph("User could not print.")
    d.add_paragraph().add_run("Resolution").bold = True
    d.add_paragraph("Reinstalled the driver.")
    d.save(path)
    got = sections(load_text(path))
assert got == ["Ticket Summary", "Resolution"], got

for name in ["Actions Completed", "Step-by-Step Fix Applied", "Step 1 - Remove Enrollment Restriction", "Resolution"]:
    assert is_fix_section(name), name
for name in ["Root Cause Diagnosis", "Findings", "Overview", "Steps Overview"]:
    assert not is_fix_section(name), name

print("ingest self-check passed")
