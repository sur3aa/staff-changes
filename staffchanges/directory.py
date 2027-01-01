"""Talks to Active Directory over LDAPS."""
import ssl

from ldap3 import MODIFY_ADD, MODIFY_DELETE, SUBTREE, Connection, Server, Tls
from ldap3.utils.dn import escape_rdn, parse_dn, safe_rdn

from .plan import Account

READ = ["sAMAccountName", "employeeID", "userAccountControl", "memberOf",
        "givenName", "sn", "displayName", "department", "title", "manager"]
TEXT = ["givenName", "sn", "displayName", "department", "title", "manager"]


class Changed(Exception):
    """The directory no longer looks the way it did when the plan was made, or it said no."""


class Directory:
    def __init__(self, host, user, password, base, ca_file, port=636):
        tls = Tls(validate=ssl.CERT_REQUIRED, ca_certs_file=ca_file)
        self.conn = Connection(Server(host, port=port, use_ssl=True, tls=tls, connect_timeout=10), user, password,
                               auto_bind=True, receive_timeout=30)
        self.base = base
        self.staff, self.leavers, self.access = (f"OU={n},{base}" for n in ("Staff", "Leavers", "Access"))

    def close(self):
        self.conn.unbind()

    def accounts(self):
        found = []
        for ou in (self.staff, self.leavers):
            # In pages, because Active Directory stops at 1,000 answers.
            for e in self.conn.extend.standard.paged_search(
                    ou, "(&(objectCategory=person)(objectClass=user))", SUBTREE, attributes=READ, paged_size=500):
                if e["type"] != "searchResEntry":
                    continue
                raw = e["attributes"]
                one = {k: first(raw.get(k)) for k in READ if k != "memberOf"}
                found.append(Account(
                    dn=e["dn"], username=one["sAMAccountName"], staff_id=one["employeeID"] or "",
                    flags=int(one["userAccountControl"]), attrs={k: one[k] for k in TEXT},
                    groups=frozenset(group_name(g) for g in many(raw.get("memberOf"))),
                    in_leavers=ou == self.leavers))
        return found

    def missing_groups(self, names):
        have = {group_name(e["dn"]) for e in self.conn.extend.standard.paged_search(
            self.access, "(objectClass=group)", SUBTREE, attributes=["cn"], paged_size=500)
            if e["type"] == "searchResEntry"}
        return sorted(set(names) - have)

    def new_dn(self, person):
        # The staff id keeps two people with the same name apart.
        return f"CN={escape_rdn(f'{person.name} ({person.staff_id})')},{self.staff}"

    def group_dn(self, name):
        return f"CN={escape_rdn(name)},{self.access}"

    def create(self, dn, values):
        self._check(self.conn.add(dn, ["top", "person", "organizationalPerson", "user"], values), f"create {dn}")

    def modify(self, dn, changes):
        """Deletes the exact old value and adds the new one, in one request.

        If someone else changed it after the plan was made, the old value isn't there, and the
        server refuses the lot. So a stale plan can't overwrite newer work.
        """
        ops = {}
        for key, (old, new) in changes.items():
            ops[key] = ([(MODIFY_DELETE, [str(old)])] if old is not None else []) + \
                       ([(MODIFY_ADD, [str(new)])] if new is not None else [])
        self._check(self.conn.modify(dn, ops), f"change {', '.join(changes)} on {dn}")

    def join(self, dn, group):
        self._check(self.conn.modify(self.group_dn(group), {"member": [(MODIFY_ADD, [dn])]}), f"add to {group}")

    def drop(self, dn, group):
        self._check(self.conn.modify(self.group_dn(group), {"member": [(MODIFY_DELETE, [dn])]}),
                    f"remove from {group}")

    def move(self, dn, where):
        ou = {"staff": self.staff, "leavers": self.leavers}[where]
        rdn = "+".join(safe_rdn(dn))
        self._check(self.conn.modify_dn(dn, rdn, new_superior=ou), f"move to {where}")
        return f"{rdn},{ou}"

    def _check(self, ok, what):
        if not ok:
            r = self.conn.result
            raise Changed(f"couldn't {what}: {r['description']}")


def first(value):
    values = many(value)
    return str(values[0]) if values else None


def many(value):
    if value is None:
        return []
    return list(value) if isinstance(value, (list, tuple)) else [value]


def group_name(dn):
    return parse_dn(dn)[0][1].replace("\\", "")
