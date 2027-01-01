import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta

from . import hr, rules
from .apply import apply, undo
from .directory import Directory
from .plan import make_plan

SIGN = {"start": "+", "change": "~", "return": "+", "leave": "-"}


def connect():
    try:
        e = os.environ
        return Directory(e["AD_HOST"], e["AD_USER"], e["AD_PASSWORD"], e["AD_BASE"], e["AD_CA_FILE"],
                         int(e.get("AD_PORT", 636)))
    except KeyError as missing:
        sys.exit(f"Set {missing.args[0]} first. The README lists the settings.")


def show(plan):
    for a in plan["actions"]:
        print(f"{SIGN[a['kind']]} {a['who']}: {a['why']}")
        for key, (old, new) in a["changes"].items():
            if a["kind"] == "start":
                continue
            if key == "userAccountControl":
                print("    sign-in: " + ("switched off" if int(new) & 2 else "switched on"))
            else:
                print(f"    {key}: {short(old)} -> {short(new)}")
        for g in a["remove"]:
            print(f"    leaves  {g}")
        for g in a["add"]:
            print(f"    joins   {g}")
        if a["move_to"]:
            print(f"    moves to the {a['move_to']} folder")
    for title, lines in (("Needs a person", plan["problems"]), ("Worth knowing", plan["notes"])):
        if lines:
            print(f"\n{title}:")
            for line in lines:
                print(f"  {line}")
    print(f"\n{len(plan['actions'])} to change, {plan['leavers']} of them leavers.")
    if plan["blocked"]:
        print(f"STOPPED: {plan['blocked']}")


def short(value):
    """Managers are stored as a full path. People only need the name."""
    return (value or "(empty)").split(",OU=")[0].removeprefix("CN=")


def report(failed):
    for who, why in failed:
        print(f"NOT FINISHED {who}: {why}")
    return 1 if failed else 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="staffchanges", description="Starters, movers and leavers in Active Directory.")
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("plan", help="compare the staff list with the directory and save a plan")
    q.add_argument("staff_list")
    q.add_argument("--rules", default="rules.toml")
    q.add_argument("--out", default="staff.plan.json")
    q.add_argument("--today", type=date.fromisoformat, default=date.today())
    q.add_argument("--allow-leavers", type=int, metavar="N", help="the exact number you expect")
    q = sub.add_parser("apply", help="carry out a saved plan")
    q.add_argument("plan")
    q.add_argument("--journal", help="where to write what was done")
    q = sub.add_parser("undo", help="take back what a journal says was done")
    q.add_argument("journal")
    a = p.parse_args(argv)

    if a.cmd == "plan":
        r = rules.load(a.rules)
        people, seen, problems = hr.read(a.staff_list, r.departments)
        d = connect()
        try:
            missing = d.missing_groups(r.managed)
            if missing:
                sys.exit(f"The rules name groups that don't exist: {', '.join(missing)}")
            plan = make_plan(people, seen, d.accounts(), r, a.today, d.new_dn, problems, a.allow_leavers).to_json()
        finally:
            d.close()
        show(plan)
        plan["made"] = datetime.now().isoformat(timespec="seconds")
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(plan, f, indent=1)
        print(f"Saved to {a.out}. Nothing has been changed.")
        return 1 if plan["blocked"] else 0

    if a.cmd == "apply":
        with open(a.plan, encoding="utf-8") as f:
            plan = json.load(f)
        if plan["blocked"]:
            sys.exit(f"STOPPED: {plan['blocked']}")
        if datetime.now() - datetime.fromisoformat(plan["made"]) > timedelta(days=1):
            sys.exit("This plan is over a day old. Make a new one.")
        name = a.journal or f"{datetime.now():%Y%m%d-%H%M%S}.journal.jsonl"
        d = connect()
        try:
            # "x": never write over the record of an earlier run.
            with open(name, "x", encoding="utf-8") as journal:
                failed = apply(d, plan["actions"], journal)
        finally:
            d.close()
        print(f"{len(plan['actions'])} planned, {len(failed)} not finished. To take it back: undo {name}")
        return report(failed)

    with open(a.journal, encoding="utf-8") as f:
        steps = [json.loads(line) for line in f]
    d = connect()
    try:
        failed = undo(d, steps)
    finally:
        d.close()
    print(f"{len(steps)} steps, {len(failed)} couldn't be taken back. New accounts stay, switched off.")
    return report(failed)


if __name__ == "__main__":
    sys.exit(main())
