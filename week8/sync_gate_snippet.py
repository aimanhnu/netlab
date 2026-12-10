# ---- Paste into sync.py ----------------------------------------------
# 1) Near the top, with the other imports:
import subprocess
import sys

# 2) Add this function:
def gate(intent_path):
    """Run validate.py (the YANG model) before anything else.
    Stops the program if the intent is invalid: no login, no plan, no request."""
    r = subprocess.run([sys.executable, "validate.py", intent_path],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("REFUSED: intent does not match wic2005-intent.yang")
        print((r.stdout + r.stderr).strip())
        print("No plan made. No API request sent.")
        sys.exit(1)
    print("Intent valid against wic2005-intent.yang")

# 3) In main(), make gate() the FIRST line after reading the path argument,
#    BEFORE reading LAB_USERNAME/LAB_PASSWORD, logging in, or GET-ing state:
#
#        intent_path = args.intent            # whatever your Week 7 code calls it
#        gate(intent_path)
#        intent = load_intent(intent_path)    # now only reads the YAML
#
# 4) Delete every rule check inside load_intent() (VLAN range, name regex,
#    counts, address checks, permit/deny, ports...). It should just do:
#
#        def load_intent(path):
#            with open(path) as f:
#                return yaml.safe_load(f)
# ----------------------------------------------------------------------
