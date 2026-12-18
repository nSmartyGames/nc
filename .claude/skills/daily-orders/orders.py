#!/usr/bin/env python3
"""Daily orders helper for the Yoga Subscriber system.

Talks to the production proxy (airtable-proxy.php). Three subcommands:

  scan   [days]                 Read-only scan of unread + flagged WooCommerce orders + Airtable
                                dup-check. Prints a table and the raw JSON. NEVER marks emails read.
  insert <rows.json | ->        Bulk-apply next-month payments (sets next='P') via upsert_sub.
                                rows = [{"name","email","course","group"}]. '-' reads stdin.
  mark   <names.json | -> [-f]  Mark order emails + matching NETOPIA confirmations read (and
                                clears \Flagged on them). names = ["Buyer Name", ...].
                                -f also marks failed orders.

Course ids: YTT-M1 YTT-M2 YTT-M3 "I Ching" AL.  Workshops go to their own CSVs via *_upsert:
KS26 (ks26.csv), YOB (yob26.csv), HARI (harihara.csv), ARDH = Shiva Ardhanarishvara (ardhanarishvara.csv).
Seminars are NOT monthly subs — handle by hand.
"""
import re, sys, json, urllib.request

PROXY = "https://nicolaecatrina.com/app/airtable-proxy.php"

def call(action, payload, method="POST"):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(PROXY + "?action=" + action, data=data,
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": "Mozilla/5.0"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())

def _load(arg):
    return json.load(sys.stdin) if arg == "-" else json.load(open(arg))

ARDH_RE = re.compile(r"ardhanari\w*vara", re.I)

def ardh_info(o):
    """Shiva Ardhanarishvara workshop order -> (session, tax), or None if not that workshop.
    session: 'replay' if the product/nota says replay, else 'live'.
    tax: 'eb' if the product says early bird, else '' (tier unclear -> pass tax by hand)."""
    text = (o.get("product") or "") + " " + (o.get("nota") or "")
    if not ARDH_RE.search(text):
        return None
    t = text.lower()
    session = "replay" if re.search(r"replay|reply|revizuire|reluare", t) else "live"
    tax = "eb" if ("early bird" in t or "early-bird" in t) else ""
    return session, tax

def ardh_existing():
    """email+session pairs already in ardhanarishvara.csv (read from the proxy)."""
    r = call("ardhanarishvara_read", {})
    return {(x["email"].strip().lower(), x["session"].strip().lower()) for x in r.get("rows", [])}

def scan(days=2):
    r = call("orders_scan", {"days": int(days)})
    if r.get("error"):
        print("ERROR:", r["error"]); sys.exit(1)
    orders = r.get("orders", [])
    # Workshop detection from the product title / nota (the proxy only knows KS26/YOB/HARI).
    ard_seen = None
    for o in orders:
        info = ardh_info(o)
        if not info:
            continue
        if ard_seen is None:
            ard_seen = ardh_existing()
        session, tax = info
        o["course"], o["group"], o["session"], o["tax"] = "ARDH", "", session, tax
        o["course_source"] = "workshop_product"
        o.pop("course_candidates", None)
        o.setdefault("check", {})["already_paid"] = (o["email"].strip().lower(), session) in ard_seen
    print(f"# {r['count']} unread/flagged order(s) since {r['since']}\n")
    hdr = f"{'#':>6} {'Date':16} {'Name':24} {'Email':32} {'Course/Grp':13} {'Sum':>8}  Check"
    print(hdr); print("-" * len(hdr))
    for o in orders:
        if not o["course"] and o.get("course_candidates"):
            cg = "?"
        else:
            cg = o["course"] + (" G" + o["group"] if o["group"] else "")
        c = o.get("check", {})
        if not o["course"] and o.get("course_candidates"):
            flag = f"course unclear — student has: {', '.join(o['course_candidates'])} (check fee/nota by hand)"
        elif o["course"] == "KS26":
            flag = f"ALREADY IN ks26.csv (session={o.get('session')!r})" if c.get("already_paid") else f"new — session={o.get('session')!r}"
        elif o["course"] == "YOB":
            flag = f"ALREADY IN yob26.csv (session={o.get('session')!r})" if c.get("already_paid") else f"new — session={o.get('session')!r}"
        elif o["course"] == "HARI":
            flag = f"ALREADY IN harihara.csv (session={o.get('session')!r})" if c.get("already_paid") else f"new — session={o.get('session')!r}"
        elif o["course"] == "ARDH":
            if not o.get("tax"):
                flag = "tax unclear (not early bird) — add tax eb/regular by hand"
            else:
                flag = f"ALREADY IN ardhanarishvara.csv (session={o.get('session')!r})" if c.get("already_paid") else f"new — session={o.get('session')!r} tax={o.get('tax')!r}"
        elif not c.get("student_exists"): flag = "NEW student"
        elif not c.get("has_course"):     flag = f"no {o['course']} sub (curr courses differ)"
        elif o.get("target","next") == "next" and str(c.get("curr","")).rstrip("0123456789") not in ("P","F","G"):
                                          flag = f"BLOCKED next — curr={c.get('curr')!r} not paid; pay curr first (target curr)"
        elif c.get("already_paid"):       flag = f"ALREADY PAID {o.get('target','next')}={c.get(o.get('target','next'))!r} (leave unchecked)"
        else:                             flag = f"ok curr={c.get('curr')!r} G={c.get('group')!r}"
        if o.get("course_source") == "inferred_from_student": flag += "  [course inferred from Student table]"
        if o.get("course_source") == "inferred_from_yob": flag += "  [course inferred from yob26.csv]"
        if o.get("course_source") == "inferred_from_harihara": flag += "  [course inferred from harihara.csv]"
        if o.get("course_source") == "workshop_product": flag += "  [workshop from product title]"
        flag += f"  -> {o.get('target','next')}" + (f" ({o['month']})" if o.get("month") else "")
        if o.get("month_warn"): flag += f"  WARN: {o['month_warn']}"
        if o.get("flagged"): flag = "[FLAGGED] " + flag
        print(f"{o['onum']:>6} {o['date']:16} {o['name'][:24]:24} {o['email'][:32]:32} {cg:13} {o['total']:>8}  {flag}")
    print("\n--- JSON ---")
    print(json.dumps(orders, ensure_ascii=False, indent=2))

def insert(arg):
    rows = _load(arg)
    for row in rows:
        try:
            if row.get("course") == "KS26":
                r = call("ks26_upsert", {"name": row.get("name", ""), "email": row["email"],
                                         "tax": str(row.get("tax", "")), "session": row.get("session", "live"),
                                         "notes": row.get("notes", "")})
                print(f"{r.get('action','?'):8} {row['email']:34} {'KS26':8} "
                      f"{row.get('session','live')}")
            elif row.get("course") == "YOB":
                # YOB replay: live/inperson participant buying replay gets a
                # 'replay' row with 100lei tax. A NEW replay-only subscription
                # (no prior live/inperson row) gets 1049lei (full amount).
                # The original live/inperson row is never touched (email+session dedupe).
                _chk = row.get("check", {}) or {}
                _tax = str(row.get("tax", "") or "") or ("100lei" if _chk.get("student_exists") else "1049lei")
                r = call("yob26_upsert", {"name": row.get("name", ""), "email": row["email"],
                                          "tax": _tax,
                                          "session": row.get("session", "replay") or "replay",
                                          "notes": row.get("notes", "")})
                print(f"{r.get('action','?'):8} {row['email']:34} {'YOB':8} "
                      f"{row.get('session','replay')}")
            elif row.get("course") == "HARI":
                # HARI: live (Nov 6-8) vs replay (Nov 21-22) products carry the tier in
                # the amount paid — 587lei early bird, 748lei standard. A live
                # participant buying replay gets a SECOND 'replay' row at full price.
                # The original live row is never touched (email+session dedupe).
                _tax = str(row.get("tax", "") or "")
                if not _tax:
                    _tot = str(row.get("total", "") or "")
                    _tax = "eb" if "587" in _tot else "regular"
                r = call("harihara_upsert", {"name": row.get("name", ""), "email": row["email"],
                                             "tax": _tax,
                                             "session": row.get("session", "live") or "live",
                                             "notes": row.get("notes", "")})
                print(f"{r.get('action','?'):8} {row['email']:34} {'HARI':8} "
                      f"{row.get('session','live')}")
            elif row.get("course") == "ARDH":
                # ARDH: Shiva Ardhanarishvara workshop (live 29-31 Jan 2027, replay). Same
                # email+session upsert as HARI, on ardhanarishvara.csv. Session/tax come from
                # the row, or from the product title when the row is a scan JSON object.
                _info = ardh_info(row)
                _ses = row.get("session") or (_info[0] if _info else "live")
                _tax = str(row.get("tax") or (_info[1] if _info else "") or "")
                if not _tax:
                    print(f"SKIP     {row['email']:34} {'ARDH':8} tax unclear (not early bird) — add \"tax\" (eb/regular) to this row")
                    continue
                r = call("ardhanarishvara_upsert", {"name": row.get("name", ""), "email": row["email"],
                                                    "tax": _tax, "session": _ses,
                                                    "notes": row.get("notes", "")})
                print(f"{r.get('action','?'):8} {row['email']:34} {'ARDH':8} {_ses}")
            else:
                r = call("upsert_sub", {"name": row.get("name", ""), "email": row["email"],
                                        "course": row["course"], "group": str(row.get("group", "")),
                                        "status": row.get("status", "P"),
                                        "field": row.get("target", "next")})
                print(f"{r.get('action','?'):8} {row['email']:34} {row['course']:8} "
                      f"G{row.get('group') or '-'}  {r.get('name','')}")
        except Exception as e:
            print(f"ERROR    {row.get('email','?')}  {row.get('course','?')}  -> {e}")

def mark(arg, failed=False):
    names = _load(arg)
    r = call("orders_mark", {"names": names, "mark_failed": failed})
    print(json.dumps(r, ensure_ascii=False))

if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        print(__doc__); sys.exit(0)
    cmd = a[0]
    if cmd == "scan":     scan(a[1] if len(a) > 1 else 2)
    elif cmd == "insert": insert(a[1])
    elif cmd == "mark":   mark(a[1], failed=("-f" in a[2:] or "--failed" in a[2:]))
    else:
        print("unknown command:", cmd); print(__doc__); sys.exit(1)
