import calendar
import datetime as dt
import os
import random
import uuid
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

import pandas as pd
import matplotlib
matplotlib.use("TkAgg")
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

# ------------------------------------------------------------------ theme
BG, NAVY, PRIMARY, ACCENT = "#F4F2FA", "#252332", "#6554C0", "#A99AF5"
INK, MUTED, CARD = "#1f1d2e", "#7a7790", "#ffffff"
GREEN, RED, AMBER, AMBER_CHART = "#0b7a3b", "#d93025", "#b26a00", "#f2a541"
BORDER, FONT, CUR = "#dcd8ee", "Segoe UI", "৳"
PIE_COLORS = [PRIMARY, ACCENT, AMBER_CHART, "#6b6880", "#a9a5c4", "#c9c6dd"]

FREQS = ("Monthly", "Weekly", "Quarterly")
STATUSES = ("Active", "Paused", "Completed")

# ---------------------------------------------------------------- storage
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
FILES = {
    "plans": ("plans.csv", ["plan_id", "plan_name", "goal", "fund", "amount", "start",
                            "frequency", "next_date", "target", "status"]),
    "nav": ("nav.csv", ["fund", "date", "nav"]),
    "purchases": ("purchases.csv", ["txn_id", "plan_id", "fund", "date", "amount",
                                    "nav", "units"]),
}


def _path(key):
    return os.path.join(DATA_DIR, FILES[key][0])


def load(key):
    """Read a CSV into a DataFrame of strings (always has every column)."""
    cols = FILES[key][1]
    df = pd.read_csv(_path(key), dtype=str, keep_default_na=False)
    for c in cols:
        if c not in df.columns:
            df[c] = ""
    return df[cols].reset_index(drop=True)


def save(key, df):
    df[FILES[key][1]].to_csv(_path(key), index=False)


def append(key, row):
    df = load(key)
    df.loc[len(df)] = [str(row[c]) for c in FILES[key][1]]
    save(key, df)


def num(df, *cols):
    out = df.copy()
    for c in cols:
        out[c] = pd.to_numeric(out[c], errors="coerce").fillna(0.0)
    return out


# ------------------------------------------------------- validation/dates
def parse_date(s, name="Date"):
    try:
        return dt.datetime.strptime(str(s).strip(), "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"{name} must be a valid date in YYYY-MM-DD format.")


def pos_float(s, name):
    try:
        v = float(str(s).replace(",", "").strip())
    except ValueError:
        raise ValueError(f"{name} must be a number.")
    if v <= 0:
        raise ValueError(f"{name} must be greater than 0.")
    return v


def money(x):
    return f"{CUR}{float(x):,.2f}"


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def advance(d, freq, n=1):
    """Date of the n-th installment after d for a SIP frequency."""
    if freq == "Weekly":
        return d + dt.timedelta(weeks=n)
    if freq == "Quarterly":
        return add_months(d, 3 * n)
    return add_months(d, n)


def next_contribution_date(start, freq, today=None):
    """First scheduled installment date that is today or later."""
    today = today or dt.date.today()
    i = 0
    while True:
        d = advance(start, freq, i)
        if d >= today:
            return d
        i += 1


def monthly_equivalent(amount, freq):
    return {"Weekly": amount * 52 / 12, "Quarterly": amount / 3}.get(freq, amount)


# ------------------------------------------------------ finance functions
def calc_units(amount, nav):
    """Units Purchased = Investment Amount / NAV."""
    return amount / nav


def nav_lookup(nav_df, fund, date_str):
    """NAV on the date, else the latest earlier record -> (nav, nav_date) or None."""
    sub = nav_df[(nav_df["fund"] == fund) & (nav_df["date"] <= date_str)]
    if sub.empty:
        return None
    row = sub.sort_values("date").iloc[-1]
    return float(row["nav"]), row["date"]


def latest_nav(nav_df, fund):
    sub = nav_df[nav_df["fund"] == fund]
    return float(sub.sort_values("date").iloc[-1]["nav"]) if not sub.empty else None


def holdings(purch, nav):
    """Per (plan, fund): contributions, units, latest NAV, market value."""
    cols = ["plan_id", "fund", "invested", "units", "nav", "value"]
    p = num(purch, "amount", "units")
    if p.empty:
        return pd.DataFrame(columns=cols)
    g = p.groupby(["plan_id", "fund"], as_index=False).agg(
        invested=("amount", "sum"), units=("units", "sum"))
    g["nav"] = g["fund"].map(lambda f: latest_nav(nav, f) or 0.0)
    g["value"] = g["units"] * g["nav"]                 # Total Units x Latest NAV
    return g[cols]


SUMMARY_COLS = ["plan_id", "plan_name", "goal", "fund", "status", "invested", "units",
                "value", "gain", "gain_pct", "target", "gap", "progress"]


def plan_summary(plans, purch, nav):
    h = holdings(purch, nav)
    rows = []
    for _, pl in plans.iterrows():
        sub = h[h["plan_id"] == pl["plan_id"]]
        invested, units, value = sub["invested"].sum(), sub["units"].sum(), sub["value"].sum()
        target = float(pl["target"] or 0)
        gain = value - invested
        rows.append({
            "plan_id": pl["plan_id"], "plan_name": pl["plan_name"], "goal": pl["goal"],
            "fund": pl["fund"], "status": pl["status"], "invested": invested,
            "units": units, "value": value, "gain": gain,
            "gain_pct": gain / invested * 100 if invested else 0.0,
            "target": target, "gap": max(target - value, 0.0),          # Target Gap
            "progress": value / target * 100 if target else 0.0})       # Goal Progress
    return pd.DataFrame(rows, columns=SUMMARY_COLS)


def generate_purchases(plan):
    """Create historical SIP purchases (dates <= today) from offline NAV records."""
    nav, purch = load("nav"), load("purchases")
    have = set(purch[purch["plan_id"] == plan["plan_id"]]["date"])
    used = set(purch["txn_id"])
    start, freq, amount = parse_date(plan["start"]), plan["frequency"], float(plan["amount"])
    rows, today = [], dt.date.today()
    for i in range(5000):
        d = advance(start, freq, i)
        if d > today:
            break
        ds = d.isoformat()
        r = nav_lookup(nav, plan["fund"], ds)
        if ds in have or r is None:
            continue
        txn = new_txn_id(used)
        used.add(txn)
        rows.append({"txn_id": txn, "plan_id": plan["plan_id"], "fund": plan["fund"],
                     "date": ds, "amount": f"{amount:.2f}", "nav": f"{r[0]:.4f}",
                     "units": f"{calc_units(amount, r[0]):.4f}"})
    if rows:
        new = pd.DataFrame(rows)
        save("purchases", new if purch.empty else pd.concat([purch, new], ignore_index=True))
    return len(rows)


def new_txn_id(existing):
    while True:
        t = "TXN-" + uuid.uuid4().hex[:6].upper()
        if t not in existing:
            return t


def plan_options():
    return list(load("plans")["plan_name"])


def filter_records_by_plan(plan_name):
    """Plans + purchase records for one plan, or everything for 'All plans'."""
    plans, purch = load("plans"), load("purchases")
    if plan_name and plan_name != "All plans":
        plans = plans[plans["plan_name"] == plan_name]
        purch = purch[purch["plan_id"].isin(plans["plan_id"])]
    return plans.reset_index(drop=True), purch.reset_index(drop=True)


# ------------------------------------------------------------ first-run data
def ensure_files():
    os.makedirs(DATA_DIR, exist_ok=True)
    # older versions used a different plans/purchases layout -> keep as .old
    bad = False
    for key in ("plans", "purchases"):
        if os.path.exists(_path(key)):
            with open(_path(key), encoding="utf-8") as f:
                if f.readline().strip().split(",") != FILES[key][1]:
                    bad = True
    if bad:
        for key in ("plans", "purchases"):
            if os.path.exists(_path(key)):
                os.replace(_path(key), _path(key) + ".old")
    fresh = set()
    for key, (_, cols) in FILES.items():
        if not os.path.exists(_path(key)):
            save(key, pd.DataFrame(columns=cols))
            fresh.add(key)
    if "nav" in fresh:                       # sample OFFLINE NAV history
        rng, rows = random.Random(7), []
        for fund, base, drift in (("Alpha Equity Fund", 100, 0.012),
                                  ("Beta Balanced Fund", 50, 0.007),
                                  ("Gamma Index Fund", 20, 0.010)):
            nav = base
            for m in range(12):
                nav *= 1 + drift + rng.uniform(-0.03, 0.03)
                rows.append({"fund": fund, "date": dt.date(2026, 1 + m, 1).isoformat(),
                             "nav": f"{nav:.4f}"})
        save("nav", pd.DataFrame(rows))
    if "plans" in fresh:                     # sample plans so the app is not empty
        funds = sorted(load("nav")["fund"].unique())
        if funds:
            samples = [("Dream Laptop", "Buy a new laptop", 5000, 120000),
                       ("Emergency Fund", "6-month safety net", 3000, 60000),
                       ("Higher Study", "Master's tuition", 4000, 250000)]
            for i, (name, goal, amt, target) in enumerate(samples):
                start = dt.date(2026, 1, 1)
                plan = {"plan_id": "PLN-DEMO0" + str(i + 1), "plan_name": name,
                        "goal": goal, "fund": funds[i % len(funds)], "amount": f"{amt:.2f}",
                        "start": start.isoformat(), "frequency": "Monthly",
                        "next_date": next_contribution_date(start, "Monthly").isoformat(),
                        "target": f"{target:.2f}", "status": "Active"}
                append("plans", plan)
                generate_purchases(plan)


# ------------------------------------------------------------- UI helpers
def btn(parent, text, cmd, bg=NAVY, fg="white"):
    return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, bd=0, relief="flat",
                     activebackground=PRIMARY, activeforeground="white", padx=12, pady=6,
                     font=(FONT, 9, "bold"), cursor="hand2")


def label(parent, text, size=9, bold=False, fg=INK, bg=BG):
    return tk.Label(parent, text=text, bg=bg, fg=fg,
                    font=(FONT, size, "bold" if bold else "normal"))


def entry(parent, var, width=22, readonly=False):
    e = tk.Entry(parent, textvariable=var, width=width, relief="solid", bd=1,
                 font=(FONT, 10), highlightthickness=0)
    if readonly:
        e.config(state="readonly", readonlybackground="#ebe8f5")
    return e


def combo(parent, var, values, width=22, readonly=True):
    return ttk.Combobox(parent, textvariable=var, values=list(values), width=width,
                        state="readonly" if readonly else "normal")


def make_tree(parent, cols, height=8):
    wrap = tk.Frame(parent, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
    tree = ttk.Treeview(wrap, columns=[c[0] for c in cols], show="headings", height=height)
    for cid, head, w, anc in cols:
        tree.heading(cid, text=head)
        tree.column(cid, width=w, anchor=anc, minwidth=40)
    sb = ttk.Scrollbar(wrap, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    tree.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    tree.tag_configure("gain", foreground=GREEN)
    tree.tag_configure("loss", foreground=RED)
    return wrap, tree


class Page(tk.Frame):
    def __init__(self, app, title):
        super().__init__(app.content, bg=BG)
        self.app = app
        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=28, pady=(20, 6))
        label(head, title, 22, True).pack(side="left")
        self.date_lbl = label(head, "", 9, True, MUTED)
        self.date_lbl.pack(side="right")
        self.body = tk.Frame(self, bg=BG)
        self.body.pack(fill="both", expand=True, padx=28, pady=(0, 12))

    def refresh(self):
        self.date_lbl.config(text=dt.date.today().strftime("%A, %d %B %Y"))


# =====================================================================
# PAGE 1 - GOALS DASHBOARD
# =====================================================================
class DashboardPage(Page):
    def __init__(self, app):
        super().__init__(app, "Goals Dashboard")
        top = tk.Frame(self.body, bg=BG)
        top.pack(fill="x")
        self.kp = {}
        for key, title in (("inv", "TOTAL CONTRIBUTIONS"), ("val", "CURRENT MARKET VALUE"),
                           ("gain", "UNREALIZED GAIN / LOSS"), ("goals", "ACTIVE GOALS")):
            c = tk.Frame(top, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
            c.pack(side="left", fill="x", expand=True, padx=(0, 10))
            label(c, title, 8, True, MUTED, CARD).pack(anchor="w", padx=14, pady=(8, 0))
            v = label(c, "-", 16, True, INK, CARD)
            v.pack(anchor="w", padx=14)
            sub = label(c, " ", 9, True, MUTED, CARD)
            sub.pack(anchor="w", padx=14, pady=(0, 8))
            self.kp[key] = (v, sub)

        bar = tk.Frame(self.body, bg=BG)
        bar.pack(fill="x", pady=(12, 4))
        label(bar, "Goal progress & remaining target gap", 12, True).pack(side="left")
        btn(bar, "Export progress report", self.export_report, PRIMARY).pack(side="right")
        self.goals = tk.Frame(self.body, bg=CARD, highlightbackground=BORDER,
                              highlightthickness=1)
        self.goals.pack(fill="x")

        bot = tk.Frame(self.body, bg=BG)
        bot.pack(fill="both", expand=True, pady=(12, 0))
        bot.columnconfigure((0, 1), weight=1, uniform="c")
        bot.rowconfigure(1, weight=1)
        label(bot, "Upcoming SIP contributions", 12, True).grid(row=0, column=0, sticky="w")
        label(bot, "Recent investment transactions", 12, True).grid(row=0, column=1,
                                                                   sticky="w", padx=(10, 0))
        w1, self.up_tree = make_tree(bot, [
            ("plan", "Plan", 130, "w"), ("date", "Next date", 90, "center"),
            ("amt", "Amount", 90, "e"), ("days", "In", 60, "center")], height=5)
        w1.grid(row=1, column=0, sticky="nsew", padx=(0, 6))
        w2, self.rec_tree = make_tree(bot, [
            ("txn", "Txn ID", 80, "w"), ("plan", "Plan", 105, "w"),
            ("date", "Date", 85, "center"), ("amt", "Amount", 85, "e"),
            ("units", "Units", 75, "e")], height=5)
        w2.grid(row=1, column=1, sticky="nsew", padx=(6, 0))

    def refresh(self):
        super().refresh()
        plans, purch, nav = load("plans"), load("purchases"), load("nav")
        s = plan_summary(plans, purch, nav)
        inv, val = s["invested"].sum(), s["value"].sum()
        gain = val - inv
        pct = gain / inv * 100 if inv else 0.0
        self.kp["inv"][0].config(text=money(inv))
        self.kp["val"][0].config(text=money(val))
        col = GREEN if gain >= 0 else RED
        self.kp["gain"][0].config(text=money(gain), fg=col)
        self.kp["gain"][1].config(text=f"{'▲' if gain >= 0 else '▼'} {pct:+.2f}%", fg=col)
        active = int((plans["status"] == "Active").sum())
        self.kp["goals"][0].config(text=str(active))
        self.kp["goals"][1].config(text=f"of {len(plans)} goal(s) total", fg=MUTED)

        for w in self.goals.winfo_children():
            w.destroy()
        if s.empty:
            label(self.goals, "No SIP plans yet - create one in SIP Planner.", 9, False,
                  MUTED, CARD).pack(padx=14, pady=14)
        for _, r in s.head(4).iterrows():
            row = tk.Frame(self.goals, bg=CARD)
            row.pack(fill="x", padx=14, pady=5)
            label(row, f"{r['plan_name']}  ·  {r['goal']}  [{r['status']}]", 10, True,
                  INK, CARD).grid(row=0, column=0, sticky="w")
            label(row, f"{money(r['value'])} of {money(r['target'])}   |   "
                  f"Target gap {money(r['gap'])}", 9, False, MUTED, CARD).grid(
                row=0, column=1, sticky="e")
            ttk.Progressbar(row, style="Goal.Horizontal.TProgressbar", maximum=100,
                            value=min(100, r["progress"])).grid(row=1, column=0,
                                                                sticky="ew", pady=(3, 0))
            label(row, f"{r['progress']:.1f}%", 9, True, PRIMARY, CARD).grid(
                row=1, column=1, sticky="e", padx=(10, 0))
            row.columnconfigure(0, weight=1)
        if len(s) > 4:
            label(self.goals, f"... and {len(s) - 4} more goal(s) - see SIP Planner", 8,
                  False, MUTED, CARD).pack(anchor="w", padx=14, pady=(0, 6))

        self.up_tree.delete(*self.up_tree.get_children())
        today, ups = dt.date.today(), []
        for _, p in plans[plans["status"] == "Active"].iterrows():
            try:
                d = next_contribution_date(parse_date(p["start"]), p["frequency"])
                ups.append((d, p))
            except ValueError:
                continue
        for d, p in sorted(ups, key=lambda t: t[0]):
            days = (d - today).days
            self.up_tree.insert("", "end", values=(
                p["plan_name"], d.isoformat(), money(p["amount"]),
                "Today" if days == 0 else f"{days} d"))

        self.rec_tree.delete(*self.rec_tree.get_children())
        names = dict(zip(plans["plan_id"], plans["plan_name"]))
        rec = purch.sort_values(["date", "txn_id"], ascending=False).head(8)
        for _, r in rec.iterrows():
            self.rec_tree.insert("", "end", values=(
                r["txn_id"], names.get(r["plan_id"], "(deleted)"), r["date"],
                money(r["amount"]), r["units"]))

    def export_report(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".txt", initialfile="investment_goal_progress_report.txt",
            filetypes=[("Text report", "*.txt")])
        if not path:
            return
        s = plan_summary(load("plans"), load("purchases"), load("nav"))
        lines = ["INVESTMENT GOAL PROGRESS REPORT",
                 f"Generated: {dt.datetime.now():%Y-%m-%d %H:%M}", "=" * 60,
                 f"Total contributions : {money(s['invested'].sum())}",
                 f"Current market value: {money(s['value'].sum())}",
                 f"Unrealized gain/loss: {money(s['gain'].sum())}", ""]
        for _, r in s.iterrows():
            lines += [f"{r['plan_name']} ({r['goal']}) - {r['fund']} [{r['status']}]",
                      f"  Contributions {money(r['invested'])} | Units {r['units']:.4f}",
                      f"  Market value  {money(r['value'])} | Gain/Loss {money(r['gain'])} "
                      f"({r['gain_pct']:+.2f}%)",
                      f"  Target {money(r['target'])} | Gap {money(r['gap'])} | "
                      f"Progress {r['progress']:.1f}%", ""]
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        messagebox.showinfo("Export", f"Report saved:\n{path}")


# =====================================================================
# PAGE 2 - SIP PLANNER
# =====================================================================
class PlannerPage(Page):
    FIELDS = [("Plan name", "plan_name"), ("Financial goal", "goal"),
              ("Fund name", "fund"), ("Contribution amount (" + CUR + ")", "amount"),
              ("Start date (YYYY-MM-DD)", "start"), ("SIP frequency", "frequency"),
              ("Next contribution date (auto)", "next_date"),
              ("Target amount (" + CUR + ")", "target"), ("Plan status", "status")]

    def __init__(self, app):
        super().__init__(app, "SIP Planner")
        self.sel = None
        self.v = {k: tk.StringVar() for _, k in self.FIELDS}
        form = tk.Frame(self.body, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        form.pack(fill="x")
        for i, (lab, key) in enumerate(self.FIELDS):
            r, c = (i // 3) * 2, i % 3
            label(form, lab, 8, True, MUTED, CARD).grid(row=r, column=c, sticky="w",
                                                       padx=14, pady=(8, 0))
            if key == "fund":
                self.fund_cb = combo(form, self.v[key], [], 24, readonly=False)
                w = self.fund_cb
            elif key == "frequency":
                w = combo(form, self.v[key], FREQS, 24)
            elif key == "status":
                w = combo(form, self.v[key], STATUSES, 24)
            else:
                w = entry(form, self.v[key], 26, readonly=(key == "next_date"))
            w.grid(row=r + 1, column=c, sticky="w", padx=14, pady=(0, 2))
        bf = tk.Frame(form, bg=CARD)
        bf.grid(row=6, column=0, columnspan=3, sticky="w", padx=14, pady=8)
        for text, cmd, bg in (("+ Add plan", self.add, NAVY),
                              ("Update selected", self.update, PRIMARY),
                              ("Pause / Resume", self.toggle, "#c9822b"),
                              ("Delete selected", self.delete, RED),
                              ("Generate purchases", self.generate, NAVY),
                              ("Clear", self.clear, "#6b6880")):
            btn(bf, text, cmd, bg).pack(side="left", padx=(0, 6))

        sf = tk.Frame(self.body, bg=BG)
        sf.pack(fill="x", pady=(10, 4))
        label(sf, "Search (plan, goal or fund):", 9, True, MUTED).pack(side="left")
        self.q = tk.StringVar()
        entry(sf, self.q, 28).pack(side="left", padx=8)
        self.total_lbl = label(sf, "", 9, True, PRIMARY)
        self.total_lbl.pack(side="right")
        wrap, self.tree = make_tree(self.body, [
            ("id", "Plan ID", 80, "w"), ("name", "Plan", 110, "w"),
            ("goal", "Goal", 110, "w"), ("fund", "Fund", 130, "w"),
            ("amount", "Amount", 80, "e"), ("freq", "Frequency", 70, "center"),
            ("start", "Start", 80, "center"), ("next", "Next date", 80, "center"),
            ("target", "Target", 85, "e"), ("status", "Status", 65, "center")], height=8)
        wrap.pack(fill="both", expand=True)
        self.tree.tag_configure("paused", foreground=AMBER)
        self.tree.tag_configure("done", foreground=MUTED)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.q.trace_add("write", lambda *a: self.load_table())
        self.v["start"].trace_add("write", self.recalc_next)
        self.v["frequency"].trace_add("write", self.recalc_next)
        self.defaults()

    def defaults(self):
        for v in self.v.values():
            v.set("")
        self.v["frequency"].set("Monthly")
        self.v["status"].set("Active")

    def recalc_next(self, *_):
        try:
            d = parse_date(self.v["start"].get())
            self.v["next_date"].set(
                next_contribution_date(d, self.v["frequency"].get() or "Monthly").isoformat())
        except ValueError:
            self.v["next_date"].set("")

    def refresh(self):
        super().refresh()
        self.fund_cb["values"] = sorted(load("nav")["fund"].unique())
        self.load_table()

    def load_table(self):
        plans = load("plans")
        active = plans[plans["status"] == "Active"]
        tot = sum(monthly_equivalent(float(a), f)
                  for a, f in zip(active["amount"], active["frequency"]))
        self.total_lbl.config(text=f"Monthly contribution total (active plans): {money(tot)}")
        q = self.q.get().strip().lower()
        self.tree.delete(*self.tree.get_children())
        for _, p in plans.iterrows():
            if q and q not in f"{p['plan_name']} {p['goal']} {p['fund']}".lower():
                continue
            try:     # keep the next date current for active plans
                nd = next_contribution_date(parse_date(p["start"]), p["frequency"]).isoformat()
            except ValueError:
                nd = p["next_date"]
            tag = {"Paused": "paused", "Completed": "done"}.get(p["status"], "")
            self.tree.insert("", "end", iid=p["plan_id"], tags=(tag,), values=(
                p["plan_id"], p["plan_name"], p["goal"], p["fund"], money(p["amount"]),
                p["frequency"], p["start"], nd, money(p["target"]), p["status"]))

    def read_form(self):
        try:
            g = {k: self.v[k].get().strip() for k in self.v}
            if not g["plan_name"]:
                raise ValueError("Plan name is required.")
            if not g["goal"]:
                raise ValueError("Financial goal is required.")
            if not g["fund"]:
                raise ValueError("Fund name is required.")
            amount = pos_float(g["amount"], "Contribution amount")
            start = parse_date(g["start"], "Start date")
            target = pos_float(g["target"], "Target amount")
            if g["frequency"] not in FREQS:
                raise ValueError("Choose a SIP frequency.")
            if g["status"] not in STATUSES:
                raise ValueError("Choose a plan status.")
            dup = load("plans")
            dup = dup[(dup["plan_name"].str.lower() == g["plan_name"].lower())
                      & (dup["plan_id"] != (self.sel or ""))]
            if not dup.empty:
                raise ValueError("A plan with this name already exists.")
            return {"plan_name": g["plan_name"], "goal": g["goal"], "fund": g["fund"],
                    "amount": f"{amount:.2f}", "start": start.isoformat(),
                    "frequency": g["frequency"],
                    "next_date": next_contribution_date(start, g["frequency"]).isoformat(),
                    "target": f"{target:.2f}", "status": g["status"]}
        except ValueError as e:
            messagebox.showerror("Invalid input", str(e))

    def add(self):
        d = self.read_form()
        if not d:
            return
        d["plan_id"] = "PLN-" + uuid.uuid4().hex[:6].upper()
        append("plans", d)
        if messagebox.askyesno("Plan added", "Generate historical purchase records from "
                               "NAV history up to today?"):
            n = generate_purchases(d)
            messagebox.showinfo("Purchases", f"{n} purchase record(s) created.")
        self.clear()
        self.app.refresh_all()

    def update(self):
        if not self.sel:
            return messagebox.showwarning("Select", "Select a plan first.")
        d = self.read_form()
        if not d:
            return
        df = load("plans")
        for k, v in d.items():
            df.loc[df["plan_id"] == self.sel, k] = str(v)
        save("plans", df)
        self.app.refresh_all()

    def toggle(self):
        if not self.sel:
            return messagebox.showwarning("Select", "Select a plan first.")
        df = load("plans")
        i = df.index[df["plan_id"] == self.sel][0]
        cur = df.at[i, "status"]
        if cur == "Completed":
            return messagebox.showinfo("Completed", "A completed plan cannot be resumed. "
                                       "Change its status with Update if needed.")
        new = "Paused" if cur == "Active" else "Active"
        df.at[i, "status"] = new
        if new == "Active":
            df.at[i, "next_date"] = next_contribution_date(
                parse_date(df.at[i, "start"]), df.at[i, "frequency"]).isoformat()
        save("plans", df)
        self.v["status"].set(new)
        self.app.refresh_all()

    def delete(self):
        if not self.sel:
            return messagebox.showwarning("Select", "Select a plan first.")
        purch = load("purchases")
        n = int((purch["plan_id"] == self.sel).sum())
        if not messagebox.askyesno("Confirm delete", f"Delete this SIP plan and its "
                                   f"{n} purchase record(s)? This cannot be undone."):
            return
        plans = load("plans")
        save("plans", plans[plans["plan_id"] != self.sel])
        save("purchases", purch[purch["plan_id"] != self.sel])
        self.clear()
        self.app.refresh_all()

    def generate(self):
        if not self.sel:
            return messagebox.showwarning("Select", "Select a plan first.")
        plans = load("plans")
        plan = plans[plans["plan_id"] == self.sel].iloc[0]
        n = generate_purchases(plan)
        messagebox.showinfo("Generate", f"{n} new purchase record(s) created.\n"
                            "Dates with no NAV record for the fund are skipped.")
        self.app.refresh_all()

    def clear(self):
        self.sel = None
        self.defaults()
        self.tree.selection_remove(self.tree.selection())

    def on_select(self, _e=None):
        s = self.tree.selection()
        if not s:
            return
        self.sel = s[0]
        plans = load("plans")
        p = plans[plans["plan_id"] == self.sel].iloc[0]
        for k in self.v:
            self.v[k].set(p[k])
        self.recalc_next()


# =====================================================================
# PAGE 3 - FUND NAV & PURCHASE RECORDS
# =====================================================================
class RecordsPage(Page):
    def __init__(self, app):
        super().__init__(app, "Fund NAV & Purchase Records")
        self.nb = ttk.Notebook(self.body)
        self.nb.pack(fill="both", expand=True)
        self.build_nav_tab()
        self.build_purchase_tab()
        self.build_accum_tab()
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.refresh())

    # ------------------------------------------------ A. fund NAV records
    def build_nav_tab(self):
        f = tk.Frame(self.nb, bg=BG)
        self.nb.add(f, text="  Fund NAV records  ")
        self.nv = {k: tk.StringVar() for k in ("fund", "date", "nav")}
        self.nav_sel = None
        form = tk.Frame(f, bg=BG)
        form.pack(fill="x", pady=8)
        label(form, "Fund", 8, True, MUTED).grid(row=0, column=0, sticky="w", padx=6)
        self.nav_fund_cb = combo(form, self.nv["fund"], [], 26, readonly=False)
        self.nav_fund_cb.grid(row=1, column=0, padx=6)
        label(form, "NAV date (YYYY-MM-DD)", 8, True, MUTED).grid(row=0, column=1,
                                                                  sticky="w", padx=6)
        entry(form, self.nv["date"], 22).grid(row=1, column=1, padx=6)
        label(form, "NAV price", 8, True, MUTED).grid(row=0, column=2, sticky="w", padx=6)
        entry(form, self.nv["nav"], 18).grid(row=1, column=2, padx=6)
        bf = tk.Frame(f, bg=BG)
        bf.pack(fill="x", pady=4)
        btn(bf, "+ Add NAV", self.nav_add).pack(side="left", padx=(6, 4))
        btn(bf, "Update selected", self.nav_update, PRIMARY).pack(side="left", padx=4)
        btn(bf, "Delete selected", self.nav_delete, RED).pack(side="left", padx=4)
        btn(bf, "Import NAV CSV", self.nav_import).pack(side="left", padx=4)
        self.nq_fund, self.nq_date = tk.StringVar(), tk.StringVar()
        label(bf, "   Search fund:", 9, True, MUTED).pack(side="left")
        entry(bf, self.nq_fund, 18).pack(side="left", padx=4)
        label(bf, "date:", 9, True, MUTED).pack(side="left")
        entry(bf, self.nq_date, 12).pack(side="left", padx=4)
        wrap, self.nav_tree = make_tree(f, [("fund", "Fund", 260, "w"),
                                            ("date", "NAV date", 130, "center"),
                                            ("nav", "NAV price", 130, "e")], height=13)
        wrap.pack(fill="both", expand=True, pady=6)
        self.nav_tree.bind("<<TreeviewSelect>>", self.nav_select)
        self.nq_fund.trace_add("write", lambda *a: self.load_nav())
        self.nq_date.trace_add("write", lambda *a: self.load_nav())

    def load_nav(self):
        qf, qd = self.nq_fund.get().strip().lower(), self.nq_date.get().strip()
        df = load("nav")
        self.nav_tree.delete(*self.nav_tree.get_children())
        for i, r in df.sort_values(["fund", "date"], ascending=[True, False]).iterrows():
            if (qf and qf not in r["fund"].lower()) or (qd and qd not in r["date"]):
                continue
            self.nav_tree.insert("", "end", iid=str(i),
                                 values=(r["fund"], r["date"], r["nav"]))

    def nav_read(self, ignore_index=None):
        try:
            fund = self.nv["fund"].get().strip()
            if not fund:
                raise ValueError("Fund name is required.")
            d = parse_date(self.nv["date"].get(), "NAV date").isoformat()
            nav = pos_float(self.nv["nav"].get(), "NAV price")
            df = load("nav")
            dup = df[(df["fund"] == fund) & (df["date"] == d)]
            if ignore_index is not None:
                dup = dup.drop(index=ignore_index, errors="ignore")
            if not dup.empty:
                raise ValueError("A NAV record for this fund and date already exists.")
            return {"fund": fund, "date": d, "nav": f"{nav:.4f}"}
        except ValueError as e:
            messagebox.showerror("Invalid input", str(e))

    def nav_add(self):
        r = self.nav_read()
        if r:
            append("nav", r)
            self.app.refresh_all()

    def nav_update(self):
        if self.nav_sel is None:
            return messagebox.showwarning("Select", "Select a NAV record first.")
        r = self.nav_read(ignore_index=self.nav_sel)
        if r:
            df = load("nav")
            for k, v in r.items():
                df.at[self.nav_sel, k] = v
            save("nav", df)
            self.app.refresh_all()

    def nav_delete(self):
        if self.nav_sel is None:
            return messagebox.showwarning("Select", "Select a NAV record first.")
        if messagebox.askyesno("Confirm", "Delete this NAV record?"):
            save("nav", load("nav").drop(index=self.nav_sel))
            self.nav_sel = None
            self.app.refresh_all()

    def nav_select(self, _e=None):
        s = self.nav_tree.selection()
        if s:
            self.nav_sel = int(s[0])
            r = load("nav").loc[self.nav_sel]
            for k in self.nv:
                self.nv[k].set(r[k])

    def nav_import(self):
        path = filedialog.askopenfilename(filetypes=[("CSV files", "*.csv")])
        if not path:
            return
        try:
            src = pd.read_csv(path, dtype=str, keep_default_na=False)
            src.columns = [c.strip().lower() for c in src.columns]
            if not {"fund", "date", "nav"} <= set(src.columns):
                raise ValueError("CSV must have the columns: fund,date,nav")
        except Exception as e:
            return messagebox.showerror("Import failed", str(e))
        df = load("nav")
        have = set(zip(df["fund"], df["date"]))
        ok = bad = 0
        for _, r in src.iterrows():
            try:
                fund = r["fund"].strip()
                d = parse_date(r["date"]).isoformat()
                nav = pos_float(r["nav"], "NAV")
                if not fund or (fund, d) in have:
                    raise ValueError
                df.loc[len(df)] = [fund, d, f"{nav:.4f}"]
                have.add((fund, d))
                ok += 1
            except ValueError:
                bad += 1
        save("nav", df)
        messagebox.showinfo("Import finished", f"Imported {ok} record(s); "
                            f"skipped {bad} invalid or duplicate row(s).")
        self.app.refresh_all()

    # ------------------------------------------- B. SIP purchase records
    def build_purchase_tab(self):
        f = tk.Frame(self.nb, bg=BG)
        self.nb.add(f, text="  SIP purchase records  ")
        self.pv = {k: tk.StringVar() for k in
                   ("txn", "plan", "fund", "date", "amount", "nav", "units")}
        self.pur_sel = None
        form = tk.Frame(f, bg=BG)
        form.pack(fill="x", pady=6)
        label(form, "Transaction ID (blank = auto)", 8, True, MUTED).grid(
            row=0, column=0, sticky="w", padx=6)
        self.txn_entry = entry(form, self.pv["txn"], 22)
        self.txn_entry.grid(row=1, column=0, padx=6)
        label(form, "SIP plan", 8, True, MUTED).grid(row=0, column=1, sticky="w", padx=6)
        self.plan_cb = combo(form, self.pv["plan"], [], 24)
        self.plan_cb.grid(row=1, column=1, padx=6)
        self.plan_cb.bind("<<ComboboxSelected>>", self.on_plan_pick)
        label(form, "Fund", 8, True, MUTED).grid(row=0, column=2, sticky="w", padx=6)
        self.fund_cb = combo(form, self.pv["fund"], [], 24)
        self.fund_cb.grid(row=1, column=2, padx=6)
        label(form, "Investment date (YYYY-MM-DD)", 8, True, MUTED).grid(
            row=0, column=3, sticky="w", padx=6)
        entry(form, self.pv["date"], 18).grid(row=1, column=3, padx=6)
        label(form, "Investment amount (" + CUR + ")", 8, True, MUTED).grid(
            row=2, column=0, sticky="w", padx=6, pady=(6, 0))
        entry(form, self.pv["amount"], 22).grid(row=3, column=0, padx=6)
        label(form, "NAV (from NAV records)", 8, True, MUTED).grid(
            row=2, column=1, sticky="w", padx=6, pady=(6, 0))
        entry(form, self.pv["nav"], 24, readonly=True).grid(row=3, column=1, padx=6)
        label(form, "Units purchased (auto)", 8, True, MUTED).grid(
            row=2, column=2, sticky="w", padx=6, pady=(6, 0))
        entry(form, self.pv["units"], 24, readonly=True).grid(row=3, column=2, padx=6)
        self.nav_info = label(form, "", 8, True, PRIMARY)
        self.nav_info.grid(row=3, column=3, sticky="w", padx=6)

        bf = tk.Frame(f, bg=BG)
        bf.pack(fill="x", pady=6)
        btn(bf, "Fetch NAV", self.pur_fetch_btn, PRIMARY).pack(side="left", padx=(6, 4))
        btn(bf, "+ Add purchase", self.pur_add).pack(side="left", padx=4)
        btn(bf, "Update selected", self.pur_update, PRIMARY).pack(side="left", padx=4)
        btn(bf, "Delete selected", self.pur_delete, RED).pack(side="left", padx=4)
        btn(bf, "Clear", self.pur_clear, "#6b6880").pack(side="left", padx=4)
        self.pq = tk.StringVar()
        label(bf, "   Search:", 9, True, MUTED).pack(side="left")
        entry(bf, self.pq, 22).pack(side="left", padx=4)
        wrap, self.pur_tree = make_tree(f, [
            ("txn", "Transaction ID", 105, "w"), ("plan", "Plan name", 130, "w"),
            ("fund", "Fund name", 150, "w"), ("date", "Purchase date", 95, "center"),
            ("amount", "Investment amount", 120, "e"), ("nav", "NAV", 80, "e"),
            ("units", "Units purchased", 110, "e")], height=10)
        wrap.pack(fill="both", expand=True, pady=4)
        self.pur_tree.bind("<<TreeviewSelect>>", self.pur_select)
        self.pq.trace_add("write", lambda *a: self.load_pur())

    def plan_row(self, name):
        plans = load("plans")
        m = plans[plans["plan_name"] == name]
        return m.iloc[0] if not m.empty else None

    def on_plan_pick(self, _e=None):
        p = self.plan_row(self.pv["plan"].get())
        if p is not None:
            self.pv["fund"].set(p["fund"])

    def form_nav(self):
        """Look up NAV for the form's fund/date. Returns (fund, date, nav, nav_date)."""
        fund = self.pv["fund"].get().strip()
        if not fund:
            raise ValueError("Select a fund.")
        d = parse_date(self.pv["date"].get(), "Investment date").isoformat()
        r = nav_lookup(load("nav"), fund, d)
        if r is None:
            self.nv["fund"].set(fund)          # help the user add the missing NAV
            self.nv["date"].set(d)
            self.nb.select(0)
            raise ValueError(f"No NAV record found for '{fund}' on or before {d}.\n"
                             "Add the NAV record first (form is pre-filled).")
        return fund, d, r[0], r[1]

    def show_nav(self, nav, nav_date, d):
        self.pv["nav"].set(f"{nav:.4f}")
        self.nav_info.config(text="exact-date NAV" if nav_date == d
                             else f"latest earlier NAV ({nav_date})")
        try:
            self.pv["units"].set(f"{calc_units(pos_float(self.pv['amount'].get(), 'x'), nav):.4f}")
        except ValueError:
            self.pv["units"].set("")

    def pur_fetch_btn(self):
        try:
            fund, d, nav, nd = self.form_nav()
            self.show_nav(nav, nd, d)
        except ValueError as e:
            messagebox.showerror("NAV not available", str(e))

    def pur_read(self):
        try:
            plan = self.plan_row(self.pv["plan"].get())
            if plan is None:
                raise ValueError("Select an existing SIP plan.")
            fund, d, nav, nd = self.form_nav()
            amount = pos_float(self.pv["amount"].get(), "Investment amount")
            self.show_nav(nav, nd, d)
            return {"plan_id": plan["plan_id"], "fund": fund, "date": d,
                    "amount": f"{amount:.2f}", "nav": f"{nav:.4f}",
                    "units": f"{calc_units(amount, nav):.4f}"}
        except ValueError as e:
            messagebox.showerror("Cannot save purchase", str(e))

    def pur_add(self):
        r = self.pur_read()
        if not r:
            return
        df = load("purchases")
        txn = self.pv["txn"].get().strip()
        if txn and txn in set(df["txn_id"]):
            return messagebox.showerror("Duplicate", f"Transaction ID '{txn}' already exists.")
        r["txn_id"] = txn or new_txn_id(set(df["txn_id"]))
        append("purchases", r)
        self.pur_clear()
        self.app.refresh_all()

    def pur_update(self):
        if not self.pur_sel:
            return messagebox.showwarning("Select", "Select a purchase record first.")
        r = self.pur_read()
        if r:
            df = load("purchases")
            for k, v in r.items():
                df.loc[df["txn_id"] == self.pur_sel, k] = v
            save("purchases", df)
            self.app.refresh_all()

    def pur_delete(self):
        if not self.pur_sel:
            return messagebox.showwarning("Select", "Select a purchase record first.")
        if messagebox.askyesno("Confirm", f"Delete transaction {self.pur_sel}?"):
            df = load("purchases")
            save("purchases", df[df["txn_id"] != self.pur_sel])
            self.pur_clear()
            self.app.refresh_all()

    def pur_clear(self):
        self.pur_sel = None
        for k in self.pv:
            self.pv[k].set("")
        self.nav_info.config(text="")

    def pur_select(self, _e=None):
        s = self.pur_tree.selection()
        if not s:
            return
        self.pur_sel = s[0]
        df, plans = load("purchases"), load("plans")
        r = df[df["txn_id"] == self.pur_sel].iloc[0]
        names = dict(zip(plans["plan_id"], plans["plan_name"]))
        self.pv["txn"].set(r["txn_id"])
        self.pv["plan"].set(names.get(r["plan_id"], ""))
        self.pv["fund"].set(r["fund"])
        self.pv["date"].set(r["date"])
        self.pv["amount"].set(r["amount"])
        self.pv["nav"].set(r["nav"])
        self.pv["units"].set(r["units"])
        self.nav_info.config(text="")

    def load_pur(self):
        q = self.pq.get().strip().lower()
        plans, df = load("plans"), load("purchases")
        names = dict(zip(plans["plan_id"], plans["plan_name"]))
        self.pur_tree.delete(*self.pur_tree.get_children())
        for _, r in df.sort_values(["date", "txn_id"], ascending=False).iterrows():
            pn = names.get(r["plan_id"], "(deleted)")
            if q and q not in f"{r['txn_id']} {pn} {r['fund']} {r['date']}".lower():
                continue
            self.pur_tree.insert("", "end", iid=r["txn_id"], values=(
                r["txn_id"], pn, r["fund"], r["date"], money(r["amount"]),
                r["nav"], r["units"]))

    # ------------------------------------------- unit accumulation table
    def build_accum_tab(self):
        f = tk.Frame(self.nb, bg=BG)
        self.nb.add(f, text="  Unit accumulation table  ")
        top = tk.Frame(f, bg=BG)
        top.pack(fill="x", pady=8)
        label(top, "Plan:", 9, True, MUTED).pack(side="left", padx=6)
        self.acc_var = tk.StringVar()
        self.acc_cb = combo(top, self.acc_var, [], 34)
        self.acc_cb.pack(side="left")
        self.acc_cb.bind("<<ComboboxSelected>>", lambda e: self.load_acc())
        wrap, self.acc_tree = make_tree(f, [
            ("date", "Date", 95, "center"), ("amount", "Contribution", 105, "e"),
            ("nav", "NAV", 85, "e"), ("units", "Units bought", 100, "e"),
            ("cu", "Cumulative units", 115, "e"), ("ci", "Cumulative invested", 130, "e"),
            ("val", "Value at latest NAV", 135, "e")], height=13)
        wrap.pack(fill="both", expand=True, pady=6)

    def load_acc(self):
        self.acc_tree.delete(*self.acc_tree.get_children())
        p = self.plan_row(self.acc_var.get()) if self.acc_var.get() else None
        if p is None:
            return
        nav = load("nav")
        df = num(load("purchases"), "amount", "units")
        df = df[df["plan_id"] == p["plan_id"]].sort_values("date")
        cu = ci = 0.0
        for _, r in df.iterrows():
            cu += r["units"]
            ci += r["amount"]
            now = (latest_nav(nav, r["fund"]) or 0) * cu
            self.acc_tree.insert("", "end", tags=("gain" if now >= ci else "loss",), values=(
                r["date"], money(r["amount"]), r["nav"], f"{r['units']:.4f}",
                f"{cu:.4f}", money(ci), money(now)))

    def refresh(self):
        super().refresh()
        names, funds = plan_options(), sorted(load("nav")["fund"].unique())
        self.plan_cb["values"] = names
        self.acc_cb["values"] = names
        self.fund_cb["values"] = funds
        self.nav_fund_cb["values"] = funds
        if names and self.acc_var.get() not in names:
            self.acc_var.set(names[0])
        self.load_nav()
        self.load_pur()
        self.load_acc()


# =====================================================================
# PAGE 4 - INVESTMENT GROWTH CHARTS
# =====================================================================
def _fmt_axis(ax):
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.grid(axis="y", alpha=0.25)
    ax.set_axisbelow(True)


def _no_data(ax, title):
    ax.set_title(title, fontsize=10, color=INK)
    ax.text(0.5, 0.5, "No investment records\nfor this selection", ha="center",
            va="center", transform=ax.transAxes, color=MUTED, fontsize=9)
    ax.set_xticks([])
    ax.set_yticks([])


def show_line_chart(ax, plans, purch, nav):
    """Cumulative invested amount vs current SIP value (units x NAV) over time."""
    title = "Cumulative invested vs SIP value over time"
    p = num(purch, "amount", "units")
    if p.empty:
        return _no_data(ax, title)
    first = p["date"].min()
    nv = nav[nav["fund"].isin(set(p["fund"])) & (nav["date"] >= first)]
    dates = sorted(set(p["date"]) | set(nv["date"]))
    inv, val = [], []
    for d in dates:
        sub = p[p["date"] <= d]
        inv.append(sub["amount"].sum())
        v = 0.0
        for fund, u in sub.groupby("fund")["units"].sum().items():
            r = nav_lookup(nav, fund, d)
            v += u * (r[0] if r else 0.0)
        val.append(v)
    x = pd.to_datetime(dates)
    ax.plot(x, inv, color=PRIMARY, marker="o", ms=3, lw=2, label="Cumulative invested")
    ax.plot(x, val, color=ACCENT, marker="o", ms=3, lw=2, label="Current SIP value")
    ax.set_title(title, fontsize=10, color=INK)
    ax.legend(fontsize=8, loc="upper left")
    ax.tick_params(axis="x", labelrotation=25, labelsize=8)
    ax.set_ylabel("Amount (BDT)", fontsize=8)
    _fmt_axis(ax)


def show_bar_chart(ax, plans, purch, nav):
    """Total contributions vs current market value (per plan, plus overall total)."""
    title = "Total contribution vs current market value"
    s = plan_summary(plans, purch, nav)
    if s.empty or s["invested"].sum() == 0:
        return _no_data(ax, title)
    names = [n[:16] for n in s["plan_name"]]
    inv, val = list(s["invested"]), list(s["value"])
    if len(s) > 1:                                   # aggregated view
        names.append("All plans")
        inv.append(sum(inv))
        val.append(sum(val))
    xs, w = range(len(names)), 0.38
    b1 = ax.bar([i - w / 2 for i in xs], inv, w, color=PRIMARY, label="Total contribution")
    b2 = ax.bar([i + w / 2 for i in xs], val, w, color=ACCENT, label="Current market value")
    for bars in (b1, b2):
        for b in bars:
            ax.annotate(f"{b.get_height() / 1000:,.1f}k", (b.get_x() + b.get_width() / 2,
                                                   b.get_height()), ha="center",
                        va="bottom", fontsize=7, xytext=(0, 2), textcoords="offset points")
    ax.set_xticks(list(xs))
    ax.set_xticklabels(names, fontsize=8)
    ax.set_xlim(-0.8, len(names) - 1 + 0.8)
    ax.margins(y=0.22)
    ax.set_title(title, fontsize=10, color=INK)
    ax.legend(fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=2,
              frameon=False)
    ax.set_ylabel("Amount (BDT)", fontsize=8)
    _fmt_axis(ax)


def show_pie_chart(ax, plans, purch, nav):
    """Fund allocation by current market value."""
    title = "Fund allocation by market value"
    h = holdings(purch, nav)
    alloc = h.groupby("fund")["value"].sum() if not h.empty else pd.Series(dtype=float)
    alloc = alloc[alloc > 0]
    if alloc.empty:
        return _no_data(ax, title)
    ax.pie(alloc.values, labels=list(alloc.index), autopct="%1.1f%%", startangle=90,
           colors=PIE_COLORS[:len(alloc)], textprops={"fontsize": 8},
           wedgeprops={"edgecolor": "white"})
    ax.set_title(title, fontsize=10, color=INK)


class ChartsPage(Page):
    CHART_TYPES = ("All Charts", "Line Chart", "Bar Chart", "Pie Chart")

    def __init__(self, app):
        super().__init__(app, "Investment Growth Charts")
        top = tk.Frame(self.body, bg=BG)
        top.pack(fill="x", pady=(0, 6))
        label(top, "Chart type:", 9, True, MUTED).pack(side="left")
        self.ctype = tk.StringVar(value="All Charts")
        cb1 = combo(top, self.ctype, self.CHART_TYPES, 16)
        cb1.pack(side="left", padx=(6, 22))
        label(top, "Select plan:", 9, True, MUTED).pack(side="left")
        self.plan_var = tk.StringVar(value="All plans")
        self.plan_cb = combo(top, self.plan_var, ["All plans"], 30)
        self.plan_cb.pack(side="left", padx=6)
        for cb in (cb1, self.plan_cb):
            cb.bind("<<ComboboxSelected>>", self.update_charts)
        self.fig = Figure(figsize=(9, 6), dpi=100, facecolor=BG, constrained_layout=True)
        self.canvas = FigureCanvasTkAgg(self.fig, master=self.body)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)

    def refresh(self):
        super().refresh()
        opts = ["All plans"] + plan_options()
        self.plan_cb["values"] = opts
        if self.plan_var.get() not in opts:       # plan was renamed/deleted
            self.plan_var.set("All plans")
        self.update_charts()

    def update_charts(self, _e=None):
        """Redraw from CSV data using BOTH dropdowns (independent + combined)."""
        ctype, plan = self.ctype.get(), self.plan_var.get()
        plans, purch = filter_records_by_plan(plan)
        nav = load("nav")
        self.fig.clear()
        if ctype == "All Charts":
            gs = self.fig.add_gridspec(2, 2, height_ratios=[1, 1.1])
            show_bar_chart(self.fig.add_subplot(gs[0, 0]), plans, purch, nav)
            show_pie_chart(self.fig.add_subplot(gs[0, 1]), plans, purch, nav)
            show_line_chart(self.fig.add_subplot(gs[1, :]), plans, purch, nav)
        else:
            ax = self.fig.add_subplot(111)
            {"Line Chart": show_line_chart, "Bar Chart": show_bar_chart,
             "Pie Chart": show_pie_chart}[ctype](ax, plans, purch, nav)
        self.fig.suptitle(f"{plan}  -  {ctype}", fontsize=11, color=INK, fontweight="bold")
        self.canvas.draw_idle()


# =====================================================================
# APP SHELL (navy sidebar, teal accent)
# =====================================================================
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("SIP Goal Planner - Graphite & Violet theme (V3)  |  " + os.path.abspath(__file__))
        self.geometry("1180x780")
        self.minsize(1020, 700)
        self.configure(bg=NAVY)
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("Treeview", rowheight=26, font=(FONT, 9), background=CARD,
                     fieldbackground=CARD, borderwidth=0)
        st.configure("Treeview.Heading", font=(FONT, 9, "bold"), background="#e9e5f6",
                     foreground=INK, relief="flat")
        st.map("Treeview", background=[("selected", PRIMARY)],
               foreground=[("selected", "white")])
        st.configure("Goal.Horizontal.TProgressbar", troughcolor="#e4e0f3",
                     background=PRIMARY, thickness=14, borderwidth=0)

        side = tk.Frame(self, bg=NAVY, width=215)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        label(side, "SIP PLANNER", 20, True, "white", NAVY).pack(anchor="w", padx=22, pady=(34, 0))
        label(side, "FUND & GOAL SUITE • V3 VIOLET", 7, True, "#a9a5c4", NAVY).pack(
            anchor="w", padx=22, pady=(2, 24))

        self.content = tk.Frame(self, bg=BG)
        self.content.pack(side="left", fill="both", expand=True)
        self.pages = {"Goals Dashboard": DashboardPage(self),
                      "SIP Planner": PlannerPage(self),
                      "NAV & Purchases": RecordsPage(self),
                      "Growth Charts": ChartsPage(self)}
        icons = {"Goals Dashboard": "⌂", "SIP Planner": "∑", "NAV & Purchases": "▤",
                 "Growth Charts": "▥"}
        self.nav, self.current = {}, None
        for name in self.pages:
            b = tk.Label(side, text=f"  {icons[name]}   {name}", anchor="w", bg=NAVY,
                         fg="white", font=(FONT, 10, "bold"), padx=14, pady=13,
                         cursor="hand2")
            b.pack(fill="x")
            b.bind("<Button-1>", lambda e, n=name: self.show(n))
            self.nav[name] = b
        label(side, "ADMIN WORKSPACE\nLocal CSV storage active", 7, False, "#a9a5c4",
              NAVY).pack(side="bottom", anchor="w", padx=20, pady=18)
        self.show("Goals Dashboard")

    def show(self, name):
        for n, b in self.nav.items():
            b.config(bg=PRIMARY if n == name else NAVY)
        for p in self.pages.values():
            p.pack_forget()
        self.current = name
        self.pages[name].pack(fill="both", expand=True)
        self.pages[name].refresh()

    def refresh_all(self):
        """Called after any data change; other pages refresh when opened."""
        if self.current:
            self.pages[self.current].refresh()


if __name__ == "__main__":
    ensure_files()
    App().mainloop() 