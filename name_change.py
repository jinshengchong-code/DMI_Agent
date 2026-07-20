import sys
import io
import os
import time
import socket
import tomllib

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
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(SCRIPT_DIR, "config.toml"), "rb") as f:
    config = tomllib.load(f)

SERVICE_ACCOUNT_FILE = config["google"]["service_account_file"]
SPREADSHEET_ID       = config["google"]["spreadsheet_id"]
SCOPES               = config["google"]["scopes"]
SHEET_NAME           = config["sheets"]["name_change"]
SEARCH_URL           = config["app"]["search_url"]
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
    try:
        current_url = driver.current_url.lower()
        page_source = driver.page_source.lower()
        if "okta" in current_url or "login" in current_url:
            return False
        if "sign in" in page_source and "okta" in page_source:
            return False
        return True
    except Exception:
        return False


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


def human_type_value(driver, element, value):
    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
    time.sleep(0.5)
    ActionChains(driver).move_to_element(element).click().perform()
    time.sleep(0.8)
    element.send_keys(Keys.CONTROL + "a")
    element.send_keys(Keys.DELETE)
    time.sleep(0.3)
    for char in value:
        element.send_keys(char)
        time.sleep(0.08)
    time.sleep(0.5)


# ── STEP FUNCTIONS ────────────────────────────────────────────────────────────

def step1_search_entity(driver, peid: str):
    print(f"  [STEP 1] Searching for entity PEID: {peid}")
    driver.get(SEARCH_URL)
    time.sleep(3)

    try:
        search_box = WebDriverWait(driver, 15).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, "input.dmi-search-query.form-control"))
        )
        search_box.click()
        search_box.clear()
        search_box.send_keys(peid)
        time.sleep(0.5)
        search_box.send_keys(Keys.RETURN)
        print(f"  [STEP 1] Search submitted for PEID: {peid}")
        time.sleep(3)
        return True
    except Exception as e:
        print(f"  [ERROR] Could not search: {e}")
        return False


def step2_click_edit(driver):
    print("  [STEP 2] Clicking edit (pencil) icon...")
    try:
        edit_btn = WebDriverWait(driver, 15).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, "i.dmi-icon.dmi-icon-pencil-large"))
        )
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", edit_btn)
        time.sleep(0.5)
        js_click(driver, edit_btn)
        print("  [STEP 2] Edit button clicked.")
        time.sleep(3)
        return True
    except Exception as e:
        print(f"  [ERROR] Could not click edit: {e}")
        return False


def step3_select_reason(driver):
    print("  [STEP 3] Selecting Reason for Update: Proactive Research")
    try:
        dropdown_el = wait_and_find(driver, By.ID, "reason-for-update")
        select = Select(dropdown_el)
        select.select_by_visible_text("Proactive Research")
        print("  [STEP 3] Reason selected.")
        time.sleep(1)
        return True
    except Exception as e:
        print(f"  [WARN] Could not select reason: {e}")
        return False


def step4_edit_existing_names(driver, new_primary, new_suffix,
                              new_osn_simp, new_osn_trad,
                              new_sv1, new_sv1_suffix,
                              new_sv2, new_sv2_suffix,
                              fka_name, fka_suffix):
    print("  [STEP 4] Editing existing name rows...")
    time.sleep(2)

    rows = driver.find_elements(
        By.CSS_SELECTOR,
        "tbody.dvControlRootNames tr.dvControl:not(.hidden)"
    )
    print(f"  [STEP 4] Found {len(rows)} visible name rows.")

    # ROW 1: Primary Name
    if len(rows) >= 1 and new_primary.strip():
        row1 = rows[0]
        try:
            name_input = row1.find_element(By.CSS_SELECTOR, "input[aria-label='Name']")
            human_type_value(driver, name_input, new_primary)
            print(f"  [STEP 4] Row 1 Name → {new_primary}")
        except Exception as e:
            print(f"  [WARN] Row 1 Name: {e}")
        if new_suffix.strip():
            try:
                suf_input = row1.find_element(By.CSS_SELECTOR, "input[aria-label='Suffix'].suffix.form-control.tt-input")
                human_type_value(driver, suf_input, new_suffix)
                print(f"  [STEP 4] Row 1 Suffix → {new_suffix}")
            except Exception as e:
                print(f"  [WARN] Row 1 Suffix: {e}")

    # ROW 2: OSN Chinese Simplified (1.1)
    if len(rows) >= 2 and new_osn_simp.strip():
        row2 = rows[1]
        try:
            lang = row2.find_element(By.CSS_SELECTOR, "select.language.form-control")
            Select(lang).select_by_value("zhcn")
            time.sleep(0.3)
        except Exception as e:
            print(f"  [WARN] Row 2 Language: {e}")
        try:
            name_input = row2.find_element(By.CSS_SELECTOR, "input[aria-label='Name']")
            human_type_value(driver, name_input, new_osn_simp)
            print(f"  [STEP 4] Row 2 Name (OSN Simp) → {new_osn_simp}")
        except Exception as e:
            print(f"  [WARN] Row 2 Name: {e}")

    # ROW 3: OSN Chinese Traditional (1.2)
    if len(rows) >= 3 and new_osn_trad.strip():
        row3 = rows[2]
        try:
            lang = row3.find_element(By.CSS_SELECTOR, "select.language.form-control")
            Select(lang).select_by_value("zhtw")
            time.sleep(0.3)
        except Exception as e:
            print(f"  [WARN] Row 3 Language: {e}")
        try:
            name_input = row3.find_element(By.CSS_SELECTOR, "input[aria-label='Name']")
            human_type_value(driver, name_input, new_osn_trad)
            print(f"  [STEP 4] Row 3 Name (OSN Trad) → {new_osn_trad}")
        except Exception as e:
            print(f"  [WARN] Row 3 Name: {e}")

    # ROW 4: OSN Chinese Simplified duplicate (1.3)
    if len(rows) >= 4 and new_osn_simp.strip():
        row4 = rows[3]
        try:
            lang = row4.find_element(By.CSS_SELECTOR, "select.language.form-control")
            Select(lang).select_by_value("zhcn")
            time.sleep(0.3)
        except Exception as e:
            print(f"  [WARN] Row 4 Language: {e}")
        try:
            name_input = row4.find_element(By.CSS_SELECTOR, "input[aria-label='Name']")
            human_type_value(driver, name_input, new_osn_simp)
            print(f"  [STEP 4] Row 4 Name (OSN Simp duplicate) → {new_osn_simp}")
        except Exception as e:
            print(f"  [WARN] Row 4 Name: {e}")

    # ROW 5: Spelling Variation 1 (1.4)
    if len(rows) >= 5 and new_sv1.strip():
        row5 = rows[4]
        try:
            name_input = row5.find_element(By.CSS_SELECTOR, "input[aria-label='Name']")
            human_type_value(driver, name_input, new_sv1)
            print(f"  [STEP 4] Row 5 Name (SV1) → {new_sv1}")
        except Exception as e:
            print(f"  [WARN] Row 5 Name: {e}")
        if new_sv1_suffix.strip():
            try:
                suf_input = row5.find_element(By.CSS_SELECTOR, "input[aria-label='Suffix'].suffix.form-control.tt-input")
                human_type_value(driver, suf_input, new_sv1_suffix)
                print(f"  [STEP 4] Row 5 Suffix → {new_sv1_suffix}")
            except Exception as e:
                print(f"  [WARN] Row 5 Suffix: {e}")

    # ROW 6: Spelling Variation 2 (1.5)
    if len(rows) >= 6 and new_sv2.strip():
        row6 = rows[5]
        try:
            name_input = row6.find_element(By.CSS_SELECTOR, "input[aria-label='Name']")
            human_type_value(driver, name_input, new_sv2)
            print(f"  [STEP 4] Row 6 Name (SV2) → {new_sv2}")
        except Exception as e:
            print(f"  [WARN] Row 6 Name: {e}")
        if new_sv2_suffix.strip():
            try:
                suf_input = row6.find_element(By.CSS_SELECTOR, "input[aria-label='Suffix'].suffix.form-control.tt-input")
                human_type_value(driver, suf_input, new_sv2_suffix)
                print(f"  [STEP 4] Row 6 Suffix → {new_sv2_suffix}")
            except Exception as e:
                print(f"  [WARN] Row 6 Suffix: {e}")

    # ROW 7: Also Known As → change to Formerly Known As and fill
    if fka_name.strip() and len(rows) >= 7:
        row7 = rows[6]
        try:
            name_type_select = row7.find_element(By.CSS_SELECTOR, "select.nameType.form-control")
            Select(name_type_select).select_by_value("FormerlyKnownAs")
            print("  [STEP 4] Row 7 Name Type → FormerlyKnownAs")
            time.sleep(0.5)
        except Exception as e:
            print(f"  [WARN] Row 7 Name Type: {e}")
        try:
            name_input = row7.find_element(By.CSS_SELECTOR, "input[aria-label='Name']")
            human_type_value(driver, name_input, fka_name)
            print(f"  [STEP 4] Row 7 Name (FKA) → {fka_name}")
        except Exception as e:
            print(f"  [WARN] Row 7 FKA Name: {e}")
        if fka_suffix.strip():
            try:
                suf_input = row7.find_element(By.CSS_SELECTOR, "input[aria-label='Suffix'].suffix.form-control.tt-input")
                human_type_value(driver, suf_input, fka_suffix)
                print(f"  [STEP 4] Row 7 Suffix (FKA) → {fka_suffix}")
            except Exception as e:
                print(f"  [WARN] Row 7 FKA Suffix: {e}")

    print("  [STEP 4] Existing name rows updated.")
    time.sleep(1)


# ── MAIN ──────────────────────────────────────────────────────────────────────

def process_row(driver, row: dict, index: int):
    peid           = row.get("PEID", "").strip()
    new_primary    = row.get("New Primary Name", "").strip()
    new_suffix     = row.get("Suffix", "").strip()
    new_osn_simp   = row.get("OSN Chinese -Simplified", "").strip()
    new_osn_trad   = row.get("OSN Chinese - Traditional", "").strip()
    new_sv1        = row.get("Spelling Variation 1", "").strip()
    new_sv1_suffix = row.get("Spelling Variation 1 Suffix", "").strip()
    new_sv2        = row.get("Spelling Variation 2", "").strip()
    new_sv2_suffix = row.get("Spelling Variation 2 Suffix", "").strip()
    fka_name       = row.get("Formerly Known As", "").strip()
    fka_suffix     = row.get("FKA Suffix", "").strip()

    if not peid:
        print(f"[SKIP] Row {index}: No PEID — skipping.")
        return

    print(f"\n{'='*60}")
    print(f"  ROW {index} — PEID: {peid} | New Primary: {new_primary}")
    print(f"{'='*60}")

    try:
        driver.execute_script("window.open('');")
        driver.switch_to.window(driver.window_handles[-1])

        if not step1_search_entity(driver, peid):
            return

        if not step2_click_edit(driver):
            return

        if len(driver.window_handles) > 2:
            driver.switch_to.window(driver.window_handles[-1])
            time.sleep(2)

        step3_select_reason(driver)

        step4_edit_existing_names(
            driver, new_primary, new_suffix,
            new_osn_simp, new_osn_trad,
            new_sv1, new_sv1_suffix,
            new_sv2, new_sv2_suffix,
            fka_name, fka_suffix
        )

        print(f"  [DONE] Row {index} completed. Tab left open for review.")

    except Exception as e:
        print(f"  [ERROR] Row {index} failed: {e}")


def main():
    print("[INFO] Fetching sheet rows...")
    rows = get_sheet_rows()
    if not rows:
        print("[WARN] No rows found — check sheet name and data.")
        return
    print(f"[INFO] {len(rows)} rows loaded. First row keys: {list(rows[0].keys())}")

    print("[INFO] Launching Chrome...")
    driver = create_driver()
    print("[INFO] Chrome launched.")

    driver.set_page_load_timeout(30)
    driver.implicitly_wait(10)

    try:
        print(f"[INFO] Navigating to {SEARCH_URL}...")
        try:
            driver.get(SEARCH_URL)
            print("[INFO] Page loaded.")
        except Exception as e:
            print(f"[WARN] Page load timed out or failed: {e}")

        time.sleep(3)

        if not is_logged_in(driver):
            print("[INFO] Not logged in — waiting for manual login...")
            wait_for_manual_login(driver)
        else:
            print("[INFO] Already logged in — proceeding.")

        for i, row in enumerate(rows, start=2):
            if not is_logged_in(driver):
                print("[INFO] Session expired. Please log in again.")
                wait_for_manual_login(driver)

            process_row(driver, row, i)

            print("  [INFO] Pausing 3s before next row...")
            time.sleep(3)

        print("\n[INFO] All rows processed. Press Ctrl+C to exit.")
        while True:
            time.sleep(5)

    except KeyboardInterrupt:
        print("\n[INFO] Exiting.")
    finally:
        driver.quit()


if __name__ == "__main__":
    main()