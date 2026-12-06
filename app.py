"""
The screen. Run it with:
    streamlit run app.py

It opens a page in your web browser. That page runs on your own computer:
the statement you pick is read here and is not uploaded anywhere.
"""

import streamlit as st

from statement import read_statement

st.set_page_config(page_title="Bank statement classifier", layout="wide")
st.title("Bank statement classifier")
st.caption("Stage 1: read and clean a Bankwest statement")

uploaded = st.file_uploader("Choose your Bankwest CSV export", type=["csv"])

if uploaded is None:
    st.info("Pick a CSV file above to see your transactions as a tidy table.")
    st.stop()

try:
    table, summary = read_statement(uploaded)
except Exception as error:  # show a plain message instead of a crash
    st.error(f"Couldn't read that file. {error}")
    st.stop()

# Headline numbers
c1, c2, c3, c4 = st.columns(4)
c1.metric("Transactions", summary["transactions"])
c2.metric("Period", f"{summary['first_date']} to {summary['last_date']}")
c3.metric("Money in", f"${summary['money_in']:,.2f}")
c4.metric("Money out", f"${summary['money_out']:,.2f}")

if summary["possible_duplicates"]:
    st.info(
        f"{summary['possible_duplicates']} transaction(s) look identical to another one "
        "(same date, description and amount). They're kept, because that's usually "
        "a real repeat purchase. Check them if it looks wrong."
    )
if summary["unreadable_rows"]:
    st.warning(f"Skipped {summary['unreadable_rows']} row(s) with no readable date.")

show_original = st.checkbox("Show the bank's original description next to the clean name")
columns = ["Date", "Merchant", "Amount", "Direction", "Type"]
if show_original:
    columns.append("Description")

st.dataframe(
    table[columns],
    use_container_width=True,
    hide_index=True,
    column_config={"Amount": st.column_config.NumberColumn(format="$%.2f")},
)
