"""Scrub real IT write-ups before they are indexed or sent anywhere.

Reads   data/raw/**/*.md|.docx
Writes  data/sanitized/**/*.md          (wiped and rebuilt on every run)
        sanitize_report.csv             (per-file replacement counts, busiest files first)
        private/name_candidates.txt     (capitalized "First Last" pairs left in the output, for review)

Replaces: URLs (except a few public doc sites), emails, BitLocker recovery keys, GUIDs, secrets, MACs, IPs,
phone numbers, user paths, hostnames, company asset tags (private/asset_prefixes.txt), labeled serials,
company and venue names (private/org_map.csv), and people (private/names.txt, minus private/not_names.txt). Filenames and folder names are scrubbed too.
Files with fewer than 2 sections, and exact duplicates, are skipped.

Usage:
    python sanitize.py
    python sanitize.py --raw data/raw --out data/sanitized
"""
import argparse
import csv
import hashlib
import re
import shutil
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

import config
from ingest import SUPPORTED, is_writeup, load_text, parse_document

PRIVATE = config.ROOT / "private"
KEEP_URL_HOSTS = ("microsoft.com", "github.com", "python.org", "anthropic.com")
SEP = r"[\s._-]+"  # how name parts can be joined: "Will Martinez", "will.martinez", "Will_Martinez"
STOP = {"Microsoft", "Windows", "Entra", "Azure", "Intune", "Defender", "Outlook", "Teams", "Exchange",
        "Office", "Google", "Chrome", "HubSpot", "Toast", "SharePoint", "OneDrive", "Copilot", "Power",
        "Wazuh", "Company", "Venue", "Person", "Vendor", "Dell", "Lenovo", "Sharp", "Kyocera", "Apple",
        "January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
        "November", "December"} | {w for s in config.SECTIONS for w in s.split()}
# Words that are never masked as a standalone first name, even if someone in the directory has that first name
# ("Long" Beach, an "Intune Enrollment" service account). Full names are still masked. Extend per run with
# private/not_names.txt after reviewing private/first_name_hits.txt.
PLACES = {"Long", "Beach", "San", "Downtown", "Corporate", "Warehouse", "Main", "North", "South", "East", "West"}
FIRST_NAME_HITS = Counter()  # standalone first names actually masked this run, for review


def keep_or_mask_url(m: re.Match) -> str:
    host = (urlparse(m.group()).hostname or "").lower()
    return m.group() if host.endswith(KEEP_URL_HOSTS) else "[URL]"


FIXED_RULES = [  # (report column, pattern, replacement), applied in this order
    ("url", re.compile(r"https?://[^\s)>\]|\"'<]+"), keep_or_mask_url),
    ("email", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"), "[EMAIL]"),
    ("recovery_key", re.compile(r"\b(?:\d{6}-){7}\d{6}\b"), "[RECOVERY_KEY]"),
    ("guid", re.compile(r"\b[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\b"), "[GUID]"),
    # Labeled secrets: "password: X", "PIN = 1234", "client secret is X". Over-masking here is the safe side.
    ("secret", re.compile(r"(?i)\b(password|passwd|pwd|passcode|pin|secret|client[\s_-]?secret|api[\s_-]?key|"
                          r"access[\s_-]?key|token)(\s*(?::|=|\bis\b)\s*)(\S+?)(?=[.,;)]*(?:\s|$))"), r"\1\2[SECRET]"),
    # Key-shaped strings: Anthropic/OpenAI, GitHub, AWS, JWTs, and long random tokens.
    ("secret", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|"
                          r"eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]{10,}|"
                          r"(?=[A-Za-z0-9+/_-]*\d)(?=[A-Za-z0-9+/_-]*[A-Z])(?=[A-Za-z0-9+/_-]*[a-z])[A-Za-z0-9+/_-]{32,}={0,2})"),
     "[SECRET]"),
    ("mac", re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b"), "[MAC]"),
    ("ip", re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}(?:\d{1,3}(?:/\d{1,2})?|[xX*])(?!\w|\.\w)"), "[IP]"),  # also 10.20.30.x
    ("phone", re.compile(r"(?<!\w)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}\b"), "[PHONE]"),
    ("userpath", re.compile(r"(?i)(\\users\\)([^\\\s\"'<>|]+)"), r"\1[USER]"),  # C:\Users\<name>\...
    ("hostname", re.compile(r"\b(?:DESKTOP|LAPTOP|WIN|PC|LT)-[A-Z0-9]{4,}(?:-[A-Z0-9]+)*\b", re.I), "[HOSTNAME]"),
    # Labeled device names, whatever they look like ("Device name | CHRISTOPHER", "Computer name: FRONT-DESK").
    ("hostname", re.compile(r"(?i)\b((?:device|computer|host|machine|pc)\s*name)(\s*[:|=]\s*)([A-Za-z0-9][A-Za-z0-9-]+)"),
     r"\1\2[HOSTNAME]"),
    # shortcut: only catches IDs that follow a label ("Serial:", "Service Tag", ...). Unlabeled serials in
    # tables can slip through; check the busiest and quietest files in the report.
    ("serial", re.compile(r"(?i)\b(serial(?:\s+number)?|s/n|service\s+tag|equipment\s+id|asset(?:\s+tag)?)"
                          r"(\s*[:#|]?\s*)(?=[A-Za-z0-9-]*\d)([A-Za-z0-9-]{5,})"), r"\1\2[SERIAL]"),
]
COLUMNS = list(dict.fromkeys(name for name, _, _ in FIXED_RULES)) + ["asset", "org", "person"]


def person_label(name: str) -> str:
    # Stable across runs: the same person always gets the same label.
    return "Person-" + hashlib.sha1(name.lower().encode()).hexdigest()[:4].upper()


def read_lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    return [l.strip() for l in path.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]


B, E = r"(?<![A-Za-z0-9])", r"(?![A-Za-z0-9])"  # word edges where "_" counts as a separator


def build_rules(names_path: Path, org_path: Path, common_words: frozenset = frozenset(),
                not_names: frozenset = frozenset(), asset_prefixes: tuple = ()) -> list:
    """common_words: lowercase words seen in the docs. A first name that is also one of them (will, mark,
    grant) is not masked on its own, only as part of a full name."""
    rules = []
    org = {}
    if asset_prefixes:
        # Company asset tags and device names: a prefix, 4+ digits, then anything glued on (AC2025004,
        # AC2026<FirstName>). Runs before org names so a short company prefix inside the tag isn't relabeled.
        alts = "|".join(sorted(map(re.escape, asset_prefixes), key=len, reverse=True))
        rules.append(("asset", re.compile(r"\b(?:" + alts + r")\d{4,}[A-Za-z0-9-]*", re.I), "[ASSET]"))
    blocked = {w.lower() for w in STOP | PLACES} | {w.lower() for w in not_names}

    if org_path.exists():
        with org_path.open(encoding="utf-8", newline="") as f:
            org = {re.sub(r"[\s_]+", " ", r["real"].strip()).lower(): r["label"].strip()
                   for r in csv.DictReader(f) if r.get("real", "").strip()}
        if org:
            alts = sorted((r"[\s_]+".join(map(re.escape, k.split())) for k in org), key=len, reverse=True)
            pattern = re.compile(B + r"(?:" + "|".join(alts) + r")" + E, re.I)
            rules.append(("org", pattern, lambda m: org[re.sub(r"[\s_]+", " ", m.group()).lower()]))
            # Glued forms: domains, DLs, site names (acmeeats1, AcmeEatsMarketing, acme02). Long names match
            # glued anywhere; short ones (a two-letter code, "Acme") only when digits follow, so "Acmeful" survives.
            fused = {k.replace(" ", ""): v.replace(" ", "") for k, v in org.items()}
            long_alts = sorted((re.escape(k) for k in fused if len(k) >= 8), key=len, reverse=True)
            all_alts = sorted(map(re.escape, fused), key=len, reverse=True)
            parts = ([r"(?:" + "|".join(long_alts) + r")"] if long_alts else []) + \
                    [r"(?:" + "|".join(all_alts) + r")(?=\d)"]
            pattern = re.compile(B + r"(?:" + "|".join(parts) + r")", re.I)
            rules.append(("org", pattern, lambda m: fused[m.group().lower()]))

    names = read_lines(names_path)
    split = [re.split(SEP, n) for n in names]  # "Ruiz-Soto" -> two parts, so either spelling matches
    # Shared/venue accounts from the directory ("Long Beach", "Acme Eats") are places, not people.
    full = [p for p in split if len(p) > 1
            and not all(w.lower() in blocked for w in p) and " ".join(p).lower() not in org]
    singles = [p[0] for p in split if len(p) == 1]

    def key(s: str) -> str:  # same normalization for building and matching, so "Ruiz-Soto" lines up
        return re.sub(SEP, "", s).lower()

    lookup, alts = {}, set()
    for parts in full:
        label = person_label(" ".join(parts))
        lookup[key("".join(parts))] = label                      # willmartinez / will.martinez / Will Martinez
        lookup[key(parts[0][0] + "".join(parts[1:]))] = label    # wmartinez (common username form)
        alts.add(SEP.join(map(re.escape, parts)))
        alts.add(re.escape("".join(parts)))
        alts.add(re.escape(parts[0][0] + "".join(parts[1:])))
    if alts:
        pattern = re.compile(B + r"(?:" + "|".join(sorted(alts, key=len, reverse=True)) + r")" + E, re.I)
        # Fallback still masks the text if an unusual name form ever misses the table.
        rules.append(("person", pattern, lambda m: lookup.get(key(m.group()), person_label(key(m.group())))))

    def first_label(first: str) -> str:  # a unique first name gets the same label as its full name
        owners = [p for p in full if p[0].lower() == first.lower()]
        return person_label(" ".join(owners[0])) if len(owners) == 1 else person_label(first)

    # First names alone ("the user (Zorina)"), unless the word is also ordinary text in these docs.
    firsts = {p[0] for p in full if len(p[0]) >= 3 and p[0].isalpha() and p[0].lower() not in common_words}
    singles = sorted(w for w in set(singles) | firsts if w.lower() not in blocked)
    # Names that are never ordinary words here match in any case ("zorina" in a username). Names listed by hand
    # that are also ordinary words stay case-sensitive, so "Will" never hits the word "will".
    any_case = {s.lower(): first_label(s) for s in singles if s.lower() not in common_words}
    exact = {s: first_label(s) for s in singles if s.lower() in common_words}
    for table, flags in ((any_case, re.I), (exact, 0)):
        if table:
            pattern = re.compile(B + r"(?:" + "|".join(sorted(map(re.escape, table), key=len, reverse=True)) + r")" + E, flags)
            def repl(m, t=table, f=flags):
                FIRST_NAME_HITS[m.group().capitalize()] += 1
                return t[m.group().lower() if f else m.group()]
            rules.append(("person", pattern, repl))

    # ALL-CAPS first names, common as device names ("CHRISTOPHER"). 5+ letters so WILL, MAX, MARK survive.
    caps_label = {}
    for first in {p[0] for p in full} | set(singles):
        if len(first) >= 5 and first.isalpha() and first.lower() not in common_words and first.lower() not in blocked:
            caps_label[first.upper()] = first_label(first)
    if caps_label:
        pattern = re.compile(r"(?<![A-Za-z])(?:" + "|".join(sorted(caps_label, key=len, reverse=True)) + r")(?![A-Za-z])")
        rules.append(("person", pattern, lambda m: caps_label[m.group()]))

    return FIXED_RULES + rules


def sanitize_text(text: str, rules: list) -> tuple[str, Counter]:
    counts = Counter()
    for name, pattern, repl in rules:
        text, n = pattern.subn(repl, text)
        counts[name] += n
    return text, counts


def sanitize_name(part: str, rules: list, underscores: bool) -> tuple[str, Counter]:
    # Long folder/file names look like random tokens to the secret rules; names never hold real secrets.
    rules = [r for r in rules if r[0] != "secret"]
    if not underscores:
        return sanitize_text(part, rules)
    # "_" is a word char, so names wouldn't match. Swap it for a figure space (counts as \s) and back.
    clean, counts = sanitize_text(part.replace("_", " "), rules)
    return clean.replace(" ", "_"), counts


def lower_vocab(texts, min_docs: int = 1, majority: bool = False) -> frozenset:
    """Lowercase words found in at least min_docs docs. With majority=True a word must also be written lowercase
    at least as often as capitalized: "will" and "mark" pass, a name like Zorina (mostly Zorina/ZORINA) does not."""
    df, low, cap = Counter(), Counter(), Counter()
    for t in texts:
        words = re.findall(r"\b[A-Za-z]{3,}\b", t)
        df.update({w for w in words if w.islower()})
        for w in words:
            if w.islower():
                low[w] += 1
            elif w[0].isupper():
                cap[w.lower()] += 1
    return frozenset(w for w, n in df.items() if n >= min_docs and (not majority or low[w] >= cap[w]))


def name_candidates(texts: list[str]) -> Counter:
    """Capitalized word pairs still in the output that look like names (neither word is ever lowercase)."""
    lower = lower_vocab(texts)
    found = Counter()
    for t in texts:
        for a, b in re.findall(r"\b([A-Z][a-z]{2,})[ \t]+([A-Z][a-z]{2,})\b", t):
            if a.lower() not in lower and b.lower() not in lower and not {a, b} & STOP:
                found[f"{a} {b}"] += 1
    return found


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw", type=Path, default=config.ROOT / "data" / "raw")
    ap.add_argument("--out", type=Path, default=config.ROOT / "data" / "sanitized")
    ap.add_argument("--names", type=Path, default=PRIVATE / "names.txt")
    ap.add_argument("--org", type=Path, default=PRIVATE / "org_map.csv")
    args = ap.parse_args()

    raw, out = args.raw.resolve(), args.out.resolve()
    if not raw.is_dir():
        raise SystemExit(f"Raw folder not found: {raw}")
    if out == raw or out in raw.parents:
        raise SystemExit("--out must not be the raw folder or contain it.")
    if not args.names.exists():
        print(f"WARNING: {args.names} not found. People will not be replaced.")

    # Rebuild from scratch so a file renamed by a newly added name leaves no old copy behind.
    if out.exists():
        shutil.rmtree(out)

    files = sorted((p for p in raw.rglob("*") if p.suffix.lower() in SUPPORTED and not p.name.startswith("~$")),
                   key=lambda p: (" (" in p.name, str(p)))  # keep "x.docx" over its "x (1).docx" copy
    rows, totals, outputs, seen, docs = [], Counter(), [], set(), []
    skipped_format = skipped_dupe = failed = 0

    for path in files:
        rel = path.relative_to(raw)
        try:
            text = load_text(path)
        except Exception as e:
            print(f"  FAILED to read {rel}: {e}")
            failed += 1
            continue
        digest = hashlib.sha1(re.sub(r"\s+", " ", text).strip().encode()).hexdigest()
        if digest in seen:
            skipped_dupe += 1
            continue
        seen.add(digest)
        if not is_writeup(parse_document(text, path.name)):
            skipped_format += 1
            continue
        docs.append((path, rel, text))

    # Emails, URLs and user paths are masked first so "zorina@..." doesn't make a name look like an ordinary word.
    premasked = (sanitize_text(text, FIXED_RULES)[0] for _, _, text in docs)
    not_names = frozenset(read_lines(PRIVATE / "not_names.txt"))
    asset_prefixes = tuple(read_lines(PRIVATE / "asset_prefixes.txt"))
    rules = build_rules(args.names, args.org, lower_vocab(premasked, min_docs=3, majority=True), not_names,
                        asset_prefixes)
    for path, rel, text in docs:
        clean, counts = sanitize_text(text, rules)
        out_parts = []
        for folder in rel.parent.parts:
            part, c = sanitize_name(folder, rules, underscores=False)
            out_parts.append(part)
            counts += c
        stem, c = sanitize_name(path.stem, rules, underscores=True)
        counts += c
        out_path = out.joinpath(*out_parts, stem + ".md")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(clean, encoding="utf-8")

        outputs.append(clean)
        totals += counts
        rows.append({"source": rel.as_posix(), "output": out_path.relative_to(out).as_posix(),
                     "total": sum(counts.values()), **{col: counts[col] for col in COLUMNS}})

    rows.sort(key=lambda r: r["total"], reverse=True)
    report = config.ROOT / "sanitize_report.csv"
    with report.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["source", "output", "total"] + COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    PRIVATE.mkdir(exist_ok=True)
    candidates = name_candidates(outputs)
    with (PRIVATE / "name_candidates.txt").open("w", encoding="utf-8") as f:
        f.write("# Capitalized pairs still in the sanitized output. Add real people to names.txt and rerun.\n")
        for pair, n in candidates.most_common(300):
            f.write(f"{n}\t{pair}\n")

    with (PRIVATE / "first_name_hits.txt").open("w", encoding="utf-8") as f:
        f.write("# First names masked on their own, most frequent first. If one is not a person (a product,\n"
                "# a place, a word), add it to private/not_names.txt on its own line and rerun.\n")
        for name, n in FIRST_NAME_HITS.most_common(60):
            f.write(f"{n}\t{name}\n")

    print(f"Files found:              {len(files)}")
    print(f"Sanitized write-ups:       {len(rows)}")
    print(f"Skipped (no sections):    {skipped_format}")
    print(f"Skipped (duplicate):      {skipped_dupe}")
    print(f"Failed to read:           {failed}")
    print("Replacements:             " + ", ".join(f"{col} {totals[col]}" for col in COLUMNS))
    print(f"Files with 0 replacements: {sum(1 for r in rows if r['total'] == 0)} (check a few, something may be missed)")
    print(f"Possible missed names:    {len(candidates)} pairs listed in private/name_candidates.txt")
    print(f"First names masked alone: {sum(FIRST_NAME_HITS.values())}, top ones in private/first_name_hits.txt")
    print(f"Report:                   {report}")


if __name__ == "__main__":
    main()
