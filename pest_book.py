#!/usr/bin/env python3
"""pest-book: an offline log of pest control treatments and what you see after.

Write down each treatment (date, pest, company, cost, and the protection
period the company promised, in days). Then write down each sighting. The
book matches a sighting to the latest earlier treatment for the same pest at
the same place and tells you whether it fell inside the promised period. It
also tracks promised follow-up visits and flags the ones with no visit
recorded by a date you give.

It records what you type. It does not identify pests, judge a treatment,
decide whether a warranty applies, or talk to the company.

Zero dependencies. Python 3.9+. Single file. Data lives in one JSON store
written with atomic replace (temp file + os.replace).

Rules: a sighting belongs to the latest treatment of the same pest (compared
ignoring case and extra spaces) at the same site (same rule) dated on or
before the sighting. A sighting is "inside the promised period" when the days
since that treatment are at most the promised days (day 0 is the treatment
day). Every date is passed in explicitly; the tool never reads the clock.
"""

import argparse
import datetime
import decimal
import json
import os
import re
import sys
import tempfile

STORE_VERSION = 1
D = decimal.Decimal


class StoreError(Exception):
    pass


def norm(text):
    return " ".join(text.split()).casefold()


def parse_date(text):
    try:
        return datetime.date.fromisoformat(text)
    except (ValueError, TypeError):
        raise argparse.ArgumentTypeError(
            "date must be YYYY-MM-DD (got %r)" % text)


def parse_paise(text):
    t = text.strip().replace(",", "")
    if not re.match(r"^\d+(\.\d{1,2})?$", t):
        raise argparse.ArgumentTypeError("bad amount: %r" % text)
    return int((D(t) * 100).to_integral_value())


def parse_days(text):
    if not re.match(r"^\d+$", text.strip()):
        raise argparse.ArgumentTypeError(
            "days must be a whole number of 0 or more: %r" % text)
    return int(text.strip())


def parse_nonblank(text):
    if not text.strip():
        raise argparse.ArgumentTypeError("must not be blank")
    return " ".join(text.split())


def fmt(paise):
    return "Rs %d.%02d" % (paise // 100, paise % 100)


def empty_store():
    return {"version": STORE_VERSION, "next_treatment": 1,
            "treatments": [], "sightings": []}


def load(path):
    if not os.path.exists(path):
        raise StoreError("no store at %s (run init first)" % path)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise StoreError("cannot read store %s: %s" % (path, e))
    if (not isinstance(data, dict) or data.get("version") != STORE_VERSION
            or not isinstance(data.get("treatments"), list)
            or not isinstance(data.get("sightings"), list)):
        raise StoreError("store %s is not a pest-book store" % path)
    return data


def save(path, data):
    d = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".pb-", suffix=".tmp", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def dt(text):
    return datetime.date.fromisoformat(text)


def find_treatment(data, tid):
    for t in data["treatments"]:
        if t["id"] == tid:
            return t
    raise StoreError("no treatment #%d" % tid)


def owner_of(data, s):
    """Latest treatment of the same site and pest on or before the sighting."""
    best = None
    for t in data["treatments"]:
        if norm(t["site"]) != norm(s["site"]) or norm(t["pest"]) != norm(s["pest"]):
            continue
        if dt(t["date"]) > dt(s["date"]):
            continue
        if best is None or (dt(t["date"]), t["id"]) > (dt(best["date"]), best["id"]):
            best = t
    return best


def sightings_of(data, t):
    out = []
    for s in data["sightings"]:
        o = owner_of(data, s)
        if o is not None and o["id"] == t["id"]:
            out.append(s)
    return sorted(out, key=lambda s: (s["date"], s["n"]))


def window_end(t):
    if not t["promised_days"]:
        return None
    return dt(t["date"]) + datetime.timedelta(days=t["promised_days"])


def day_of(t, s):
    return (dt(s["date"]) - dt(t["date"])).days


def inside(t, s):
    return bool(t["promised_days"]) and day_of(t, s) <= t["promised_days"]


def overdue_followups(t, as_of):
    return [f for f in t["followups"] if not f["visited_on"] and dt(f["due"]) < as_of]


def cmd_init(args, out):
    if os.path.exists(args.store):
        raise StoreError("store already exists: %s" % args.store)
    save(args.store, empty_store())
    out.write("created pest-book store: %s\n" % args.store)


def cmd_treat(args, out):
    data = load(args.store)
    t = {"id": data["next_treatment"], "site": args.site, "date": args.on.isoformat(),
         "pest": args.pest, "company": args.company, "method": args.method or "",
         "cost": args.cost, "promised_days": args.promised_days,
         "promise": args.promise or "", "followups": []}
    data["next_treatment"] += 1
    data["treatments"].append(t)
    save(args.store, data)
    if t["promised_days"]:
        end = window_end(t).isoformat()
        prom = "promised protection %d days, through %s" % (t["promised_days"], end)
    else:
        prom = "no protection period recorded"
    out.write("treatment #%d: %s at %s on %s by %s, %s, %s\n" % (
        t["id"], t["pest"], t["site"], t["date"], t["company"], fmt(t["cost"]), prom))


def cmd_followup(args, out):
    data = load(args.store)
    t = find_treatment(data, args.treatment)
    if args.due < dt(t["date"]):
        raise StoreError("follow-up due date is before the treatment date %s" % t["date"])
    f = {"n": len(t["followups"]) + 1, "due": args.due.isoformat(), "visited_on": None}
    t["followups"].append(f)
    save(args.store, data)
    out.write("treatment #%d follow-up %d due %s\n" % (t["id"], f["n"], f["due"]))


def cmd_visited(args, out):
    data = load(args.store)
    t = find_treatment(data, args.treatment)
    m = [f for f in t["followups"] if f["n"] == args.n]
    if not m:
        raise StoreError("treatment #%d has no follow-up %d" % (t["id"], args.n))
    f = m[0]
    if f["visited_on"]:
        raise StoreError("follow-up %d already visited on %s" % (f["n"], f["visited_on"]))
    if args.on < dt(t["date"]):
        raise StoreError("visit date is before the treatment date %s" % t["date"])
    f["visited_on"] = args.on.isoformat()
    save(args.store, data)
    out.write("treatment #%d follow-up %d visited on %s\n" % (t["id"], f["n"], args.on.isoformat()))


def cmd_sighting(args, out):
    data = load(args.store)
    s = {"n": len(data["sightings"]) + 1, "site": args.site, "date": args.on.isoformat(),
         "pest": args.pest, "where": args.where or "", "note": args.note or ""}
    o = owner_of(data, s)
    data["sightings"].append(s)
    save(args.store, data)
    if o is None:
        out.write("sighting %d: %s at %s on %s; no earlier treatment for this pest at this site\n" % (
            s["n"], s["pest"], s["site"], s["date"]))
    else:
        d = day_of(o, s)
        if not o["promised_days"]:
            state = "no protection period recorded"
        elif inside(o, s):
            state = "INSIDE the promised %d days" % o["promised_days"]
        else:
            state = "after the promised %d days" % o["promised_days"]
        out.write("sighting %d: %s at %s on %s; day %d after treatment #%d (%s)\n" % (
            s["n"], s["pest"], s["site"], s["date"], d, o["id"], state))


def cmd_check(args, out):
    data = load(args.store)
    ts = sorted([t for t in data["treatments"] if norm(t["site"]) == norm(args.site)],
                key=lambda t: (t["date"], t["id"]))
    if not ts:
        raise StoreError("no treatments recorded for site %r" % args.site)
    out.write("site: %s (as of %s)\n" % (args.site, args.as_of.isoformat()))
    for t in ts:
        if dt(t["date"]) > args.as_of:
            out.write("#%d %s %s by %s: dated after the as-of date, skipped\n" % (
                t["id"], t["date"], t["pest"], t["company"]))
            continue
        ss = [s for s in sightings_of(data, t) if dt(s["date"]) <= args.as_of]
        ins = [s for s in ss if inside(t, s)]
        age = (args.as_of - dt(t["date"])).days
        out.write("#%d %s %s by %s, %s\n" % (t["id"], t["date"], t["pest"], t["company"], fmt(t["cost"])))
        if t["promised_days"]:
            end = window_end(t)
            if args.as_of <= end:
                out.write("  promised %d days, through %s: day %d, %d day(s) left\n" % (
                    t["promised_days"], end.isoformat(), age, (end - args.as_of).days))
            else:
                out.write("  promised %d days, through %s: ended %d day(s) ago\n" % (
                    t["promised_days"], end.isoformat(), (args.as_of - end).days))
        else:
            out.write("  no protection period recorded\n")
        out.write("  sightings since: %d (inside promised period: %d)\n" % (len(ss), len(ins)))
        for s in ss:
            tag = "inside" if inside(t, s) else "after"
            if not t["promised_days"]:
                tag = "no period"
            out.write("    %s day %d %s (%s)\n" % (s["date"], day_of(t, s), s["where"] or "place not noted", tag))
        for f in overdue_followups(t, args.as_of):
            out.write("  follow-up %d was due %s, no visit recorded\n" % (f["n"], f["due"]))
    loose = [s for s in data["sightings"] if norm(s["site"]) == norm(args.site)
             and dt(s["date"]) <= args.as_of and owner_of(data, s) is None]
    if loose:
        out.write("sightings with no earlier treatment for that pest: %d\n" % len(loose))
        for s in sorted(loose, key=lambda s: (s["date"], s["n"])):
            out.write("    %s %s\n" % (s["date"], s["pest"]))


def cmd_sheet(args, out):
    data = load(args.store)
    t = find_treatment(data, args.treatment)
    if dt(t["date"]) > args.as_of:
        raise StoreError("treatment #%d is dated %s, after the as-of date" % (t["id"], t["date"]))
    ss = [s for s in sightings_of(data, t) if dt(s["date"]) <= args.as_of]
    out.write("PEST TREATMENT RECORD #%d (as of %s)\n" % (t["id"], args.as_of.isoformat()))
    out.write("Site: %s\n" % t["site"])
    out.write("Company: %s\n" % t["company"])
    out.write("Treatment date: %s\n" % t["date"])
    out.write("Pest: %s\n" % t["pest"])
    if t["method"]:
        out.write("Method: %s\n" % t["method"])
    out.write("Charged: %s\n" % fmt(t["cost"]))
    if t["promised_days"]:
        out.write("Protection promised: %d days, through %s\n" % (
            t["promised_days"], window_end(t).isoformat()))
    else:
        out.write("Protection promised: none recorded\n")
    if t["promise"]:
        out.write("As promised (my note): %s\n" % t["promise"])
    out.write("Sightings after treatment:\n")
    if not ss:
        out.write("- none recorded\n")
    for s in ss:
        out.write("- %s, day %d, %s%s\n" % (
            s["date"], day_of(t, s), s["where"] or "place not noted",
            (", " + s["note"]) if s["note"] else ""))
    if t["followups"]:
        out.write("Follow-up visits:\n")
        for f in t["followups"]:
            if f["visited_on"]:
                out.write("- due %s, visited %s\n" % (f["due"], f["visited_on"]))
            else:
                out.write("- due %s, no visit recorded\n" % f["due"])
    out.write("These are my own dated notes.\n")


def cmd_list(args, out):
    data = load(args.store)
    if not data["treatments"]:
        out.write("no treatments\n")
    for t in sorted(data["treatments"], key=lambda t: (t["date"], t["id"])):
        out.write("#%d %s | %s | %s | %s | %s | %d sighting(s)\n" % (
            t["id"], t["date"], t["site"], t["pest"], t["company"], fmt(t["cost"]),
            len(sightings_of(data, t))))


def build_parser():
    p = argparse.ArgumentParser(
        prog="pest_book.py",
        description="Pest control treatments, sightings and the promised period.")
    p.add_argument("--store", default="pest-book.json")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init").set_defaults(fn=cmd_init)
    a = sub.add_parser("treat")
    a.add_argument("site", type=parse_nonblank)
    a.add_argument("--on", type=parse_date, required=True)
    a.add_argument("--pest", type=parse_nonblank, required=True)
    a.add_argument("--company", type=parse_nonblank, required=True)
    a.add_argument("--cost", type=parse_paise, required=True)
    a.add_argument("--promised-days", type=parse_days, default=0)
    a.add_argument("--method")
    a.add_argument("--promise")
    a.set_defaults(fn=cmd_treat)
    f = sub.add_parser("followup")
    f.add_argument("treatment", type=int)
    f.add_argument("--due", type=parse_date, required=True)
    f.set_defaults(fn=cmd_followup)
    v = sub.add_parser("visited")
    v.add_argument("treatment", type=int)
    v.add_argument("n", type=int)
    v.add_argument("--on", type=parse_date, required=True)
    v.set_defaults(fn=cmd_visited)
    s = sub.add_parser("sighting")
    s.add_argument("site", type=parse_nonblank)
    s.add_argument("--on", type=parse_date, required=True)
    s.add_argument("--pest", type=parse_nonblank, required=True)
    s.add_argument("--where")
    s.add_argument("--note")
    s.set_defaults(fn=cmd_sighting)
    c = sub.add_parser("check")
    c.add_argument("site", type=parse_nonblank)
    c.add_argument("--as-of", type=parse_date, required=True)
    c.set_defaults(fn=cmd_check)
    sh = sub.add_parser("sheet")
    sh.add_argument("treatment", type=int)
    sh.add_argument("--as-of", type=parse_date, required=True)
    sh.set_defaults(fn=cmd_sheet)
    sub.add_parser("list").set_defaults(fn=cmd_list)
    return p


def main(argv=None, out=None):
    out = out or sys.stdout
    args = build_parser().parse_args(argv)
    try:
        args.fn(args, out)
    except StoreError as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
