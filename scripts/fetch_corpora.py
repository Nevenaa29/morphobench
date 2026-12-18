# Skripta preuzima tredbank UD Serbian-SET u folder data/raw.
# To je izvor za gold standard.

import argparse
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE_URL = "https://raw.githubusercontent.com/UniversalDependencies/UD_Serbian-SET/master/"
FILES = ["sr_set-ud-train.conllu", "sr_set-ud-dev.conllu", "sr_set-ud-test.conllu", "LICENSE.txt"]


# preuzima fajlove tredbanka
def main() -> None:
    parser = argparse.ArgumentParser(description="Skripta preuzima tredbank UD Serbian-SET u folder data/raw. To je izvor za gold standard.", formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "data" / "raw")
    parser.add_argument("--force", action="store_true", help="download again even if the file exists")
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        target = args.out_dir / (f"UD_Serbian-SET_{name}" if name == "LICENSE.txt" else name)
        if target.exists() and not args.force:
            print(f"{target.name}: already there ({target.stat().st_size:,} bytes)")
            continue
        request = urllib.request.Request(BASE_URL + name, headers={"User-Agent": "morphobench/1.0"})
        with urllib.request.urlopen(request, timeout=60) as response:
            target.write_bytes(response.read())
        print(f"{target.name}: downloaded ({target.stat().st_size:,} bytes)")


if __name__ == "__main__":
    sys.exit(main())
