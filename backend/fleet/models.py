from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class Customer(models.Model):
    name = models.CharField(max_length=180, unique=True, db_collation="nocase")
    contact = models.CharField(max_length=120, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)

    def __str__(self):
        return self.name


class Unit(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="units")
    number = models.CharField("Unit number", max_length=60, db_collation="nocase")
    kind = models.CharField(max_length=24, choices=[
        ("van", "Dry van"), ("heavy", "Heavy haul"), ("tank", "Tanker"),
        ("reefer", "Refrigerated trailer"), ("flat", "Flatbed"),
        ("tractor", "Tractor"), ("truck", "Truck"), ("other", "Other equipment"),
    ])
    vin = models.CharField("VIN or serial", max_length=80, blank=True, null=True,
                           unique=True, db_collation="nocase")
    make = models.CharField(max_length=80, blank=True)
    model = models.CharField(max_length=80, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["customer", "number"],
                                                name="unique_customer_unit")]

    def __str__(self):
        return f"{self.customer} / {self.number}"


class WorkOrder(models.Model):
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT, related_name="orders")
    reference = models.CharField("Work order number", max_length=64, unique=True, db_collation="nocase")
    opened = models.DateField(default=timezone.localdate)
    status = models.CharField(max_length=20, default="open", choices=[
        ("open", "Open"), ("pending", "Awaiting approval"), ("active", "In progress"),
        ("completed", "Completed"), ("cancelled", "Cancelled"),
    ])
    completed = models.DateField(blank=True, null=True)
    repair_code = models.CharField(max_length=90, db_collation="nocase",
        help_text="Use the same component and fault code for recurring issues on this unit.")
    complaint = models.TextField()
    diagnosis = models.TextField(blank=True)
    correction = models.TextField(blank=True)
    plate_estimate = models.ForeignKey("purchasing.PlateEstimate", null=True, blank=True,
        on_delete=models.PROTECT, help_text="Reference only. Enter actual material usage under parts.")

    class Meta:
        ordering = ["-opened", "-pk"]
        indexes = [models.Index(fields=["unit", "repair_code", "status"], name="unit_issue_status")]

    def __str__(self):
        return f"{self.reference} · {self.unit}"

    def clean(self):
        if self.status == "completed":
            if not self.completed or not self.correction.strip():
                raise ValidationError("Completion requires a completion date and work performed.")
            if self.opened and self.completed < self.opened:
                raise ValidationError("Completion cannot precede the opening date.")
            if self.completed > timezone.localdate():
                raise ValidationError("Completion cannot be in the future.")
        elif self.completed:
            raise ValidationError("Only completed orders can have a completion date.")

    @property
    def previous_repairs(self):
        if not self.unit_id or not self.opened:
            return 0
        return WorkOrder.objects.filter(
            unit_id=self.unit_id, repair_code=self.repair_code,
            status="completed", completed__lte=self.opened,
        ).exclude(pk=self.pk).count()

    @property
    def hours(self):
        return sum((entry.hours for entry in self.labor.all()), Decimal(0))

    @property
    def direct_cost(self):
        entries = [*self.parts.all(), *self.labor.all()]
        return sum((entry.cost for entry in entries), Decimal(0)) if entries else None


class Part(models.Model):
    order = models.ForeignKey(WorkOrder, related_name="parts", on_delete=models.CASCADE)
    description = models.CharField("Part number / description", max_length=200)
    quantity = models.DecimalField(max_digits=11, decimal_places=3, validators=[MinValueValidator(Decimal("0.001"))])
    unit = models.CharField("Unit of measure", max_length=24, default="each")
    unit_cost = models.DecimalField("Cost per unit USD", max_digits=12, decimal_places=4, validators=[MinValueValidator(0)])

    @property
    def cost(self):
        return (self.quantity * self.unit_cost).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class Labor(models.Model):
    order = models.ForeignKey(WorkOrder, related_name="labor", on_delete=models.CASCADE)
    technician = models.CharField(max_length=100)
    hours = models.DecimalField("Actual hours", max_digits=7, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    hourly_cost = models.DecimalField("Internal cost per hour USD", max_digits=9, decimal_places=2, validators=[MinValueValidator(0)])

    @property
    def cost(self):
        return (self.hours * self.hourly_cost).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class BidRevision(models.Model):
    """Append-only review of a fixed external bid against one complete scope."""
    order = models.ForeignKey(WorkOrder, related_name="reviews", on_delete=models.PROTECT)
    number = models.PositiveIntegerField()
    estimate = models.OneToOneField("purchasing.FabricationEstimate", on_delete=models.PROTECT)
    author = models.ForeignKey("auth.User", on_delete=models.PROTECT)
    created = models.DateTimeField(auto_now_add=True)
    reason = models.CharField(max_length=250)
    bid = models.DecimalField(max_digits=14, decimal_places=2)
    target = models.DecimalField(max_digits=5, decimal_places=2)
    basis = models.CharField(max_length=12)
    details = models.JSONField()
    material_cost = models.DecimalField(max_digits=24, decimal_places=2)
    cost = models.DecimalField(max_digits=24, decimal_places=2)

    class Meta:
        ordering = ["-number"]
        constraints = [models.UniqueConstraint(fields=["order", "number"], name="order_revision")]

    @property
    def margin(self):
        return (self.bid - self.cost) * 100 / self.bid

    @property
    def below_target(self):
        return self.bid * (100 - self.target) < self.cost * 100

    @property
    def required_bid(self):
        from decimal import ROUND_CEILING
        return (self.cost * 100 / (100 - self.target)).quantize(Decimal(".01"), rounding=ROUND_CEILING)

    @property
    def increase(self):
        return max(Decimal(0), self.required_bid - self.bid)


class ServiceEvent(models.Model):
    """Recorded decisions and cost entries, sequenced within a work order."""
    order = models.ForeignKey(WorkOrder, related_name="events", on_delete=models.PROTECT)
    revision = models.ForeignKey(BidRevision, on_delete=models.PROTECT, null=True)
    author = models.ForeignKey("auth.User", on_delete=models.PROTECT)
    sequence = models.PositiveIntegerField()
    created = models.DateTimeField(auto_now_add=True)
    kind = models.CharField(max_length=16, choices=[
        ("intake", "Order opened"), ("proposal", "Price proposed"),
        ("approved", "Approval recorded"), ("declined", "Decline recorded"),
        ("started", "Work started"), ("part", "Part posted"),
        ("labor", "Labor posted"), ("expense", "Expense posted"),
        ("complete", "Job closed"), ("cancel", "Order cancelled")])
    note = models.TextField()
    amount = models.DecimalField(max_digits=24, decimal_places=2, null=True)
    data = models.JSONField(default=dict)

    class Meta:
        ordering = ["-sequence"]
        constraints = [models.UniqueConstraint(fields=["order", "sequence"], name="order_event_sequence")]
