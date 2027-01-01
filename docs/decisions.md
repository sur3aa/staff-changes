# Why it works this way

**A plan is a file.** What you read is exactly what runs. If `apply` worked it out again, it could do something nobody had looked at. A plan over a day old is refused.

**Old value out, new value in, as one request.** To change a title, it asks the server to delete "Accountant" and add "Account Manager" together. If a colleague has already changed the title, "Accountant" isn't there to delete, and the server refuses the whole change. The usual way, replace, would have quietly overwritten them. The cost is that one person can fail while the rest go through, so `apply` lists who wasn't finished.

**Group changes aren't part of that request.** They're changes to the group, not the person, so they can't be. For a leaver, switching off comes first. If the network drops halfway, the person is already locked out and only the tidying up is left.

**New accounts are switched off and have no password.** The tool never sees, makes or writes down a password. The service desk sets one on the first-day call, once they know who they're talking to. That's one more step for them, and one less secret lying around.

**Leavers are never deleted.** A deleted account loses its identity, and a new one with the same name doesn't get the old one's files back. Here they're switched off and moved. If they come back, they get the same account and the groups for their new department, not their old ones.

**The journal is written after every step.** If the computer stops halfway, the journal still says what really happened, and `undo` works from that.

**Undo isn't a time machine.** It uses the same rule as everything else: if someone has changed the account since, that step is refused and listed. Accounts it created stay, switched off and with no groups.

**Names that don't fit.** `Zoë O'Brien` becomes `zoe.obrien`. A name written only in Arabic can't become a sign-in name without choosing a spelling, and that's for the person to choose. So it's listed for someone to ask.

## What I'd want before using it at work

- A run on a copy of the real domain, comparing its plan with what the service desk would have done.
- The staff list delivered somewhere only HR can write to. Whoever can edit that file can give themselves access.
- The journals kept with the audit logs, because they show who was given what, and when.
