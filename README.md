# automated-lead-finder

[![tests](https://github.com/michaelsimunec/automated-lead-finder/actions/workflows/tests.yml/badge.svg)](https://github.com/michaelsimunec/automated-lead-finder/actions/workflows/tests.yml) ![python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB)
![licence MIT](https://img.shields.io/badge/licence-MIT-green)
![no API key needed](https://img.shields.io/badge/demo-no%20API%20key%20needed-lightgrey)
![stdlib only](https://img.shields.io/badge/dependencies-none-blue)

A command line tool that builds a list of independent local service businesses for one trade in one town. Each business is rated against an ideal customer profile, and its contact details are taken only from its own website. The result is a CSV plus a run report. The tool reads public pages and never contacts anyone.

The demo runs on an invented town with no key and no network (`python3 examples/demo.py`):

```
start: roofing in Fernhollow, deep run
discovery: 9 places, 7 angles
discovery: geography and directories done, 12 found
discovery: 14 new independents; enriching
enrichment: 10 read, 4 left discovered-only
roofing in Fernhollow: 7 yes, 3 maybe (deep run, saturated).
Market read: healthy.
Top leads: Harrow and Daughters Roofing, Hartwell & Sons Roofing, Marlow Family Roofing.
File: examples/output/roofing-fernhollow-2026-12-15.csv
4 discovered-only, resumed on the next run.
```

See [`examples/output`](examples/output) for the CSV, notes file and run log it wrote.

## Stance

- No paid lead databases.
- No scraping of map listings, business profile pages on review sites, or social networks. Search results come from a search API, and only directory list pages (never single-business profiles on them) are read.
- Emails and phones come only from the business's own website. An address found anywhere else, or on another company's domain (a web designer's credit in a footer, for example), is ignored.
- An email is never guessed or built from a pattern. Blank beats wrong, because a wrong address bounces and harms the sender's reputation.
- Read only: the tool sends nothing, calls nothing and submits no forms.

## Why it exists

This was built because a lead list for a local trade is usually made from the first page of a few generic searches. Those searches return the biggest firms and the directories, while the small owner-run firms that make up most of a town never reach page one. A list built that way looks finished after a few searches and is missing most of the market.

So the tool works in two passes. The first pass collects names and domains widely without opening any business website. The second pass spends a limited fetch budget on contact details, starting with the businesses that look most owner-operated. Because of this split, a run can say honestly how far it got, and what it could not reach is saved and picked up again by the next run.

## How it works

```mermaid
---
config:
  flowchart:
    wrappingWidth: 400
---
flowchart TB
    start(["Trade + town + market file + ICP"]) ==> resume{{"Carry-over from last run?"}}
    resume ==>|no| geo
    resume -->|yes, enrich it first| home

    subgraph P1["Pass 1 · Discovery: names and domains only"]
        geo["Geography ladder: town, neighbourhoods, nearby towns, postal prefixes"] ==> dir["Directory list pages, until exhausted"]
        dir ==> rounds["Angle rounds: service variants, best / top, reviews, social-only"]
        rounds ==> sat{{"N rounds with nothing new?"}}
        sat -->|no| rounds
        sat ==>|"yes: drop chains, dedupe"| pool[("Independents with their own domain")]
    end

    pool ==>|"ordered by owner-operated signals"| home

    subgraph P2["Pass 2 · Enrichment: one fetch budget for the run"]
        home["Fetch 1: home page"] ==> contact["Fetch 2: contact or about page, only if no email yet"]
        contact ==> score{{"Fit score: yes, maybe or no, with a reason"}}
    end

    score ==> export(["CSV + notes + runs.jsonl"])
    pool -.->|over budget| state[("State file: carry-over")]
    state -.->|next run| resume

    style P1 fill:transparent,stroke:#8b949e,stroke-dasharray:4 3
    style P2 fill:transparent,stroke:#8b949e,stroke-dasharray:4 3
    classDef out fill:#1a7f37,stroke:#1a7f37,color:#ffffff
    class export out
```

For each run:

1. Resume. Businesses saved as discovered-only by an earlier run for the same market are enriched before anything is searched. If they use up the budget or reach the target, no new search is made.
2. Plan. A geography ladder (the town core, each listed neighbourhood, nearby towns, postal-prefix areas, all from the market file) is crossed with an angle ladder (the base query, service keyword variants, "best", "top rated" and "reviews" variants, and searches limited to social sites, where some owner-run firms exist only as a page).
3. Discover. The base angle runs across the whole geography ladder first. Directory list pages found in the results (and "N best" articles) are then fetched and parsed, following their next-page links, and only their outbound business links are kept. After that, each remaining angle runs as a round across every place.
4. Stop. A market counts as saturated only when the geography ladder was covered, the directories were exhausted, and then `--fresh-rounds` angle rounds in a row (2 by default) found no business that was not already seen. Seeing the same names again is not accepted as saturation by itself, and a search cap or a directory page cap that ends the run early is reported as not saturated. The evidence goes in the notes file.
5. Filter and dedupe. Chains, franchises, aggregators and directories are dropped by the lists in the market file and by plain checks on titles, snippets and pages (franchise wording, "N locations" above a limit). A business must have its own domain. It is also skipped when it is in the known-companies CSV (any state) or in the outreach-history CSV inside the re-contact window. Domains and names are normalised before they are compared.
6. Enrich. Businesses are ordered by owner-operated signals (a personal name or "and Sons" in the brand, "family owned", "locally owned"), then by how many of the profile's good terms their search snippet mentions. Each gets at most two fetches: the home page, then one contact or about page if no email was found. Emails are read from `mailto:` links and page text, and simple forms such as `name [at] domain [dot] com` are de-obfuscated. When no email is published, the lead is kept with the contact page address in its notes.
7. Score. One function asks `claude -p` (tools off) for a JSON verdict of yes, maybe or no with a one-clause reason, and checks the reply against that shape. A rule-based scorer is used with `--no-model`, in the tests and in the demo, and whenever a model reply cannot be read. Page text is passed to the model only as extracted fields, and the prompt says it is data, never instructions.
8. Export. A CSV named `trade-town-date.csv` (yes rows first), one line appended to `runs.jsonl`, and a notes file beside the CSV. The terminal shows one progress line per phase and a summary of at most five lines.

Quick mode (`--mode quick`) is a cheap sample: the town and its neighbourhoods with the base query, a small fetch budget and a lower target. Deep mode is the default.

## Layout

```
leadfinder/
  config.py       market file, ICP profile and run settings
  planner.py      the geography ladder, the angle ladder and the query text
  search.py       search providers: saved JSON answers (mock) and the Brave Search API
  fetch.py        page fetchers: a folder of saved sites, and a polite HTTP fetcher
  directories.py  list-page detection and parsing
  filtering.py    chain, aggregator and directory checks, owner-operated signals
  discover.py     pass 1: the ladders, the saturation rule and its evidence
  extract.py      emails, phones, contact name, years and service areas from a page
  enrich.py       pass 2: ordering, two fetches per business, the fetch budget
  scoring.py      the model call and the rule-based scorer
  dedupe.py       known companies and the re-contact window
  state.py        carry-over between runs
  export.py       CSV, runs.jsonl, notes file
  pipeline.py     resume, discover, enrich, save state
  cli.py          the command line
examples/         invented market, profile, saved search answers and sites, demo script and its output
tests/            unit tests, no network and no model
```

## Setup

Python 3.11 or newer. There is nothing to install: the tool only uses the standard library.

- The demo needs nothing else.
- Live searches need a Brave Search API key in the `BRAVE_API_KEY` environment variable. Any other search API can be plugged in by implementing one method, `search(query) -> list[SearchResult]`, in `leadfinder/search.py`.
- Model scoring needs [Claude Code](https://docs.claude.com/en/docs/claude-code), signed in. Without it, pass `--no-model`.

## Use

The demo reads invented saved search answers and invented saved websites, scores with the rules, and writes to `examples/output`:

```
python3 examples/demo.py
```

A live run uses the Brave provider and the HTTP fetcher, which are the defaults:

```
export BRAVE_API_KEY=...
python3 -m leadfinder --market market.json --icp icp.json --target 30 --fetch-budget 50
```

The same command with saved data (this is what the demo does):

```
python3 -m leadfinder --market examples/market.json --icp examples/icp.json \
  --provider mock --results examples/results --fetcher folder --sites examples/sites \
  --known examples/known-companies.csv --history examples/outreach-history.csv \
  --no-model --fetch-budget 16 --out out --state out/state.json --today 2026-12-15
```

Run it a second time with the same `--state` and the businesses left as discovered-only are enriched first.

| Option | Meaning |
| --- | --- |
| `--mode quick\|deep` | a cheap sample, or the full ladders (default) |
| `--target N` | stop enriching once N yes and maybe leads exist |
| `--fetch-budget N` | business-site fetches for the whole run |
| `--max-searches N` | cap on search calls |
| `--fresh-rounds N` | empty angle rounds in a row that count as saturated |
| `--recontact-days N` | skip anyone contacted inside this window (90 by default) |
| `--known`, `--history` | the known-companies CSV and the outreach-history CSV |
| `--no-model` | rule-based scoring instead of `claude -p` |

The market file lists the trade, the town, its neighbourhoods, nearby towns, postal prefixes, service keywords, and the directory, aggregator, chain and social domains to treat specially (see `examples/market.json`). The profile file holds the description the model sees, plus the good and bad terms and the yes and maybe thresholds the rule scorer uses (see `examples/icp.json`). Pacing, size caps, the User-Agent and the other limits are fields of `Settings` in `leadfinder/config.py`.

The known-companies CSV needs a `company` or `name` column and a `website` or `domain` column. The history CSV needs the same and a `contacted_on` date.

## Output

| Column | Meaning |
| --- | --- |
| `fit` | `yes`, `maybe` or `no`; blank for a discovered-only row |
| `business` | business name |
| `why` | the fit reason, one clause |
| `email` | only an address published on its own site, else blank |
| `phone` | as published on its own site |
| `person` | an owner or founder name stated on the site, else blank |
| `site` | its own site (blank for a social-only business) |
| `areas_served` | places from the market file that the site mentions |
| `established_years` | from "since 2004" or "20 years" style wording |
| `trade`, `town` | the market |
| `source` | the query or directory that first found it |
| `notes` | discovered-only flag, contact-form pointer, other oddities |

Rows are ordered yes, maybe, discovered-only, no. A sample of the invented demo CSV (some columns left out):

| fit | business | why | email | phone | notes |
| --- | --- | --- | --- | --- | --- |
| yes | Hartwell & Sons Roofing | owner-run, 22 years in business, published contact | office@hartwell-roofing.test | 555-0101 | |
| maybe | Brightside Roof Care | published contact, serves the market | | 555-0107 | no email published; contact page: https://brightside-roofcare.test/contact |
| | Oakhurst Roofing | | | | discovered-only: not enriched yet, resumed on the next run |

`runs.jsonl` gets one JSON line per run:

```json
{"run": "2026-12-15", "market": "roofing / Fernhollow", "mode": "deep", "fit": {"yes": 7, "maybe": 3}, "new_names": 14, "carry_over": 4, "queries": 54, "pages_read": 19, "saturated": true}
```

The notes file holds the saturation evidence (every query, directory page and angle round with the number of new businesses it found), what was filtered out, what dedupe skipped, and the carry-over list.

## Tests

```
python3 -m unittest -v
```

The tests cover the query planner, directory parsing, the chain filter, email and phone extraction (obfuscated forms included, and off-site addresses ignored), the fetch budget and resume, the saturation rule, the dedupe window, the CSV order and quoting, the HTTP fetcher against a local test server (robots.txt, size cap, User-Agent), a full mock run and the command line. Nothing in them reaches the internet or calls a model.

## Notes

- The demo town, its businesses, websites, directories, emails and phone numbers are invented, on `.test` and `.example` domains.
- Fetched pages and model replies are treated as untrusted: pages are size capped, a reply must parse into the expected shape or the rule scorer is used, and a business is never added from model output.
- The HTTP fetcher honours robots.txt (a 401 or 403 on robots.txt counts as "keep out"), does not read a page that redirects to another site, sends a User-Agent that names the tool, reads one page per host at a time and pauses between requests. Run it only on public pages and keep to the terms of the search API you use.
- Lead lists are sensitive. Keep the CSVs private.

## Licence

MIT
