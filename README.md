# pest-book

A homeowner's log of pest control treatments and what you see afterwards.
Write down each treatment: date, pest, company, cost, and the protection
period the company promised, in days. Then write down each sighting. The book
matches a sighting to the latest earlier treatment for the same pest at the
same place and says whether it fell inside the promised period. It also
tracks promised follow-up visits and flags the ones with no visit recorded by
a date you give. `sheet` prints a plain, dated record you can show the
company.

Zero dependencies. Python 3.9+. Single file. Data lives in one JSON store
written with atomic replace.

## The itch

Razorpay's [Fix My Itch](https://razorpay.com/m/fix-my-itch/) initiative
lists (Home Services category, itch score 73, verified on the live page on
2026-12-08):

> Why are pest control treatments ineffective within months?

That list is AI-curated from crowdsourced problems; inclusion is not proof of
market demand. This repo is one small take on one entry. It cannot tell you
why a treatment failed, and it does not make a treatment work. It gives a
household one place where "what was promised", "what was done" and "what I
saw, and when" are written with dates, so the question "did it come back
inside the period they promised" has a plain answer.

## What exists already

A dated look at the landscape (2026-12-08): pest control software is
common, mostly for the companies doing the work. A web search that day
surfaced ServBuilder, Bug HQ, Ormi, Pro-cess and an Odoo pest control module,
all pitched at pest control businesses (scheduling, CRM, field service).
On the household side, the same search found an Android app, "Pest Control &
Termite Log" (its store listing says it tracks treatments, reminders and
bond expiry per property), and a small GitHub repo, `yassine2med/pest-control-log`
(MIT, created 2026-11-21; its description says it is a plain-CSV visit log with
validation, an area summary and an overdue follow-up tracker). None of these
were installed or tested for this note, so this repo does not compare
features. It makes no uniqueness claim. It differs only in scope, as far as
the descriptions go: free, offline, one file, no account, and its core output
is the check of each sighting against the promised protection period.

## Install

Python 3.9 or newer. No dependencies, nothing to install:

```
curl -O https://raw.githubusercontent.com/mehul82099/pest-book/main/pest_book.py
python3 pest_book.py --help
```

## Commands

| Command | What it does |
|---|---|
| `init` | create the store |
| `treat SITE --on D --pest P --company C --cost A [--promised-days N] [--method M] [--promise TEXT]` | record a treatment; `--promised-days` is the protection period the company promised |
| `followup T --due D` | record a promised follow-up visit for treatment T |
| `visited T N --on D` | record that follow-up N happened |
| `sighting SITE --on D --pest P [--where W] [--note TEXT]` | record a sighting; the answer says which treatment it belongs to and whether it is inside the period |
| `check SITE --as-of D` | per treatment: promised period, days left or ended, sightings inside and after, overdue follow-ups, sightings with no earlier treatment |
| `sheet T --as-of D` | print a plain dated record of treatment T |
| `list` | all treatments |

Rules, all explicit: a sighting belongs to the latest treatment of the same
pest at the same site dated on or before the sighting. Pest and site names are
compared ignoring case and extra spaces. Day 0 is the treatment day, and a
sighting is inside the promised period when its day count is at most the
promised days, so day 90 of a 90-day promise is inside and day 91 is not. If
no days are recorded (or 0), nothing is called inside or outside. A follow-up
is overdue only when its due date is before the as-of date. Dates may not
run backwards for follow-ups and visits (before the treatment date). Every
date is passed in explicitly; the tool never reads the clock.

## A run

Quoted arguments are shown as typed in a shell; the output is verbatim from a
real run (error text goes to stderr and is shown here after the command).

```
$ python3 pest_book.py init
created pest-book store: pest-book.json
$ python3 pest_book.py treat "Flat 4B Powai" --on 2026-06-10 --pest cockroach --company "CleanShield Services" --cost 2,800 --promised-days 90 --method "gel baiting" --promise "no roaches for 3 months"
treatment #1: cockroach at Flat 4B Powai on 2026-06-10 by CleanShield Services, Rs 2800.00, promised protection 90 days, through 2026-09-08
$ python3 pest_book.py followup 1 --due 2026-07-10
treatment #1 follow-up 1 due 2026-07-10
$ python3 pest_book.py sighting "Flat 4B Powai" --on 2026-07-02 --pest cockroach --where "kitchen sink"
sighting 1: cockroach at Flat 4B Powai on 2026-07-02; day 22 after treatment #1 (INSIDE the promised 90 days)
$ python3 pest_book.py sighting "flat 4b  powai" --on 2026-09-20 --pest Cockroach --where "under fridge"
sighting 2: Cockroach at flat 4b powai on 2026-09-20; day 102 after treatment #1 (after the promised 90 days)
$ python3 pest_book.py sighting "Flat 4B Powai" --on 2026-08-01 --pest termite --where "bedroom door frame"
sighting 3: termite at Flat 4B Powai on 2026-08-01; no earlier treatment for this pest at this site
$ python3 pest_book.py check "Flat 4B Powai" --as-of 2026-09-25
site: Flat 4B Powai (as of 2026-09-25)
#1 2026-06-10 cockroach by CleanShield Services, Rs 2800.00
  promised 90 days, through 2026-09-08: ended 17 day(s) ago
  sightings since: 2 (inside promised period: 1)
    2026-07-02 day 22 kitchen sink (inside)
    2026-09-20 day 102 under fridge (after)
  follow-up 1 was due 2026-07-10, no visit recorded
sightings with no earlier treatment for that pest: 1
    2026-08-01 termite
$ python3 pest_book.py sheet 1 --as-of 2026-09-25
PEST TREATMENT RECORD #1 (as of 2026-09-25)
Site: Flat 4B Powai
Company: CleanShield Services
Treatment date: 2026-06-10
Pest: cockroach
Method: gel baiting
Charged: Rs 2800.00
Protection promised: 90 days, through 2026-09-08
As promised (my note): no roaches for 3 months
Sightings after treatment:
- 2026-07-02, day 22, kitchen sink
- 2026-09-20, day 102, under fridge
Follow-up visits:
- due 2026-07-10, no visit recorded
These are my own dated notes.
$ python3 pest_book.py visited 1 1 --on 2026-07-20
treatment #1 follow-up 1 visited on 2026-07-20
$ python3 pest_book.py check "Flat 4B Powai" --as-of 2026-09-25
site: Flat 4B Powai (as of 2026-09-25)
#1 2026-06-10 cockroach by CleanShield Services, Rs 2800.00
  promised 90 days, through 2026-09-08: ended 17 day(s) ago
  sightings since: 2 (inside promised period: 1)
    2026-07-02 day 22 kitchen sink (inside)
    2026-09-20 day 102 under fridge (after)
sightings with no earlier treatment for that pest: 1
    2026-08-01 termite
$ python3 pest_book.py followup 9 --due 2026-07-10
error: no treatment #9
```

The last command exits with code 2.

## Limits

- It records what you type. It does not identify pests, judge whether a
  treatment was done properly, or know what any company promised.
- It does not decide whether a warranty or guarantee applies. A sighting
  inside the period is a dated note, not proof the treatment failed or that a
  company owes you anything; one after the period is not proof it worked.
- Matching is by exact pest and site text (ignoring case and spaces). A
  sighting of "roach" will not match a treatment for "cockroach".
- It is not a contract and gives no legal advice. Dates are the dates you
  typed.
- It does not talk to companies. `sheet` only prints text for you to show or
  send.
- Amounts are in rupees, kept as integer paise. No GST, no receipts.
- Single user, one local file. No sync, no backups, no encryption. Site
  names and notes are stored in plain text in the JSON file.
- Durability is limited to this: the store is written to a temp file and
  swapped in with an atomic replace, so a failed write leaves the old store
  in place. This is tested. Nothing more is claimed.

## Tests

```
python -m unittest -v
```

48 tests, standard library only, no clock or timezone dependence. CI runs on
ubuntu-24.04 and windows-latest with Python 3.9 and 3.13.

## License

MIT. See LICENSE.
