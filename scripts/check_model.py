# Skripta proverava da li model ispunjava ugovor.
# Može da proveri sve dodatne modele ili samo one sa zadatim imenom.

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from services import registry  # noqa: E402
from services.contract import SAMPLE_TEXT, check_service  # noqa: E402


# proverava modele i ispisuje da li su prošli
def main() -> None:
    parser = argparse.ArgumentParser(description="Skripta proverava da li model ispunjava ugovor. Može da proveri sve dodatne modele ili samo one sa zadatim imenom.", formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", help="model names to check (default: every plugin)")
    parser.add_argument("--all", action="store_true", help="include the built-in models")
    args = parser.parse_args()

    builtin = registry._BUILTIN if (args.all or args.names) else {}
    services = registry._build_registry(builtin=builtin, only=args.names or [])
    failed = dict(registry._failures)
    bad = False

    print(f"{'model':20s} {'tasks':10s} {'version':10s} {'load s':>7s} {'MB':>6s} {'sample ms':>10s}  contract")
    for name, service in services.items():
        started = time.perf_counter()
        tokens = service.process_text(SAMPLE_TEXT)
        sample_ms = (time.perf_counter() - started) * 1000
        problems = check_service(service)
        bad |= bool(problems)
        print(f"{name:20s} {','.join(sorted(service.supported_tasks)):10s} {service.version:10s} {service.load_seconds or 0:7.2f} {service.load_memory_mb or 0:6.0f} {sample_ms:10.1f}  "
              f"{'OK (%d tokens)' % len(tokens) if not problems else 'FAILED'}")
        for problem in problems:
            print(f"    - {problem}")
    for name, reason in failed.items():
        bad = True
        print(f"{name:20s} NOT USABLE: {reason}")
    if not services and not failed:
        print("no models found" + ("" if args.names else " (put a plugin file into services/plugins/, see the _template_*.py files)"))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
