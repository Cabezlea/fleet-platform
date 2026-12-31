"""Inventory is valued by receipt lot. A transfer never creates a new cost basis."""

from decimal import Decimal, ROUND_HALF_UP
from django.db import models
from django.db.models import Q, F
from django.utils import timezone

PROTECT = models.PROTECT
D = Decimal


def cash(value):
    return value.quantize(D(".01"), rounding=ROUND_HALF_UP)


def qty(**kw):
    return models.DecimalField(max_digits=15, decimal_places=3, **kw)


def money(**kw):
    return models.DecimalField(max_digits=18, decimal_places=2, **kw)


def link(target, **kw):
    return models.ForeignKey(target, on_delete=PROTECT, **kw)


class Stamp(models.Model):
    created = models.DateTimeField(auto_now_add=True)
    author = link("auth.User")

    class Meta:
        abstract = True


class Site(models.Model):
    name = models.CharField(max_length=90, unique=True, db_collation="nocase")
    kind = models.CharField(
        max_length=20,
        choices=[
            ("shop", "Shop"),
            ("truck", "Service truck"),
            ("yard", "Yard"),
            ("other", "Other"),
        ],
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Item(models.Model):
    sku = models.CharField(max_length=55, unique=True, db_collation="nocase")
    description = models.CharField(max_length=140)
    unit = models.CharField(
        max_length=10,
        choices=[
            ("each", "Each"),
            ("sheet", "Sheet"),
            ("lb", "Pound"),
            ("kg", "Kilogram"),
            ("ft", "Foot"),
            ("ft2", "Square foot"),
            ("coil", "Coil"),
        ],
    )
    material = link("purchasing.Material", null=True, blank=True)
    minimum = qty(
        default=0, help_text="Company-wide available stock threshold, in the selected unit."
    )

    class Meta:
        ordering = ["sku"]

    def __str__(self):
        return f"{self.sku} · {self.description} ({self.unit})"


class Quote(Stamp):
    supplier = link("purchasing.Supplier")
    reference = models.CharField(max_length=100)
    item = link(Item)
    quantity = qty()
    price = money(help_text="Entire line before freight, USD")
    freight = money(default=0, help_text="Freight allocated to this line, USD")
    expires = models.DateField(null=True, blank=True)
    lead_days = models.PositiveIntegerField(null=True, blank=True)

    @property
    def landed(self):
        return self.price + self.freight

    @property
    def rate(self):
        return self.landed / self.quantity

    @property
    def expired(self):
        return self.expires and self.expires < timezone.localdate()

    def __str__(self):
        return f"{self.supplier} / {self.reference} · {self.item.sku} · {self.quantity:g} {self.item.unit} · ${self.rate:.4f}/unit"


class PO(Stamp):
    number = models.CharField(max_length=64, unique=True, db_collation="nocase")
    supplier = link("purchasing.Supplier")
    destination = link(Site)
    expected = models.DateField(null=True, blank=True)
    closed_reason = models.CharField(max_length=300, blank=True)
    closed_by = link("auth.User", null=True, related_name="+")
    closed_at = models.DateTimeField(null=True)

    @property
    def pending(self):
        return not self.closed_at and any(line.remaining for line in self.lines.all())

    @property
    def phase(self):
        if self.closed_at:
            return "Stopped"
        if not self.pending:
            return "Received"
        return "Partial" if any(line.received for line in self.lines.all()) else "Ordered"

    @property
    def overdue(self):
        return self.pending and self.expected and self.expected < timezone.localdate()

    @property
    def total(self):
        return sum(line.quote.landed for line in self.lines.all())

    def __str__(self):
        return self.number


class POLine(models.Model):
    po = link(PO, related_name="lines")
    quote = models.OneToOneField(Quote, on_delete=PROTECT)
    received = qty(default=0)

    @property
    def remaining(self):
        return self.quote.quantity - self.received


class Lot(Stamp):
    document_date = models.DateField(default=timezone.localdate)
    """Vendor invoice row or documented opening balance."""
    item = link(Item)
    line = link(POLine, null=True, related_name="receipts")
    supplier = link("purchasing.Supplier", null=True)
    reference = models.CharField(max_length=90, db_collation="nocase")
    line_no = models.PositiveIntegerField(default=1)
    quantity = qty()
    amount = money()
    freight = money(default=0)
    rate = models.DecimalField(max_digits=12, decimal_places=4)
    purchase = models.OneToOneField("purchasing.Purchase", on_delete=PROTECT, null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["supplier", "reference", "line_no"], name="vendor_receipt_once"
            ),
            models.UniqueConstraint(
                fields=["item", "reference", "line_no"],
                condition=Q(line__isnull=True),
                name="opening_once",
            ),
        ]


class Balance(models.Model):
    lot = link(Lot, related_name="balances")
    site = link(Site)
    on_hand = qty(default=0)
    held = qty(default=0)
    version = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["lot", "site"], name="one_balance"),
            models.CheckConstraint(
                condition=Q(held__gte=0, on_hand__gte=F("held")), name="stock_coverage"
            ),
        ]

    @property
    def available(self):
        return self.on_hand - self.held

    @property
    def value(self):
        return cash(self.on_hand * self.lot.rate)

    def __str__(self):
        return f"{self.lot.item.sku} / {self.site} · lot {self.lot_id}"


class Hold(models.Model):
    balance = link(Balance, related_name="holds")
    order = link("fleet.WorkOrder", related_name="holds")
    quantity = qty(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["order", "balance"], name="one_job_hold"),
            models.CheckConstraint(condition=Q(quantity__gte=0), name="nonnegative_hold"),
        ]


class Move(Stamp):
    balance = link(Balance, related_name="moves")
    destination = link(Site, null=True)
    order = link("fleet.WorkOrder", null=True, related_name="stock_moves")
    kind = models.CharField(
        max_length=20,
        choices=[
            (i, i.title())
            for i in (
                "opening",
                "receive",
                "reserve",
                "release",
                "transfer",
                "issue",
                "return",
                "count",
                "vendor return",
            )
        ],
    )
    quantity = qty()
    delta = qty()
    after = qty()
    held_after = qty()
    note = models.CharField(max_length=300)
    part = models.OneToOneField("fleet.Part", on_delete=models.SET_NULL, null=True)
    original = link("self", null=True, related_name="returns")

    @property
    def remaining(self):
        return self.quantity - sum(r.quantity for r in self.returns.all())


class Invoice(Stamp):
    close = models.ForeignKey("fleet.ServiceEvent", on_delete=PROTECT, related_name="invoices")
    replaces = models.OneToOneField(
        "self", on_delete=PROTECT, null=True, related_name="replacement"
    )
    number = models.CharField(max_length=100, unique=True, db_collation="nocase")
    customer = models.CharField(max_length=180)
    unit = models.CharField(max_length=60)
    scope = models.TextField()
    issued = models.DateField()
    due = models.DateField()
    subtotal = money()
    tax = money(default=0)
    cost = money()
    paid = money(default=0)
    credited = money(default=0)
    tax_credited = money(default=0)
    voided = models.BooleanField(default=False)

    @property
    def net(self):
        return self.subtotal - self.credited

    @property
    def net_tax(self):
        return self.tax - self.tax_credited

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(paid__gte=0, paid__lte=F("subtotal") + F("tax")), name="payment_bounds"
            ),
            models.UniqueConstraint(
                fields=["close"], condition=Q(voided=False), name="one_live_invoice_per_close"
            ),
            models.CheckConstraint(
                condition=Q(
                    credited__gte=0,
                    credited__lte=F("subtotal"),
                    tax_credited__gte=0,
                    tax_credited__lte=F("tax"),
                    paid__lte=F("subtotal") + F("tax") - F("credited") - F("tax_credited"),
                ),
                name="adjusted_invoice_bounds",
            ),
        ]

    @property
    def total(self):
        return self.net + self.net_tax

    @property
    def outstanding(self):
        return self.total - self.paid

    @property
    def late_days(self):
        return max(0, (timezone.localdate() - self.due).days) if self.outstanding else 0

    @property
    def profit(self):
        return self.net - self.cost

    @property
    def margin(self):
        return self.profit * 100 / self.net if self.net else None


class Payment(Stamp):
    invoice = link(Invoice, related_name="payments")
    reference = models.CharField(max_length=100, db_collation="nocase")
    amount = money()
    received = models.DateField(default=timezone.localdate)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["invoice", "reference"], name="one_payment_ref")
        ]


class Submission(Stamp):
    token = models.UUIDField(unique=True)

    class Meta:
        permissions = [
            ("operate_service", "Manage service desk and bid reviews"),
            ("operate_supply", "Manage purchasing and inventory"),
            ("operate_billing", "Manage invoices and payments"),
            ("view_performance", "View management reports"),
        ]


class PortalAccess(models.Model):
    user = models.OneToOneField("auth.User", on_delete=models.CASCADE)
    customer = link("fleet.Customer")
    enabled = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "Customer portal access"

    def __str__(self):
        return f"{self.user} · {self.customer}"
