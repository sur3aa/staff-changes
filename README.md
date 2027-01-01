# Staff changes

[![tests](https://github.com/sur3aa/staff-changes/actions/workflows/tests.yml/badge.svg)](https://github.com/sur3aa/staff-changes/actions/workflows/tests.yml)

![Omar moves from Finance to Sales: two groups go, two arrive](img/plan.png)

A Python tool that keeps Active Directory in step with HR's staff list. It works out what should change for starters, movers and leavers, including the old access that people usually keep when they change teams. You read the plan, then carry it out, and you can undo it.

Seven of its 26 tests run against a live Samba domain controller. It hasn't been run against a Windows server yet.

```console
$ python -m staffchanges plan example/day2.csv --rules example/rules.toml --today 2026-06-15
+ adam.lee2: starts 2026-06-15
    joins   All Staff
    joins   Finance Files
    joins   Invoices App
~ omar.khalil: moved from Finance to Sales
    department: Finance -> Sales
    title: Accountant -> Account Manager
    manager: Huda Salem (1001) -> Grace O'Brien (1003)
    leaves  Finance Files
    leaves  Invoices App
    joins   CRM App
    joins   Sales Files
~ adam.lee2: new manager
    manager: (empty) -> Huda Salem (1001)
- zoe.martin: last day was 2026-06-12
    leaves  All Staff
    leaves  CRM App
    leaves  Sales Files
    moves to the leavers folder

4 to change, 1 of them leavers.
Saved to staff.plan.json. Nothing has been changed.
```

## What it's careful about

| What could go wrong | What it does |
| --- | --- |
| HR's export is cut short, and half the company looks like it left | Missing from the list means "ask HR", never "switch off". Only a last day in the past makes a leaver |
| A wrong date makes twenty people leavers | Over the limit, nothing at all runs until you type the exact number you expect |
| A colleague changes the account after you made the plan | The server refuses the old plan for that person, and nothing of theirs is overwritten |
| Two people called Adam Lee | It matches on staff id, never on the name |
| Someone was given extra access by hand | It lists it and leaves it. It only touches groups named in the rules |
| Security switched an account off | It stays off, even if the staff list says the person still works here |
| The tool's own account is stolen | It has rights on three folders and can't touch administrators. The server enforces that |

## Trying it

You need Docker and Python 3.11 or later. This starts a real domain controller on your computer, with invented people:

```console
$ echo "127.0.0.1 dc1.lab.test" | sudo tee -a /etc/hosts
$ bash lab/up.sh
$ pip install -r requirements-dev.txt
$ set -a; . lab/env; set +a
$ pytest
$ python -m staffchanges plan example/day1.csv --rules example/rules.toml --today 2026-06-10
$ python -m staffchanges apply staff.plan.json --journal one.jsonl
$ python -m staffchanges undo one.jsonl
```

The settings are `AD_HOST`, `AD_PORT`, `AD_BASE`, `AD_USER`, `AD_PASSWORD` and `AD_CA_FILE`. The connection is always encrypted, and a server with the wrong certificate never gets the password.

## How it's tested

19 tests cover the decisions, with no directory at all. Another 7 run against a live domain controller on every push. They hire five people, move one, lose one, take it all back, try a stale plan, try to make the tool an administrator, and load 1,050 accounts.

I also broke the tool on purpose to see whether the tests would notice. Overwriting without checking, trusting any certificate, and leaving old groups behind were each caught.

## Where it stands

The domain controller is [Samba](https://www.samba.org/), which speaks the same protocol as Microsoft's. **It hasn't been run against a Windows server or at a company.** It doesn't cover Microsoft 365: licences, mailboxes and sessions there need their own steps.

[Why it works this way](docs/decisions.md) · [When someone leaves](docs/leaver-checklist.md)
