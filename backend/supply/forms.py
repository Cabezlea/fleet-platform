from decimal import Decimal as D
from django import forms
from django.utils import timezone
from backend.fleet.models import WorkOrder
from backend.purchasing.models import Supplier
from .models import Item, Site, Quote, PO, Move, Payment
from .services import units


class Date(forms.DateInput):
    input_type = "date"


def money_field(label, minimum="0.01"):
    return forms.DecimalField(label=label, min_value=D(minimum), max_digits=13, decimal_places=2)


def quantity(label="Quantity", minimum=".001"):
    return forms.DecimalField(label=label, min_value=D(minimum), decimal_places=3, max_digits=11)


class ItemForm(forms.ModelForm):
    class Meta:
        model = Item
        fields = ("sku", "description", "unit", "material", "minimum")
        labels = {
            "sku": "Part number / SKU",
            "unit": "Purchase and issue unit",
            "material": "CAD material (optional)",
            "minimum": "Reorder point",
        }

    def clean(self):
        data = super().clean()
        if data.get("unit") and data.get("minimum") is not None:
            units(Item(unit=data["unit"]), data["minimum"], zero=True)
        return data


class SiteForm(forms.ModelForm):
    class Meta:
        model = Site
        fields = ("name", "kind")


class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ("name",)


class QuoteForm(forms.ModelForm):
    quantity = quantity()
    price = money_field("Total quoted line cost ($)")
    freight = money_field("Allocated freight ($)", "0")

    class Meta:
        model = Quote
        fields = (
            "supplier",
            "reference",
            "item",
            "quantity",
            "price",
            "freight",
            "expires",
            "lead_days",
        )
        widgets = {"expires": Date()}
        labels = {"reference": "Supplier quote and line reference"}

    def clean(self):
        data = super().clean()
        if data.get("item") and data.get("quantity"):
            units(data["item"], data["quantity"])
        return data


class POForm(forms.Form):
    number = forms.CharField(max_length=64, label="Purchase order number")
    destination = forms.ModelChoiceField(queryset=Site.objects.all())
    expected = forms.DateField(required=False, widget=Date())
    quotes = forms.ModelMultipleChoiceField(
        label="Quote lines · one supplier per order",
        queryset=Quote.objects.none(),
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["quotes"].queryset = (
            Quote.objects.filter(poline__isnull=True)
            .exclude(expires__lt=timezone.localdate())
            .select_related("supplier", "item")
            .order_by("supplier__name", "-pk")
        )


class StopForm(forms.Form):
    reason = forms.CharField(max_length=300, label="Why is the remaining quantity being cancelled?")


class Receipt(forms.Form):
    date = forms.DateField(widget=Date(), initial=timezone.localdate, label="Document date")
    reference = forms.CharField(max_length=90, label="Supplier invoice number")
    line_no = forms.IntegerField(min_value=1, initial=1, label="Document line number")
    quantity = quantity("Quantity received this delivery")
    amount = money_field("Line total before freight ($)")
    freight = money_field("Allocated freight ($)", "0")
    weight = forms.DecimalField(
        required=False,
        min_value=D(".0001"),
        max_digits=14,
        decimal_places=4,
        label="Verified total mass (kg) for non-weight material units only",
    )

    def clean_date(self):
        date = self.cleaned_data["date"]
        if date > timezone.localdate():
            raise forms.ValidationError("Future receipts cannot be posted.")
        return date


class Opening(Receipt):
    weight = None
    item = forms.ModelChoiceField(queryset=Item.objects.all())
    site = forms.ModelChoiceField(queryset=Site.objects.all())
    reference = forms.CharField(max_length=90, label="Opening count / document reference")
    field_order = ("item", "site", "date", "reference", "line_no", "quantity", "amount", "freight")


class Movement(forms.Form):
    version = forms.IntegerField(widget=forms.HiddenInput)
    quantity = quantity()
    note = forms.CharField(max_length=300, label="Reason / document reference")

    def __init__(self, balance, kind, order, *args):
        super().__init__(*args)
        self.fields["version"].initial = balance.version
        if kind == "count":
            self.fields["quantity"] = quantity("Physical count for this lot at this location", "0")
        if kind == "transfer":
            self.fields["destination"] = forms.ModelChoiceField(
                queryset=Site.objects.exclude(pk=balance.site_id)
            )
        if order:
            self.fields["revision"] = forms.IntegerField(
                widget=forms.HiddenInput, initial=order.latest.pk if order.latest else 0
            )
            if kind == "return":

                class Issue(forms.ModelChoiceField):
                    def label_from_instance(self, m):
                        return f"#{m.pk} · {m.created.date()} · {m.remaining:g} still issued"

                self.fields["original"] = Issue(
                    label="Original issue",
                    queryset=Move.objects.filter(
                        order=order, balance=balance, kind="issue", part__isnull=False
                    ).prefetch_related("returns"),
                )


class Bill(forms.Form):
    issued = forms.DateField(widget=Date(), initial=timezone.localdate)
    due = forms.DateField(widget=Date(), label="Due date")
    scope = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 4}), label="Customer-facing work performed"
    )
    tax = money_field("Verified tax amount ($)", "0")


class Pay(forms.Form):
    received = forms.DateField(widget=Date(), initial=timezone.localdate)
    reference = forms.CharField(max_length=100, label="Payment reference")
    amount = money_field("Amount received ($)")
