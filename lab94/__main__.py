"""Run from the project root: python -m lab94 verify."""

import argparse
import json
import time

from .study import evaluate,verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=("evaluate","verify","publish","tick","schedule"))
    parser.add_argument("--originals",action="store_true",help="Vérifier les trois archives locales scellées")
    args = parser.parse_args()
    if args.originals and args.command!="evaluate":
        parser.error("--originals exige evaluate")
    if args.command=="evaluate":
        print(json.dumps(evaluate(args.originals),indent=2))
    elif args.command=="verify":
        result = verify()
        print(result["seal"],len(result["report"]["cards"]),"fiches · observation seule")
    else:
        from .jobs import run,scheduled
        if args.command=="publish":
            print(json.dumps(run(force=True)))
            return
        tick = scheduled()
        while True:
            try:
                print(json.dumps(tick()),flush=True)
            except Exception as exc:
                if args.command=="tick":
                    raise
                print("Échec du cycle :",type(exc).__name__,flush=True)
            if args.command=="tick":
                return
            time.sleep(3600-time.time()%3600)


if __name__=="__main__":
    main()
