"""Compares the staff list with the directory and says what should change. Changes nothing itself."""
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import timedelta

DISABLED = 0x2
NORMAL_ACCOUNT = 0x200


@dataclass(frozen=True)
class Account:
    dn: str
    username: str
    staff_id: str
    flags: int
    attrs: dict           # givenName, sn, displayName, department, title, manager
    groups: frozenset     # names of the groups it's directly in
    in_leavers: bool = False

    @property
    def enabled(self):
        return not self.flags & DISABLED


@dataclass
class Action:
    kind: str             # start, change, return, leave
    staff_id: str
    who: str
    dn: str
    why: str
    changes: dict = field(default_factory=dict)   # attribute -> [old, new]
    add: list = field(default_factory=list)
    remove: list = field(default_factory=list)
    move_to: str = ""     # "staff" or "leavers"


@dataclass
class Plan:
    actions: list
    problems: list
    notes: list
    leavers: int = 0
    blocked: str = ""

    def to_json(self):
        return asdict(self)


def plain(text):
    """Zoë -> zoe, O'Brien -> obrien. Empty when nothing usable is left, such as an Arabic name."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", text.lower())


def username(person, taken):
    first, last = plain(person.first), plain(person.last)
    if not first or not last:
        return None
    # Windows still limits the old-style sign-in name to 20 characters.
    for n in range(1, 100):
        tail = "" if n == 1 else str(n)
        name = f"{first}.{last}"[: 20 - len(tail)].rstrip(".") + tail
        if name not in taken:
            return name
    return None


def wanted(person):
    return {"givenName": person.first, "sn": person.last, "displayName": person.name,
            "department": person.department, "title": person.title or None}


def make_plan(people, seen, accounts, rules, today, new_dn, hr_problems=(), allow_leavers=None):
    """`accounts` is every account in the staff and leavers folders. `new_dn(person)` names a new one."""
    problems, notes = list(hr_problems), []
    starts, changes, leaves = [], [], []
    by_id, doubled = {}, set()
    for a in accounts:
        if not a.staff_id:
            problems.append(f"{a.username} has no staff id, so nobody owns it on paper")
        elif a.staff_id in by_id:
            doubled.add(a.staff_id)
        else:
            by_id[a.staff_id] = a
    for sid in sorted(doubled):
        problems.append(f"two accounts share staff id {sid}, so nothing is done for it")

    taken = {a.username.lower() for a in accounts}
    gone = {p.staff_id for p in people.values() if p.last_day and p.last_day < today}
    # Hired again, but not here yet. Their old password would let them in, so wait for the day itself.
    waiting = {sid for sid, p in people.items()
               if sid not in gone and sid in by_id and by_id[sid].in_leavers and p.start > today}
    dns = {sid: a.dn for sid, a in by_id.items()}

    for sid, person in sorted(people.items()):
        account = by_id.get(sid)
        if sid in doubled:
            continue
        if sid in gone:
            if account and (account.enabled or account.groups & rules.managed or not account.in_leavers):
                leaves.append(leave(person, account, rules))
                kept = account.groups - rules.managed
                if kept:
                    notes.append(f"{account.username} is leaving but is still in {names(kept)}. Remove by hand")
            continue
        if sid in waiting:
            notes.append(f"{account.username} comes back on {person.start}. Nothing is changed until then")
            continue
        if not account:
            if person.start > today + timedelta(days=rules.days_before_start):
                continue
            name = username(person, taken)
            if not name:
                problems.append(f"{sid} ({person.name}) needs a spelling in Latin letters for a sign-in name")
                continue
            taken.add(name)
            dns[sid] = new_dn(person)
            fields = {k: [None, v] for k, v in wanted(person).items() if v}
            fields |= {"sAMAccountName": [None, name], "employeeID": [None, sid],
                       "userAccountControl": [None, NORMAL_ACCOUNT | DISABLED]}
            starts.append(Action("start", sid, name, dns[sid], f"starts {person.start}", fields,
                                 add=sorted(rules.groups_for(person))))
            continue
        action = change(person, account, rules)
        if action:
            changes.append(action)
        extra = account.groups - rules.managed
        if extra:
            notes.append(f"{account.username} is also in {names(extra)}, which no department gives")

    # Managers come last, because a new starter's manager may be a new starter too.
    pending = {a.staff_id: a for a in changes}
    for sid, person in sorted(people.items()):
        if sid not in dns or sid in gone | waiting | doubled:
            continue
        account = by_id.get(sid)
        old = account.attrs.get("manager") if account else None
        if not person.manager_id:
            new = None
        elif person.manager_id not in dns or person.manager_id in gone | waiting | doubled:
            problems.append(f"{person.name}'s manager ({person.manager_id}) has left or has no account")
            continue
        else:
            new = dns[person.manager_id]
        if (old or "").lower() == (new or "").lower():
            continue
        if sid not in pending:
            who = account.username if account else next(a.who for a in starts if a.staff_id == sid)
            pending[sid] = Action("change", sid, who, dns[sid], "new manager")
            changes.append(pending[sid])
        pending[sid].changes["manager"] = [old, new]

    # Someone missing from the list hasn't necessarily left. The export may have been cut short.
    for sid, a in sorted(by_id.items()):
        if sid not in seen and a.enabled:
            problems.append(f"{a.username} ({sid}) isn't in the staff list. Ask HR. Nothing is changed")

    plan = Plan(starts + changes + leaves, problems, notes, leavers=len(leaves))
    if len(leaves) > rules.max_leavers and allow_leavers != len(leaves):
        plan.blocked = (f"{len(leaves)} people would lose access, and the limit is {rules.max_leavers}. "
                        f"If that's right, plan again with --allow-leavers {len(leaves)}")
    return plan


def change(person, account, rules):
    fields = {}
    for key, new in wanted(person).items():
        old = account.attrs.get(key)
        if old != new:
            fields[key] = [old, new]
    should = rules.groups_for(person)
    have = account.groups & rules.managed
    back = not account.enabled and account.in_leavers
    if back:
        fields["userAccountControl"] = [account.flags, account.flags & ~DISABLED]
    add, remove = sorted(should - have), sorted(have - should)
    if not (fields or add or remove or account.in_leavers):
        return None
    if back:
        why = "is back"
    elif "department" in fields:
        why = f"moved from {fields['department'][0] or 'nowhere'} to {person.department}"
    else:
        why = "details or groups don't match"
    return Action("return" if back else "change", person.staff_id, account.username, account.dn, why,
                  fields, add, remove, "staff" if account.in_leavers else "")


def leave(person, account, rules):
    fields = {}
    if account.enabled:
        fields["userAccountControl"] = [account.flags, account.flags | DISABLED]
    return Action("leave", person.staff_id, account.username, account.dn, f"last day was {person.last_day}",
                  fields, remove=sorted(account.groups & rules.managed),
                  move_to="" if account.in_leavers else "leavers")


def names(groups):
    return ", ".join(sorted(groups))
