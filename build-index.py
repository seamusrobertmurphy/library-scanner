#!/usr/bin/env python3
"""Build the search index of a library-science clone.

    python3 build-index.py                  # library at ../library-science
    LIBRARY_SCIENCE=/path python3 build-index.py

It reads the clone's manifest, citation list and source notes, and the text of every
PDF present in its library/pdf/ folder, and writes cache/library.sqlite. The page text
of each PDF is kept, compressed, in cache/text.sqlite under its checksum, so a second run
extracts only new PDFs. One file rather than one per PDF, because an exFAT drive gives
every small file a large block of disk.
Everything it writes stays in cache/, which git ignores, because the library is private.
"""

import csv
import json
import os
import re
import sqlite3
import subprocess
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIB = Path(os.environ.get("LIBRARY_SCIENCE", HERE.parent / "library-science")).resolve()
CACHE = HERE / "cache"
TEXT = CACHE / "text.sqlite"
DB = CACHE / "library.sqlite"


def clean(s):
    # Angle brackets are swapped so a snippet can carry <mark> tags into the page safely.
    s = s.replace("&", "and").replace("<", "‹").replace(">", "›")
    return re.sub(r"[ \t]+", " ", s).strip()


def read_works():
    rows = list(csv.DictReader(open(LIB / "library" / "manifest.csv", newline="")))
    cites = json.load(open(LIB / "library" / "citations.json"))
    works = {}
    for r in rows:
        k = r["key"]
        if not k or k in works:
            continue
        c = cites.get(k, {})
        works[k] = dict(
            key=k, status=r["status"], year=r["year"], title=r["title"],
            container=r["container"], domains=r["domains"], place=r["place"],
            role=r["role"], n_pages=int(r["n_pages"]) if r["n_pages"].isdigit() else None, sha256=r["sha256"],
            filename=r["original_filename"], citation=c.get("citation", ""),
            doi=c.get("doi") or r["doi"], url=c.get("url", ""),
            has_note=int((LIB / "sources" / f"{k}.md").exists()))
    return works


def note_passages(key):
    """One passage per section of a note, plus one per quotation with its printed page."""
    path = LIB / "sources" / f"{key}.md"
    text = path.read_text(errors="replace")
    front = {}
    if text.startswith("---"):
        head, text = text[3:].split("---", 1)
        for line in head.splitlines():
            if ":" in line:
                a, b = line.split(":", 1)
                front[a.strip()] = b.strip().strip("[]")
    out, section, buf = [], "Citation", []
    for line in text.splitlines():
        if line.startswith("## "):
            if buf:
                out.append((section, None, " ".join(buf)))
            section, buf = line[3:].strip(), []
        elif line.startswith(">"):
            q = line.lstrip("> ").strip()
            m = re.search(r"\(p\.\s*(\d+)\)\s*$", q)
            out.append(("Quotation", int(m.group(1)) if m else None, q))
        elif line.strip() and not line.startswith("# "):
            buf.append(line.strip())
    if buf:
        out.append((section, None, " ".join(buf)))
    return front, [(s, p, clean(t)) for s, p, t in out if t.strip()]


def extract(work):
    """Page text of one PDF. Pages are split at form feeds. None when the PDF is absent."""
    pdf = LIB / "library" / "pdf" / work["filename"]
    if not pdf.exists():
        return work, None
    r = subprocess.run(["pdftotext", "-q", str(pdf), "-"], capture_output=True, text=True, errors="replace")
    return work, r.stdout


def main():
    if not (LIB / "library" / "manifest.csv").exists():
        sys.exit(f"No library-science clone at {LIB}. Set LIBRARY_SCIENCE to its path.")
    CACHE.mkdir(exist_ok=True)
    tc = sqlite3.connect(TEXT)
    tc.execute("create table if not exists text (sha256 text primary key, body blob)")
    cached = {s: b for s, b in tc.execute("select sha256, body from text")}
    works = read_works()
    print(f"{len(works)} works in {LIB}")

    tmp = DB.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.execute("""create table works (key text primary key, status text, year text, title text,
        container text, domains text, place text, role text, n_pages integer, sha256 text,
        filename text, citation text, doi text, url text, has_note integer, has_pdf integer)""")
    con.execute("""create virtual table passages using fts5(key unindexed, kind unindexed,
        section unindexed, page unindexed, text, tokenize='porter unicode61')""")

    notes = 0
    for k in works:
        if works[k]["has_note"]:
            front, ps = note_passages(k)
            for f in ("domain", "place", "role"):
                if front.get(f):
                    works[k]["domains" if f == "domain" else f] = ";".join(
                        x.strip() for x in front[f].split(","))
            con.executemany("insert into passages values (?,?,?,?,?)",
                            [(k, "note", s, p, t) for s, p, t in ps])
            notes += 1

    todo = [w for w in works.values() if w["sha256"]]
    texts = [(w, zlib.decompress(cached[w["sha256"]]).decode()) for w in todo if w["sha256"] in cached]
    fresh = [w for w in todo if w["sha256"] not in cached]
    absent = [w for w in fresh if not (LIB / "library" / "pdf" / w["filename"]).exists()]
    texts += [(w, None) for w in absent]
    fresh = [w for w in fresh if w not in absent]
    print(f"  {len(texts) - len(absent)} PDFs read from the cache, {len(fresh)} new to extract, "
          f"{len(absent)} not on this machine")
    with ThreadPoolExecutor(3) as pool:
        for n, (w, txt) in enumerate(pool.map(extract, fresh), 1):
            if txt is not None:
                tc.execute("insert or replace into text values (?, ?)", (w["sha256"], zlib.compress(txt.encode())))
            texts.append((w, txt))
            if n % 200 == 0:
                tc.commit()
                print(f"  {n}/{len(fresh)} PDFs extracted")
    tc.commit()
    tc.close()
    pdfs = pages = 0
    for w, txt in texts:
        k = w["key"]
        works[k]["has_pdf"] = int(txt is not None)
        if not txt:
            continue
        pdfs += 1
        rows = []
        for i, page in enumerate(txt.split("\f"), 1):
            t = clean(" ".join(page.split()))
            if len(t) > 40:
                rows.append((k, "pdf", "", i, t))
        pages += len(rows)
        con.executemany("insert into passages values (?,?,?,?,?)", rows)

    cols = ["key", "status", "year", "title", "container", "domains", "place", "role", "n_pages",
            "sha256", "filename", "citation", "doi", "url", "has_note", "has_pdf"]
    con.executemany(f"insert into works values ({','.join('?' * len(cols))})",
                    [[w.get(c, 0) for c in cols] for w in works.values()])
    con.execute("insert into passages(passages) values ('optimize')")
    con.commit()
    con.close()
    tmp.replace(DB)
    print(f"Wrote {DB.relative_to(HERE)}: {len(works)} works, {notes} notes, "
          f"{pdfs} PDFs with {pages} pages of text, {len(todo) - pdfs} PDFs not on this machine.")


if __name__ == "__main__":
    main()
