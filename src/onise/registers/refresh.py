"""Rebuild a country's public sponsor records when they're missing or old. Stops the run if a list comes back empty,
because every job would otherwise look unsponsored.

  python -m onise.registers.refresh us|uk|ca|au
"""
import subprocess
import sys
import time

from onise.paths import DATA, load_json

# How old each list may get. The UK register changes daily; Canada's list and the US filings come out quarterly.
LISTS = {"us": (DATA / "sponsors.json", 7, "onise.registers.us_dol", 5000),
         "uk": (DATA / "uk" / "sponsors.json", 2, "onise.registers.uk_register", 1000),
         "ca": (DATA / "ca" / "sponsors.json", 7, "onise.registers.ca_lmia", 1000)}


def refresh(cc):
    if cc not in LISTS:
        return 0  # Australia has no public sponsor list
    path, days, module, minimum = LISTS[cc]
    old = not path.exists() or time.time() - path.stat().st_mtime > days * 86400
    # US records from before employer states were kept (us_dol.py "states"): rebuild once to add them
    no_states = cc == "us" and path.exists() and not any("states" in e for e in
                                                        (load_json(path) or {}).get("employers", {}).values())
    if old or no_states:
        print(f"Rebuilding the {cc.upper()} sponsor list", flush=True)
        subprocess.run([sys.executable, "-m", module], check=False)
    n = len((load_json(path) or {}).get("employers", {}))
    if n < minimum:
        print(f"The {cc.upper()} sponsor list has {n} employers (expected at least {minimum}): stopping", flush=True)
        return 1
    print(f"{cc.upper()} sponsor list: {n:,} employers", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(refresh(sys.argv[1].lower()))
