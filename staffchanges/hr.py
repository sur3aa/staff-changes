"""Reads the staff list. A row that can't be trusted is reported, never guessed at."""
import csv
from dataclasses import dataclass
from datetime import date

COLUMNS = ["staff_id", "first", "last", "department", "title", "manager_id", "start", "last_day"]


@dataclass(frozen=True)
class Person:
    staff_id: str
    first: str
    last: str
    department: str
    title: str
    manager_id: str
    start: date
    last_day: date | None

    @property
    def name(self):
        return f"{self.first} {self.last}"


def read(path, departments):
    """Returns (people by id, ids that appear at all, problems)."""
    people, seen, problems = {}, set(), []
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        missing = [c for c in COLUMNS if c not in (rows.fieldnames or [])]
        if missing:
            raise ValueError(f"{path} has no column called {', '.join(missing)}")
        for line, row in enumerate(rows, start=2):
            row = {k: (row[k] or "").strip() for k in COLUMNS}
            sid = row["staff_id"]
            if not sid:
                problems.append(f"line {line}: no staff id")
                continue
            if sid in seen:
                # Two rows, two answers. Neither is used, including one read earlier.
                people.pop(sid, None)
                problems.append(f"line {line}: staff id {sid} appears more than once, so nothing is done for it")
                continue
            seen.add(sid)
            try:
                person = Person(**{**row, "start": date.fromisoformat(row["start"]),
                                   "last_day": date.fromisoformat(row["last_day"]) if row["last_day"] else None})
            except ValueError:
                problems.append(f"line {line}: a date for {sid} isn't written as YYYY-MM-DD")
                continue
            if not person.first or not person.last:
                problems.append(f"line {line}: {sid} has no first or last name")
            elif person.department not in departments:
                problems.append(f"line {line}: {sid} is in '{person.department}', which isn't in the rules")
            else:
                people[sid] = person
    return people, seen, problems
