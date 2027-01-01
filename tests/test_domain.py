"""The same tool against a real domain controller. Start it with lab/up.sh."""
import json
import os

import pytest
from ldap3 import MODIFY_ADD
from ldap3.core.exceptions import LDAPException

from staffchanges.__main__ import connect, main
from staffchanges.directory import Changed

pytestmark = pytest.mark.domain
if "AD_HOST" not in os.environ:
    pytest.skip("no lab domain running", allow_module_level=True)

RULES = "example/rules.toml"


@pytest.fixture
def ad():
    d = connect()
    yield d
    d.close()


@pytest.fixture(autouse=True)
def clean(ad):
    for a in ad.accounts():
        ad.conn.delete(a.dn)
    yield


def people(ad):
    return {a.username: a for a in ad.accounts()}


def run(tmp_path, staff, today, name, *more):
    plan, journal = tmp_path / f"{name}.json", tmp_path / f"{name}.jsonl"
    assert main(["plan", staff, "--rules", RULES, "--today", today, "--out", str(plan), *more]) == 0
    return plan, journal


def go(tmp_path, staff, today, name):
    plan, journal = run(tmp_path, staff, today, name)
    assert main(["apply", str(plan), "--journal", str(journal)]) == 0
    return json.loads(plan.read_text(encoding="utf-8")), journal


def test_two_days_at_a_small_company(ad, tmp_path):
    go(tmp_path, "example/day1.csv", "2026-06-10", "one")
    day1 = people(ad)
    assert set(day1) == {"huda.salem", "omar.khalil", "grace.obrien", "zoe.martin", "adam.lee"}
    assert not any(a.enabled for a in day1.values()), "nobody can sign in until the first-day call"
    assert day1["omar.khalil"].attrs["manager"] == day1["huda.salem"].dn
    assert day1["omar.khalil"].groups == {"All Staff", "Finance Files", "Invoices App"}

    plan, _ = go(tmp_path, "example/day2.csv", "2026-06-15", "two")
    day2 = people(ad)
    assert day2["omar.khalil"].groups == {"All Staff", "Sales Files", "CRM App"}
    assert day2["omar.khalil"].attrs["manager"] == day2["grace.obrien"].dn
    assert day2["zoe.martin"].in_leavers and not day2["zoe.martin"].groups
    assert day2["adam.lee2"].staff_id == "1006"

    # Once it's done, a second look finds nothing to do.
    plan, _ = run(tmp_path, "example/day2.csv", "2026-06-15", "again")
    assert json.loads(plan.read_text(encoding="utf-8"))["actions"] == []


def test_a_manager_and_their_team_come_back_together(ad, tmp_path):
    """Coming back moves the manager's account, so its address changes halfway through the plan."""
    head = "staff_id,first,last,department,title,manager_id,start,last_day\n"
    staff = tmp_path / "staff.csv"

    def on(day, *rows):
        staff.write_text(head + "\n".join(rows) + "\n", encoding="utf-8")
        return go(tmp_path, str(staff), day, day)

    on("2026-06-01", "1,Huda,Salem,Finance,Manager,,2026-06-01,", "2,Omar,Khalil,Finance,Clerk,1,2026-06-01,",
       "3,Adam,Lee,Finance,Clerk,,2026-06-01,")
    on("2026-07-01", "1,Huda,Salem,Finance,Manager,,2026-06-01,2026-06-30",
       "2,Omar,Khalil,Finance,Clerk,,2026-06-01,2026-06-30", "3,Adam,Lee,Finance,Clerk,,2026-06-01,")
    before = people(ad)
    _, journal = on("2026-08-01", "1,Huda,Salem,Finance,Manager,,2026-08-01,", "2,Omar,Khalil,Finance,Clerk,3,2026-08-01,",
                    "3,Adam,Lee,Finance,Clerk,1,2026-06-01,")
    now = people(ad)
    assert now["omar.khalil"].attrs["manager"] == now["adam.lee"].dn
    assert now["adam.lee"].attrs["manager"] == now["huda.salem"].dn
    assert not any(a.in_leavers for a in now.values())
    assert main(["undo", str(journal)]) == 0
    assert people(ad) == before


def test_undo_puts_everything_back(ad, tmp_path):
    go(tmp_path, "example/day1.csv", "2026-06-10", "one")
    before = people(ad)
    _, journal = go(tmp_path, "example/day2.csv", "2026-06-15", "two")
    assert people(ad) != before
    assert main(["undo", str(journal)]) == 0
    after = people(ad)
    new = after.pop("adam.lee2")
    assert after == before
    assert not new.enabled and not new.groups


def test_a_stale_plan_cannot_overwrite_newer_work(ad, tmp_path):
    go(tmp_path, "example/day1.csv", "2026-06-10", "one")
    plan, journal = run(tmp_path, "example/day2.csv", "2026-06-15", "two")
    omar = people(ad)["omar.khalil"]
    ad.modify(omar.dn, {"title": ["Accountant", "Senior Accountant"]})   # a colleague gets there first

    assert main(["apply", str(plan), "--journal", str(journal)]) == 1
    now = people(ad)
    assert now["omar.khalil"].attrs["title"] == "Senior Accountant"
    assert now["omar.khalil"].attrs["department"] == "Finance", "all of the change is refused, not half"
    assert now["zoe.martin"].in_leavers, "the others still go through"


def test_the_tool_cannot_touch_administrators(ad):
    """Its account has rights on three folders. The server enforces that, not this code."""
    with pytest.raises(Changed, match="insufficientAccessRights"):
        ad._check(ad.conn.modify(f"CN=Domain Admins,CN=Users,{ad.base}",
                                 {"member": [(MODIFY_ADD, [f"CN=svc-staffchanges,CN=Users,{ad.base}"])]}), "become an admin")
    with pytest.raises(Changed, match="insufficientAccessRights"):
        ad.modify(f"CN=Administrator,CN=Users,{ad.base}", {"title": [None, "Intern"]})


def test_awkward_names(ad, tmp_path):
    staff = tmp_path / "odd.csv"
    staff.write_text("staff_id,first,last,department,title,manager_id,start,last_day\n"
                     '2001,"Ana, Maria",Del+Rio,Sales,"Buyer = EU, ""North""",2002,2026-06-01,\n'
                     "2002,Nour*,(Test)\\,IT,Engineer,,2026-06-01,\n", encoding="utf-8")
    go(tmp_path, str(staff), "2026-06-10", "odd")
    got = people(ad)
    assert got["anamaria.delrio"].attrs["title"] == 'Buyer = EU, "North"'
    assert got["anamaria.delrio"].attrs["manager"] == got["nour.test"].dn
    plan, _ = run(tmp_path, str(staff), "2026-06-10", "again")
    assert json.loads(plan.read_text(encoding="utf-8"))["actions"] == []


def test_more_people_than_one_answer_holds(ad):
    """Active Directory stops at 1,000 results. Without pages, person 1,001 looks like a new starter."""
    for n in range(1, 1051):
        ad.create(f"CN=Load {n},{ad.staff}", {"sAMAccountName": f"load{n}", "employeeID": str(50000 + n),
                                              "userAccountControl": "514"})
    assert len(ad.accounts()) == 1050


def test_a_server_it_does_not_trust_gets_no_password(monkeypatch):
    """A certificate from someone else stops it before it signs in."""
    import certifi
    monkeypatch.setenv("AD_CA_FILE", certifi.where())
    with pytest.raises(LDAPException, match="certificate"):
        connect()
