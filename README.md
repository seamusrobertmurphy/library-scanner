# Library Scanner

A Quarto dashboard that searches a private literature store and records the answers to
literature review questions. It reads a clone of the store, indexes every source note
and every page of every PDF held on the machine, and ranks works against a question.
It shows the matching passages with their page numbers, so a claim can be checked
against the paper itself.

This repository holds code only. The store it reads is private, and everything built
from it stays in two git-ignored folders on the machine that built it. `cache/` holds
the page text and the search index, and `review/` holds the saved searches and marks.

## Running it

The dashboard needs Python 3 with poppler's `pdftotext`, Quarto, and R with the
packages `shiny`, `bslib`, `DT`, `ggplot2`, `DBI` and `RSQLite`. The index
uses SQLite's built-in full-text search, so nothing else is downloaded.

```sh
./run.sh
```

It builds or refreshes the index, then serves the dashboard in the browser. The first
build reads every PDF and takes some minutes. Later builds read only new PDFs. The store
is looked for beside this folder, at `../library-science`. Set `LIBRARY_SCIENCE` to use
a clone anywhere else.

```sh
LIBRARY_SCIENCE=~/repos/library-science ./run.sh
```

A clone that holds no PDFs, such as one on a second machine, is indexed from its notes
alone, and the build reports how many PDFs were absent.

## The pages

1. Search takes a question in the sidebar, with filters for domain, place, year, notes
   or PDF pages, and checked references. It lists the works that match, best first.
   Selecting a work shows its citation, its link and each matching passage, labelled
   with its note section, quotation page or PDF page. A work can be marked relevant,
   not relevant or unsure for the question.
2. Coverage charts the matched works by year, domain and place, to show where the
   evidence for a question sits.
3. Review lists every saved search and every mark, with their dates, the exact query
   run and the counts it returned. Both tables download as CSV, to be committed with the
   manuscript whose review they record.

## How matching works

Search ranks passages by BM25, the standard relevance score used by search engines,
over words reduced to their stems, so that "burned" also finds "burn". A work's score
adds its three best passages, so a paper about the subject outranks one that mentions
it once. The Exact phrase setting matches words in order, and Search syntax accepts
SQLite's full-text operators, such as `NEAR(spruce beetle, 5)` and `kesiya NOT oocarpa`.

## Planned next

1. Search by meaning, which embeds each passage with a small local model so a question
   finds passages that use different words.
2. Answers, in which a local model reads the best passages and says whether each
   supports the question, quoting the sentence it relied on.
3. New papers, drawn from OpenAlex for a question the store cannot yet answer.
