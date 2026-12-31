"""Send explicitly approved journal entries, preserving the same request ID on retries."""

import json
import os
from decimal import Decimal
from http.client import HTTPSConnection, HTTPException
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from backend.console.models import Journal


def payload(entry, accounts):
    lines = []
    if len(entry.entries) < 2 or sum(map(Decimal, entry.entries.values())) != 0:
        raise CommandError("Unbalanced journal.")
    used = set()
    for account, amount in entry.entries.items():
        account_id = accounts.get("QBO_" + account, "")
        if not account_id.isdigit() or account_id in used:
            raise CommandError("Check distinct account IDs in books.env.")
        used.add(account_id)
        number = Decimal(amount)
        if Decimal(str(float(number))) != number:
            raise CommandError("Cannot represent the amount with exact cents.")
        lines.append(
            dict(
                Amount=float(abs(number)),
                DetailType="JournalEntryLineDetail",
                JournalEntryLineDetail=dict(
                    PostingType="Debit" if number > 0 else "Credit",
                    AccountRef={"value": account_id},
                ),
            )
        )
    return dict(
        TxnDate=entry.date.isoformat(),
        PrivateNote=f"Fleet {entry.event} · {entry.invoice.number} · {entry.key}",
        Line=lines,
    )


def send(entry, realm, mode, token):
    host = (
        "quickbooks.api.intuit.com" if mode == "production" else "sandbox-quickbooks.api.intuit.com"
    )
    client = HTTPSConnection(host, timeout=20)
    try:
        client.request(
            "POST",
            f"/v3/company/{realm}/journalentry?requestid={entry.key}",
            json.dumps(entry.payload).encode(),
            {
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": "Bearer " + token,
            },
        )
        response = client.getresponse()
        if not 200 <= response.status < 300:
            raise ValueError(f"HTTP {response.status}")
        remote = json.loads(response.read(1048576))["JournalEntry"]["Id"]
        if not remote:
            raise ValueError
        return str(remote)
    finally:
        client.close()


class Command(BaseCommand):
    help = "Preview entries by default. Pass --send REALM to post to the configured company."

    def add_arguments(self, parser):
        parser.add_argument("--send")
        parser.add_argument("--limit", type=int, default=25)
        parser.add_argument("--retry", type=int, help="Reconciled failed journal ID to resubmit")

    def handle(self, *args, **options):
        mode = os.getenv("QBO_MODE", "sandbox")
        realm = os.getenv("QBO_REALM", "")
        target = f"{mode}/{realm}"
        token = os.getenv("QBO_ACCESS_TOKEN", "")
        if (
            mode not in ("sandbox", "production")
            or not realm.isdigit()
            or not 1 <= options["limit"] <= 500
        ):
            raise CommandError("Set QBO_MODE, QBO_REALM and a limit between 1 and 500.")
        if options["send"] is not None and (not token or options["send"] != realm):
            raise CommandError("Provide an access token and confirm the matching company ID.")
        if Journal.objects.exclude(target="").exclude(target=target).exists():
            raise CommandError(
                "Journals are bound to a different QuickBooks company or environment."
            )
        pending = Journal.objects.filter(remote_id="").order_by("pk")
        ids = list(pending.values_list("pk", flat=True)[: options["limit"]])
        for pk in ids:
            with transaction.atomic():
                entry = Journal.objects.select_for_update().get(pk=pk)
                if entry.remote_id:
                    continue
                if entry.target and entry.target != target:
                    raise CommandError("This entry is bound to another company.")
                detail = entry.payload or payload(entry, os.environ)
                if not options["send"]:
                    self.stdout.write(f"#{pk} {target} {entry.error} {json.dumps(detail)}")
                    continue
                if entry.error and options["retry"] != pk:
                    raise CommandError(f"Reconcile journal #{pk} in QuickBooks before retrying.")
                entry.target = target
                entry.payload = detail
                entry.error = "Unconfirmed. Reconcile before retry."
                entry.save(update_fields=["target", "payload", "error"])
            # Persist request identity before any external side effect.
            try:
                remote = send(entry, realm, mode, token)
            except (ValueError, KeyError, TypeError, HTTPException, OSError) as exc:
                raise CommandError(
                    f"Journal #{pk} unconfirmed ({type(exc).__name__}). Reconcile before retry."
                ) from None
            Journal.objects.filter(pk=pk).update(remote_id=remote, error="")
            self.stdout.write(f"Journal #{pk} posted as {remote}.")
