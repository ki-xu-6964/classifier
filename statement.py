"""
Stage 1: read a Bankwest CSV export and clean it up.

In plain English, this file does two jobs:
  1. read_statement()  - opens the bank's CSV file and turns each row into
                         date, description, amount, and money in or out.
  2. clean_merchant()  - turns a messy bank description such as
                         "EFTPOS PURCHASE SQ *BEAN BAR 1234 SURRY HILLS AU 03/11"
                         into a readable merchant name: "Bean Bar Surry Hills".

Account numbers, BSBs and balances are dropped here, on purpose, so nothing
later in the app (like the AI in stage 3) can ever see them.

You can also try it without the screen:
    python statement.py path/to/your-statement.csv
"""

import re
import sys

import pandas as pd


# ---------------------------------------------------------------------------
# Part 1: name cleaning
# ---------------------------------------------------------------------------

# Words banks put at the START of a description to say what kind of payment
# it was. They tell us nothing about the merchant, so we strip them off.
# Longer phrases come first so "VISA DEBIT PURCHASE" is removed whole
# before "VISA" alone gets a chance.
PAYMENT_PREFIXES = [
    "AUTHORISATION ONLY -",
    "AUTHORISATION ONLY",
    "VISA DEBIT PURCHASE",
    "VISA PURCHASE",
    "VISA DEBIT",
    "DEBIT CARD PURCHASE",
    "EFTPOS PURCHASE AT",
    "EFTPOS PURCHASE",
    "EFTPOS",
    "POS PURCHASE",
    "PURCHASE AT",
    "PURCHASE",
    "RECURRING PAYMENT",
    "DIRECT DEBIT",
    "DIRECT CREDIT",
    "BPAY BILL PAYMENT",
    "BPAY PAYMENT",
    "BPAY",
    "BILL PAYMENT",
    "OSKO PAYMENT",
    "VISA",
    "POS",
]

# Payment companies (Square, PayPal, etc.) that put their own short code in
# front of the real shop name, e.g. "SQ *BEAN BAR" really means "BEAN BAR".
PROCESSOR_PREFIXES = [
    r"SQ \*", r"SQ\*",          # Square
    r"PAYPAL \*", r"PAYPAL\*",  # PayPal
    r"SP \*", r"SP\*",          # Shopify
    r"ZLR\*", r"ZLR \*",        # Zeller
    r"TST\* ?",                 # Toast
    r"LS ",                     # Lightspeed
    r"SMP\*",                   # Square Market Place
    r"IZ \*", r"IZ\*",          # iZettle / Zettle
    r"PP\*",                    # PayPal (short)
    r"DNH\*",                   # GoDaddy-style billing
    r"GOOGLE \*",               # Google Play / Workspace
]

# Patterns for bits of junk found anywhere in the description.
JUNK_PATTERNS = [
    r"\bCARD\s*(NO\.?|NUMBER)?\s*[X\*\d]{2,}\d*",     # "CARD 1234", "CARD XXXX1234"
    r"\b[X\*]{2,}\d{2,}\b",                          # "XXXX1234", "****1234"
    r"\bVALUE DATE:?\s*\S+",                         # "VALUE DATE: 03/11/2026"
    r"\b(REF|REFERENCE|RECEIPT|RCPT)\b[:#\s]*\S*",   # reference numbers
    r"\b\d{1,2}/\d{1,2}(/\d{2,4})?\b",               # dates like 03/11 or 03/11/2026
    r"\b\d{4}-\d{2}-\d{2}\b",                        # dates like 2026-11-03
    r"\b\d{1,2}\s?(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*(\s?\d{2,4})?\b",
    r"\b\d{1,2}:\d{2}(:\d{2})?\s?(AM|PM)?\b",       # times like 14:32 or 5:53AM
    r"\b\d{3}-?\d{3}\b-?",                          # BSBs like 303-432 (private!)
    r"\b(AUD|USD|EUR|GBP|NZD|JPY|SGD|THB|IDR|CAD)\s?\d+[\.,]?\d*\b",  # "USD 12.50"
    r"\b\d+\.\d{2}\b",                               # stray amounts like 12.50
    r"\b\d{4,}\b",                                   # long numbers (terminal IDs, store numbers)
    r"\b(AU|AUS|AUSTRALIA)\s*$",                     # country code at the end
]


def clean_merchant(description: str) -> str:
    """Turn a raw bank description into a short, readable merchant name.

    Example:
        "EFTPOS PURCHASE SQ *BEAN BAR 1234 SURRY HILLS AU 03/11"
        -> "Bean Bar Surry Hills"
    """
    if not isinstance(description, str):
        return ""

    text = description.upper().strip()

    # 1. Strip payment-type words from the start. Repeat, because banks
    #    sometimes stack them ("AUTHORISATION ONLY - EFTPOS PURCHASE AT ...").
    changed = True
    while changed:
        changed = False
        for prefix in PAYMENT_PREFIXES:
            if text.startswith(prefix + " ") or text == prefix:
                text = text[len(prefix):].lstrip(" -:")
                changed = True

    # 2. Strip a payment company's code from the start ("SQ *", "PAYPAL *").
    for pattern in PROCESSOR_PREFIXES:
        text = re.sub(r"^" + pattern, "", text).strip()
    # Any leftover "*" is just a separator ("UBER *EATS" -> "UBER EATS").
    text = text.replace("*", " ")

    # 3. Remove card numbers, dates, times, reference numbers and the like.
    #    Run twice so that removing one bit can expose another at the end
    #    (e.g. "... SYDNEY AU 03/11" -> "... SYDNEY AU" -> "... SYDNEY").
    for _ in range(2):
        for pattern in JUNK_PATTERNS:
            text = re.sub(pattern, " ", text)
        text = re.sub(r"\s+", " ", text).strip(" -*#:,")

    # 4. Tidy capitalisation so it reads like a name: "BEAN BAR" -> "Bean Bar".
    return text.title()


# ---------------------------------------------------------------------------
# Part 2: reading the CSV
# ---------------------------------------------------------------------------

# Bankwest's export uses these column names. We also accept a few common
# alternatives, in case the layout changes or you load a different bank later.
DATE_COLUMNS = ["Transaction Date", "Date"]
DESCRIPTION_COLUMNS = ["Narration", "Description", "Details", "Transaction Details"]
DEBIT_COLUMNS = ["Debit", "Withdrawals", "Money Out"]
CREDIT_COLUMNS = ["Credit", "Deposits", "Money In"]
AMOUNT_COLUMNS = ["Amount"]
TYPE_COLUMNS = ["Transaction Type", "Type"]


def _find_column(df: pd.DataFrame, options: list[str]) -> str | None:
    """Return the first column in the file that matches one of the names."""
    lookup = {c.strip().lower(): c for c in df.columns}
    for name in options:
        if name.lower() in lookup:
            return lookup[name.lower()]
    return None


def _to_number(series: pd.Series) -> pd.Series:
    """Turn text like "$1,234.50" or "" into numbers (blank becomes 0)."""
    cleaned = series.astype(str).str.replace(r"[\$,\s]", "", regex=True)
    return pd.to_numeric(cleaned, errors="coerce").fillna(0.0)


def read_statement(file) -> tuple[pd.DataFrame, dict]:
    """Read a Bankwest CSV export and return (tidy table, summary info).

    `file` can be a file path or an uploaded file from the screen.

    The tidy table has these columns:
        Date, Merchant, Amount, Direction ("In" or "Out"), Type, Description
    Amount is negative for money out and positive for money in.
    """
    raw = pd.read_csv(file, dtype=str, encoding="utf-8-sig", skip_blank_lines=True)
    raw.columns = [c.strip() for c in raw.columns]

    date_col = _find_column(raw, DATE_COLUMNS)
    desc_col = _find_column(raw, DESCRIPTION_COLUMNS)
    debit_col = _find_column(raw, DEBIT_COLUMNS)
    credit_col = _find_column(raw, CREDIT_COLUMNS)
    amount_col = _find_column(raw, AMOUNT_COLUMNS)
    type_col = _find_column(raw, TYPE_COLUMNS)

    if not date_col or not desc_col or not (amount_col or (debit_col or credit_col)):
        raise ValueError(
            "This file doesn't look like a Bankwest transaction export. "
            f"I found these columns: {', '.join(raw.columns)}. "
            "I need a date column, a description (Narration) column, and "
            "either Debit/Credit columns or an Amount column."
        )

    # Work out the amount: money out is negative, money in is positive.
    if debit_col or credit_col:
        debit = _to_number(raw[debit_col]).abs() if debit_col else 0.0
        credit = _to_number(raw[credit_col]).abs() if credit_col else 0.0
        amount = credit - debit
    else:
        amount = _to_number(raw[amount_col])

    # Australian dates are day first (03/11/2026 is 3 November).
    dates = pd.to_datetime(raw[date_col].str.strip(), dayfirst=True, errors="coerce")

    tidy = pd.DataFrame({
        "Date": dates.dt.date,
        "Merchant": raw[desc_col].map(clean_merchant),
        "Amount": amount.round(2),
        "Direction": ["In" if a > 0 else "Out" for a in amount],
        "Type": raw[type_col].fillna("").str.strip() if type_col else "",
        "Description": raw[desc_col].fillna("").str.strip(),
    })
    # Note: BSB, account number and balance columns are deliberately NOT kept.

    # Drop rows that aren't real transactions (blank lines, missing dates).
    bad_rows = int(tidy["Date"].isna().sum())
    tidy = tidy.dropna(subset=["Date"])

    # Count look-alike rows (same date, description and amount). Inside one
    # file these are usually real, e.g. two identical coffees on the same day,
    # so we KEEP them and just point them out. Skipping duplicates caused by
    # overlapping statements comes later, once transactions are saved.
    duplicates = int(tidy.duplicated(subset=["Date", "Description", "Amount"]).sum())

    tidy = tidy.sort_values("Date").reset_index(drop=True)

    summary = {
        "transactions": len(tidy),
        "first_date": tidy["Date"].min() if len(tidy) else None,
        "last_date": tidy["Date"].max() if len(tidy) else None,
        "money_in": round(float(tidy.loc[tidy["Amount"] > 0, "Amount"].sum()), 2),
        "money_out": round(float(-tidy.loc[tidy["Amount"] < 0, "Amount"].sum()), 2),
        "possible_duplicates": duplicates,
        "unreadable_rows": bad_rows,
    }
    return tidy, summary


if __name__ == "__main__":
    # Quick check from the command line: python statement.py my-statement.csv
    if len(sys.argv) != 2:
        print("Usage: python statement.py path/to/statement.csv")
        sys.exit(1)
    table, info = read_statement(sys.argv[1])
    pd.set_option("display.width", 200)
    pd.set_option("display.max_rows", 500)
    print(table[["Date", "Merchant", "Amount", "Direction"]].to_string(index=False))
    print()
    for key, value in info.items():
        print(f"{key.replace('_', ' ').capitalize()}: {value}")
