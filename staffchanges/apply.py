"""Carries out a plan, and writes down every step so it can be taken back."""
import json

from ldap3.core.exceptions import LDAPException

from .directory import Changed


def apply(directory, actions, journal):
    """Returns the people it couldn't finish. One person's failure doesn't stop the rest."""
    failed, moved = [], {}
    for a in actions:
        dn, changes = a["dn"], a["changes"]
        if "manager" in changes:
            # A manager who came back a moment ago has a new address. The plan only knows the old one.
            changes = {**changes, "manager": [moved.get(m, m) for m in changes["manager"]]}

        def done(step, **more):
            # Written straight away. If the power goes, the journal still matches the directory.
            journal.write(json.dumps({"who": a["who"], "step": step, "dn": dn, **more}) + "\n")
            journal.flush()

        try:
            if a["kind"] == "start":
                directory.create(dn, {k: str(new) for k, (_, new) in changes.items()})
                done("create")
            elif changes:
                # For a leaver this is the switch-off, so it comes before any tidying up.
                directory.modify(dn, changes)
                done("modify", changes=changes)
            for g in a["remove"]:
                directory.drop(dn, g)
                done("drop", group=g)
            for g in a["add"]:
                directory.join(dn, g)
                done("join", group=g)
            if a["move_to"]:
                old, dn = dn, directory.move(dn, a["move_to"])
                moved[old] = dn
                done("move", was=old, to=a["move_to"])
        except (Changed, LDAPException) as e:
            failed.append((a["who"], str(e)))
    return failed


def undo(directory, steps):
    """Takes the steps back, last one first. A created account is left switched off, not deleted."""
    failed = []
    for s in reversed(steps):
        try:
            if s["step"] == "modify":
                directory.modify(s["dn"], {k: [new, old] for k, (old, new) in s["changes"].items()})
            elif s["step"] == "drop":
                directory.join(s["dn"], s["group"])
            elif s["step"] == "join":
                directory.drop(s["dn"], s["group"])
            elif s["step"] == "move":
                directory.move(s["dn"], "staff" if s["to"] == "leavers" else "leavers")
        except (Changed, LDAPException) as e:
            failed.append((s["who"], str(e)))
    return failed
