import sys
import io
import os
import time
import socket

# Force IPv4 — corporate network blocks IPv6 to Google APIs
orig_getaddrinfo = socket.getaddrinfo
def getaddrinfo_ipv4_only(host, port, family=0, type=0, proto=0, flags=0):
    return orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)
socket.getaddrinfo = getaddrinfo_ipv4_only

if sys.platform.startswith("win"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8")

from selenium import webdriver
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.support.ui import WebDriverWait, Select
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.by import By
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys
from google.oauth2 import service_account
from googleapiclient.discovery import build

# ── CONFIG ────────────────────────────────────────────────────────────────────
import tomllib
import os

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(SCRIPT_DIR, "config.toml"), "rb") as f:
    config = tomllib.load(f)

SERVICE_ACCOUNT_FILE = config["google"]["service_account_file"]
SPREADSHEET_ID       = config["google"]["spreadsheet_id"]
SCOPES               = config["google"]["scopes"]
SHEET_NAME           = config["sheets"]["relationship_bulk_update"]
MANAGE_REL_BASE_URL  = config["app"]["manage_rel_base_url"]
# ─────────────────────────────────────────────────────────────────────────────


# ── GOOGLE SHEETS ─────────────────────────────────────────────────────────────

def get_sheet_rows() -> list[dict]:
    creds = service_account.Credentials.from_service_account_file(
        SERVICE_ACCOUNT_FILE, scopes=SCOPES
    )
    service = build("sheets", "v4", credentials=creds)
    result = service.spreadsheets().values().get(
        spreadsheetId=SPREADSHEET_ID,
        range=SHEET_NAME
    ).execute()

    values = result.get("values", [])
    if not values:
        print("[WARN] Sheet is empty.")
        return []

    headers = values[0]
    rows = []
    for row in values[1:]:
        padded = row + [""] * (len(headers) - len(row))
        rows.append(dict(zip(headers, padded)))

    print(f"[INFO] Loaded {len(rows)} row(s) from sheet.")
    return rows


# ── SELENIUM HELPERS ──────────────────────────────────────────────────────────

def is_logged_in(driver) -> bool:
    current_url = driver.current_url.lower()
    page_source = driver.page_source.lower()
    if "okta" in current_url or "login" in current_url:
        return False
    if "sign in" in page_source and "okta" in page_source:
        return False
    return True


def create_driver():
    options = ChromeOptions()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    return webdriver.Chrome(options=options)


def wait_for_manual_login(driver):
    print("\n" + "=" * 60)
    print("  MANUAL LOGIN REQUIRED")
    print("=" * 60)
    print("  Please log in through Okta/SSO in the browser window.")
    print("  The script will continue once login is detected.")
    print("=" * 60 + "\n")
    while not is_logged_in(driver):
        time.sleep(2)
    print("[INFO] Login detected! Waiting for page to fully load...")
    time.sleep(5)


def wait_and_find(driver, by, selector, timeout=15):
    return WebDriverWait(driver, timeout).until(
        EC.presence_of_element_located((by, selector))
    )


def js_click(driver, element):
    driver.execute_script("arguments[0].click();", element)


# ── GROUP ROWS BY SAN_PEID ────────────────────────────────────────────────────

def group_by_san(rows: list[dict]) -> dict:
    """Group rows by SAN_PEID. Returns dict: san_peid -> list of row dicts."""
    groups = {}
    for row in rows:
        san_peid = row.get("SAN_PEID", "").strip()
        if not san_peid:
            continue
        if san_peid not in groups:
            groups[san_peid] = []
        groups[san_peid].append(row)
    return groups


# ── STEP FUNCTIONS ────────────────────────────────────────────────────────────

def step1_navigate_manage_relationship(driver, branch_peids: list[str]):
    """Navigate directly to the manage relationship page with all branch PEIDs."""
    peid_str = ",".join(branch_peids)
    url = MANAGE_REL_BASE_URL + peid_str
    print(f"  [STEP 1] Navigating to Manage Relationship page...")
    print(f"           URL: {url[:100]}{'...' if len(url) > 100 else ''}")
    driver.get(url)
    time.sleep(5)


def step2_add_san_peid(driver, san_peid: str):
    """Enter SAN_PEID in the search bar and click '+' to add it."""
    print(f"  [STEP 2] Adding SAN_PEID: {san_peid}")
    try:
        peid_input = wait_and_find(
            driver, By.CSS_SELECTOR,
            "input.form-control.dmi-entityIds"
        )
        peid_input.clear()
        peid_input.send_keys(san_peid)
        time.sleep(1)

        # Click the "+" button
        plus_btn = wait_and_find(
            driver, By.CSS_SELECTOR,
            "i.dmi-icon-plus"
        )
        js_click(driver, plus_btn)
        print(f"  [STEP 2] Clicked '+'. Waiting for SAN entity to load...")
        time.sleep(5)
        return True
    except Exception as e:
        print(f"  [ERROR] Could not add SAN_PEID: {e}")
        return False


def step3_star_san_peid(driver, san_peid: str):
    """Click the star icon on the SAN_PEID row to mark it as primary entity."""
    print(f"  [STEP 3] Starring SAN_PEID {san_peid} as primary entity...")
    try:
        # Row uses entityid attribute, star is inside <a class="setPrimary">
        star_link = WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((
                By.XPATH,
                f"//tr[@entityid='{san_peid}']//a[contains(@class, 'setPrimary')]"
            ))
        )
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", star_link)
        time.sleep(0.5)
        js_click(driver, star_link)
        print(f"  [STEP 3] Star clicked — SAN_PEID marked as primary.")
        time.sleep(3)
        return True
    except Exception as e:
        print(f"  [ERROR] Could not star SAN_PEID: {e}")
        return False


def step4_select_branch_checkboxes(driver, branch_peids: list[str]):
    """Select checkboxes for specific branch PEIDs."""
    print(f"  [STEP 4] Selecting {len(branch_peids)} branch checkbox(es)...")

    # First uncheck "select all" in case it's checked
    try:
        select_all = driver.find_element(By.ID, "chkSelectAll")
        if select_all.is_selected():
            js_click(driver, select_all)
            time.sleep(0.5)
    except Exception:
        pass

    selected_count = 0
    for peid in branch_peids:
        try:
            checkbox = driver.find_element(
                By.XPATH,
                f"//tr[@entityid='{peid}']//input[@type='checkbox' and contains(@class, 'cbkSelect')]"
            )
            if not checkbox.is_selected():
                js_click(driver, checkbox)
                time.sleep(0.3)
            selected_count += 1
        except Exception as e:
            print(f"  [WARN] Could not select checkbox for PEID {peid}: {e}")

    print(f"  [STEP 4] Selected {selected_count}/{len(branch_peids)} checkboxes.")
    time.sleep(1)
    return selected_count > 0


def step4_select_all_branches(driver, san_peid: str):
    """Select all checkboxes using the 'select all' header checkbox,
    then uncheck the SAN_PEID row."""
    print(f"  [STEP 4] Selecting all branch checkboxes (excluding SAN)...")
    try:
        select_all = wait_and_find(driver, By.ID, "chkSelectAll")
        if not select_all.is_selected():
            js_click(driver, select_all)
            time.sleep(1)

        # Uncheck the SAN_PEID row if it got selected
        try:
            san_checkbox = driver.find_element(
                By.XPATH,
                f"//tr[@entityid='{san_peid}']//input[@type='checkbox' and contains(@class, 'cbkSelect')]"
            )
            if san_checkbox.is_selected():
                js_click(driver, san_checkbox)
                time.sleep(0.3)
        except Exception:
            pass  # SAN row might not have a checkbox

        print(f"  [STEP 4] All branches selected (SAN excluded).")
        time.sleep(1)
        return True
    except Exception as e:
        print(f"  [ERROR] Could not select all: {e}")
        return False


def step5_uncheck_all(driver):
    """Uncheck all checkboxes to reset selection between passes."""
    try:
        select_all = driver.find_element(By.ID, "chkSelectAll")
        if select_all.is_selected():
            js_click(driver, select_all)
            time.sleep(0.5)
        # Also uncheck any individually checked ones
        checked = driver.find_elements(
            By.CSS_SELECTOR, "input.cbkSelect:checked"
        )
        for cb in checked:
            js_click(driver, cb)
            time.sleep(0.2)
    except Exception:
        pass
    time.sleep(0.5)


def step6_open_relationship_helper(driver):
    """Click the RELATIONSHIP HELPER button."""
    print("  [STEP 6] Opening Relationship Helper...")
    try:
        helper_btn = wait_and_find(
            driver, By.CSS_SELECTOR,
            "button.btn.btn-default.dmi-relationship-helper"
        )
        js_click(driver, helper_btn)
        print("  [STEP 6] Relationship Helper opened.")
        time.sleep(2)
        return True
    except Exception as e:
        print(f"  [ERROR] Could not open Relationship Helper: {e}")
        return False


def step7_set_relationship(driver, is_ex: bool = False):
    """In the Relationship Helper dialog:
    - Set right-side Relationship to 'Branch' (value=53)
    - Set right-side Reverse Relationship to 'Main Entity' (value=54)
    - Optionally tick 'Is Ex?' checkbox
    - Click 'Apply Changes'
    """
    print(f"  [STEP 7] Setting relationship: Branch / Main Entity | Is Ex: {is_ex}")

    # Select Branch (value=53) in right-side Relationship dropdown
    try:
        rel_select = wait_and_find(
            driver, By.CSS_SELECTOR,
            "select.ddlModalRelationshipE2.form-control"
        )
        Select(rel_select).select_by_value("53")
        print("  [STEP 7] Relationship = Branch")
        time.sleep(0.5)
    except Exception as e:
        print(f"  [ERROR] Could not set Relationship: {e}")
        return False

    # Select Main Entity (value=54) in right-side Reverse Relationship dropdown
    try:
        rev_select = wait_and_find(
            driver, By.CSS_SELECTOR,
            "select.ddlModalReverseRelationshipE2.form-control"
        )
        Select(rev_select).select_by_value("54")
        print("  [STEP 7] Reverse Relationship = Main Entity")
        time.sleep(0.5)
    except Exception as e:
        print(f"  [ERROR] Could not set Reverse Relationship: {e}")
        return False

    # Tick "Is Ex?" if needed
    if is_ex:
        try:
            ex_checkbox = wait_and_find(
                driver, By.ID, "inputModalExE2"
            )
            if not ex_checkbox.is_selected():
                js_click(driver, ex_checkbox)
                print("  [STEP 7] 'Is Ex?' checked.")
                time.sleep(0.3)
        except Exception as e:
            print(f"  [WARN] Could not tick Is Ex: {e}")

    # Click "Apply Changes"
    try:
        apply_btn = wait_and_find(
            driver, By.XPATH,
            "//button[contains(@class, 'btn-primary') and contains(text(), 'Apply Changes')]"
        )
        js_click(driver, apply_btn)
        print("  [STEP 7] 'Apply Changes' clicked. Dialog should close.")
        time.sleep(3)
        return True
    except Exception as e:
        print(f"  [ERROR] Could not click Apply Changes: {e}")
        return False


def step8_apply_relationships(driver):
    """Click the final 'Apply Relationships' button."""
    print("  [STEP 8] Clicking 'Apply Relationships'...")
    try:
        apply_rel_btn = wait_and_find(
            driver, By.CSS_SELECTOR,
            "button.btn.btn-primary.btn-sm.dmi-applyrelationships"
        )
        js_click(driver, apply_rel_btn)
        print("  [STEP 8] 'Apply Relationships' clicked.")
        time.sleep(5)
        return True
    except Exception as e:
        print(f"  [ERROR] Could not click Apply Relationships: {e}")
        return False


# ── MAIN WORKFLOW ─────────────────────────────────────────────────────────────

def process_san_group(driver, san_peid: str, branches: list[dict]):
    """Process all branches for a single SAN bank."""
    # Separate branches into normal (Associate) and ex (Ex-associate)
    normal_peids = []
    ex_peids = []

    for branch in branches:
        branch_peid = branch.get("Branch_PEID", "").strip()
        relationship = branch.get("Relationship", "").strip()
        if not branch_peid:
            continue
        if relationship.lower() == "ex-associate":
            ex_peids.append(branch_peid)
        else:
            normal_peids.append(branch_peid)

    all_branch_peids = normal_peids + ex_peids
    if not all_branch_peids:
        print(f"[SKIP] SAN {san_peid}: No branch PEIDs found.")
        return

    san_company = branches[0].get("SAN_CompanyName", "Unknown")
    print(f"\n{'='*60}")
    print(f"  SAN: {san_peid} ({san_company})")
    print(f"  Branches: {len(normal_peids)} normal + {len(ex_peids)} ex-associate")
    print(f"{'='*60}")

    try:
        # Open new tab
        driver.execute_script("window.open('');")
        driver.switch_to.window(driver.window_handles[-1])

        # Step 1: Navigate to manage relationship page with all branch PEIDs
        step1_navigate_manage_relationship(driver, all_branch_peids)

        # Step 2: Add SAN_PEID via search
        if not step2_add_san_peid(driver, san_peid):
            return

        # Step 3: Star SAN_PEID as primary entity
        if not step3_star_san_peid(driver, san_peid):
            return

        # ── PASS 1: Normal branches (Associate → Branch / Main Entity) ──
        if normal_peids:
            print(f"\n  --- PASS 1: {len(normal_peids)} normal branch(es) ---")
            step5_uncheck_all(driver)
            # Select all, then uncheck ex-associates (faster than ticking one by one)
            select_all = driver.find_element(By.ID, "chkSelectAll")
            if not select_all.is_selected():
                js_click(driver, select_all)
                time.sleep(1)
            # Uncheck the SAN row (it shouldn't be selected but just in case)
            try:
                san_cb = driver.find_element(
                    By.XPATH,
                    f"//tr[@entityid='{san_peid}']//input[@type='checkbox' and contains(@class, 'cbkSelect')]"
                )
                if san_cb.is_selected():
                    js_click(driver, san_cb)
                    time.sleep(0.3)
            except Exception:
                pass
            # Uncheck ex-associate rows
            for ex_peid in ex_peids:
                try:
                    cb = driver.find_element(
                        By.XPATH,
                        f"//tr[@entityid='{ex_peid}']//input[@type='checkbox' and contains(@class, 'cbkSelect')]"
                    )
                    if cb.is_selected():
                        js_click(driver, cb)
                        time.sleep(0.3)
                except Exception as e:
                    print(f"  [WARN] Could not uncheck ex PEID {ex_peid}: {e}")
            time.sleep(0.5)
            if step6_open_relationship_helper(driver):
                step7_set_relationship(driver, is_ex=False)

        # ── PASS 2: Ex-associate branches (with Is Ex? ticked) ──
        if ex_peids:
            print(f"\n  --- PASS 2: {len(ex_peids)} ex-associate branch(es) ---")
            step5_uncheck_all(driver)
            if step4_select_branch_checkboxes(driver, ex_peids):
                if step6_open_relationship_helper(driver):
                    step7_set_relationship(driver, is_ex=True)

        # Step 8: Apply Relationships
        step8_apply_relationships(driver)

        print(f"  [DONE] SAN {san_peid} completed. Tab left open.")

    except Exception as e:
        print(f"  [ERROR] SAN {san_peid} failed: {e}")


def main():
    print("[INFO] Fetching sheet rows...")
    rows = get_sheet_rows()
    if not rows:
        print("[WARN] No rows found — check sheet name and data.")
        return

    # Group by SAN_PEID
    groups = group_by_san(rows)
    print(f"[INFO] Found {len(groups)} SAN bank group(s) to process.")

    for san, branches in groups.items():
        print(f"  - SAN {san}: {len(branches)} branch(es)")

    print("\n[INFO] Launching Chrome...")
    driver = create_driver()
    print("[INFO] Chrome launched.")

    try:
        # Initial login check
        driver.get("https://dmi.int.dowjones.com")
        time.sleep(5)

        if not is_logged_in(driver):
            print("[INFO] Not logged in — waiting for manual login...")
            wait_for_manual_login(driver)
        else:
            print("[INFO] Already logged in — proceeding.")

        # Process each SAN group
        for san_peid, branches in groups.items():
            if not is_logged_in(driver):
                print("[INFO] Session expired. Please log in again.")
                wait_for_manual_login(driver)

            process_san_group(driver, san_peid, branches)

            print("  [INFO] Pausing 3s before next SAN group...")
            time.sleep(3)

        print("\n[INFO] All SAN groups processed. Press Ctrl+C to exit.")
        while True:
            time.sleep(5)

    except KeyboardInterrupt:
        print("\n[INFO] Exiting.")
    finally:
        driver.quit()


if __name__ == "__main__":
    main()
