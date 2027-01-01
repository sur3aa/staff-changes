"""The decisions, with no directory at all."""
from datetime import date

import pytest

from staffchanges import hr
from staffchanges.plan import Account, make_plan, username
from staffchanges.rules import Rules

TODAY = date(2026, 6, 15)
RULES = Rules(frozenset({"All Staff"}), {"Finance": frozenset({"Finance Files"}), "Sales": frozenset({"CRM App"})},
              max_leavers=2)
HEAD = "staff_id,first,last,department,title,manager_id,start,last_day\n"


def account(sid, first, last, dept, groups, on=True, leavers=False, title="Clerk", manager=None):
    return Account(f"CN={first} {last} ({sid}),OU={'Leavers' if leavers else 'Staff'}", f"{first}.{last}".lower(), sid,
                   512 if on else 514, {"givenName": first, "sn": last, "displayName": f"{first} {last}",
                                        "department": dept, "title": title, "manager": manager},
                   frozenset(groups), leavers)


def plan(tmp_path, rows, accounts=(), **more):
    f = tmp_path / "staff.csv"
    f.write_text(HEAD + rows, encoding="utf-8")
    people, seen, problems = hr.read(f, RULES.departments)
    return make_plan(people, seen, list(accounts), RULES, TODAY, lambda p: f"CN={p.name} ({p.staff_id}),OU=Staff",
                     problems, **more)


OMAR = ("1", "Omar", "Khalil", "Finance", {"All Staff", "Finance Files"})
ROW = "1,Omar,Khalil,Finance,Clerk,,2026-01-05,\n"


def test_nothing_to_do(tmp_path):
    p = plan(tmp_path, ROW, [account(*OMAR)])
    assert (p.actions, p.problems, p.notes) == ([], [], [])


def test_moving_department_takes_the_old_access_away(tmp_path):
    [a] = plan(tmp_path, ROW.replace("Finance", "Sales"), [account(*OMAR)]).actions
    assert (a.add, a.remove) == (["CRM App"], ["Finance Files"])
    assert a.changes == {"department": ["Finance", "Sales"]}


def test_groups_it_does_not_manage_are_mentioned_and_left(tmp_path):
    p = plan(tmp_path, ROW, [account(*OMAR[:4], OMAR[4] | {"VPN Admins"})])
    assert not p.actions
    assert "VPN Admins" in p.notes[0]


def test_last_day_is_still_a_working_day(tmp_path):
    assert not plan(tmp_path, ROW.strip() + "2026-06-15\n", [account(*OMAR)]).actions
    [a] = plan(tmp_path, ROW.strip() + "2026-06-14\n", [account(*OMAR)]).actions
    assert a.kind == "leave" and a.changes == {"userAccountControl": [512, 514]} and a.move_to == "leavers"
    assert a.remove == ["All Staff", "Finance Files"]


def test_a_finished_leaver_is_left_alone(tmp_path):
    gone = account(*OMAR[:4], set(), on=False, leavers=True)
    assert not plan(tmp_path, ROW.strip() + "2026-06-14\n", [gone]).actions


def test_missing_from_the_list_is_a_question_not_a_leaver(tmp_path):
    p = plan(tmp_path, "", [account(*OMAR)])
    assert not p.actions
    assert "Ask HR" in p.problems[0]


def test_too_many_leavers_stops_everything(tmp_path):
    staff = [account(str(n), f"A{'bcd'[n]}", "Lee", "Sales", {"CRM App"}) for n in range(3)]
    rows = "".join(f"{n},A{'bcd'[n]},Lee,Sales,Clerk,,2026-01-05,2026-06-01\n" for n in range(3))
    assert plan(tmp_path, rows, staff).blocked
    assert plan(tmp_path, rows, staff, allow_leavers=4).blocked, "only the exact number will do"
    assert not plan(tmp_path, rows, staff, allow_leavers=3).blocked


def test_coming_back_gets_the_same_account(tmp_path):
    [a] = plan(tmp_path, ROW, [account(*OMAR[:4], set(), on=False, leavers=True)]).actions
    assert (a.kind, a.move_to, a.add) == ("return", "staff", ["All Staff", "Finance Files"])
    assert a.changes["userAccountControl"] == [514, 512]


def test_coming_back_later_changes_nothing_until_that_day(tmp_path):
    """Hired again, starting next month. Their old sign-in mustn't work until then."""
    gone = account(*OMAR[:4], set(), on=False, leavers=True)
    boss = account("2", "Huda", "Salem", "Sales", {"All Staff", "CRM App"})
    rows = "1,Omar,Khalil,Finance,Clerk,2,{},\n2,Huda,Salem,Sales,Clerk,,2026-01-05,\n"
    p = plan(tmp_path, rows.format("2026-06-16"), [gone, boss])
    assert not p.actions and "comes back on 2026-06-16" in p.notes[0]
    assert [a.kind for a in plan(tmp_path, rows.format("2026-06-15"), [gone, boss]).actions] == ["return"]


def test_someone_switched_off_in_staff_stays_off(tmp_path):
    """Security may have done that by hand. The staff list isn't a reason to undo it."""
    assert not plan(tmp_path, ROW, [account(*OMAR, on=False)]).actions


def test_same_name_is_a_different_person(tmp_path):
    p = plan(tmp_path, ROW + "2,Omar,Khalil,Sales,Clerk,,2026-06-15,\n", [account(*OMAR)])
    [a] = p.actions
    assert (a.kind, a.who) == ("start", "omar.khalil2")


def test_new_starter_is_switched_off_and_not_early(tmp_path):
    [a] = plan(tmp_path, ROW.replace("2026-01-05", "2026-06-22")).actions
    assert a.changes["userAccountControl"] == [None, 514]
    assert not plan(tmp_path, ROW.replace("2026-01-05", "2026-06-23")).actions


def test_repeated_staff_id_uses_neither_row(tmp_path):
    p = plan(tmp_path, ROW.replace("Finance", "Sales") + ROW, [account(*OMAR)])
    assert not p.actions and "more than once" in p.problems[0]


def test_two_accounts_with_one_staff_id_are_both_left_alone(tmp_path):
    p = plan(tmp_path, ROW.replace("Finance", "Sales"), [account(*OMAR), account(*OMAR, title="Boss")])
    assert not p.actions and "two accounts share staff id 1" in p.problems[0]


def test_a_department_nobody_wrote_rules_for_is_a_question(tmp_path):
    p = plan(tmp_path, ROW.replace("Finance", "Finanse"), [account(*OMAR)])
    assert not p.actions and "'Finanse'" in p.problems[0]


def test_new_starter_can_report_to_a_new_starter(tmp_path):
    p = plan(tmp_path, "1,Omar,Khalil,Sales,Clerk,2,2026-06-15,\n2,Huda,Salem,Sales,Boss,,2026-06-15,\n")
    assert [a.kind for a in p.actions] == ["start", "start", "change"]
    assert p.actions[2].changes == {"manager": [None, "CN=Huda Salem (2),OU=Staff"]}


def test_manager_who_left_is_reported(tmp_path):
    rows = "1,Omar,Khalil,Finance,Clerk,2,2026-01-05,\n2,Huda,Salem,Sales,Boss,,2026-01-05,2026-06-01\n"
    for huda in ([], [account("2", "Huda", "Salem", "Sales", set(), on=False, leavers=True)]):
        p = plan(tmp_path, rows, [account(*OMAR), *huda])
        assert not p.actions and "manager (2)" in p.problems[0]


@pytest.mark.parametrize("first,last,expected", [
    ("Zoë", "Martin", "zoe.martin"), ("Grace", "O'Brien", "grace.obrien"),
    ("Abdulrahman", "Al-Mansouri", "abdulrahman.almansou"), ("هدى", "سالم", None)])
def test_sign_in_names(first, last, expected):
    person = hr.Person("1", first, last, "Sales", "", "", TODAY, None)
    assert username(person, set()) == expected


def test_a_bad_date_does_not_switch_anyone_off(tmp_path):
    p = plan(tmp_path, ROW.strip() + "14/06/2026\n", [account(*OMAR)])
    assert not p.actions and "YYYY-MM-DD" in p.problems[0]
