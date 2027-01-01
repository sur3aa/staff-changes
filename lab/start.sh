#!/bin/bash
# Builds the domain the first time, then runs it.
set -euo pipefail
base="DC=lab,DC=test"
if [ ! -f /var/lib/samba/private/sam.ldb ]; then
  samba-tool domain provision --realm=LAB.TEST --domain=LAB --server-role=dc --dns-backend=SAMBA_INTERNAL \
    --host-name=dc1 --adminpass="$ADMIN_PASSWORD" >/dev/null
  for ou in Staff Leavers Access; do samba-tool ou add "OU=$ou"; done
  for g in "All Staff" "Finance Files" "Invoices App" "Sales Files" "CRM App" "IT Files" "Ticket System"; do
    samba-tool group add "$g" --groupou="OU=Access"
  done
  # The tool's own account. It can manage these three folders and nothing else.
  samba-tool user create svc-staffchanges "$TOOL_PASSWORD"
  sid=$(samba-tool user show svc-staffchanges --attributes=objectSid | sed -n 's/^objectSid: //p')
  for ou in Staff Leavers Access; do
    samba-tool dsacl set --action=allow --objectdn="OU=$ou,$base" --sddl="(A;CI;GA;;;$sid)" >/dev/null
  done
fi
exec samba --foreground --no-process-group --debug-stdout
