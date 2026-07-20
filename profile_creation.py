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
SERVICE_ACCOUNT_FILE = os.path.join(SCRIPT_DIR, config["google"]["service_account_file"])
SPREADSHEET_ID       = config["google"]["spreadsheet_id"]
SHEET_NAME = config["sheets"]["creation"]
SCOPES               = config["google"]["scopes"]
CHROME_PROFILE_DIR   = config["chrome"]["profile_dir"]
CHROME_PROFILE_NAME  = config["chrome"]["profile_name"]
CREATE_URL           = config["app"]["create_url"]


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


def react_set_value(driver, element, value):
    driver.execute_script("""
        var nativeInputValueSetter = Object.getOwnPropertyDescriptor(
            window.HTMLInputElement.prototype, 'value'
        ).set;
        nativeInputValueSetter.call(arguments[0], arguments[1]);
        arguments[0].dispatchEvent(new Event('input', { bubbles: true }));
        arguments[0].dispatchEvent(new Event('change', { bubbles: true }));
    """, element, value)


# ── STEP FUNCTIONS ────────────────────────────────────────────────────────────

def step1_navigate(driver):
    print(f"  [STEP 1] Navigating to {CREATE_URL}")
    driver.get(CREATE_URL)
    time.sleep(3)


def step2_select_country(driver, country: str):
    if not country.strip():
        print("  [STEP 2] No Country File value — skipping.")
        return

    print(f"  [STEP 2] Selecting Country File: {country}")
    try:
        options = driver.execute_script("""
            var sel = document.getElementById('countryFile');
            var result = [];
            for (var i = 0; i < sel.options.length; i++) {
                result.push([sel.options[i].value, sel.options[i].text]);
            }
            return result;
        """)

        option_value = None
        for value, text in options:
            if text.strip().lower() == country.strip().lower():
                option_value = value
                break

        if not option_value:
            print(f"  [WARN] Country '{country}' not found in dropdown.")
            return

        driver.execute_script("""
            var sel = document.getElementById('countryFile');
            sel.value = arguments[0];
            sel.dispatchEvent(new Event('change', {bubbles: true}));
        """, option_value)

        print(f"  [STEP 2] Country selected: {country} (value={option_value})")
        time.sleep(1)
    except Exception as e:
        print(f"  [WARN] Could not select country '{country}': {e}")


def step3_select_reason(driver, reason: str):
    if not reason.strip():
        print("  [STEP 3] No Reason for Update — skipping.")
        return

    print(f"  [STEP 3] Selecting Reason for Update: {reason}")
    dropdown_el = wait_and_find(driver, By.ID, "reason-for-update")
    select = Select(dropdown_el)
    try:
        select.select_by_visible_text(reason.strip())
        print(f"  [STEP 3] Reason for Update selected: {reason}")
    except Exception as e:
        print(f"  [WARN] Could not select '{reason}': {e}")
    time.sleep(1)


def step4_select_status(driver, status: str):
    if not status.strip():
        print("  [STEP 4] No Status value — skipping.")
        return

    print(f"  [STEP 4] Selecting Status: {status}")
    try:
        select = wait_and_find(driver, By.ID, "status")
        Select(select).select_by_visible_text(status.strip())
        print(f"  [STEP 4] Status set to: {status}")
        time.sleep(0.5)
    except Exception as e:
        print(f"  [WARN] Status: {e}")


def step5_click_add_multiple(driver):
    print("  [STEP 5] Clicking 'Add multiple' button...")
    try:
        add_multiple_btn = wait_and_find(
            driver, By.CSS_SELECTOR,
            "button[aria-label='Add multiple']"
        )
        js_click(driver, add_multiple_btn)
        print("  [STEP 5] 'Add multiple' dropdown opened.")
        time.sleep(1)
    except Exception as e:
        print(f"  [WARN] Could not click 'Add multiple' button: {e}")


def step6_select_4(driver):
    print("  [STEP 6] Selecting '4' from dropdown...")
    try:
        option_4 = wait_and_find(
            driver, By.XPATH,
            "//li[@role='menuitem' and @data-add='4']/a"
        )
        js_click(driver, option_4)
        print("  [STEP 6] Selected '4'.")
        time.sleep(2)
    except Exception as e:
        print(f"  [WARN] Could not select '4': {e}")


def step7_fill_names(driver, primary_name, suffix, osn_simplified,
                     osn_traditional, sv1, sv1_suffix, sv2, sv2_suffix):
    print("  [STEP 7] Filling name rows...")
    time.sleep(2)

    rows = driver.find_elements(
        By.CSS_SELECTOR,
        "tbody.dvControlRootNames tr.dvControl:not(.hidden)"
    )
    print(f"  [STEP 7] Found {len(rows)} visible name rows.")

    try:
        driver.execute_script(
            "var sels = document.querySelectorAll('select.nametype.form-control.prepopulated');"
            "sels[1].value = 'OSN';"
            "sels[1].dispatchEvent(new Event('change', {bubbles: true}));"
            "sels[2].value = 'OSN';"
            "sels[2].dispatchEvent(new Event('change', {bubbles: true}));"
        )
        print("  [STEP 7] Set rows 2 and 3 Name Type to OSN.")
        time.sleep(1)
    except Exception as e:
        print(f"  [WARN] Name Type OSN: {e}")

    try:
        driver.execute_script(
            "var langs = document.querySelectorAll('select.language.form-control');"
            "langs[0].value = 'zhcn';"
            "langs[0].dispatchEvent(new Event('change', {bubbles: true}));"
            "langs[1].value = 'zhtw';"
            "langs[1].dispatchEvent(new Event('change', {bubbles: true}));"
        )
        print("  [STEP 7] Set languages: Chinese Simplified + Traditional.")
        time.sleep(2)
    except Exception as e:
        print(f"  [WARN] Language: {e}")

    rows = driver.find_elements(
        By.CSS_SELECTOR,
        "tbody.dvControlRootNames tr.dvControl:not(.hidden)"
    )

    if len(rows) >= 1:
        row1 = rows[0]
        try:
            name = row1.find_element(By.CSS_SELECTOR, "input[aria-label='Name'].name.form-control")
            if primary_name.strip():
                human_type_value(driver, name, primary_name)
                print(f"  [STEP 7] Row 1 Name: {primary_name}")
        except Exception as e:
            print(f"  [WARN] Row 1 Name: {e}")
        try:
            suf = row1.find_element(By.CSS_SELECTOR, "input[aria-label='Suffix'].suffix.form-control.tt-input")
            if suffix.strip():
                human_type_value(driver, suf, suffix)
                print(f"  [STEP 7] Row 1 Suffix: {suffix}")
        except Exception as e:
            print(f"  [WARN] Row 1 Suffix: {e}")

    if len(rows) >= 2:
        row2 = rows[1]
        try:
            name = row2.find_element(By.CSS_SELECTOR, "input[aria-label='Name'].name.form-control.dmi-lang-zhcn")
            if osn_simplified.strip():
                human_type_value(driver, name, osn_simplified)
                print(f"  [STEP 7] Row 2 Name: {osn_simplified}")
        except Exception as e:
            print(f"  [WARN] Row 2 Name: {e}")

    if len(rows) >= 3:
        row3 = rows[2]
        try:
            name = row3.find_element(By.CSS_SELECTOR, "input[aria-label='Name'].name.form-control.dmi-lang-zhtw")
            if osn_traditional.strip():
                human_type_value(driver, name, osn_traditional)
                print(f"  [STEP 7] Row 3 Name: {osn_traditional}")
        except Exception as e:
            print(f"  [WARN] Row 3 Name: {e}")

    if len(rows) >= 4:
        row4 = rows[3]
        try:
            name = row4.find_element(By.CSS_SELECTOR, "input[aria-label='Name'].name.form-control")
            if sv1.strip():
                human_type_value(driver, name, sv1)
                print(f"  [STEP 7] Row 4 Name: {sv1}")
        except Exception as e:
            print(f"  [WARN] Row 4 Name: {e}")
        try:
            suf = row4.find_element(By.CSS_SELECTOR, "input[aria-label='Suffix'].suffix.form-control.tt-input")
            if sv1_suffix.strip():
                human_type_value(driver, suf, sv1_suffix)
                print(f"  [STEP 7] Row 4 Suffix: {sv1_suffix}")
        except Exception as e:
            print(f"  [WARN] Row 4 Suffix: {e}")

    if len(rows) >= 5:
        row5 = rows[4]
        try:
            name = row5.find_element(By.CSS_SELECTOR, "input[aria-label='Name'].name.form-control")
            if sv2.strip():
                human_type_value(driver, name, sv2)
                print(f"  [STEP 7] Row 5 Name: {sv2}")
        except Exception as e:
            print(f"  [WARN] Row 5 Name: {e}")
        try:
            suf = row5.find_element(By.CSS_SELECTOR, "input[aria-label='Suffix'].suffix.form-control.tt-input")
            if sv2_suffix.strip():
                human_type_value(driver, suf, sv2_suffix)
                print(f"  [STEP 7] Row 5 Suffix: {sv2_suffix}")
        except Exception as e:
            print(f"  [WARN] Row 5 Suffix: {e}")

    print("  [STEP 7] All name rows filled.")
    time.sleep(1)


def step8_add_owner(driver, peid: str, direct_pct: str):
    if not peid.strip():
        print("  [STEP 8] No Direct Owner PEID — skipping.")
        return

    peid_list = [p.strip() for p in peid.split(",") if p.strip()]
    pct_list = [p.strip() for p in direct_pct.split(",")] if direct_pct.strip() else []

    while len(pct_list) < len(peid_list):
        pct_list.append("")

    print(f"  [STEP 8] Adding {len(peid_list)} owner(s): {peid_list} with %: {pct_list}")

    for idx, (single_peid, single_pct) in enumerate(zip(peid_list, pct_list)):
        print(f"  [STEP 8] Processing owner {idx + 1}/{len(peid_list)} — PEID: {single_peid}, %: {single_pct}")

        if idx == 0:
            try:
                target_peid_input = wait_and_find(
                    driver, By.XPATH,
                    "//input[@name='peid' and contains(@id, 'peid--')]"
                )
            except Exception:
                print("  [WARN] Could not find default PEID input.")
                continue
        else:
            try:
                add_owner_btn = wait_and_find(
                    driver, By.XPATH,
                    "//button[@aria-label='Add new Owner' and @title='Add new Owner']"
                )
                js_click(driver, add_owner_btn)
                print(f"  [STEP 8] Clicked Add new Owner for owner {idx + 1}.")
                time.sleep(10)
            except Exception as e:
                print(f"  [WARN] Could not click Add new Owner: {e}")
                continue

            try:
                peid_inputs = driver.find_elements(
                    By.XPATH,
                    "//input[@name='peid' and contains(@id, 'peid--')]"
                )
                if not peid_inputs:
                    print("  [WARN] No new owner PEID input found.")
                    continue
                target_peid_input = peid_inputs[-1]
            except Exception as e:
                print(f"  [WARN] Could not find PEID input: {e}")
                continue

            print("  [STEP 8] Waiting 5s for new row to fully render...")
            time.sleep(5)

        human_type_value(driver, target_peid_input, single_peid)
        print(f"  [STEP 8] Typed PEID: {single_peid}")

        try:
            existing_peid = driver.find_elements(
                By.XPATH,
                "//input[@name='peid' and not(contains(@id, 'peid--')) and @style]"
            )
            if existing_peid:
                js_click(driver, existing_peid[0])
                print("  [STEP 8] Clicked existing PEID box.")
            else:
                driver.find_element(By.TAG_NAME, "h1").click()
                print("  [STEP 8] No existing PEID box — clicked page heading as fallback.")
        except Exception as e:
            print(f"  [WARN] Could not trigger blur: {e}")

        try:
            WebDriverWait(driver, 30).until(
                lambda d: "orange" in (target_peid_input.get_attribute("style") or "")
            )
            print(f"  [STEP 8] Owner {idx + 1} PEID recognised (orange).")
        except Exception:
            print(f"  [WARN] Owner {idx + 1} PEID did not turn orange within 30s — proceeding anyway.")

        time.sleep(3)

        if single_pct.strip():
            try:
                direct_inputs = driver.find_elements(
                    By.XPATH,
                    "//input[@aria-label='Direct percentage value']"
                )
                target_direct = direct_inputs[-1] if direct_inputs else None
                if target_direct:
                    human_type_value(driver, target_direct, single_pct.strip())
                    print(f"  [STEP 8] Filled Direct % for owner {idx + 1}: {single_pct}")

                    existing_peid = driver.find_elements(
                        By.XPATH,
                        "//input[@name='peid' and not(contains(@id, 'peid--')) and @style]"
                    )
                    if existing_peid:
                        js_click(driver, existing_peid[0])
                        print("  [STEP 8] Clicked existing PEID box to register Direct %.")
                    else:
                        driver.find_element(By.TAG_NAME, "h1").click()
                        print("  [STEP 8] No existing PEID box — clicked h1 as fallback.")
                    time.sleep(1)
                else:
                    print(f"  [WARN] Could not find Direct % input for owner {idx + 1}.")
            except Exception as e:
                print(f"  [WARN] Could not fill Direct % for owner {idx + 1}: {e}")
        else:
            print(f"  [STEP 8] No Direct % value for owner {idx + 1} — skipping.")

        try:
            time.sleep(1)
            mae_buttons = driver.find_elements(By.CSS_SELECTOR, "button[aria-label='MAE']")
            if mae_buttons:
                print(f"  [STEP 8] Red MAE error detected for owner {idx + 1} — clicking MAE button...")
                js_click(driver, mae_buttons[0])
                print("  [STEP 8] MAE button clicked.")
                time.sleep(1)
            else:
                print(f"  [STEP 8] No MAE error detected for owner {idx + 1}.")
        except Exception as e:
            print(f"  [WARN] MAE button check: {e}")

        time.sleep(0.5)

    print(f"  [STEP 8] Finished adding all {len(peid_list)} owner(s).")


def step9_calculate_ownership(driver):
    print("  [STEP 9] Looking for Calculate Ownership button...")

    try:
        owners_header_btn = wait_and_find(
            driver, By.XPATH,
            "//h3[text()='Owners Information:']/following-sibling::button[@aria-label='Expand/Collapse']"
        )
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", owners_header_btn)
        time.sleep(0.5)
        js_click(driver, owners_header_btn)
        print("  [STEP 9] Re-expanded Owners Information section.")
        time.sleep(2)
    except Exception as e:
        print(f"  [WARN] Could not re-expand Owners Information: {e}")

    all_calc_btns = driver.find_elements(
        By.XPATH,
        "//button[starts-with(@aria-label, 'Calculate Ownership')]"
    )
    if not all_calc_btns:
        print("  [WARN] No Calculate Ownership button found at all.")
        return

    try:
        calc_btn = all_calc_btns[0]
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", calc_btn)
        time.sleep(0.5)
        js_click(driver, calc_btn)
        print("  [STEP 9] Calculate Ownership clicked.")
        time.sleep(2)
    except Exception as e:
        print(f"  [WARN] Could not click Calculate Ownership: {e}")


def step10_select_voting_control(driver):
    print("  [STEP 10] Selecting Voting Control = Yes...")
    try:
        select = wait_and_find(driver, By.CSS_SELECTOR, "select[aria-label='Voting Control']")
        Select(select).select_by_value("Yes")
        print("  [STEP 10] Voting Control set to Yes.")
        time.sleep(0.5)
    except Exception as e:
        print(f"  [WARN] Voting Control: {e}")


def step11_select_board_appointing(driver):
    print("  [STEP 11] Selecting Board Appointing Control = Yes...")
    try:
        select = wait_and_find(driver, By.CSS_SELECTOR, "select[aria-label='Board Appointing Control']")
        Select(select).select_by_value("Yes")
        print("  [STEP 11] Board Appointing Control set to Yes.")
        time.sleep(0.5)
    except Exception as e:
        print(f"  [WARN] Board Appointing Control: {e}")


def step12_toggle_relationship_linking(driver):
    print("  [STEP 12] Toggling Relationship Linking to ON...")
    try:
        toggle_btn = wait_and_find(driver, By.ID, "autoRelationshipLinkingToggleSwitch")
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", toggle_btn)
        time.sleep(0.5)
        js_click(driver, toggle_btn)
        print("  [STEP 12] Relationship Linking toggled.")
        time.sleep(1)
        state = toggle_btn.get_attribute("data-state")
        print(f"  [STEP 12] Toggle state after click: {state}")
    except Exception as e:
        print(f"  [WARN] Relationship Linking toggle: {e}")


def step13_select_registration_country(driver, country: str):
    if not country.strip():
        print("  [STEP 13] No country for registration — skipping.")
        return

    print(f"  [STEP 13] Selecting Registration Country: {country}")
    driver.execute_script("window.scrollBy(0, 400);")
    time.sleep(1)

    try:
        options = driver.execute_script("""
            var rows = document.querySelectorAll('tr.dvCountryDetail.Registration');
            if (rows.length === 0) return [];
            var sel = rows[0].querySelector('select.country-detail');
            if (!sel) return [];
            var result = [];
            for (var i = 0; i < sel.options.length; i++) {
                result.push([sel.options[i].value, sel.options[i].text]);
            }
            return result;
        """)

        option_value = None
        for value, text in options:
            if text.strip().lower() == country.strip().lower():
                option_value = value
                break

        if not option_value:
            print(f"  [WARN] Country '{country}' not found in Registration dropdown.")
            return

        driver.execute_script("""
            var rows = document.querySelectorAll('tr.dvCountryDetail.Registration');
            var sel = rows[0].querySelector('select.country-detail');
            sel.value = arguments[0];
            sel.dispatchEvent(new Event('change', {bubbles: true}));
        """, option_value)

        print(f"  [STEP 13] Registration Country selected: {country} (value={option_value})")
        time.sleep(1)

    except Exception as e:
        print(f"  [WARN] Could not select Registration Country: {e}")


def step14_select_date_type(driver):
    print("  [STEP 14] Selecting Date Type = Registration...")
    try:
        driver.execute_script("window.scrollBy(0, 300);")
        time.sleep(1)
        select = wait_and_find(driver, By.CSS_SELECTOR, "select.dateType.form-control")
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", select)
        time.sleep(0.5)
        Select(select).select_by_value("DateOfRegistration")
        print("  [STEP 14] Date Type set to Registration.")
        time.sleep(1)
    except Exception as e:
        print(f"  [WARN] Date Type: {e}")


def step15_fill_date(driver, day: str, month: str, year: str):
    print(f"  [STEP 15] Filling Date — Day: '{day}', Month: '{month}', Year: '{year}'")

    def get_visible_select(css_selector):
        elements = driver.find_elements(By.CSS_SELECTOR, css_selector)
        for el in elements:
            if el.is_displayed():
                return el
        return None

    if day.strip():
        try:
            day_val = day.strip().zfill(2)
            sel = get_visible_select("select.dd.daySelect.form-control")
            if sel:
                Select(sel).select_by_value(day_val)
                print(f"  [STEP 15] Day set to: {day_val}")
            else:
                print("  [WARN] No visible Day select found.")
            time.sleep(0.3)
        except Exception as e:
            print(f"  [WARN] Day: {e}")

    if month.strip():
        try:
            sel = get_visible_select("select.mm.monthSelect.form-control")
            if sel:
                Select(sel).select_by_value(month.strip()[:3].capitalize())
                print(f"  [STEP 15] Month set to: {month}")
            else:
                print("  [WARN] No visible Month select found.")
            time.sleep(0.3)
        except Exception as e:
            print(f"  [WARN] Month: {e}")

    if year.strip():
        try:
            sel = get_visible_select("select.yy.yearSelect.form-control")
            if sel:
                Select(sel).select_by_value(year.strip())
                print(f"  [STEP 15] Year set to: {year}")
            else:
                print("  [WARN] No visible Year select found.")
            time.sleep(0.3)
        except Exception as e:
            print(f"  [WARN] Year: {e}")


def step16_fill_address(driver, address: str, address_country: str,
                        city: str, region: str, zipcode: str):

    def get_visible_input(css_selector):
        elements = driver.find_elements(By.CSS_SELECTOR, css_selector)
        for el in elements:
            if el.is_displayed():
                return el
        return None

    if address.strip():
        print(f"  [STEP 16] Filling Address: {address}")
        try:
            field = get_visible_input("input[aria-label='Address Line']")
            if field:
                human_type_value(driver, field, address.strip())
                print("  [STEP 16] Address filled.")
            else:
                print("  [WARN] No visible Address Line input found.")
        except Exception as e:
            print(f"  [WARN] Address: {e}")

    if address_country.strip():
        print(f"  [STEP 16] Selecting Address Country: {address_country}")
        try:
            result = driver.execute_script("""
                var sels = document.querySelectorAll('select.country-detail');
                for (var i = 0; i < sels.length; i++) {
                    var sel = sels[i];
                    if (sel.closest('#countryDetails')) continue;
                    for (var j = 0; j < sel.options.length; j++) {
                        if (sel.options[j].text.trim().toLowerCase() === arguments[0].toLowerCase()) {
                            sel.value = sel.options[j].value;
                            sel.dispatchEvent(new Event('change', {bubbles: true}));
                            return 'found: ' + sel.options[j].value;
                        }
                    }
                }
                return 'not found';
            """, address_country.strip())
            print(f"  [STEP 16] Address Country JS result: {result}")
            time.sleep(1)
        except Exception as e:
            print(f"  [WARN] Address Country: {e}")

    if city.strip():
        print(f"  [STEP 16] Filling City: {city}")
        try:
            field = get_visible_input("input[aria-label='Address City'].tt-input")
            if field:
                human_type_value(driver, field, city.strip())
                time.sleep(1)
                suggestion = driver.find_elements(
                    By.CSS_SELECTOR,
                    "div.tt-dataset-cityList div.tt-suggestion"
                )
                if suggestion:
                    js_click(driver, suggestion[0])
                    print("  [STEP 16] City suggestion clicked.")
                else:
                    field.send_keys(Keys.TAB)
                    print("  [STEP 16] No city suggestion — pressed Tab.")
            else:
                print("  [WARN] No visible City input found.")
        except Exception as e:
            print(f"  [WARN] City: {e}")

    if region.strip():
        print(f"  [STEP 16] Filling Region: {region}")
        try:
            field = get_visible_input("input[aria-label='Address Region'].tt-input")
            if field:
                human_type_value(driver, field, region.strip())
                time.sleep(1.5)
                suggestion = driver.find_elements(
                    By.CSS_SELECTOR,
                    "div.tt-dataset-regionList div.tt-suggestion"
                )
                if suggestion:
                    js_click(driver, suggestion[0])
                    print("  [STEP 16] Region suggestion clicked.")
                else:
                    field.send_keys(Keys.TAB)
                    print("  [STEP 16] No region suggestion — pressed Tab.")
            else:
                print("  [WARN] No visible Region input found.")
        except Exception as e:
            print(f"  [WARN] Region: {e}")

    if zipcode.strip():
        print(f"  [STEP 16] Filling ZipCode: {zipcode}")
        try:
            driver.execute_script("""
                var inputs = document.querySelectorAll('input[aria-label="Address Zip Code"]');
                for (var i = 0; i < inputs.length; i++) {
                    var rect = inputs[i].getBoundingClientRect();
                    if (rect.width > 0 && rect.height > 0) {
                        var nativeInputValueSetter = Object.getOwnPropertyDescriptor(
                            window.HTMLInputElement.prototype, 'value').set;
                        nativeInputValueSetter.call(inputs[i], arguments[0]);
                        inputs[i].dispatchEvent(new Event('input', {bubbles: true}));
                        inputs[i].dispatchEvent(new Event('change', {bubbles: true}));
                        inputs[i].dispatchEvent(new Event('blur', {bubbles: true}));
                        return;
                    }
                }
            """, zipcode.strip())
            print("  [STEP 16] ZipCode filled.")
        except Exception as e:
            print(f"  [WARN] ZipCode: {e}")

    print("  [STEP 16] Waiting 3s after address fields...")
    time.sleep(3)


def step17_fill_identification(driver, id_number: str):
    if not id_number.strip():
        print("  [STEP 17] No Company Identification No. — skipping.")
        return

    print(f"  [STEP 17] Filling identification numbers: {id_number}")

    try:
        pre_filled = driver.execute_script(
            "var tbody = document.querySelector('table[aria-label=\"External Identification Details\"]')"
            ".querySelector('tbody.dvIdentificationDetailsMain');"
            "var rows = tbody.querySelectorAll('tr');"
            "if (rows.length >= 3) {"
            "    var row2text = rows[1].textContent.trim();"
            "    var row3text = rows[2].textContent.trim();"
            "    return row2text.length > 5 && row3text.length > 5;"
            "}"
            "return false;"
        )
        print(f"  [STEP 17] Rows 2 and 3 pre-filled: {pre_filled}")

        if pre_filled:
            driver.execute_script(
                "var tbody = document.querySelector('table[aria-label=\"External Identification Details\"]')"
                ".querySelector('tbody.dvIdentificationDetailsMain');"
                "var row1 = tbody.querySelectorAll('tr')[0];"
                "row1.querySelectorAll('td')[2].click();"
            )
            print("  [STEP 17] Clicked row 1 to enter edit mode.")
            time.sleep(1.5)

            result1 = driver.execute_script(
                "var tbody = document.querySelector('table[aria-label=\"External Identification Details\"]')"
                ".querySelector('tbody.dvIdentificationDetailsMain');"
                "var editRow = tbody.querySelectorAll('tr')[0];"
                "var sel = editRow.querySelector('select.identificationType');"
                "if (!sel) return 'select not found';"
                "sel.value = '7';"
                "sel.dispatchEvent(new Event('change', {bubbles: true}));"
                "return 'type set: ' + sel.value;"
            )
            print(f"  [STEP 17] Row 1 type: {result1}")
            time.sleep(0.5)

            result2 = driver.execute_script(
                "var tbody = document.querySelector('table[aria-label=\"External Identification Details\"]')"
                ".querySelector('tbody.dvIdentificationDetailsMain');"
                "var editRow = tbody.querySelectorAll('tr')[0];"
                "var inp = editRow.querySelector('input.identificationNumber');"
                "if (!inp) return 'input not found';"
                "var setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;"
                "setter.call(inp, arguments[0]);"
                "inp.dispatchEvent(new Event('input', {bubbles: true}));"
                "inp.dispatchEvent(new Event('change', {bubbles: true}));"
                "inp.dispatchEvent(new Event('blur', {bubbles: true}));"
                "return 'filled: ' + inp.value;",
                id_number.strip()
            )
            print(f"  [STEP 17] Row 1 number: {result2}")
            time.sleep(0.5)

            driver.execute_script(
                "var table = document.querySelector('table[aria-label=\"External Identification Details\"]');"
                "table.querySelector('button[aria-label=\"Add Row\"]').click();"
            )
            print("  [STEP 17] Clicked Add Row for National Tax No.")
            time.sleep(1.5)

            result3 = driver.execute_script(
                "var tbody = document.querySelector('table[aria-label=\"External Identification Details\"]')"
                ".querySelector('tbody.dvIdentificationDetailsMain');"
                "var rows = tbody.querySelectorAll('tr');"
                "var editRow = rows[rows.length - 1];"
                "var sel = editRow.querySelector('select.identificationType');"
                "if (!sel) return 'select not found';"
                "sel.value = '9';"
                "sel.dispatchEvent(new Event('change', {bubbles: true}));"
                "return 'type set: ' + sel.value;"
            )
            print(f"  [STEP 17] Row 4 type: {result3}")
            time.sleep(0.5)

            result4 = driver.execute_script(
                "var tbody = document.querySelector('table[aria-label=\"External Identification Details\"]')"
                ".querySelector('tbody.dvIdentificationDetailsMain');"
                "var rows = tbody.querySelectorAll('tr');"
                "var editRow = rows[rows.length - 1];"
                "var inp = editRow.querySelector('input.identificationNumber');"
                "if (!inp) return 'input not found';"
                "var setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;"
                "setter.call(inp, arguments[0]);"
                "inp.dispatchEvent(new Event('input', {bubbles: true}));"
                "inp.dispatchEvent(new Event('change', {bubbles: true}));"
                "inp.dispatchEvent(new Event('blur', {bubbles: true}));"
                "return 'filled: ' + inp.value;",
                id_number.strip()
            )
            print(f"  [STEP 17] Row 4 number: {result4}")
            time.sleep(1)

        else:
            driver.execute_script(
                "var table = document.querySelector('table[aria-label=\"External Identification Details\"]');"
                "table.querySelector('button[aria-label=\"Add Row\"]').click();"
            )
            print("  [STEP 17] Clicked Add Row for Company Identification No.")
            time.sleep(1.5)

            driver.execute_script(
                "var tbody = document.querySelector('table[aria-label=\"External Identification Details\"]')"
                ".querySelector('tbody.dvIdentificationDetailsMain');"
                "tbody.querySelectorAll('tr')[0].querySelectorAll('td')[2].click();"
            )
            time.sleep(1)

            result1 = driver.execute_script(
                "var tbody = document.querySelector('table[aria-label=\"External Identification Details\"]')"
                ".querySelector('tbody.dvIdentificationDetailsMain');"
                "var editRow = tbody.querySelectorAll('tr')[0];"
                "var sel = editRow.querySelector('select.identificationType');"
                "if (!sel) return 'select not found';"
                "sel.value = '7';"
                "sel.dispatchEvent(new Event('change', {bubbles: true}));"
                "return 'type set: ' + sel.value;"
            )
            print(f"  [STEP 17] Row 1 type: {result1}")
            time.sleep(0.5)

            result2 = driver.execute_script(
                "var tbody = document.querySelector('table[aria-label=\"External Identification Details\"]')"
                ".querySelector('tbody.dvIdentificationDetailsMain');"
                "var editRow = tbody.querySelectorAll('tr')[0];"
                "var inp = editRow.querySelector('input.identificationNumber');"
                "if (!inp) return 'input not found';"
                "var setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;"
                "setter.call(inp, arguments[0]);"
                "inp.dispatchEvent(new Event('input', {bubbles: true}));"
                "inp.dispatchEvent(new Event('change', {bubbles: true}));"
                "inp.dispatchEvent(new Event('blur', {bubbles: true}));"
                "return 'filled: ' + inp.value;",
                id_number.strip()
            )
            print(f"  [STEP 17] Row 1 number: {result2}")
            time.sleep(0.5)

            driver.execute_script(
                "var table = document.querySelector('table[aria-label=\"External Identification Details\"]');"
                "table.querySelector('button[aria-label=\"Add Row\"]').click();"
            )
            print("  [STEP 17] Clicked Add Row for National Tax No.")
            time.sleep(1.5)

            driver.execute_script(
                "var tbody = document.querySelector('table[aria-label=\"External Identification Details\"]')"
                ".querySelector('tbody.dvIdentificationDetailsMain');"
                "tbody.querySelectorAll('tr')[1].querySelectorAll('td')[2].click();"
            )
            time.sleep(1)

            result3 = driver.execute_script(
                "var tbody = document.querySelector('table[aria-label=\"External Identification Details\"]')"
                ".querySelector('tbody.dvIdentificationDetailsMain');"
                "var editRow = tbody.querySelectorAll('tr')[1];"
                "var sel = editRow.querySelector('select.identificationType');"
                "if (!sel) return 'select not found';"
                "sel.value = '9';"
                "sel.dispatchEvent(new Event('change', {bubbles: true}));"
                "return 'type set: ' + sel.value;"
            )
            print(f"  [STEP 17] Row 2 type: {result3}")
            time.sleep(0.5)

            result4 = driver.execute_script(
                "var tbody = document.querySelector('table[aria-label=\"External Identification Details\"]')"
                ".querySelector('tbody.dvIdentificationDetailsMain');"
                "var editRow = tbody.querySelectorAll('tr')[1];"
                "var inp = editRow.querySelector('input.identificationNumber');"
                "if (!inp) return 'input not found';"
                "var setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;"
                "setter.call(inp, arguments[0]);"
                "inp.dispatchEvent(new Event('input', {bubbles: true}));"
                "inp.dispatchEvent(new Event('change', {bubbles: true}));"
                "inp.dispatchEvent(new Event('blur', {bubbles: true}));"
                "return 'filled: ' + inp.value;",
                id_number.strip()
            )
            print(f"  [STEP 17] Row 2 number: {result4}")
            time.sleep(1)

    except Exception as e:
        print(f"  [WARN] Identification: {e}")


def step18_fill_industry_code(driver, industry_code: str):
    if not industry_code.strip():
        print("  [STEP 18] No Industry Code — skipping.")
        return

    print(f"  [STEP 18] Filling Industry Code: {industry_code}")

    try:
        field = wait_and_find(
            driver, By.CSS_SELECTOR,
            "#react-industry-row-1 input.sc-jTQCzO.llptmc"
        )
        human_type_value(driver, field, industry_code.strip())
        print("  [STEP 18] Typed industry code, waiting for dropdown...")
        time.sleep(1.5)

        result = driver.execute_script(
            "var dropdown = document.querySelector('#react-industry-row-1 div[style*=\"overflow-y: scroll\"] div');"
            "if (!dropdown) return 'dropdown not found';"
            "var text = dropdown.textContent;"
            "dropdown.click();"
            "return 'clicked: ' + text;"
        )
        print(f"  [STEP 18] Industry Code result: {result}")
        time.sleep(0.5)

    except Exception as e:
        print(f"  [WARN] Industry Code: {e}")


def step19_fill_internal_source(driver, internal: str):
    if not internal.strip():
        print("  [STEP 19] No Internal source — skipping.")
        return

    print(f"  [STEP 19] Filling Internal source: {internal}")
    try:
        field = wait_and_find(
            driver, By.CSS_SELECTOR,
            "input[aria-labelledby='internalSourceHeader']"
        )
        human_type_value(driver, field, internal.strip())
        print("  [STEP 19] Internal source filled.")
    except Exception as e:
        print(f"  [WARN] Internal source: {e}")


def step20_fill_external_sources(driver, external_wl: str, external_mae: str, external_tae: str):
    if not external_wl.strip() and not external_mae.strip() and not external_tae.strip():
        print("  [STEP 20] No external source values — skipping.")
        return

    print("  [STEP 20] Filling external source fields...")

    # Fill ExternalWL and ExternalMAE via the inline source rows
    try:
        result = driver.execute_script(
            "var sourceSelects = document.querySelectorAll('select[aria-labelledby=\"externalSourceTypeHeader\"]');"
            "var sourceInputs = document.querySelectorAll('input[aria-labelledby=\"externalSourceHeader\"]');"
            "var filled = [];"
            "for (var i = 0; i < sourceSelects.length; i++) {"
            "    var sel = sourceSelects[i];"
            "    var inp = sourceInputs[i];"
            "    var sourceType = sel.value;"
            "    var rect = inp.getBoundingClientRect();"
            "    if (rect.width > 0) {"
            "        var val = '';"
            "        if (sourceType === 'ExternalWL') val = arguments[0];"
            "        else if (sourceType === 'ExternalMAE') val = arguments[1];"
            "        if (val) {"
            "            var setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;"
            "            setter.call(inp, val);"
            "            inp.dispatchEvent(new Event('input', {bubbles: true}));"
            "            inp.dispatchEvent(new Event('change', {bubbles: true}));"
            "            inp.dispatchEvent(new Event('blur', {bubbles: true}));"
            "            filled.push(sourceType + ': ' + val);"
            "        }"
            "    }"
            "}"
            "return filled.length > 0 ? filled.join(', ') : 'nothing filled';",
            external_wl.strip(),
            external_mae.strip()
        )
        print(f"  [STEP 20] Inline sources result: {result}")
        time.sleep(0.5)

    except Exception as e:
        print(f"  [WARN] Inline external sources: {e}")

    # Fill ExternalTAE via the Sources modal
    if external_tae.strip():
        print(f"  [STEP 20] Filling ExternalTAE via Sources modal: {external_tae}")
        try:
            # Click Sources button to open modal
            sources_btn = wait_and_find(driver, By.CSS_SELECTOR, "button.btnSources")
            js_click(driver, sources_btn)
            print("  [STEP 20] Clicked Sources button.")
            time.sleep(1.5)

            # Select ExternalTAE from dropdown
            driver.execute_script(
                "var sel = document.querySelector('select[aria-label=\"Source Type\"].sourceType.form-control');"
                "if (!sel) return 'select not found';"
                "sel.value = 'ExternalTAE';"
                "sel.dispatchEvent(new Event('change', {bubbles: true}));"
            )
            print("  [STEP 20] Selected ExternalTAE.")
            time.sleep(0.5)

            # Fill source value
            driver.execute_script(
                "var inp = document.querySelector('input[aria-label=\"Source Value\"].sourceValue');"
                "if (!inp) return 'input not found';"
                "var setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;"
                "setter.call(inp, arguments[0]);"
                "inp.dispatchEvent(new Event('input', {bubbles: true}));"
                "inp.dispatchEvent(new Event('change', {bubbles: true}));",
                external_tae.strip()
            )
            print(f"  [STEP 20] Filled ExternalTAE value: {external_tae}")
            time.sleep(0.5)

            # Click OK button
            ok_btn = wait_and_find(driver, By.CSS_SELECTOR, "button.btnAddSources")
            js_click(driver, ok_btn)
            print("  [STEP 20] Clicked OK — modal closed.")
            time.sleep(1)

        except Exception as e:
            print(f"  [WARN] ExternalTAE modal: {e}")


def step21_submit(driver) -> bool:
    """Click Review & Submit, then confirm Submit. Returns True only if success alert found."""
    print("  [STEP 21] Clicking Review & Submit...")
    try:
        review_btn = wait_and_find(
            driver, By.CSS_SELECTOR,
            "button.btn.btn-primary.btn-sm.btnSubmit.submit"
        )
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", review_btn)
        time.sleep(0.5)
        js_click(driver, review_btn)
        print("  [STEP 21] Clicked Review & Submit.")
        time.sleep(2)

        submit_btn = wait_and_find(
            driver, By.CSS_SELECTOR,
            "button.btn.btn-primary.btnSubmit[data-dismiss='modal']"
        )
        js_click(driver, submit_btn)
        print("  [STEP 21] Clicked Submit confirmation.")

        # Poll every 0.5s for up to 60s
        print("  [STEP 21] Waiting for page response...")
        for _ in range(120):
            time.sleep(0.5)

            # Check for success
            try:
                driver.find_element(By.CSS_SELECTOR, "div.alert.alert-success")
                print("  [STEP 21] Success alert detected.")
                return True
            except Exception:
                pass

            # Check for relationship linking error — just retry submit
            try:
                page_text = driver.find_element(By.TAG_NAME, "body").text
                if "Relationships DraftId is either missing or not a number" in page_text:
                    print("  [STEP 21] Relationship linking error detected — retrying submit...")
                    time.sleep(1)

                    review_btn = wait_and_find(
                        driver, By.CSS_SELECTOR,
                        "button.btn.btn-primary.btn-sm.btnSubmit.submit"
                    )
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", review_btn)
                    time.sleep(0.5)
                    js_click(driver, review_btn)
                    print("  [STEP 21] Clicked Review & Submit (retry).")
                    time.sleep(2)

                    submit_btn = wait_and_find(
                        driver, By.CSS_SELECTOR,
                        "button.btn.btn-primary.btnSubmit[data-dismiss='modal']"
                    )
                    js_click(driver, submit_btn)
                    print("  [STEP 21] Clicked Submit confirmation (retry).")
                    time.sleep(3)

                    # Continue polling for success after retry
                    continue
            except Exception:
                pass

            # Check for other validation errors
            try:
                driver.find_element(By.CSS_SELECTOR, "div.alert.alert-danger, div.alert-error, .validation-error, .has-error")
                print("  [STEP 21] Validation error detected.")
                return False
            except Exception:
                pass

        print("  [STEP 21] Timed out waiting for response — treating as validation error.")
        return False

    except Exception as e:
        print(f"  [WARN] Submit: {e}")
        return False

def step22_extract_peid(driver) -> str:
    """Extract the PEID from the success alert after submission."""
    print("  [STEP 22] Extracting PEID from success alert...")
    try:
        success_div = WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "div.alert.alert-success"))
        )
        entity_link = success_div.find_element(By.CSS_SELECTOR, "a.view-entity[data-entity-id]")
        peid = entity_link.get_attribute("data-entity-id")
        title = entity_link.get_attribute("title")
        print(f"  [STEP 22] Extracted PEID: {peid} — {title}")
        return peid
    except Exception as e:
        print(f"  [WARN] Could not extract PEID: {e}")
        return ""


def write_peid_to_sheet(row_index: int, peid: str):
    """Write the extracted PEID or status back to Column C of the sheet."""
    try:
        creds = service_account.Credentials.from_service_account_file(
            SERVICE_ACCOUNT_FILE, scopes=SCOPES
        )
        service = build("sheets", "v4", credentials=creds)
        cell_range = f"{SHEET_NAME}!C{row_index}"
        body = {"values": [[peid]]}
        service.spreadsheets().values().update(
            spreadsheetId=SPREADSHEET_ID,
            range=cell_range,
            valueInputOption="RAW",
            body=body
        ).execute()
        print(f"  [STEP 22] Written '{peid}' to {cell_range}.")
    except Exception as e:
        print(f"  [WARN] Could not write to sheet: {e}")


# ── MAIN ──────────────────────────────────────────────────────────────────────

def process_row(driver, row: dict, index: int) -> list:
    errors = []

    country         = row.get("Country File", "").strip()
    reason          = row.get("Reason for Update", "").strip()
    status          = row.get("Status", "").strip()
    primary         = row.get("Primary Name", "").strip()
    suffix          = row.get("Suffix", "").strip()
    osn_simp        = row.get("OSN Chinese -Simplified", "").strip()
    osn_trad        = row.get("OSN Chinese - Traditional", "").strip()
    sv1             = row.get("Spelling Variation 1", "").strip()
    sv1_suffix      = row.get("Spelling Variation 1 Suffix", "").strip()
    sv2             = row.get("Spelling Variation 2", "").strip()
    sv2_suffix      = row.get("Spelling Variation 2 Suffix", "").strip()
    owner_peid      = row.get("Direct Owner PEID", "").strip()
    direct_pct      = row.get("Percentage", "").strip()
    day             = row.get("Day", "").strip()
    month           = row.get("Month", "").strip()
    year            = row.get("Year", "").strip()
    address         = row.get("Address", "").strip()
    address_city    = row.get("Address City", "").strip()
    region          = row.get("Region", "").strip()
    zipcode         = row.get("ZipCode", "").strip()
    address_country = row.get("Address Country", "").strip()
    company_id      = row.get("Company Identification No. ", "").strip()
    industry_code   = row.get("Industry Code", "").strip()
    internal_source = row.get("Internal", "").strip()
    external_wl     = row.get("External WL", "").strip()
    external_mae    = row.get("External MAE", "").strip()
    external_tae    = row.get("External TAE", "").strip()
    pause           = row.get("Pause(YES/NO)", "").strip().upper()

    # Skip row if Column C "PEID" already has a value
    existing_peid = row.get("PEID", "").strip()
    if existing_peid:
        print(f"[SKIP] Row {index}: PEID already exists ({existing_peid}) — skipping.")
        return errors

    if not country and not primary:
        print(f"[SKIP] Row {index}: No Country or Primary Name — skipping.")
        return errors

    print(f"\n{'='*60}")
    print(f"  ROW {index} — Country: {country} | Primary: {primary} | Pause: {pause}")
    print(f"{'='*60}")

    try:
        driver.execute_script("window.open('');")
        driver.switch_to.window(driver.window_handles[-1])

        step1_navigate(driver)
        step2_select_country(driver, country)
        step3_select_reason(driver, reason)
        step4_select_status(driver, status)
        step5_click_add_multiple(driver)
        step6_select_4(driver)
        step7_fill_names(
            driver, primary, suffix, osn_simp,
            osn_trad, sv1, sv1_suffix, sv2, sv2_suffix
        )
        step8_add_owner(driver, owner_peid, direct_pct)
        step9_calculate_ownership(driver)
        step10_select_voting_control(driver)
        step11_select_board_appointing(driver)
        step12_toggle_relationship_linking(driver)
        step13_select_registration_country(driver, country)
        step14_select_date_type(driver)
        step15_fill_date(driver, day, month, year)
        step16_fill_address(driver, address, address_country, address_city, region, zipcode)
        step17_fill_identification(driver, company_id)
        step18_fill_industry_code(driver, industry_code)
        step19_fill_internal_source(driver, internal_source)
        step20_fill_external_sources(driver, external_wl, external_mae, external_tae)
        if pause == "YES":
            print(f"  [STEP 21] Pause = YES — leaving tab open, skipping submit.")
        else:
            submit_success = step21_submit(driver)

            if submit_success:
                extracted_peid = step22_extract_peid(driver)
                if extracted_peid:
                    write_peid_to_sheet(index, extracted_peid)
                    print(f"  [STEP 22] PEID {extracted_peid} written to sheet.")
                    print(f"  [STEP 21] Closing tab...")
                    driver.close()
                    driver.switch_to.window(driver.window_handles[-1])
                    print(f"  [STEP 21] Tab closed.")
                else:
                    write_peid_to_sheet(index, "Pending Review")
                    errors.append(f"Row {index} ({primary}): Submitted but PEID not extracted — tab left open.")
                    print(f"  [WARN] Row {index} — PEID not extracted. Tab left open.")
            else:
                write_peid_to_sheet(index, "Pending Review")
                errors.append(f"Row {index} ({primary}): Validation error on submit — tab left open.")
                print(f"  [WARN] Row {index} — validation error. Tab left open.")

        print(f"  [DONE] Row {index} completed.")

    except Exception as e:
        errors.append(f"Row {index} crashed: {str(e)}")
        print(f"  [ERROR] Row {index} failed: {e}")

    return errors


def main():
    print("[INFO] Fetching sheet rows...")
    rows = get_sheet_rows()
    if not rows:
        print("[WARN] No rows found — check sheet name and data.")
        return
    print(f"[INFO] {len(rows)} rows loaded. First row: {rows[0]}")

    print("[INFO] Launching Chrome...")
    driver = create_driver()
    print("[INFO] Chrome launched.")

    all_errors = []

    try:
        print(f"[INFO] Navigating to {CREATE_URL}...")
        driver.get(CREATE_URL)
        time.sleep(5)
        print(f"[INFO] Current URL: {driver.current_url}")
        print(f"[INFO] is_logged_in: {is_logged_in(driver)}")

        if not is_logged_in(driver):
            print("[INFO] Not logged in — waiting for manual login...")
            wait_for_manual_login(driver)
        else:
            print("[INFO] Already logged in — proceeding.")

        for i, row in enumerate(rows, start=2):
            if not is_logged_in(driver):
                print("[INFO] Session expired. Please log in again.")
                wait_for_manual_login(driver)

            row_errors = process_row(driver, row, i)
            if row_errors:
                all_errors.extend(row_errors)

            print("  [INFO] Pausing 3s before next row...")
            time.sleep(3)

        print("\n[INFO] All rows processed. Showing final summary...")
        if all_errors:
            summary = "AUTOMATION COMPLETE — ERRORS FOUND:\n\n" + "\n".join(all_errors)
        else:
            summary = "AUTOMATION COMPLETE\n\nAll rows processed successfully with no errors."

        driver.execute_script(f"alert({repr(summary)});")

        try:
            WebDriverWait(driver, 3600).until(EC.alert_is_present())
            alert = driver.switch_to.alert
            alert.accept()
        except Exception:
            pass

        print("[INFO] Summary dismissed. Press Ctrl+C to exit.")
        while True:
            time.sleep(5)

    except KeyboardInterrupt:
        print("\n[INFO] Exiting.")
    finally:
        driver.quit()


if __name__ == "__main__":
    main()