# DMI Automation Tool — User Manual

## Overview

This tool automates repetitive form-filling tasks in DMI INT using data from a Google Sheet. It opens a real Chrome browser, you log in once via Okta, then it handles the rest.

Three tasks are available, picked from a menu after you launch the tool:

| Task | What it does | Sheet tab |
|------|-------------|-----------|
| Profile Creation | Creates new entity profiles | Creation - INT |
| Name Change | Updates entity names + adds Formerly Known As | Name Change - INT |
| Relationship Bulk Update | Bulk-assigns Branch/Main Entity relationships | Relationship Bulk Update |

**Quickest way to run it:** double-click `run_dmi_tool.bat` in the `DJ_Automation_Projects` folder. It sets up everything automatically and shows you a menu to pick a task — see [Quick Start](#quick-start) below.

---

## Quick Start

### Prerequisites

- Windows with Google Chrome installed
- Python 3.11 or higher, with "Add Python to PATH" checked during install
- Access to DMI INT (you can log in manually)
- The Google Sheet shared with the service account (ask your team lead for access)
- `djscraping-6a46e9cc1624.json` present in the `DMI_Agent` folder (ask your team lead if it's missing)

### Every time you want to run the tool

1. Double-click **`run_dmi_tool.bat`** in the `DJ_Automation_Projects` folder.
   - First run only: it creates a virtual environment and installs dependencies automatically — this can take a minute or two.
   - It then shows a menu:
     ```
     ============================================================
       DMI Automation Tool
     ============================================================
       1. Profile Creation  (Sheet: Creation - INT)
       2. Name Change  (Sheet: Name Change - INT)
       3. Relationship Bulk Update  (Sheet: Relationship Bulk Update)
       Q. Quit
     ============================================================
     Select a task:
     ```
2. Type `1`, `2`, or `3` and press Enter for the task you need.
3. A Chrome window opens — log in via Okta when prompted (see below).
4. When the task finishes, you're returned to the menu — pick another task or type `Q` to quit.

Prefer the terminal? You can still run each script directly — see [Advanced: Running Scripts Manually](#advanced-running-scripts-manually).

---

## Setup (one-time, manual/advanced only)

If you're using `run_dmi_tool.bat`, you can skip this — it does all of this for you automatically. This section is only needed if you want to set things up by hand (see [Advanced](#advanced-running-scripts-manually)).

### Step 1: Clone or download the project

Place the `DJ_Automation_Projects` folder on your machine (e.g. your Desktop).

### Step 2: Open a terminal in the DMI_Agent folder

```
cd C:\Users\<YourUsername>\Desktop\DJ_Automation_Projects\DMI_Agent
```

### Step 3: Create a virtual environment (first time only)

```
python -m venv .venv
```

### Step 4: Activate the virtual environment

```
.venv\Scripts\activate
```

You should see `(.venv)` at the start of your terminal prompt. This means you're in the virtual environment.

### Step 5: Install dependencies

```
pip install -r requirements.txt
```

### Step 6: Verify the service account file

Make sure `djscraping-6a46e9cc1624.json` exists in the `DMI_Agent` folder. This file lets the script read from the Google Sheet. If you don't have it, ask your team lead.

---

## Advanced: Running Scripts Manually

Every time you want to run the tool this way:

### 1. Open terminal and activate the environment

```
cd C:\Users\<YourUsername>\Desktop\DJ_Automation_Projects\DMI_Agent
.venv\Scripts\activate
```

### 2. Run the task you need directly

```
python profile_creation.py
```
or
```
python name_change.py
```
or
```
python relationship_bulk_update.py
```

Or run `python run.py` to get the same menu as `run_dmi_tool.bat`.

### 3. Log in via Okta

A Chrome window opens and navigates to DMI. The terminal will say:

```
============================================================
  MANUAL LOGIN REQUIRED
  Please log in through Okta/SSO in the browser window.
  The script will continue once login is detected.
============================================================
```

Complete the Okta login (including MFA if prompted). The script detects when you're logged in and proceeds automatically.

### 4. Let it run

The script processes rows from the Google Sheet one by one. Progress is printed in the terminal. Don't click or type in the Chrome window while it's working.

### 5. When it's done

The terminal prints `All rows processed`. Chrome stays open so you can review. Press `Ctrl+C` to exit.

---

## Google Sheet Setup

- The first row must contain the correct column headers (the script matches by header name)
- Column order doesn't matter — extra columns are ignored
- The sheet must be shared with the service account email — **Editor** access (Profile Creation writes the generated PEID back to column C; Viewer access isn't enough)
- The script reads all rows at startup — changes made to the sheet during a run won't be picked up

### Using your own spreadsheet instead of the shared one

By default everyone points at the same spreadsheet (set in `config.toml`). If you want to run against your own copy — for testing, or a separate team — do this:

1. **Create your sheet.** Easiest way: open the existing spreadsheet → **File → Make a copy**, so the tab names and column headers already match. (If you build one from scratch instead, the tabs must be named exactly `Creation - INT`, `Name Change - INT`, and `Relationship Bulk Update`, with the same column headers as documented below for each task.)

2. **Find the service account's email.** Open `djscraping-*.json` in the `DMI_Agent` folder and copy the value of `"client_email"` — it looks like `something@some-project.iam.gserviceaccount.com`.

3. **Share your sheet with that email**, with **Editor** access.

4. **Update `config.toml`** — open it and change `spreadsheet_id` under `[google]` to your sheet's ID. The ID is the long string in your sheet's URL, between `/d/` and `/edit`:
   ```
   https://docs.google.com/spreadsheets/d/PASTE_THIS_PART_HERE/edit
   ```

5. Save `config.toml` and run the tool as usual — it now reads from and writes to your sheet instead of the shared one.

Note: `config.toml` is shared by all three scripts, so this switches *all* tasks (Profile Creation, Name Change, Relationship Bulk Update) to your sheet at once, not just one of them.

---

## Profile Creation

**Sheet tab:** `Creation - INT`

**Required columns:** Country File, Reason for Update, Primary Name, Suffix, OSN Chinese -Simplified, OSN Chinese - Traditional, Spelling Variation 1, Spelling Variation 1 Suffix, Spelling Variation 2, Spelling Variation 2 Suffix, Direct Owner PEID, Percentage

**What it does per row:**
1. Opens a new tab → navigates to entity creation page
2. Selects country and reason for update
3. Adds 4 extra name rows
4. Fills primary name + suffix, OSN simplified/traditional, spelling variations
5. Adds the direct owner PEID and ownership percentage
6. Leaves the tab open for review (does not submit)

---

## Name Change

**Sheet tab:** `Name Change - INT`

**Required columns:** PEID, New Primary Name, Suffix, OSN Chinese -Simplified, OSN Chinese - Traditional, Spelling Variation 1, Spelling Variation 1 Suffix, Spelling Variation 2, Spelling Variation 2 Suffix, Formerly Known As, FKA Suffix, FKA OSN Chinese -Simplified, FKA OSN Chinese - Traditional, FKA Spelling Variation 1, FKA Spelling Variation 1 Suffix, FKA Spelling Variation 2, FKA Spelling Variation 2 Suffix

**What it does per row:**
1. Searches for the entity by PEID
2. Clicks edit
3. Selects "Proactive Research" as reason
4. Edits the existing name rows in place (primary, OSNs, spelling variations)
5. Adds a new "Formerly Known As" root name row with the old name + 4 child rows (OSN simp, OSN trad, SV1, SV2)
6. Leaves the tab open for review

---

## Relationship Bulk Update

**Sheet tab:** `Relationship Bulk Update`

**Required columns:** SAN_PEID, SAN_CompanyName, Branch_PEID, Branch_PrimaryName, Relationship

The `Relationship` column should be either `Associate` or `Ex-associate`.

**What it does per SAN bank:**
1. Groups all rows by SAN_PEID
2. Opens the Manage Relationship page with all branch PEIDs in the URL
3. Adds the SAN bank via the search bar and marks it as primary (star icon)
4. Selects all normal branches → sets relationship to Branch / Main Entity
5. If any rows are marked Ex-associate, selects those separately and ticks "Is Ex?"
6. Clicks "Apply Relationships"

---

## Troubleshooting

**Script fails to find an element**
The page might not have loaded fully. Check your internet connection. You can re-run the script — already-opened tabs won't be affected.

**Chrome doesn't open**
Make sure Chrome is installed at the default location. Make sure no other automation is using Chrome at the same time.

**"Could not find service account file" error**
The `djscraping-6a46e9cc1624.json` file is missing from the `DMI_Agent` folder. Get it from your team lead.

**`run_dmi_tool.bat` closes immediately or shows a Python error**
Python isn't installed or isn't on PATH. Install Python 3.11+ from python.org and check "Add Python to PATH" during setup, then try again.

**Okta login keeps appearing**
The script uses a fresh Chrome session every time — no saved cookies. You'll need to log in once per run.

**Script gets stuck (no progress for 60+ seconds)**
Press `Ctrl+C` to stop, close Chrome, and re-run.

**Wrong data in DMI**
The script fills exactly what's in the Google Sheet. Double-check your sheet for typos or extra spaces before running.

---

## Tips

- Test with 2–3 rows first before running a large batch
- Don't interact with the Chrome window while the script is running
- Keep the terminal visible to monitor progress
- If you need to browse the web during a run, use a different browser (Edge, Firefox)
- All scripts target DMI INT (test environment) — validate results before pointing at production
- Rows that fail are logged and skipped; the script continues to the next row

---

## FAQ

**Can I stop mid-run?**
Yes — `Ctrl+C`. Rows already processed won't be undone.

**Does the script write back to the Google Sheet?**
Name Change and Relationship Bulk Update only read. Profile Creation writes the generated PEID (or "Pending Review" if submission needs a manual look) back to column C — this is why it needs Editor access, not just Viewer.

**How do I track which rows are done?**
Watch the terminal output — it prints the row number for each one. Add your own "done" column in the sheet for manual tracking.

**How long per entity?**
Roughly 15–30 seconds depending on page load and form complexity.

**Can multiple people use it at the same time?**
Yes. Each person runs it on their own machine with their own Okta login.
