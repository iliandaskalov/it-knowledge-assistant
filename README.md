# IT Knowledge Assistant

![tests](https://github.com/iliandaskalov/it-knowledge-assistant/actions/workflows/tests.yml/badge.svg)

A retrieval-augmented assistant that answers IT troubleshooting questions from past incident write-ups. It indexes ticket close-out documents into a local vector store, retrieves the most relevant sections for a question, and has Claude answer **only** from those records, citing the document, date, and section for every fact. If the records don't cover a question, it says so instead of guessing.

Built and evaluated against **240 sanitized IT write-ups** from a real multi-venue hospitality IT environment (Microsoft 365, Entra ID, Intune, Defender, Wazuh, HubSpot, Toast, and on-site hardware). Real documents never leave the author's machine; this repo ships with synthetic samples.

![Example query](docs/query-demo.png)

## How it works

```
data/raw/*.md | *.docx            (real documents, never committed)
        |
   sanitize.py -> scrub people, contact info, network and device IDs, secrets, company names
        |
data/sanitized/*.md
        |
   ingest.py  -> parse -> chunk by section -> embed (local MiniLM) -> ChromaDB (./chroma_db)
        |
   query.py   -> embed question -> top-k chunks -> add the matching docs' fix steps
        |
   rag.py     -> Claude answers from numbered records only, citing [n]
        |
   answer + sources (title, date, section, file)
```

| File | Purpose |
|---|---|
| `sanitize.py` | Scrubs raw documents into `data/sanitized/` and writes review reports |
| `ingest.py` | Loads .md and .docx, splits by section, embeds, and upserts into ChromaDB. Safe to rerun. |
| `rag.py` | Retrieval, fix-section expansion, grounding prompt, and citation handling |
| `query.py` | Command-line interface |
| `eval.py` | Scores retrieval and out-of-scope handling against a fixed question set |
| `config.py` | Paths, chunk sizes, top-k, similarity floor, and model, all overridable from `.env` |
| `tests/` | Self-checks for the sanitizer and the section parser |
| `data/sample/` | Six fully synthetic write-ups so anyone can run the project |

## Setup (Windows PowerShell)

Requires Python 3.11 or newer and an [Anthropic API key](https://console.anthropic.com).

```powershell
git clone https://github.com/iliandaskalov/it-knowledge-assistant.git
cd it-knowledge-assistant
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env        # paste your API key on the ANTHROPIC_API_KEY line
```

On macOS or Linux, use `python3 -m venv .venv`, `source .venv/bin/activate`, and `cp .env.example .env`.

## Run

On the synthetic samples:

```powershell
python ingest.py --data data/sample --reset
python query.py "How was the TPM sign-in failure 0x80090030 fixed?"
python eval.py --answers
```

On your own documents:

```powershell
python sanitize.py                                   # data/raw -> data/sanitized, plus review reports
python ingest.py --data data/sanitized --reset
python eval.py --questions eval/questions_real.json --answers
```

Useful flags: `query.py --retrieve-only` shows matched chunks and similarity scores without calling Claude, and `query.py --show-chunks` prints the exact text Claude was given. The first ingest downloads the embedding model (about 80 MB); after that, everything except the Claude call runs offline.

## Design choices

**Section-based chunking.** IT write-ups have structure: summary, findings, fix steps, final state, notes. Each section becomes its own chunk, so a retrieved chunk is a complete thought rather than an arbitrary 1,000-character slice. The parser recognizes the standard close-out headings, any `##` heading, Word heading styles, and short fully bold lines (how many hand-formatted Word docs mark headings). Long sections are split again at about 900 characters with 150 characters of overlap, and every chunk is embedded with its document title and section name prepended.

**Fix-section expansion.** Testing showed that "how was X fixed?" matches a ticket's summary and findings most strongly, while the actual answer lives in the fix steps, which can rank just outside the top 5. After retrieval, the assistant adds the fix-step sections (Actions Completed, Resolution, Steps Taken, "Step 1 -", and similar) of the top three matching documents. In the first real test this changed the answer from "the records don't list the fix" to the full procedure.

**Local embeddings.** Embeddings use ChromaDB's default model (all-MiniLM-L6-v2, run locally with ONNX). No cost, no second vendor, and document text is never sent anywhere for indexing. Only the few retrieved chunks are sent to Claude at question time.

**Grounding prompt.** Claude is told to answer only from the numbered records, cite every fact as `[n]`, keep commands verbatim, and say "The records don't cover this" when they don't. If no chunk clears the similarity floor (`MIN_SIMILARITY`, default 0.30), the app answers "not found" without calling the API at all.

**Citations built by code, not the model.** The Sources list is generated from chunk metadata, filtered to the record numbers Claude actually cited. The model can't invent a source.

**Rerun-safe ingest.** Chunk IDs are a hash of file, section position, and chunk index, and a file's old chunks are removed before its new ones are written. Exact duplicate documents are skipped, as are files with fewer than two sections.

## Sanitization and data privacy

Real documents stay on the author's machine. `data/raw/`, `data/sanitized/`, `private/`, the vector store, and `.env` are all gitignored. Only sanitized text is ever sent to the API.

`sanitize.py` replaces:

- **People:** full names, `first.last` and `flast` usernames, first names on their own, ALL-CAPS device names, and `\Users\<name>` paths. Names come from a private list (a directory export plus reviewed additions). A first name on its own is only masked if it isn't an ordinary word in the corpus, judged by how often it appears lowercase versus capitalized across documents, so "will" and "mark" survive while an uncommon first name does not.
- **Contact and network data:** emails, phone numbers, IP addresses (including partial ones like `10.20.30.x`), MAC addresses, and internal URLs (public documentation links are kept).
- **Device and account identifiers:** hostnames, company asset tags and device naming conventions (prefixes kept in a private file), labeled serials and service tags, GUIDs, and BitLocker recovery keys.
- **Secrets:** labeled passwords, PINs, client secrets, API keys, and tokens, plus anything key-shaped.
- **Organizations:** company, venue, and tenant names from a private mapping file, including glued forms in domains, distribution lists, and SharePoint names (`AcmeEatsMarketing`-style strings become `CompanyAMarketing`).

Filenames and folder names are scrubbed too. Every run writes review files so a person checks the output instead of trusting the rules:

- `sanitize_report.csv`: replacement counts per file. Files with zero replacements get read by hand.
- `private/name_candidates.txt`: capitalized pairs still in the output that look like names.
- `private/first_name_hits.txt`: first names masked on their own, so over-masking (a place or product that happens to be someone's first name) is caught and added to `private/not_names.txt`.

The sanitizer was tightened over several rounds by reading the assistant's answers on real data. Each leak found that way (a first name alone, a venue hostname, a partial subnet, a service tag in a table cell) became a rule with a regression test in `tests/test_sanitize.py`.

## Evaluation

`eval.py` asks a fixed set of questions with known answers. A question counts as a hit when the document that holds the answer is among the retrieved results. Out-of-scope questions, which the records deliberately don't cover, pass when the assistant answers "not found" instead of guessing.

| Dataset | Documents | Retrieval hit rate | Out-of-scope handled |
|---|---|---|---|
| Real sanitized write-ups | 240 (3,081 chunks) | **13/13 (100%)** | **2/2** |
| Synthetic sample | 6 | 8/8 (100%) | 2/2 |

The real question set covers TPM and Pluton sign-in failures, HubSpot workflow enrollment, charging and SSD hardware faults, printer network issues, Wazuh vulnerability analysis, QR-code phishing, mailbox offboarding, a geofence exemption automation, a Power Automate approval gate, and site access setup.

**Hit rate is not answer quality.** In one early run, retrieval scored 100% while an answer still missed the fix, because the fix lived under a heading the parser didn't recognize. Every eval run prints the full answers for review, and that review drove both the section-parsing and sanitizer improvements.

## Next steps

- Hybrid search (BM25 keyword scoring plus vectors) so exact error codes like `0x80090030` always match
- A reranking step on the top 20 candidates before choosing the final 5
- A Streamlit UI and a Microsoft Teams bot front end
- Feedback buttons that log which answers were useful, feeding the eval set
