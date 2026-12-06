"""
Stage 2: the category list and the rule book.

In plain English:
  - CATEGORIES is your list of categories, copied from your spreadsheet.
    Nothing else (including the AI, later) is allowed to invent a category.
  - A "rule" says: if the clean merchant name contains these words, it goes
    in this category. For example: WOOLWORTHS -> Groceries.
  - The rules live in a small database file, classifier.db, next to this
    file. It's on your computer only and is never uploaded to GitHub.
  - Every time a rule is added, changed or deleted, a line is written to a
    log, so any rule can be traced back.
"""

import re
import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent / "classifier.db"

# Shown for any transaction no rule matches. Stage 3 will send these to the AI.
UNSORTED = "Unsorted"

# (group, category, what gets matched here) - from your categories.xlsx
CATEGORIES = [
    ("Home", "Mortgage", "Your lender's repayments"),
    ("Home", "Strata", "Strata levies"),
    ("Home", "Rates", "Council rates"),
    ("Home", "Water", "e.g. Sydney Water"),
    ("Utilities", "Electricity", "Your energy retailer"),
    ("Utilities", "Gas", "Your gas retailer"),
    ("Utilities", "Internet", "Your broadband provider"),
    ("Utilities", "Mobile phone", "Optus, Amaysim"),
    ("Insurance", "Health insurance", "Medibank, CBHS"),
    ("Insurance", "Car insurance", "Your car insurer"),
    ("Insurance", "Pet insurance", "Your pet insurer"),
    ("Insurance", "Home contents", "Your contents insurer"),
    ("Transport", "Petrol", "Service stations"),
    ("Transport", "Public transport", "Opal / Transport for NSW"),
    ("Transport", "Uber", "Rides only (Uber Eats goes to Eating out)"),
    ("Food & drink", "Groceries", "Supermarkets, butchers, grocers"),
    ("Food & drink", "Eating out", "Cafés, restaurants, takeaway, Uber Eats"),
    ("Food & drink", "Smoking/booze", "Bottle shops, tobacconists"),
    ("Health & fitness", "Health", "GP, pharmacy, dentist, specialists"),
    ("Health & fitness", "Gym", "Gunyama"),
    ("Lifestyle", "Holiday", "Flights, hotels, and anything during trip dates"),
    ("Lifestyle", "Subscriptions", "Claude, plus any future ones"),
    ("Lifestyle", "Other", "Only things you've confirmed are miscellaneous"),
    ("Money in", "Rent received", 'Your "Less rent"'),
    ("Money in", "Refunds", "e.g. health fund claims, netted against the original category"),
    ("Ignored", "Transfers", "Moving money between your own accounts, credit card repayments"),
    ("System", "Needs review", "Anything unclear, sent to the research agent"),
]
CATEGORY_NAMES = [c[1] for c in CATEGORIES]
GROUP_OF = {c[1]: c[0] for c in CATEGORIES}

# Starting rules: (words to match, category, money direction or None).
# Direction "In" means the rule only applies to money coming in.
STARTING_RULES = [
    # Groceries
    ("WOOLWORTHS", "Groceries", None), ("COLES", "Groceries", None),
    ("ALDI", "Groceries", None), ("IGA", "Groceries", None),
    ("HARRIS FARM", "Groceries", None),
    # Eating out (Uber Eats is more specific than Uber, so it wins)
    ("UBER EATS", "Eating out", None), ("MENULOG", "Eating out", None),
    ("DOORDASH", "Eating out", None), ("MCDONALDS", "Eating out", None),
    # Smoking/booze
    ("DAN MURPHY", "Smoking/booze", None), ("BWS", "Smoking/booze", None),
    ("LIQUORLAND", "Smoking/booze", None), ("FIRST CHOICE LIQUOR", "Smoking/booze", None),
    # Transport
    ("UBER", "Uber", None),
    ("BP", "Petrol", None), ("AMPOL", "Petrol", None), ("SHELL", "Petrol", None),
    ("CALTEX", "Petrol", None), ("UNITED PETROLEUM", "Petrol", None),
    ("OPAL", "Public transport", None), ("TRANSPORTFORNSW", "Public transport", None),
    ("TRANSPORT FOR NSW", "Public transport", None),
    # Utilities and home
    ("OPTUS", "Mobile phone", None), ("AMAYSIM", "Mobile phone", None),
    ("SYDNEY WATER", "Water", None),
    # Insurance (a Medibank payment IN is a claim refund)
    ("MEDIBANK", "Health insurance", None), ("CBHS", "Health insurance", None),
    ("MEDIBANK", "Refunds", "In"), ("CBHS", "Refunds", "In"),
    ("PET INSURANCE", "Pet insurance", None),
    # Health and fitness
    ("CHEMIST WAREHOUSE", "Health", None), ("PRICELINE", "Health", None),
    ("PHARMACY", "Health", None), ("GUNYAMA", "Gym", None),
    # Subscriptions (realestate.com is a software subscription, not housing)
    ("ANTHROPIC", "Subscriptions", None), ("CLAUDE", "Subscriptions", None),
    ("REALESTATE", "Subscriptions", None),
    # Money in
    ("LESS RENT", "Rent received", "In"),
    # Transfers between your own accounts
    ("IB TRANSFER", "Transfers", None), ("TRANSFER TO", "Transfers", None),
    ("TRANSFER FROM", "Transfers", None),
]


# ---------------------------------------------------------------------------
# Matching (pure logic, no database - this is what the tests check)
# ---------------------------------------------------------------------------

def _specificity(rule: dict) -> tuple:
    """Higher means more specific. Used to pick a winner when rules overlap.

    Longer match words win first ("UBER EATS" beats "UBER"). On a tie, a
    rule with a direction or an amount range beats one without.
    """
    extras = sum([
        bool(rule.get("direction")),
        rule.get("min_amount") is not None,
        rule.get("max_amount") is not None,
    ])
    return (len(rule["match_text"]), extras)


def rule_applies(rule: dict, merchant: str, amount: float) -> bool:
    """Does this one rule fit this transaction?"""
    words = rule["match_text"].strip().upper()
    if not words:
        return False
    # Whole-word match, so "BP" matches "BP CONNECT" but not "BPAY" or "SUBPAR".
    if not re.search(r"(?<![A-Z0-9])" + re.escape(words) + r"(?![A-Z0-9])", merchant.upper()):
        return False
    if rule.get("direction") and rule["direction"] != ("In" if amount > 0 else "Out"):
        return False
    size = abs(amount)
    if rule.get("min_amount") is not None and size < rule["min_amount"]:
        return False
    if rule.get("max_amount") is not None and size > rule["max_amount"]:
        return False
    return True


def match_category(merchant: str, amount: float, rules: list[dict]) -> tuple[str, dict | None]:
    """Return (category, winning rule) for one transaction, or (UNSORTED, None)."""
    fits = [r for r in rules if rule_applies(r, merchant, amount)]
    if not fits:
        return UNSORTED, None
    best = max(fits, key=_specificity)
    return best["category"], best


def categorise(table, rules: list[dict]):
    """Add Category, Group and Matched rule columns to a statement table."""
    results = [match_category(m, a, rules) for m, a in zip(table["Merchant"], table["Amount"])]
    table = table.copy()
    table["Category"] = [cat for cat, _ in results]
    table["Group"] = [GROUP_OF.get(cat, "") for cat, _ in results]
    table["Matched rule"] = [rule["match_text"] if rule else "" for _, rule in results]
    return table


# ---------------------------------------------------------------------------
# Database: storing rules and the change log
# ---------------------------------------------------------------------------

RULE_FIELDS = ["match_text", "category", "direction", "min_amount", "max_amount", "note"]


def connect(path: Path | str = DB_PATH) -> sqlite3.Connection:
    """Open the database, creating it with the starting rules the first time."""
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS rules (
            id INTEGER PRIMARY KEY,
            match_text TEXT NOT NULL,      -- words to look for in the merchant name
            category TEXT NOT NULL,
            direction TEXT,                -- 'In', 'Out' or empty for either
            min_amount REAL,               -- optional amount range
            max_amount REAL,
            scope TEXT DEFAULT 'always',   -- 'always' or a single transaction (later)
            approved_by TEXT,
            approved_at TEXT,
            sources TEXT,                  -- links behind the rule (stage 4)
            note TEXT
        );
        CREATE TABLE IF NOT EXISTS rule_log (
            id INTEGER PRIMARY KEY,
            at TEXT NOT NULL,
            action TEXT NOT NULL,          -- added / changed / deleted
            rule_id INTEGER,
            details TEXT
        );
    """)
    if db.execute("SELECT COUNT(*) FROM rules").fetchone()[0] == 0 and \
       db.execute("SELECT COUNT(*) FROM rule_log").fetchone()[0] == 0:
        for words, category, direction in STARTING_RULES:
            add_rule(db, {"match_text": words, "category": category,
                          "direction": direction, "note": "starting rule"},
                     approved_by="starting list")
    return db


def load_rules(db: sqlite3.Connection) -> list[dict]:
    return [dict(row) for row in db.execute("SELECT * FROM rules ORDER BY category, match_text")]


def validate_rule(rule: dict) -> str | None:
    """Return a plain-English problem with the rule, or None if it's fine."""
    if not str(rule.get("match_text") or "").strip():
        return "Every rule needs some words to match."
    if rule.get("category") not in CATEGORY_NAMES:
        return f"'{rule.get('category')}' isn't one of your categories."
    if rule.get("direction") not in (None, "", "In", "Out"):
        return "Direction must be In, Out, or left blank."
    lo, hi = rule.get("min_amount"), rule.get("max_amount")
    if lo is not None and hi is not None and lo > hi:
        return "The smallest amount is bigger than the largest amount."
    return None


def _blank(value) -> bool:
    """True for an empty cell. (value != value is how Python spots a blank number, NaN.)"""
    return value is None or value == "" or value != value


def _clean(rule: dict) -> dict:
    """Tidy a rule from the screen: blanks become None, words become UPPER CASE."""
    out = {f: (None if _blank(rule.get(f)) else rule.get(f)) for f in RULE_FIELDS}
    out["match_text"] = str(out["match_text"] or "").strip().upper()
    for f in ("min_amount", "max_amount"):
        out[f] = None if out[f] is None else float(out[f])
    return out


def _log(db, action, rule_id, details):
    db.execute("INSERT INTO rule_log (at, action, rule_id, details) VALUES (?, ?, ?, ?)",
               (datetime.now().isoformat(timespec="seconds"), action, rule_id, details))


def _describe(rule: dict) -> str:
    text = f"{rule['match_text']} -> {rule['category']}"
    if rule.get("direction"):
        text += f" (money {rule['direction'].lower()} only)"
    if rule.get("min_amount") is not None or rule.get("max_amount") is not None:
        text += f" (amount {rule.get('min_amount') or 0} to {rule.get('max_amount') or 'any'})"
    return text


def add_rule(db, rule: dict, approved_by: str = "Lance") -> int:
    rule = _clean(rule)
    problem = validate_rule(rule)
    if problem:
        raise ValueError(problem)
    cur = db.execute(
        "INSERT INTO rules (match_text, category, direction, min_amount, max_amount, note,"
        " approved_by, approved_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (*[rule[f] for f in RULE_FIELDS], approved_by, datetime.now().isoformat(timespec="seconds")))
    _log(db, "added", cur.lastrowid, _describe(rule))
    db.commit()
    return cur.lastrowid


def update_rule(db, rule_id: int, rule: dict) -> None:
    rule = _clean(rule)
    problem = validate_rule(rule)
    if problem:
        raise ValueError(problem)
    old = dict(db.execute("SELECT * FROM rules WHERE id = ?", (rule_id,)).fetchone())
    if all(old[f] == rule[f] for f in RULE_FIELDS):
        return  # nothing changed
    db.execute("UPDATE rules SET match_text=?, category=?, direction=?, min_amount=?,"
               " max_amount=?, note=? WHERE id=?", (*[rule[f] for f in RULE_FIELDS], rule_id))
    _log(db, "changed", rule_id, f"{_describe(old)}  became  {_describe(rule)}")
    db.commit()


def delete_rule(db, rule_id: int) -> None:
    old = db.execute("SELECT * FROM rules WHERE id = ?", (rule_id,)).fetchone()
    if old is None:
        return
    db.execute("DELETE FROM rules WHERE id = ?", (rule_id,))
    _log(db, "deleted", rule_id, _describe(dict(old)))
    db.commit()


def load_log(db) -> list[dict]:
    return [dict(r) for r in db.execute("SELECT at, action, details FROM rule_log ORDER BY id DESC")]
