from backend.supply.forms import Bill
from decimal import Decimal as D
from django import forms
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from backend.supply.models import Invoice
from backend.supply.services import require
from .models import Correction, Journal


def journal(bill, user, kind, pk, date, sales, tax, cash):
    signed = {"CLEARING": sales + tax - cash, "SALES": -sales, "TAX": -tax, "CASH": cash}
    Journal.objects.create(
        author=user,
        invoice=bill,
        event=f"{kind} #{pk}",
        date=date,
        entries={account: str(value) for account, value in signed.items() if value},
    )


class Adjust(forms.Form):
    kind = forms.ChoiceField(choices=Correction._meta.get_field("kind").choices)
    reference = forms.CharField(max_length=90, label="Unique correction or refund reference")
    explanation = forms.CharField(max_length=500)
    sales = forms.DecimalField(
        max_digits=14, decimal_places=2, min_value=0, initial=0, label="Sales credit ($)"
    )
    tax = forms.DecimalField(
        max_digits=14, decimal_places=2, min_value=0, initial=0, label="Tax credit ($)"
    )
    cash = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=0,
        initial=0,
        label="Refund or payment reversal ($)",
    )
    payment = forms.ChoiceField(required=False, label="Original payment for cash adjustments")
    confirm = forms.BooleanField(
        label="I verified the correction and any external refund has already been paid."
    )

    def __init__(self, bill, *args):
        super().__init__(*args)
        self.fields["payment"].choices = [("", "None")] + [
            (p.pk, f"{p.reference} · ${p.amount}") for p in bill.payments.all()
        ]


@transaction.atomic
def adjust(user, pk, data):
    bill = Invoice.objects.select_for_update().get(pk=pk)
    require(not bill.voided, "Invoice already voided.")
    kind = data["kind"]
    sales, tax, cash = data["sales"], data["tax"], data["cash"]
    require(min(sales, tax, cash) >= 0, "Negative adjustments are not allowed.")
    payment = None
    if kind == "void":
        require(
            bill.paid == 0 and not (cash or tax or sales),
            "Reverse or refund payments first. Leave amounts at zero for a void.",
        )
        sales, tax = bill.net, bill.net_tax
        bill.voided = True
    elif kind == "credit":
        require(not cash and sales + tax > 0, "Enter a sales or tax credit with no cash movement.")
    elif kind == "refund":
        require(cash > 0 and cash == sales + tax, "Refund must match the sales and tax credit.")
    else:
        require(
            kind == "reverse" and not (sales or tax) and cash > 0,
            "Only enter the incorrect payment amount for a reversal.",
        )
    if not cash:
        require(
            not data.get("payment"), "Clear the payment selection for a non-cash credit or void."
        )
    if cash:
        payment = bill.payments.filter(pk=data.get("payment") or None).first()
        require(payment is not None, "Choose the original payment.")
        used = Correction.objects.filter(payment=payment).aggregate(amount=Sum("cash"))[
            "amount"
        ] or D(0)
        require(cash <= payment.amount - used, "Amount exceeds the unused portion of this payment.")
    require(
        sales <= bill.net
        and tax <= bill.net_tax
        and 0 <= bill.paid - cash <= bill.total - sales - tax,
        "Adjustment exceeds the balance. Check credit, tax and paid amounts.",
    )
    bill.credited += sales
    bill.tax_credited += tax
    bill.paid -= cash
    bill.save()
    adj = Correction.objects.create(
        author=user,
        invoice=bill,
        payment=payment,
        kind=kind,
        sales=sales,
        tax=tax,
        cash=cash,
        reference=data["reference"],
        explanation=data["explanation"],
    )
    if cash or sales or tax:
        journal(bill, user, kind.title(), adj.pk, timezone.localdate(), -sales, -tax, -cash)
    return adj


class Replacement(Bill):
    number = forms.CharField(max_length=100, label="Replacement invoice number")
    subtotal = forms.DecimalField(
        max_digits=14, decimal_places=2, min_value=D("0.01"), label="Corrected subtotal ($)"
    )
    field_order = ["number", "issued", "due", "scope", "subtotal", "tax"]


@transaction.atomic
def reissue(user, pk, data):
    original = Invoice.objects.select_for_update().get(pk=pk)
    require(
        original.voided and not hasattr(original, "replacement"),
        "Only an unreplaced void can be reissued.",
    )
    require(
        original.issued <= data["issued"] <= timezone.localdate() and data["due"] >= data["issued"],
        "Check issue and due dates.",
    )
    require(
        0 < data["subtotal"] <= original.close.amount and data["tax"] >= 0,
        "Check tax and the authorized closeout amount.",
    )
    require(not Invoice.objects.filter(number=data["number"]).exists(), "Use a new invoice number.")
    bill = Invoice.objects.create(
        author=user,
        replaces=original,
        close=original.close,
        customer=original.customer,
        unit=original.unit,
        cost=original.cost,
        number=data["number"],
        issued=data["issued"],
        due=data["due"],
        subtotal=data["subtotal"],
        tax=data["tax"],
        scope=data["scope"],
    )
    journal(bill, user, "Invoice", bill.pk, bill.issued, bill.subtotal, bill.tax, 0)
    return bill
