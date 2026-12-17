"""Daily deal check: alert only when a usual item is far below its usual price.

Usual price = median of every price seen for that item group (what you paid + past flyers),
compared per kg / L when sizes are known. A flyer price counts as a deal only if it is at least
`deal_min_discount` below that (stricter when there is little history), from a chain with a store
near you, matched with high confidence, and not already emailed.
"""
import os
import smtplib
import ssl
import statistics
from datetime import date, datetime, timedelta
from email.message import EmailMessage

import db
from banners import banner_name
from sources import flipp

ALERT_MIN_MATCH = 0.75


def usual_groups(con):
    n = db.setting(con, "usual_min_receipts", int) or 2
    rows = con.execute(
        "SELECT g.*, COUNT(DISTINCT l.receipt_id) receipts, MAX(r.date) last_bought "
        "FROM product_groups g JOIN products p ON p.group_id=g.id "
        "JOIN receipt_lines l ON l.product_id=p.id JOIN receipts r ON r.id=l.receipt_id "
        "GROUP BY g.id HAVING receipts >= ? ORDER BY receipts DESC, g.name", (n,)).fetchall()
    return [dict(r) for r in rows]


def baseline(con, group_id, compare_unit, exclude_id=None, days=365):
    """(usual price, basis 'unit'|'package', number of observations)."""
    since = (date.today() - timedelta(days=days)).isoformat()
    rows = con.execute("SELECT * FROM price_history WHERE group_id=? AND seen_on >= ?",
                       (group_id, since)).fetchall()
    unit = [r["unit_price"] for r in rows if r["unit_price"] and r["compare_unit"] == compare_unit
            and r["id"] != exclude_id]
    if unit:
        return statistics.median(unit), "unit", len(unit)
    pkg = [r["price"] for r in rows if r["price"] and r["id"] != exclude_id]
    if pkg:
        return statistics.median(pkg), "package", len(pkg)
    return None, None, 0


def nearby_banners(con):
    radius = db.setting(con, "radius_home_km", float) or 5
    rows = con.execute("SELECT DISTINCT banner FROM stores WHERE km_from_home IS NULL OR km_from_home <= ? "
                       "OR id IN (SELECT store_id FROM receipts)", (radius,))
    return {r["banner"] for r in rows}


def find_deals(con, today=None):
    today = today or date.today().isoformat()
    min_disc = db.setting(con, "deal_min_discount", float) or 0.2
    thin_disc = db.setting(con, "deal_min_discount_thin", float) or 0.3
    min_hist = db.setting(con, "deal_min_history", int) or 3
    banners = nearby_banners(con)
    deals = []
    for g in usual_groups(con):
        rows = con.execute(
            "SELECT * FROM price_history WHERE group_id=? AND source='flipp' AND (valid_to IS NULL OR valid_to >= ?)"
            " AND seen_on <= ?", (g["id"], today, today)).fetchall()
        for r in rows:
            if banners and r["banner"] not in banners:
                continue
            m = con.execute("SELECT note FROM prices WHERE source='flipp' AND group_id=? AND item_name=? "
                            "AND status='ok'", (g["id"], r["item_name"])).fetchone()
            try:
                match = float((m["note"] or "").split(";")[0].replace("match", "").strip()) if m else 0
            except ValueError:
                match = 0
            if match < ALERT_MIN_MATCH:
                continue
            usual, basis, n = baseline(con, g["id"], r["compare_unit"], exclude_id=r["id"])
            if not usual:
                continue
            now = r["unit_price"] if basis == "unit" else r["price"]
            if not now or (basis == "unit" and not r["unit_price"]):
                continue
            disc = 1 - now / usual
            need = min_disc if n >= min_hist else thin_disc
            if disc < need:
                continue
            sent = con.execute("SELECT 1 FROM alerts_sent WHERE group_id=? AND banner=? AND item_name=? "
                               "AND price=? AND IFNULL(valid_to,'')=IFNULL(?,'')",
                               (g["id"], r["banner"], r["item_name"], r["price"], r["valid_to"])).fetchone()
            if sent:
                continue
            deals.append({"group_id": g["id"], "group": g["name"], "banner": r["banner"],
                          "item_name": r["item_name"], "price": r["price"], "unit_price": r["unit_price"],
                          "compare_unit": r["compare_unit"], "usual": round(usual, 2), "basis": basis,
                          "history": n, "discount": round(disc, 3), "valid_to": r["valid_to"],
                          "bought_on_receipts": g["receipts"]})
    # One line per item group: keep its best offer. Biggest discounts first.
    best = {}
    for d in deals:
        if d["group_id"] not in best or d["discount"] > best[d["group_id"]]["discount"]:
            best[d["group_id"]] = d
    return sorted(best.values(), key=lambda d: -d["discount"])


def _line(d):
    if d["basis"] == "unit":
        u = d["compare_unit"]
        now, usual = f"${d['unit_price']:.2f}/{u}", f"${d['usual']:.2f}/{u}"
    else:
        now, usual = f"${d['price']:.2f}", f"${d['usual']:.2f}"
    until = f", until {d['valid_to']}" if d["valid_to"] else ""
    return (f"{d['group'].capitalize()}: {round(d['discount'] * 100)}% below usual at "
            f"{banner_name(d['banner'])}{until}. {d['item_name']}, ${d['price']:.2f} "
            f"({now} vs your usual {usual}).")


def compose(deals):
    n = len(deals)
    subject = f"Grocery deal{'s' if n > 1 else ''}: " + ", ".join(d["group"] for d in deals[:3]) + \
        (f" +{n - 3} more" if n > 3 else "")
    body = ["Items you usually buy are well below their usual price this week:", ""]
    body += [f"- {_line(d)}" for d in deals]
    body += ["", "Usual price = median of what you paid and past flyer prices. Check the size matches "
             "before buying. No Frills may ad-match these flyers on the identical item.",
             "", "To get fewer emails: gs.py settings set deal_min_discount 0.30"]
    return subject, "\n".join(body)


def _password(con):
    env = db.setting(con, "smtp_password_env") or "GROCERY_SMTP_PASSWORD"
    if os.environ.get(env):
        return os.environ[env]
    f = db.home_dir() / ".smtp_password"
    if f.exists():
        return f.read_text(encoding="utf-8").strip()
    raise SystemExit(f"No SMTP password: set ${env} or write it to {f} (chmod 600)")


def send_email(con, subject, body):
    to = db.setting(con, "alert_email")
    user = db.setting(con, "smtp_user") or to
    if not to:
        raise SystemExit("Set where alerts go: gs.py settings set alert_email you@example.com")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = user, to, subject
    msg.set_content(body)
    host, port = db.setting(con, "smtp_host"), db.setting(con, "smtp_port", int) or 465
    ctx = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=ctx, timeout=30) as s:
            s.login(user, _password(con))
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=30) as s:
            s.starttls(context=ctx)
            s.login(user, _password(con))
            s.send_message(msg)


def check(con, *, refresh=True, email=False, today=None, postal_code=None):
    """Refresh flyers for usual items, find standout deals, email them (at most one email a run)."""
    today = today or date.today().isoformat()
    groups = usual_groups(con)
    report = {"ran_at": datetime.now().isoformat(timespec="seconds"), "usual_items": len(groups)}
    if refresh and groups:
        report["refresh"] = flipp.refresh(con, groups, postal_code, today=today)
    deals = find_deals(con, today=today)
    cap = db.setting(con, "deal_max_per_email", int) or 5
    deals = deals[:cap]
    report["deals"] = deals
    if not deals:
        report["email"] = "nothing worth an email"
        return report
    subject, body = compose(deals)
    report["subject"], report["body"] = subject, body
    if email:
        send_email(con, subject, body)
        report["email"] = f"sent to {db.setting(con, 'alert_email')}"
    else:
        report["email"] = "dry run (add --email to send)"
    if email:
        con.executemany(
            "INSERT OR IGNORE INTO alerts_sent(group_id, banner, item_name, price, valid_to) VALUES (?,?,?,?,?)",
            [(d["group_id"], d["banner"], d["item_name"], d["price"], d["valid_to"]) for d in deals])
        con.commit()
    return report
