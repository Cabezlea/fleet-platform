from uuid import uuid4
from django.db import models
from backend.supply.models import Stamp, link, money


class Correction(Stamp):
    invoice = link("supply.Invoice", related_name="corrections")
    payment = link("supply.Payment", null=True)
    kind = models.CharField(
        max_length=20,
        choices=[
            ("credit", "Credit memo"),
            ("refund", "Credit and refund"),
            ("reverse", "Reverse payment"),
            ("void", "Void remaining invoice"),
        ],
    )
    reference = models.CharField(max_length=90, db_collation="nocase")
    explanation = models.CharField(max_length=500)
    sales = money()
    tax = money()
    cash = money()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["invoice", "reference"], name="unique_correction")
        ]


class Journal(Stamp):
    """A durable, one-way QuickBooks journal outbox. Historical imports stay out."""

    invoice = link("supply.Invoice", related_name="journals")
    event = models.CharField(max_length=90, unique=True)
    key = models.UUIDField(default=uuid4, unique=True)
    date = models.DateField()
    entries = models.JSONField()
    remote_id = models.CharField(max_length=100, blank=True)
    error = models.CharField(max_length=200, blank=True)
    target = models.CharField(max_length=200, blank=True)
    payload = models.JSONField(default=dict)


class LoginBucket(models.Model):
    source = models.CharField(max_length=64, primary_key=True)
    window = models.BigIntegerField(db_index=True)
    attempts = models.PositiveIntegerField()
