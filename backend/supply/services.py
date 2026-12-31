"""Transactional boundaries for the purchasing, inventory and receivables ledgers."""

from decimal import Decimal as D, ROUND_HALF_UP
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from backend.fleet.models import Part, ServiceEvent
from backend.fleet.operations import state, record, orders
from backend.purchasing.models import Purchase
from .models import Balance, Hold, Lot, Move, PO, POLine, Quote, Invoice, Payment


def require(test, message):
    if not test:
        raise ValidationError(message)


def units(item, amount, zero=False):
    require(amount > 0 or (zero and amount == 0), "Enter a positive quantity.")
    if item.unit in {"each", "sheet", "coil"}:
        require(amount == int(amount), f"Enter whole units for {item.unit}.")


@transaction.atomic
def place(user, data):
    ids = [q.pk for q in data["quotes"]]
    quotes = list(Quote.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
    require(quotes and len(quotes) == len(ids), "Choose valid quote lines.")
    for quote in quotes:
        require(
            not quote.expired and not hasattr(quote, "poline"),
            "A quote expired or was already ordered.",
        )
        require(
            quote.supplier_id == quotes[0].supplier_id,
            "Create a separate purchase order per supplier.",
        )
    po = PO.objects.create(
        supplier=quotes[0].supplier,
        number=data["number"],
        destination=data["destination"],
        expected=data["expected"],
        author=user,
    )
    POLine.objects.bulk_create([POLine(po=po, quote=q) for q in quotes])
    return po


@transaction.atomic
def stop(user, pk, reason):
    po = PO.objects.select_for_update().get(pk=pk)
    require(po.pending, "This order is already closed.")
    po.closed_at = timezone.now()
    po.closed_reason = reason
    po.closed_by = user
    po.save()


def update(balance, delta, held=0):
    balance.on_hand += delta
    balance.held += held
    require(
        0 <= balance.held <= balance.on_hand, "Insufficient available stock. Check reservations."
    )
    require(balance.on_hand < D("1e12"), "Stock exceeds storage limit.")
    changed = Balance.objects.filter(pk=balance.pk, version=balance.version).update(
        on_hand=balance.on_hand, held=balance.held, version=balance.version + 1
    )
    require(changed, "Stock changed. Refresh before submitting again.")
    balance.version += 1


def log(user, balance, kind, amount, delta, note, **kwargs):
    return Move.objects.create(
        author=user,
        balance=balance,
        kind=kind,
        quantity=amount,
        delta=delta,
        after=balance.on_hand,
        held_after=balance.held,
        note=note,
        **kwargs,
    )


@transaction.atomic
def receive(user, data, line_pk=None):
    qty = data["quantity"]
    line = supplier = purchase = None
    if line_pk:
        po = PO.objects.select_for_update().get(lines__pk=line_pk)
        line = POLine.objects.select_for_update().get(pk=line_pk)
        require(
            not po.closed_at and qty <= line.remaining,
            "Check remaining quantity. This PO may already be closed.",
        )
        site = po.destination
        item = line.quote.item
        supplier = po.supplier
        line.received += qty
        line.save(update_fields=["received"])
    else:
        site, item = data["site"], data["item"]
    units(item, qty)
    rate = ((data["amount"] + data["freight"]) / qty).quantize(D(".0001"), rounding=ROUND_HALF_UP)
    require(0 < rate < D("1e8"), "Unit cost must fit four decimals and eight whole digits.")
    if supplier and item.material_id:
        purchase = Purchase(
            supplier=supplier,
            material=item.material,
            stock=str(item),
            invoice=data["reference"],
            line=data["line_no"],
            purchase_date=data["date"],
            unit=item.unit,
            quantity=qty,
            total_mass_kg=data.get("weight"),
            amount=data["amount"],
            freight=data["freight"],
        )
        purchase.full_clean()
        purchase.save()
    else:
        require(not data.get("weight"), "Verified mass is for material-linked purchase lines only.")
    lot = Lot.objects.create(
        item=item,
        line=line,
        supplier=supplier,
        purchase=purchase,
        reference=data["reference"],
        line_no=data["line_no"],
        quantity=qty,
        amount=data["amount"],
        freight=data["freight"],
        rate=rate,
        author=user,
        document_date=data["date"],
    )
    balance = Balance.objects.create(lot=lot, site=site)
    update(balance, qty)
    log(user, balance, "receive" if line else "opening", qty, qty, lot.reference)
    return lot


@transaction.atomic
def move(user, pk, kind, data):
    amount = data["quantity"]
    note = data["note"]
    order = None
    if kind in ("reserve", "release", "issue", "return"):
        order = state(orders().select_for_update().get(pk=data["order"].pk))
        require(order.live, "This order is closed.")
        require(
            data["revision"] == (order.latest.pk if order.latest else 0),
            "Job scope changed. Check the latest revision.",
        )
    # Acquire the lot lock before site locks, including reverse-direction transfers.
    Lot.objects.select_for_update(of=("self",)).get(balances__pk=pk)
    balance = Balance.objects.select_for_update().get(pk=pk)
    require(
        data["version"] == balance.version, "Stock changed since opening the form. Refresh first."
    )
    item = balance.lot.item
    units(item, amount, zero=kind == "count")
    if kind == "count":
        delta = amount - balance.on_hand
        update(balance, delta)
        return log(user, balance, kind, amount, delta, note)
    if kind == "transfer":
        site = data["destination"]
        require(site != balance.site, "Choose a different destination.")
        update(balance, -amount)
        target, _ = Balance.objects.select_for_update().get_or_create(lot=balance.lot, site=site)
        update(target, amount)
        log(user, target, kind, amount, amount, note, destination=balance.site)
        return log(user, balance, kind, amount, -amount, note, destination=site)
    if kind == "vendor return":
        require(balance.lot.supplier_id, "Select a supplier receipt lot.")
        returned = sum(m.quantity for m in Move.objects.filter(balance__lot=balance.lot, kind=kind))
        require(returned + amount <= balance.lot.quantity, "Returns exceed the original receipt.")
        update(balance, -amount)
        return log(user, balance, kind, amount, -amount, note)
    require(order is not None, "Unknown movement.")
    existing = Hold.objects.select_for_update().filter(order=order, balance=balance).first()
    reserved = existing.quantity if existing else D(0)
    if kind in ("reserve", "release", "issue"):
        change = {"reserve": amount, "release": -amount, "issue": -min(amount, reserved)}[kind]
        require(reserved + change >= 0, "Release no more than this job's reservation.")
        delta = -amount if kind == "issue" else D(0)
        update(balance, delta, change)
        if existing or change:
            Hold.objects.update_or_create(
                order=order, balance=balance, defaults={"quantity": reserved + change}
            )
        if kind != "issue":
            return log(user, balance, kind, amount, delta, note, order=order)
        require(
            order.stage == "started",
            "Issue stock only after approval and start of the current revision.",
        )
        part = Part(
            order=order,
            description=f"{item.sku} · {item.description}",
            quantity=amount,
            unit=item.unit,
            unit_cost=balance.lot.rate,
        )
        part.full_clean()
        part.save()
        event = log(user, balance, kind, amount, delta, note, order=order, part=part)
        record(
            order, user, "part", part.description, part.cost, movement=event.pk, lot=balance.lot_id
        )
        return event
    require(kind == "return", "Unknown movement.")
    issue = Move.objects.select_for_update().get(
        pk=data["original"].pk, order=order, balance=balance, kind="issue"
    )
    require(issue.part_id and amount <= issue.remaining, "Return exceeds unreturned job quantity.")
    part = issue.part
    before = part.cost
    part.quantity -= amount
    credit = before - part.cost
    if part.quantity:
        part.save(update_fields=["quantity"])
    else:
        part.delete()
    update(balance, amount)
    event = log(user, balance, kind, amount, amount, note, order=order, original=issue)
    record(
        order,
        user,
        "part",
        f"Returned {amount:g} {item.unit} · {item.sku}",
        -credit,
        movement=event.pk,
    )
    return event


@transaction.atomic
def invoice(user, pk, data):
    close = ServiceEvent.objects.select_for_update().get(pk=pk, kind="complete")
    require(not close.invoices.exists(), "This job is already billed.")
    order = close.order
    require(
        timezone.localdate() >= data["issued"] >= timezone.localtime(close.created).date(),
        "Use a date from closeout through today.",
    )
    require(data["due"] >= data["issued"], "Due date precedes issue date.")
    bill = Invoice.objects.create(
        author=user,
        close=close,
        number=close.note,
        customer=order.unit.customer.name,
        unit=order.unit.number,
        scope=data["scope"],
        issued=data["issued"],
        due=data["due"],
        subtotal=close.amount,
        tax=data["tax"],
        cost=D(close.data["cost"]),
    )

    from backend.console.finance import journal

    journal(bill, user, "Invoice", bill.pk, bill.issued, bill.subtotal, bill.tax, 0)
    return bill


@transaction.atomic
def collect(user, pk, data):
    bill = Invoice.objects.select_for_update().get(pk=pk)
    require(
        0 < data["amount"] <= bill.outstanding,
        "Enter a positive amount up to the remaining balance.",
    )
    require(
        bill.issued <= data["received"] <= timezone.localdate(),
        "Check payment date against invoice and today.",
    )
    payment = Payment.objects.create(invoice=bill, author=user, **data)
    bill.paid += data["amount"]
    bill.save(update_fields=["paid"])
    from backend.console.finance import journal

    journal(bill, user, "Payment", payment.pk, payment.received, 0, 0, payment.amount)
