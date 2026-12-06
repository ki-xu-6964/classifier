"""
Small automated checks for stage 1. Run them with:
    python -m pytest
Each test feeds in an example and checks the answer is what we expect.
"""

from pathlib import Path

import pytest

from statement import clean_merchant, read_statement

SAMPLE = Path(__file__).parent.parent / "sample_data" / "fake_bankwest.csv"


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("EFTPOS PURCHASE WOOLWORTHS 1234 SURRY HILLS AU", "Woolworths Surry Hills"),
        ("VISA PURCHASE SQ *BEAN BAR SURRY HILLS AU CARD XXXX4321", "Bean Bar Surry Hills"),
        ("DEBIT CARD PURCHASE UBER *EATS HELP.UBER.COM SYDNEY AU 03/11", "Uber Eats Help.Uber.Com Sydney"),
        ("DEBIT CARD PURCHASE UBER *TRIP HELP.UBER.COM SYDNEY AU 03/11", "Uber Trip Help.Uber.Com Sydney"),
        ("DIRECT DEBIT MEDIBANK PRIVATE 004455667", "Medibank Private"),
        ("AUTHORISATION ONLY - EFTPOS PURCHASE AT BP CONNECT ALEXANDRIA 14:32", "Bp Connect Alexandria"),
        ("VISA PURCHASE ANTHROPIC CLAUDE SAN FRANCISCO USD 20.00", "Anthropic Claude San Francisco"),
        ("DIRECT CREDIT LESS RENT REF 556677", "Less Rent"),
        ("PAYPAL *SPOTIFY 4029357733", "Spotify"),
        # From a real Bankwest statement: the BSB and time must be removed
        ("IB TRANSFER FROM 303-432-1234567 5:53AM", "Ib Transfer From"),
        ("IB TRANSFER TO 302-985 1234567 11:02PM", "Ib Transfer To"),
        ("", ""),
    ],
)
def test_clean_merchant(raw, expected):
    assert clean_merchant(raw) == expected


def test_read_sample_statement():
    table, summary = read_statement(SAMPLE)
    # 12 rows in the file; two are identical and both are kept
    assert summary["transactions"] == 12
    assert summary["possible_duplicates"] == 1
    assert summary["money_in"] == 1200.00
    # Money out is negative, money in is positive
    rent = table[table["Merchant"] == "Less Rent"].iloc[0]
    assert rent["Amount"] == 1200.00 and rent["Direction"] == "In"
    groceries = table[table["Merchant"] == "Woolworths Surry Hills"].iloc[0]
    assert groceries["Amount"] == -85.40 and groceries["Direction"] == "Out"


def test_private_columns_are_dropped():
    table, _ = read_statement(SAMPLE)
    for private in ["BSB Number", "Account Number", "Balance"]:
        assert private not in table.columns


def test_wrong_file_gives_plain_message(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("Name,Age\nSam,30\n")
    with pytest.raises(ValueError, match="doesn't look like a Bankwest"):
        read_statement(bad)
