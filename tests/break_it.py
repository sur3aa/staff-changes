"""Do the tests notice when the tool is wrong?

Puts one fault at a time into a copy of the tool and runs the tests on it. They have to fail every time.
The faults in how it talks to the directory need the lab domain. Without it, those are skipped.

    python tests/break_it.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
PLAN, HR, APPLY, AD, MAIN = (f"staffchanges/{n}.py" for n in ("plan", "hr", "apply", "directory", "__main__"))

# What goes wrong, the file, the right code, the wrong code
DECISIONS = [
    ("people are switched off on their last day, not after it", PLAN, "p.last_day < today", "p.last_day <= today"),
    ("missing from the list isn't mentioned", PLAN, "if sid not in seen and a.enabled", "if False"),
    ("there's no limit on leavers", PLAN, "len(leaves) > rules.max_leavers", "False"),
    ("any number will do for --allow-leavers", PLAN, "allow_leavers != len(leaves)", "not allow_leavers"),
    ("old access stays after a move", PLAN, "sorted(should - have), sorted(have - should)", "sorted(should - have), []"),
    ("access given by hand is taken away", PLAN, "have = account.groups & rules.managed", "have = account.groups"),
    ("access given by hand isn't mentioned", PLAN, "        if extra:", "        if False:"),
    ("an account security switched off comes back on", PLAN, "not account.enabled and account.in_leavers", "not account.enabled"),
    ("a leaver stays switched on", PLAN, "account.flags | DISABLED", "account.flags"),
    ("a leaver keeps their groups", PLAN, "remove=sorted(account.groups & rules.managed)", "remove=[]"),
    ("someone hired again gets in before their first day", PLAN, "and p.start > today}", "and False}"),
    ("new accounts are switched on", PLAN, "NORMAL_ACCOUNT | DISABLED]", "NORMAL_ACCOUNT]"),
    ("new accounts are made too early", PLAN, "person.start > today + timedelta", "person.start > today + 2 * timedelta"),
    ("two people get the same sign-in name", PLAN, "if name not in taken", "if True"),
    ("a manager who has left is still used", PLAN, "person.manager_id in gone | waiting", "person.manager_id in waiting"),
    ("two accounts with one staff id are both trusted", PLAN, "doubled.add(a.staff_id)", "pass"),
    ("the first of two rows for one person is used", HR, "people.pop(sid, None)", "pass"),
    ("a department that isn't in the rules is let through", HR, "person.department not in departments", "False"),
]
DIRECTORY = [
    ("a newer change is written over", AD, "ops[key] = ([(MODIFY_DELETE, [str(old)])] if old is not None else []) + \\\n"
     "                       ([(MODIFY_ADD, [str(new)])] if new is not None else [])",
     "ops[key] = [(\"MODIFY_REPLACE\", [str(new)] if new is not None else [])]", "stale_plan"),
    ("it stops reading after the first page", AD, "paged_size=500):\n                if", "paged_size=500):\n                if len(found) > 999: break\n                if", "more_people"),
    ("any certificate is trusted", AD, "ssl.CERT_REQUIRED", "ssl.CERT_NONE", "does_not_trust"),
    ("a refusal from the server is ignored", AD, "        if not ok:", "        if False:", "cannot_touch_administrators"),
    ("one person's failure stops the rest", APPLY, "            failed.append((a[\"who\"], str(e)))\n    return failed\n\n\ndef undo",
     "            failed.append((a[\"who\"], str(e)))\n            break\n    return failed\n\n\ndef undo", "stale_plan"),
    ("a manager who just came back is looked for at the old address", APPLY, "moved[old] = dn", "pass", "come_back_together"),
    ("undo goes forwards", APPLY, "in reversed(steps)", "in steps", "undo_puts"),
    ("undo forgets the groups", APPLY, "directory.join(s[\"dn\"], s[\"group\"])", "pass", "undo_puts"),
    ("the journal leaves out the moves", APPLY, "done(\"move\", was=old, to=a[\"move_to\"])", "pass", "undo_puts"),
    ("names with commas aren't escaped", AD, "CN={escape_rdn(f'{person.name} ({person.staff_id})')}",
     "CN={person.name} ({person.staff_id})", "awkward_names"),
]


def notices(name, right, wrong, *tests):
    """True if the tests fail on a copy of the tool with this fault in it."""
    code = (HERE / name).read_text(encoding="utf-8")
    if code.count(right) != 1:
        raise SystemExit(f"This is in {name} {code.count(right)} times, not once: {right}")
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder)
        for part in ("staffchanges", "tests", "example"):
            shutil.copytree(HERE / part, copy / part, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(HERE / "pytest.ini", copy)
        (copy / name).write_text(code.replace(right, wrong), encoding="utf-8")
        env = dict(os.environ)
        if env.get("AD_CA_FILE"):
            env["AD_CA_FILE"] = str(HERE / env["AD_CA_FILE"])
        run = subprocess.run([sys.executable, "-m", "pytest", "-qx", "-p", "no:cacheprovider", *tests],
                             cwd=copy, env=env, capture_output=True, text=True)
    # 1 means a test failed. Anything else means they never ran properly.
    if run.returncode not in (0, 1):
        raise SystemExit(run.stdout + run.stderr)
    return run.returncode == 1


def main():
    lab = "AD_HOST" in os.environ
    faults = [(f[0], f[1:] + ("tests/test_plan.py",)) for f in DECISIONS]
    if lab:
        faults += [(f[0], f[1:4] + ("tests/test_domain.py", "-k", f[4])) for f in DIRECTORY]
    missed = 0
    for what, fault in faults:
        seen = notices(*fault)
        missed += not seen
        print(f"{'noticed' if seen else 'MISSED '}  {what}", flush=True)
    print(f"\n{len(faults) - missed} of {len(faults)} faults noticed"
          + ("" if lab else f". {len(DIRECTORY)} more need the lab domain"))
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
