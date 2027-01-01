"""Which groups come with which department."""
import tomllib
from dataclasses import dataclass


@dataclass(frozen=True)
class Rules:
    everyone: frozenset
    departments: dict
    max_leavers: int = 3
    days_before_start: int = 7

    @property
    def managed(self):
        """The only groups this tool will ever add or remove."""
        return self.everyone.union(*self.departments.values())

    def groups_for(self, person):
        return self.everyone | self.departments[person.department]


def load(path):
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    return Rules(
        everyone=frozenset(raw.get("everyone", [])),
        departments={name: frozenset(d["groups"]) for name, d in raw["departments"].items()},
        max_leavers=raw.get("max_leavers", 3),
        days_before_start=raw.get("days_before_start", 7),
    )
