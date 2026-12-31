from backend.console.forms_api import JsonResponse, schema
from decimal import Decimal, ROUND_HALF_UP

from django import forms
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from backend.purchasing.models import FabricationEstimate, Purchase
from .models import BidRevision, WorkOrder


class ReviewForm(forms.Form):
    previous = forms.IntegerField(widget=forms.HiddenInput)
    reason = forms.CharField(label="Revision note", max_length=250)
    bid = forms.DecimalField(label="Original customer bid, USD before tax", max_digits=14,
                             decimal_places=2, min_value=Decimal(".01"))
    target = forms.DecimalField(label="Target margin (%)", max_digits=5, decimal_places=2,
                                min_value=0, max_value=Decimal("99.99"))
    basis = forms.ChoiceField(label="Material costing", choices=[
        ("stock", "Quoted stock · use batch stock lines and credits"),
        ("net", "CAD net mass · use selected landed purchase rates")])
    confirmed = forms.BooleanField(label="I checked scope, quantities, stock suitability and freight. This estimate covers the entire bid.")

    def __init__(self, estimate, latest, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["previous"].initial = latest.number if latest else 0
        if latest:
            del self.fields["bid"], self.fields["target"]
        self.groups = {}
        if estimate.drawing_id:
            bodies = {b.number: b for b in estimate.drawing.bodies.all()}
            for entry in estimate.body_snapshot:
                body = bodies[entry["solid"]]
                key = f"rate_{body.material_id}"
                group = self.groups.setdefault(key, {"material": entry["material"], "kg": Decimal(0)})
                group["kg"] += Decimal(entry["batch_kg"])
                self.fields[key] = forms.ModelChoiceField(
                    label=f'{entry["material"]} · {group["kg"]:f} kg (CAD net only)',
                    required=False, queryset=Purchase.objects.filter(
                        material_id=body.material_id, purchase_date__lte=timezone.localdate()
                    ).select_related("supplier", "material"))
        if not self.groups:
            self.fields["basis"].choices = self.fields["basis"].choices[:1]

    def calculate(self, estimate):
        data = self.cleaned_data
        lines = list(estimate.lines.all())
        stock = [line for line in lines if line.category in ("Stock", "Remnant credit")]
        remaining = sum((line.amount for line in lines if line not in stock), Decimal(0))
        details = {"rates": [], "kg": str(sum(g["kg"] for g in self.groups.values())) if self.groups else None,
                   "other": str(remaining)}
        if any(line.valid_until and line.valid_until < timezone.localdate() for line in lines):
            raise forms.ValidationError("A price has expired. Create an updated estimate.")
        if data["basis"] == "stock":
            if not any(line.category == "Stock" for line in stock):
                raise forms.ValidationError("Add a Stock line to a new estimate or select CAD net.")
            if any(data[key] for key in self.groups):
                raise forms.ValidationError("Clear purchase selections for quoted stock.")
            material = sum(line.amount for line in stock)
        else:
            if stock:
                raise forms.ValidationError("CAD net requires an estimate without Stock or Remnant credit lines to avoid double counting.")
            material = Decimal(0)
            for key, group in self.groups.items():
                purchase = data[key]
                if not purchase or not purchase.price_per_kg or group["kg"] <= 0:
                    raise forms.ValidationError("Choose a purchase with verified mass for each material. Check model mass.")
                material += group["kg"] * purchase.price_per_kg
                details["rates"].append({"source": str(purchase), "id": purchase.pk,
                                         "kg": str(group["kg"]), "usd_kg": str(purchase.price_per_kg)})
            material = material.quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
        if material < 0 or not 0 < material + remaining < Decimal("1e22"):
            raise forms.ValidationError("Check material credits and total cost.")
        return material, material + remaining, details


@staff_member_required
@transaction.atomic
def desk(request, pk=None):
    if not request.user.has_perm("supply.operate_service"):
        raise PermissionDenied("Service Desk access required.")
    orders = WorkOrder.objects.select_related("unit__customer").order_by("-opened", "-pk")
    if pk is None:
        query = request.GET.get("q", "").strip()
        if query:
            orders = orders.filter(Q(reference__icontains=query) | Q(unit__number__icontains=query) |
                                   Q(unit__customer__name__icontains=query) | Q(unit__vin__icontains=query))
        return render(request, "fleet/desk.html", {"orders": orders.prefetch_related("reviews")[:75], "query": query})
    order = get_object_or_404(orders.select_for_update(), pk=pk)
    revisions = list(order.reviews.select_related("estimate__drawing", "author").defer("estimate__drawing__content").prefetch_related("estimate__lines"))
    latest = revisions[0] if revisions else None
    for i, revision in enumerate(revisions):
        previous = revisions[i+1] if i+1 < len(revisions) else None
        if previous:
            revision.delta = revision.cost - previous.cost
            revision.material_delta = revision.material_cost - previous.material_cost
            revision.other_delta = revision.delta - revision.material_delta
            revision.basis_changed = revision.basis != previous.basis
            if revision.details["kg"] and previous.details["kg"]:
                revision.mass_delta = Decimal(revision.details["kg"]) - Decimal(previous.details["kg"])
            revision.changed = revision.estimate.drawing_id != previous.estimate.drawing_id
            if revision.estimate.drawing_id and previous.estimate.drawing_id:
                revision.changed = revision.estimate.drawing.fingerprint != previous.estimate.drawing.fingerprint
    available = FabricationEstimate.objects.filter(order=order, bidrevision__isnull=True).select_related("drawing").defer("drawing__content")
    selected = request.GET.get("estimate", "")
    estimate = get_object_or_404(available, pk=int(selected)) if selected.isdigit() else None
    form = None
    if estimate:
        form = ReviewForm(estimate, latest, request.POST if request.method == "POST" else None)
        if request.method == "POST" and form.is_valid():
            data = form.cleaned_data
            try:
                if order.status in ("completed", "cancelled"):
                    raise forms.ValidationError("Closed orders cannot be revised.")
                if data["previous"] != (latest.number if latest else 0):
                    raise forms.ValidationError("This order changed. Reload and review the latest bid.")
                material, total, details = form.calculate(estimate)
                BidRevision.objects.create(order=order, number=data["previous"] + 1, estimate=estimate,
                    author=request.user, reason=data["reason"], basis=data["basis"], details=details,
                    bid=latest.bid if latest else data["bid"], target=latest.target if latest else data["target"],
                    material_cost=material, cost=total)
                order.status = "open"
                order.save(update_fields=["status"])
                if request.headers.get("X-Fleet"):
                    return JsonResponse({"ok":True,"job":pk})
                return redirect("job", pk=pk)
            except forms.ValidationError as error:
                form.add_error(None, error)
            except IntegrityError:
                form.add_error(None, "Revision conflict. Reload the order.")
    if form is not None and request.headers.get("X-Fleet"):
        return schema(form, "Review bid", f"{order.reference} · {estimate.description} · Entered costs ${estimate.total_cost}. Choose a price basis for the whole batch.", "Save revision")
    history = order.unit.orders.exclude(pk=pk).filter(opened__lte=order.opened).order_by("-opened", "-pk").prefetch_related("parts", "labor")
    return render(request, "fleet/desk.html", dict(order=order, history=history, revisions=revisions,
        latest=latest, available=available, estimate=estimate, form=form))
