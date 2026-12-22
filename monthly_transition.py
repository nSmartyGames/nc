#!/usr/bin/env python3
"""
Automatic monthly transition (curr<-next, next decremented), run by launchd
(com.nc.monthly-transition) at 00:05 on the 1st. Days 1-2 only, unless --force.

Safety:
- Before any write it saves backups/students_backup_*.json (full state) and
  backups/payments_pre-transition_*.csv (payments per course).
- If a write fails or the result does not match the plan, every changed student is
  restored from the backup. A student the admin edited after the transition is left
  alone and reported.
- Each run publishes transition_status.json next to yoga.html. The admin page shows
  a banner when a run failed, was rolled back, or never happened.
- Each month is applied once. To retry after a rollback or a failure that changed
  nothing, run with --force. Do not use the in-browser Transition button for the
  same month.
- Before writing, the run reads the published status on the server. If another Mac
  already completed this month (or it needs manual attention), the run stops. If the
  server cannot be read, the run stops and nothing is changed.
"""
import csv
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime

PROXY = "https://nicolaecatrina.com/app/airtable-proxy.php"
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
# Backups, state and logs go in ./backups next to this script (created on first run).
BACKUP_DIR = os.path.join(PROJECT_DIR, "backups")
ENV_FILE = os.path.join(PROJECT_DIR, ".deploy.prod.env")
STATUS_NAME = "transition_status.json"
STATUS_URL = "https://nicolaecatrina.com/app/" + STATUS_NAME
RUN_WINDOW_DAYS = (1, 2)  # scheduled run: 1st or 2nd of the month (catches up after sleep)
AUTO_RETRY = ("failed",)              # nothing was written: the job retries on day 2
FORCE_RETRY = ("failed", "rolled_back")  # --force may re-run these
# Server status for this month that stops a run (any Mac). "ok" and "rollback_incomplete"
# stop even --force; "rolled_back" stops automatic runs only (--force may retry it).
BLOCK_ALWAYS = ("ok", "rollback_incomplete")
BLOCK_AUTO = ("rolled_back",)
ROLLBACK_ATTEMPTS = 3
LOG_LINES = []


def say(msg):
    print(msg)
    LOG_LINES.append(msg)


def state_path():
    return os.path.join(BACKUP_DIR, "transition_state.json")


def load_state():
    """Months already handled, e.g. {"2027-01": {"status": "completed", ...}}."""
    try:
        with open(state_path(), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_state(state):
    with open(state_path(), "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def parse_subs(fields):
    try:
        return json.loads(fields.get("subscriptions", "") or "{}")
    except Exception:
        return {}


def norm_subs(subs):
    return json.dumps(subs, sort_keys=True, ensure_ascii=False)


def write_payments_csv(recs, path):
    """Payments per student and course (curr/next), same layout as the in-browser CSV."""
    course_ids = sorted({cid for r in recs for cid in parse_subs(r["fields"])})
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, quoting=csv.QUOTE_ALL)
        w.writerow(["Name", "Email"] + [h for cid in course_ids for h in (cid + "_curr", cid + "_next")])
        for r in recs:
            fields = r["fields"]
            subs = parse_subs(fields)
            row = [fields.get("name", "") or "", fields.get("email", "") or ""]
            for cid in course_ids:
                s = subs.get(cid) or {}
                row += [s.get("curr", "") or "", s.get("next", "") or ""]
            w.writerow(row)


def status_letter(v):
    return re.sub(r'\d+$', '', v or '') or ''


def status_num(v):
    m = re.search(r'\d+$', v or '')
    return int(m.group(0)) if m else None


def decrement(status):
    """Given the NEW curr, return (new_next, is_last_month)."""
    letter = status_letter(status)
    num = status_num(status)
    if letter == 'S':
        return 'S', False
    if letter == 'F' and num is None:
        return 'F', False
    if num is not None:
        if num <= 1:
            return '', True
        return letter + str(num - 1), False
    return '', False


def transitioned(fields):
    """One student's transition, as yoga.html's doTransition applies it.
    Returns (new_subs, new_note, changed)."""
    subs = parse_subs(fields)
    orig_note = fields.get("note", "") or ""
    note, changed, clear_note = orig_note, False, False
    for cid, s in subs.items():
        old_curr = s.get("curr", "") or ""
        old_next = s.get("next", "") or ""
        new_curr = old_next                    # curr <- next
        new_next, is_last = decrement(new_curr)
        if old_curr != new_curr or old_next != new_next:
            changed = True
        s["curr"] = new_curr
        s["next"] = new_next
        if is_last:
            clear_note = True
    if clear_note:
        if note != "":
            changed = True
        note = ""
    return subs, note, changed


def fetch_students():
    r = subprocess.run(
        ["curl", "-s", f"{PROXY}?action=students"],
        capture_output=True, text=True, timeout=60
    )
    return json.loads(r.stdout)


def post_update(rec_id, subs_json, note):
    body = json.dumps({"subscriptions": subs_json, "note": note}, ensure_ascii=False)
    r = subprocess.run(
        ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}",
         "-X", "POST", f"{PROXY}?action=update&id={rec_id}",
         "-H", "Content-Type: application/json",
         "--data-binary", body],
        capture_output=True, text=True, timeout=30
    )
    return r.stdout.strip()


def read_env():
    env = {}
    with open(ENV_FILE, encoding="utf-8") as f:
        for line in f:
            m = re.match(r'^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$', line)
            if m:
                env[m.group(1)] = m.group(2).strip('"\'')
    return env


def status_doc(month_key, stamp, status, message, **extra):
    doc = {"month": month_key, "stamp": stamp, "status": status, "message": message,
           "updated": datetime.now().strftime("%Y-%m-%d %H:%M")}
    doc.update(extra)
    return doc


def publish_status(doc, name=STATUS_NAME):
    """Keep a local copy and upload the status next to yoga.html (same FTP path as update.sh)."""
    payload = json.dumps(doc, ensure_ascii=False, indent=2)
    with open(os.path.join(BACKUP_DIR, "transition_status_local.json"), "w", encoding="utf-8") as f:
        f.write(payload)
    try:
        env = read_env()
        url = f"ftp://{env['FTP_HOST']}/{env['APP_PATH'].strip('/')}/{name}"
        r = subprocess.run(
            ["curl", "--ftp-pasv", "-sS", "-u", f"{env['FTP_USER']}:{env['FTP_PASS']}", url, "-T", "-"],
            input=payload.encode("utf-8"), capture_output=True, timeout=60
        )
        if r.returncode == 0:
            say("Status published to the admin page.")
            return True
        say("Status upload failed: " + r.stderr.decode("utf-8", "replace").strip())
    except Exception as e:
        say(f"Status upload failed: {e}")
    return False


def read_server_status():
    """Latest run published by any Mac: a dict, or None if nothing is published yet.
    Raises if the server cannot be read, so the caller stops instead of guessing."""
    r = subprocess.run(
        ["curl", "-s", "-o", "-", "-w", "\n%{http_code}", f"{STATUS_URL}?t={int(time.time())}"],
        capture_output=True, text=True, timeout=30
    )
    if r.returncode != 0:
        raise RuntimeError(f"curl exit {r.returncode}")
    body, _, code = r.stdout.rpartition("\n")
    if code == "404":
        return None
    if code != "200":
        raise RuntimeError(f"HTTP {code or 'no response'}")
    return json.loads(body)


def mismatches(plan, data):
    """Ids whose live values differ from the planned transition."""
    live = {r["id"]: r["fields"] for r in data.get("records", [])}
    bad = []
    for rid, (subs, note) in plan.items():
        lf = live.get(rid)
        if lf is None or norm_subs(parse_subs(lf)) != norm_subs(subs) or (lf.get("note", "") or "") != note:
            bad.append(rid)
    return bad


def roll_back(backup_path):
    """Restore changed students from the pre-transition backup. A student is restored
    only while it still holds the transitioned values; anything edited since is left alone."""
    with open(backup_path, encoding="utf-8") as f:
        orig = {r["id"]: r["fields"] for r in json.load(f).get("records", [])}
    live = {r["id"]: r["fields"] for r in fetch_students().get("records", [])}
    to_restore, left_alone, already = [], [], 0
    for rid, bf in orig.items():
        new_subs, new_note, changed = transitioned(bf)
        if not changed:
            continue
        lf = live.get(rid)
        if lf is None:
            left_alone.append(rid)
            continue
        lsubs, lnote = norm_subs(parse_subs(lf)), lf.get("note", "") or ""
        if lsubs == norm_subs(new_subs) and lnote == new_note:
            to_restore.append(rid)
        elif lsubs == norm_subs(parse_subs(bf)) and lnote == (bf.get("note", "") or ""):
            already += 1
        else:
            left_alone.append(rid)

    pending = list(to_restore)
    for attempt in range(ROLLBACK_ATTEMPTS):
        if not pending:
            break
        still = []
        for rid in pending:
            bf = orig[rid]
            if not post_update(rid, bf.get("subscriptions", "") or "", bf.get("note", "") or "").startswith("2"):
                still.append(rid)
        pending = still
        if pending and attempt < ROLLBACK_ATTEMPTS - 1:
            time.sleep(5 * (attempt + 1))

    # Check what was restored.
    failed = list(pending)
    after = {r["id"]: r["fields"] for r in fetch_students().get("records", [])}
    for rid in to_restore:
        if rid in failed:
            continue
        af = after.get(rid)
        if af is None or norm_subs(parse_subs(af)) != norm_subs(parse_subs(orig[rid])) \
                or (af.get("note", "") or "") != (orig[rid].get("note", "") or ""):
            failed.append(rid)
    return {"restored": len(to_restore) - len(failed), "already_original": already,
            "left_alone": left_alone, "failed": failed}


def finish_rollback(state, month_key, stamp, backup_path, reason):
    try:
        result = roll_back(backup_path)
    except Exception as e:
        result = {"restored": 0, "already_original": 0, "left_alone": [], "failed": [], "error": str(e)}
    say(f"[{stamp}] Rollback: restored {result['restored']}, already original {result['already_original']}, "
        f"left alone {len(result['left_alone'])}, failed {len(result['failed'])}"
        + (f", error: {result['error']}" if result.get("error") else ""))
    if result["failed"] or result["left_alone"] or result.get("error"):
        status = "rollback_incomplete"
        msg = (f"Transition failed ({reason}) and the rollback is incomplete: "
               f"{len(result['failed'])} student(s) still need restoring, "
               f"{len(result['left_alone'])} were edited after the transition and were left alone. "
               f"Backup: backups/students_backup_{stamp}_pre-transition.json. "
               f"Do not run the transition again until this is fixed.")
    else:
        status = "rolled_back"
        msg = (f"Transition failed ({reason}). The changed students were restored from the backup "
               f"({result['restored']} restored). Fix the cause, then run "
               f"python3 monthly_transition.py --force on the Mac to retry.")
    # Record IDs stay in the local state file only: the status file is publicly readable.
    state[month_key] = {"stamp": stamp, "status": status, "reason": reason, "backup": backup_path,
                        "restored": result["restored"], "failed_ids": result["failed"],
                        "left_alone_ids": result["left_alone"]}
    save_state(state)
    publish_status(status_doc(month_key, stamp, status, msg))


def finish_failed(state, month_key, stamp, reason):
    say(f"[{stamp}] FAILED before any change: {reason}")
    state[month_key] = {"stamp": stamp, "status": "failed", "reason": reason}
    save_state(state)
    publish_status(status_doc(
        month_key, stamp, "failed",
        f"Transition did not start, nothing was changed ({reason}). The job retries on day 2. "
        f"To retry sooner, run python3 monthly_transition.py --force on the Mac."))


def write_run_log(stamp):
    path = f"{BACKUP_DIR}/transition_log_{stamp}.txt"
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(LOG_LINES) + "\n")
    print(f"Log written: {path}")


def main():
    now = datetime.now()
    stamp = now.strftime("%Y-%m-%d_%H%M%S")
    month_key = now.strftime("%Y-%m")
    force = "--force" in sys.argv
    os.makedirs(BACKUP_DIR, exist_ok=True)
    state = load_state()
    entry = state.get(month_key) or {}

    # A run that stopped after writing began: undo it from its backup.
    if entry.get("status") == "started":
        say(f"[{stamp}] {month_key} was left half-applied by an earlier run. Rolling back from its backup.")
        finish_rollback(state, month_key, stamp, entry.get("backup", ""), "the earlier run stopped midway")
        write_run_log(stamp)
        return
    if not force and now.day not in RUN_WINDOW_DAYS:
        print(f"[{stamp}] Skipped: runs only on days 1-2 of the month (today is day {now.day}). "
              f"Use --force for a manual run.")
        return
    retry = entry.get("status") in AUTO_RETRY or (force and entry.get("status") in FORCE_RETRY)
    if entry and not retry:
        print(f"[{stamp}] Skipped: {month_key} is already recorded as '{entry.get('status')}' "
              f"(run {entry.get('stamp')}). Nothing was changed.")
        return

    # 0. Another Mac may already have run this month: check the published status.
    try:
        remote = read_server_status()
    except Exception as e:
        say(f"[{stamp}] Stopped: could not read the server status ({e}). Nothing was changed. "
            f"The job retries on day 2; to retry sooner, run --force.")
        write_run_log(stamp)
        return
    if remote and remote.get("month") == month_key:
        rs = remote.get("status")
        if rs in BLOCK_ALWAYS or (rs in BLOCK_AUTO and not force):
            say(f"[{stamp}] Stopped: the server already shows {month_key} as '{rs}' "
                f"(run {remote.get('stamp')}). Nothing was changed.")
            write_run_log(stamp)
            return

    # 1. Backups. Nothing has been written to Airtable yet.
    try:
        data = fetch_students()
        recs = data.get("records", [])
        if not recs:
            raise RuntimeError("no student records returned")
        backup_path = f"{BACKUP_DIR}/students_backup_{stamp}_pre-transition.json"
        with open(backup_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        payments_path = f"{BACKUP_DIR}/payments_pre-transition_{stamp}.csv"
        write_payments_csv(recs, payments_path)
    except Exception as e:
        finish_failed(state, month_key, stamp, str(e))
        write_run_log(stamp)
        return
    say(f"[{stamp}] Backup saved: {backup_path} ({len(recs)} students)")
    say(f"[{stamp}] Payments backup saved: {payments_path}")

    # 2. Plan the transition (same rules as yoga.html's doTransition).
    plan, updates = {}, []
    for r in recs:
        subs, note, changed = transitioned(r["fields"])
        if changed:
            plan[r["id"]] = (subs, note)
            updates.append((r["id"], json.dumps(subs, ensure_ascii=False), note))
    say(f"[{stamp}] Students with changes: {len(updates)}/{len(recs)}")

    # 3. Write. Recorded as 'started' first, so a run that dies midway is rolled back next time.
    state[month_key] = {"stamp": stamp, "status": "started", "planned": len(updates), "backup": backup_path}
    save_state(state)
    written = 0
    try:
        for rid, subs_json, note in updates:
            if not post_update(rid, subs_json, note).startswith("2"):
                raise RuntimeError(f"a write failed after {written} of {len(updates)}")
            written += 1
        say(f"[{stamp}] Applied: {written}/{len(updates)} OK")
        after = fetch_students()
        bad = mismatches(plan, after)
        if bad:
            raise RuntimeError(f"{len(bad)} student(s) did not match the plan after writing")
    except Exception as e:
        say(f"[{stamp}] FAILED: {e}. Rolling back from {backup_path}")
        finish_rollback(state, month_key, stamp, backup_path, str(e))
        write_run_log(stamp)
        return

    # 4. Success.
    state[month_key].update({"status": "completed", "applied_ok": written})
    save_state(state)
    summary = {}
    for r in after.get("records", []):
        for cid, s in parse_subs(r["fields"]).items():
            g = s.get("G", "") or "?"
            letter = status_letter(s.get("curr", "") or "")
            if letter in ("P", "F", "G"):
                summary[(cid, g)] = summary.get((cid, g), 0) + 1
    say(f"[{stamp}] Payment counts by course/group:")
    for (cid, g), cnt in sorted(summary.items()):
        say(f"  {cid} G{g}: {cnt}")
    publish_status(status_doc(month_key, stamp, "ok",
                              f"Transition applied: {written} students changed, all verified."))
    write_run_log(stamp)


if __name__ == "__main__":
    main()
