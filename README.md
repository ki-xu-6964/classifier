# Bank statement classifier

A tool on your own computer that reads a Bankwest CSV statement, sorts each
transaction into your categories, and learns from your approvals.

**Built so far:**
- Stage 1: reading and cleaning a statement.
- Stage 2: sorting each transaction into your categories using a rule book
  you can view, edit and delete on the **Rule book** tab.

## What's in this folder

| File | What it does |
|---|---|
| `statement.py` | Reads the CSV and cleans up merchant names |
| `rules.py` | Your category list, the rule book, and how rules are matched |
| `app.py` | The screen you look at in your browser |
| `tests/` | Automated checks that the cleaning works |
| `sample_data/fake_bankwest.csv` | A made-up statement to try before using your real one |
| `requirements.txt` | The list of add-on tools to install |
| `CLAUDE.md` | Standing instructions for Claude |

## One-time setup

You only do this once. "Terminal" is the app where you type commands
(Mac: press Cmd+Space and type Terminal. Windows: press Start and type
PowerShell).

1. **Install Python** (free) from https://www.python.org/downloads/. On
   Windows, tick "Add python.exe to PATH" on the first installer screen.
2. **Open the Terminal in this folder.** Type `cd ` (with a space), drag this
   folder onto the Terminal window, and press Enter.
3. **Make a private toolbox for this project** (called a virtual environment,
   so these tools don't mix with anything else on your computer):
   - Mac: `python3 -m venv .venv` then `source .venv/bin/activate`
   - Windows: `py -m venv .venv` then `.venv\Scripts\activate`
4. **Install the add-on tools:** `pip install -r requirements.txt`

## Every time you use it

1. Open the Terminal in this folder (step 2 above) and switch on the toolbox
   (the second command in step 3).
2. Run `streamlit run app.py`. Your browser opens a page.
3. Pick a CSV file. Try `sample_data/fake_bankwest.csv` first, then your own.
4. When finished, go back to the Terminal and press Ctrl+C to stop it.

To run the automated checks: `python -m pytest`

## Keeping your data private

The page runs only on your computer; your statement is not uploaded anywhere.
Your rules are saved in `classifier.db`, a database file that's created the
first time you run the app. It stays on your computer and never goes to GitHub.
To start the rule book again from the starting rules, quit the app and delete
that file.

Keep your real statements in a folder called `statements/` inside this folder
(or anywhere else). Real CSV files are kept out of GitHub automatically.
