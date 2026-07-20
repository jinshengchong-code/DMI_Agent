"""DMI Automation Tool — menu launcher.

Lets a user pick one of the three automation scripts by number instead of
remembering `python name_change.py` / `python profile_creation.py` / etc.
"""
import os
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

TASKS = {
    "1": ("Profile Creation", "profile_creation.py", "Creation - INT"),
    "2": ("Name Change", "name_change.py", "Name Change - INT"),
    "3": ("Relationship Bulk Update", "relationship_bulk_update.py", "Relationship Bulk Update"),
}


def print_menu():
    print("\n" + "=" * 60)
    print("  DMI Automation Tool")
    print("=" * 60)
    for key, (label, _, sheet) in TASKS.items():
        print(f"  {key}. {label}  (Sheet: {sheet})")
    print("  Q. Quit")
    print("=" * 60)


def main():
    while True:
        print_menu()
        choice = input("Select a task: ").strip().lower()

        if choice in ("q", "quit", "exit"):
            print("Goodbye.")
            return

        task = TASKS.get(choice)
        if not task:
            print(f"[WARN] '{choice}' is not a valid option.")
            continue

        label, script, _ = task
        script_path = os.path.join(SCRIPT_DIR, script)
        print(f"\n[INFO] Launching {label} ({script})...\n")

        try:
            subprocess.run([sys.executable, script_path], cwd=SCRIPT_DIR)
        except KeyboardInterrupt:
            print("\n[INFO] Stopped.")

        print(f"\n[INFO] {label} finished. Returning to menu.")


if __name__ == "__main__":
    main()
