"""
The screen. Run it with:
    streamlit run app.py

It opens a page in your web browser. That page runs on your own computer:
the statement you pick is read here and is not uploaded anywhere.
"""

import pandas as pd
import streamlit as st

import rules as rb
from statement import read_statement

st.set_page_config(page_title="Bank statement classifier", layout="wide")
st.title("Bank statement classifier")

db = rb.connect()
statement_tab, rules_tab, categories_tab = st.tabs(["Statement", "Rule book", "Categories"])


# ---------------------------------------------------------------------------
# Statement: read the CSV and sort each transaction using the rule book
# ---------------------------------------------------------------------------
with statement_tab:
    uploaded = st.file_uploader("Choose your Bankwest CSV export", type=["csv"])

    if uploaded is None:
        st.info("Pick a CSV file above to see your transactions sorted into categories.")
    else:
        try:
            table, summary = read_statement(uploaded)
        except Exception as error:  # show a plain message instead of a crash
            st.error(f"Couldn't read that file. {error}")
            st.stop()

        table = rb.categorise(table, rb.load_rules(db))
        sorted_count = int((table["Category"] != rb.UNSORTED).sum())

        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Transactions", summary["transactions"])
        c2.metric("Sorted by rules", f"{sorted_count} ({sorted_count / max(len(table), 1):.0%})")
        c3.metric("Period", f"{summary['first_date']} to {summary['last_date']}")
        c4.metric("Money in", f"${summary['money_in']:,.2f}")
        c5.metric("Money out", f"${summary['money_out']:,.2f}")

        if summary["possible_duplicates"]:
            st.info(
                f"{summary['possible_duplicates']} transaction(s) look identical to another one "
                "(same date, description and amount). They're kept, because that's usually "
                "a real repeat purchase. Check them if it looks wrong."
            )
        if summary["unreadable_rows"]:
            st.warning(f"Skipped {summary['unreadable_rows']} row(s) with no readable date.")

        only_unsorted = st.checkbox("Show only unsorted transactions")
        show_original = st.checkbox("Show the bank's original description")
        columns = ["Date", "Merchant", "Amount", "Category", "Group", "Matched rule"]
        if show_original:
            columns.append("Description")
        shown = table[table["Category"] == rb.UNSORTED] if only_unsorted else table
        st.dataframe(
            shown[columns], width="stretch", hide_index=True,
            column_config={"Amount": st.column_config.NumberColumn(format="$%.2f")},
        )

        st.subheader("Spend by category")
        spend = table[(table["Amount"] < 0) & (table["Group"] != "Ignored")]
        by_cat = (spend.assign(Spent=-spend["Amount"])
                  .groupby(["Group", "Category"], as_index=False)["Spent"].sum()
                  .sort_values("Spent", ascending=False))
        st.dataframe(by_cat, hide_index=True,
                     column_config={"Spent": st.column_config.NumberColumn(format="$%.2f")})


# ---------------------------------------------------------------------------
# Rule book: view, add, edit and delete rules
# ---------------------------------------------------------------------------
with rules_tab:
    st.write(
        "Each rule says: if the merchant name contains these words, it goes in this "
        "category. When two rules fit, the longer one wins (UBER EATS beats UBER). "
        "Edit a cell to change a rule, use the empty bottom row to add one, and tick "
        "a row's box and press the bin icon to delete it. Then press **Save changes**."
    )
    current = pd.DataFrame(rb.load_rules(db))
    edit_cols = ["id", "match_text", "category", "direction", "min_amount", "max_amount", "note"]
    edited = st.data_editor(
        current[edit_cols], num_rows="dynamic", width="stretch", hide_index=True,
        # A fresh key after each save clears the editor's memory of old edits.
        key=f"rules_editor_{st.session_state.get('saves', 0)}",
        column_config={
            "id": None,  # hidden, used to track which rule is which
            "match_text": st.column_config.TextColumn("Words to match", required=True),
            "category": st.column_config.SelectboxColumn(
                "Category", options=rb.CATEGORY_NAMES, required=True),
            "direction": st.column_config.SelectboxColumn(
                "Only money", options=["In", "Out"], help="Leave blank for either"),
            "min_amount": st.column_config.NumberColumn("From $", min_value=0),
            "max_amount": st.column_config.NumberColumn("To $", min_value=0),
            "note": st.column_config.TextColumn("Note"),
        },
    )

    if st.button("Save changes", type="primary"):
        problems = []
        kept_ids = set()
        for row in edited.to_dict("records"):
            rule_id = row.get("id")
            try:
                if rule_id is None or pd.isna(rule_id):
                    if str(row.get("match_text") or "").strip():
                        rb.add_rule(db, row)
                else:
                    kept_ids.add(int(rule_id))
                    rb.update_rule(db, int(rule_id), row)
            except ValueError as problem:
                problems.append(f"{row.get('match_text') or '(blank)'}: {problem}")
        for rule_id in set(current["id"]) - kept_ids:
            rb.delete_rule(db, int(rule_id))
        if problems:
            st.error("Some rules weren't saved:\n\n" + "\n\n".join(problems))
        else:
            st.session_state["saves"] = st.session_state.get("saves", 0) + 1
            st.session_state["just_saved"] = True
            st.rerun()
    if st.session_state.pop("just_saved", False):
        st.success("Saved. The Statement tab now uses your updated rules.")

    with st.expander("Change log (every rule added, changed or deleted)"):
        st.dataframe(pd.DataFrame(rb.load_log(db)), hide_index=True, width="stretch")


# ---------------------------------------------------------------------------
# Categories: read-only list (only you add categories, by asking Claude)
# ---------------------------------------------------------------------------
with categories_tab:
    st.dataframe(
        pd.DataFrame(rb.CATEGORIES, columns=["Group", "Category", "What gets matched here"]),
        hide_index=True, width="stretch",
    )
