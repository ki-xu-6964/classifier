"""
Automated checks for the rule book (stage 2). Run with: python -m pytest
"""

import pytest

import rules as rb
from statement import read_statement
from tests.test_statement import SAMPLE


def rule(words, category, direction=None, lo=None, hi=None):
    return {"match_text": words, "category": category, "direction": direction,
            "min_amount": lo, "max_amount": hi}


STARTING = [rule(w, c, d) for w, c, d in rb.STARTING_RULES]


@pytest.mark.parametrize("merchant, amount, expected", [
    ("Woolworths Surry Hills", -85.40, "Groceries"),
    ("Optus", -65.00, "Mobile phone"),
    ("Medibank Private", -198.20, "Health insurance"),
    ("Medibank Private", 120.00, "Refunds"),          # money in from the health fund
    ("Uber Trip Help.Uber.Com Sydney", -23.10, "Uber"),
    ("Uber Eats Help.Uber.Com Sydney", -41.95, "Eating out"),  # more specific rule wins
    ("Bp Connect Alexandria", -72.30, "Petrol"),
    ("Realestate.Com.Au Melbourne", -49.00, "Subscriptions"),  # the trap
    ("Pet Insurance", -43.58, "Pet insurance"),
    ("Ib Transfer From", 4677.14, "Transfers"),
    ("Less Rent", 1200.00, "Rent received"),
    ("Bean Bar Surry Hills", -6.50, rb.UNSORTED),      # unknown merchant
    ("Subpar Bakery", -5.00, rb.UNSORTED),             # "BP" must not match inside a word
])
def test_starting_rules(merchant, amount, expected):
    category, _ = rb.match_category(merchant, amount, STARTING)
    assert category == expected


def test_amount_range_splits_one_merchant():
    rules = [rule("OPTUS", "Mobile phone", hi=70), rule("OPTUS", "Internet", lo=70)]
    assert rb.match_category("Optus", -45.00, rules)[0] == "Mobile phone"
    assert rb.match_category("Optus", -89.00, rules)[0] == "Internet"


def test_database_add_change_delete_are_logged(tmp_path):
    db = rb.connect(tmp_path / "test.db")
    assert len(rb.load_rules(db)) == len(rb.STARTING_RULES)
    new_id = rb.add_rule(db, rule("bean bar", "Eating out"))
    rb.update_rule(db, new_id, rule("BEAN BAR", "Groceries"))
    rb.delete_rule(db, new_id)
    actions = [entry["action"] for entry in rb.load_log(db)][:3]
    assert actions == ["deleted", "changed", "added"]


def test_unknown_category_is_refused(tmp_path):
    db = rb.connect(tmp_path / "test.db")
    with pytest.raises(ValueError, match="isn't one of your categories"):
        rb.add_rule(db, rule("NETFLIX", "Streaming"))


def test_deleting_every_rule_does_not_bring_starting_rules_back(tmp_path):
    path = tmp_path / "test.db"
    db = rb.connect(path)
    for r in rb.load_rules(db):
        rb.delete_rule(db, r["id"])
    assert rb.load_rules(rb.connect(path)) == []


def test_sample_statement_is_categorised():
    table, _ = read_statement(SAMPLE)
    table = rb.categorise(table, STARTING)
    cats = dict(zip(table["Merchant"], table["Category"]))
    assert cats["Woolworths Surry Hills"] == "Groceries"
    assert cats["Gunyama Park Aquatic Zetland"] == "Gym"
    assert cats["Transfer To Credit Card Netbank"] == "Transfers"
    assert set(table["Group"]) >= {"Food & drink", "Insurance", "Ignored"}


def test_blank_cells_from_the_screen_are_accepted(tmp_path):
    db = rb.connect(tmp_path / "test.db")
    nan = float("nan")  # what an empty cell looks like coming from the screen
    rule_id = rb.add_rule(db, {"match_text": "netflix", "category": "Subscriptions",
                               "direction": nan, "min_amount": nan, "max_amount": nan, "note": nan})
    rb.update_rule(db, rule_id, {"match_text": "NETFLIX", "category": "Subscriptions",
                                 "direction": nan, "min_amount": nan, "max_amount": nan, "note": nan})
    assert [e["action"] for e in rb.load_log(db)][0] == "added"  # no change, so nothing logged
