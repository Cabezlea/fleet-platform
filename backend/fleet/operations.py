from backend.console.forms_api import schema, JsonResponse
from decimal import Decimal, ROUND_HALF_UP

from django import forms
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from backend.purchasing.models import CostLine, FabricationEstimate
from .models import BidRevision, Customer, Labor, Part, ServiceEvent, Unit, WorkOrder

CENT = Decimal(".01")
ZERO = Decimal("0.00")
STATES = {
    "draft": "Estimating",
    "pending": "Awaiting reply",
    "declined": "Declined",
    "approved": "Ready to start",
    "started": "In progress",
    "complete": "Completed",
    "cancel": "Cancelled",
}


def money(label, minimum=CENT):
    return forms.DecimalField(label=label, decimal_places=2, max_digits=14, min_value=minimum)


class Intake(forms.Form):
    customer = forms.CharField(max_length=180, widget=forms.TextInput(attrs={"list": "customers"}))
    unit = forms.CharField(label="Unit number", max_length=60)
    kind = forms.ChoiceField(label="Equipment", choices=Unit._meta.get_field("kind").choices)
    reference = forms.CharField(label="Work order number", max_length=64)
    repair_code = forms.CharField(
        label="Repair code", max_length=90, widget=forms.TextInput(attrs={"list": "codes"})
    )
    complaint = forms.CharField(
        label="Customer complaint", widget=forms.Textarea(attrs={"rows": 3})
    )


class Estimate(forms.Form):
    scope = forms.CharField(label="Scope and revision note", max_length=250)
    bid = money("Customer bid before tax ($)")
    target = forms.DecimalField(
        label="Target margin (%)",
        min_value=0,
        max_value=Decimal("99.99"),
        max_digits=5,
        decimal_places=2,
    )

    def __init__(self, latest, *args):
        super().__init__(*args)
        if latest:
            del self.fields["bid"], self.fields["target"]


class Line(forms.ModelForm):
    class Meta:
        model = CostLine
        fields = (
            "category",
            "specification",
            "quantity",
            "unit",
            "rate_usd",
            "reference",
            "valid_until",
        )
        labels = {
            "specification": "Description",
            "rate_usd": "Unit cost ($)",
            "reference": "Price source",
            "valid_until": "Valid until",
        }
        widgets = {"valid_until": forms.DateInput(attrs={"type": "date"})}


Lines = forms.formset_factory(
    Line, extra=0, min_num=1, validate_min=True, max_num=100, validate_max=True
)


class Proposal(forms.Form):
    scope = forms.CharField(
        label="Customer scope and exclusions", widget=forms.Textarea(attrs={"rows": 3})
    )
    price = money("Proposed total before tax ($)")
    override = forms.CharField(label="Reason if below target", required=False, max_length=300)


class Decision(forms.Form):
    decision = forms.ChoiceField(
        choices=[("approved", "Approved in full"), ("declined", "Declined")]
    )
    contact = forms.CharField(label="Customer representative", max_length=150)
    evidence = forms.CharField(label="PO, email or call reference and date", max_length=300)


class Start(forms.Form):
    technician = forms.CharField(label="Lead technician", max_length=100)


class Charge(forms.Form):
    kind = forms.ChoiceField(
        label="Entry type",
        choices=[("part", "Part"), ("labor", "Labor"), ("expense", "Other cost")],
    )
    label = forms.CharField(label="Part, technician or expense", max_length=100)
    quantity = forms.DecimalField(
        label="Quantity or hours", max_digits=11, decimal_places=3, min_value=Decimal(".001")
    )
    unit = forms.CharField(label="Unit (use h for labor)", max_length=24)
    rate = forms.DecimalField(
        label="Internal unit cost ($)", max_digits=12, decimal_places=4, min_value=0
    )

    def clean(self):
        data = super().clean()
        if data.get("kind") == "labor" and data.get("unit") != "h":
            self.add_error("unit", "Enter h for hours.")
        return data


class Complete(forms.Form):
    correction = forms.CharField(label="Work performed", widget=forms.Textarea(attrs={"rows": 3}))
    final = money("Actual invoice before tax ($)")
    invoice = forms.CharField(label="Invoice reference", max_length=100)
    confirmed = forms.BooleanField(label="All costs, including allocated expenses, are posted.")


class Cancel(forms.Form):
    reason = forms.CharField(label="Cancellation reason", max_length=250)


def state(order):
    """Approval applies only to its own revision. Actual costs follow the whole job."""
    events = list(order.events.all())
    latest = next(iter(order.reviews.all()), None)
    order.latest = latest
    order.log = events
    order.revision_numbers = {r.id: r.number for r in order.reviews.all()}
    for event in events:
        event.revision_number = order.revision_numbers.get(event.revision_id)
    order.version = f"{latest.pk if latest else 0}-{events[0].sequence if events else 0}"
    current = [e for e in events if latest and e.revision_id == latest.pk]
    order.offer = next((e for e in current if e.kind == "proposal"), None)
    order.approved = next((e for e in events if e.kind == "approved"), None)
    order.assignment = next((e for e in current if e.kind == "started"), None)
    stage = next(
        (e.kind for e in current if e.kind in ("approved", "declined", "started", "proposal")),
        "draft",
    )
    if stage == "proposal":
        stage = "pending"
    order.stage = {"completed": "complete", "cancelled": "cancel"}.get(order.status, stage)
    order.phase = STATES[order.stage]
    if not latest and order.status in ("active", "pending"):
        order.phase = order.get_status_display() + " · unlinked"
    order.actual = (order.direct_cost or ZERO) + sum(
        e.amount for e in events if e.kind == "expense"
    )
    order.closed = next((e for e in events if e.kind == "complete"), None)
    order.live = order.stage not in ("complete", "cancel")
    order.expired = latest and any(
        line.valid_until and line.valid_until < timezone.localdate()
        for line in latest.estimate.lines.all()
    )
    order.hold = bool(
        order.live and order.approved and latest and order.approved.revision_id != latest.pk
    )
    if latest:
        order.price = order.offer.amount if order.offer else latest.bid
        order.margin = (order.price - latest.cost) * 100 / order.price
        order.gap = max(ZERO, latest.required_bid - order.price)
        order.variance = order.actual - latest.cost
        order.exposed = order.live and (order.gap > 0 or order.variance > 0)
        if order.approved:
            order.change = order.price - order.approved.amount
    else:
        order.exposed = False
    return order


def orders():
    return WorkOrder.objects.select_related("unit__customer").prefetch_related(
        "reviews__estimate__lines", "events__author", "parts", "labor"
    )


def record(order, user, kind, note, amount=None, **extra):
    return ServiceEvent.objects.create(
        order=order,
        revision=order.latest,
        author=user,
        sequence=order.log[0].sequence + 1 if order.log else 1,
        kind=kind,
        note=note,
        amount=amount,
        data=extra,
    )


def save_estimate(order, user, data, lines):
    old = order.latest
    stock = sum(
        (line.amount for line in lines if line.category in ("Stock", "Remnant credit")), ZERO
    )
    total = sum((line.amount for line in lines), ZERO)
    if len(lines) == 0:
        raise ValidationError("Add at least one cost line.")
    if stock < 0 or total <= 0:
        raise ValidationError("Check stock credits and the positive total cost.")
    bid = old.bid if old else data["bid"]
    estimate = FabricationEstimate.objects.create(
        order=order,
        description=data["scope"],
        copies=1,
        markup_percent=0,
        total_cost=total,
        selling_price=total,
    )
    for line in lines:
        line.estimate = estimate
        line.save()
    BidRevision.objects.create(
        order=order,
        author=user,
        number=old.number + 1 if old else 1,
        estimate=estimate,
        reason=data["scope"],
        bid=bid,
        target=old.target if old else data["target"],
        basis="stock" if stock else "manual",
        cost=total,
        material_cost=stock,
        details={"rates": [], "kg": None, "other": str(total - stock)},
    )
    order.status = "open"
    order.save(update_fields=["status"])


def perform(order, user, action, data):
    """Only called inside job's transaction after stage and version checks."""
    rev = order.latest
    if action in ("cancel","complete") and order.holds.filter(quantity__gt=0).exists():
        raise ValidationError("Release or issue remaining inventory reservations first.")
    if action == "proposal":
        if data["price"] < rev.required_bid and not data["override"]:
            raise ValidationError(
                "This price misses target. Record the exception or increase the price."
            )
        record(
            order,
            user,
            "proposal",
            data["scope"],
            data["price"],
            override=data["override"],
            customer=str(order.unit.customer),
            unit=order.unit.number,
            reference=order.reference,
        )
        order.status = "pending"
    elif action == "decision":
        if order.expired and data["decision"] == "approved":
            raise ValidationError(
                "A supplier price expired. Reprice this estimate before approval."
            )
        record(
            order,
            user,
            data["decision"],
            data["contact"] + " · " + data["evidence"],
            order.offer.amount,
            proposal=order.offer.sequence,
        )
        order.status = "open"
    elif action == "start":
        record(order, user, "started", data["technician"])
        order.status = "active"
    elif action == "charge":
        kind, qty, rate = data["kind"], data["quantity"], data["rate"]
        if kind == "labor":
            row = Labor(
                order=order,
                technician=data["label"],
                hours=qty.normalize(),
                hourly_cost=rate.normalize(),
            )
        elif kind == "part":
            row = Part(
                order=order,
                description=data["label"],
                quantity=qty,
                unit=data["unit"],
                unit_cost=rate,
            )
        else:
            row = None
        if row:
            row.full_clean()
            row.save()
        record(
            order,
            user,
            kind,
            data["label"],
            (qty * rate).quantize(CENT, rounding=ROUND_HALF_UP),
            quantity=str(qty),
            unit=data["unit"],
            rate=str(rate),
        )
        return
    elif action == "complete":
        if ServiceEvent.objects.filter(kind="complete",note__iexact=data["invoice"]).exists():
            raise ValidationError("This invoice reference was already used.")
        if order.actual <= 0 or data["final"] > order.approved.amount:
            raise ValidationError(
                "Post job costs and ensure the invoice does not exceed the approved amount."
            )
        order.correction = data["correction"]
        order.completed = timezone.localdate()
        order.status = "completed"
        profit = data["final"] - order.actual
        record(
            order,
            user,
            "complete",
            data["invoice"],
            data["final"],
            cost=str(order.actual),
            profit=str(profit),
            margin=str((profit * 100 / data["final"]).quantize(CENT, rounding=ROUND_HALF_UP)),
        )
    elif action == "cancel":
        order.status = "cancelled"
        record(order, user, "cancel", data["reason"])
    order.full_clean()
    order.save()


def actions(order):
    if not order.live:
        return {}
    allowed = {"estimate": Estimate, "cancel": Cancel}
    if order.latest:
        if order.stage in ("draft", "declined") and not order.expired:
            allowed["proposal"] = Proposal
        if order.stage == "pending":
            allowed["decision"] = Decision
        if order.stage == "approved" and not order.expired:
            allowed["start"] = Start
        if order.stage == "started":
            allowed.update(charge=Charge, complete=Complete)
    if order.latest and order.latest.estimate.drawing_id:
        del allowed["estimate"]
    return allowed


def ensure_access(request):
    if not request.user.has_perm("supply.operate_service"):
        raise PermissionDenied


@staff_member_required
@require_http_methods(["GET", "POST"])
def board(request):
    ensure_access(request)
    form = Intake(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            with transaction.atomic():
                customer, _ = Customer.objects.get_or_create(name=data["customer"])
                unit, _ = Unit.objects.get_or_create(
                    customer=customer, number=data["unit"], defaults={"kind": data["kind"]}
                )
                if unit.kind != data["kind"]:
                    raise ValidationError("This unit already has a different equipment type.")
                order = WorkOrder.objects.create(
                    unit=unit,
                    reference=data["reference"],
                    repair_code=data["repair_code"],
                    complaint=data["complaint"],
                )
                record(state(order), request.user, "intake", order.complaint)
                if request.headers.get("X-Fleet"):
                    return JsonResponse({"ok": True,"job":order.pk})
                return redirect("job", pk=order.pk)
        except IntegrityError:
            form.add_error(None, "Check the order number. It must be unique.")
        except ValidationError as exc:
            form.add_error(None, exc)
    if request.headers.get("X-Fleet"):
        return schema(form,"New work order","Existing customers and units are matched by name and number.","Create work order")
    query = request.GET.get("q", "").strip()
    stage = request.GET.get("filter", "open")
    results = orders().order_by("-pk")
    if query:
        results = results.filter(
            Q(reference__icontains=query)
            | Q(unit__number__icontains=query)
            | Q(unit__vin__icontains=query)
            | Q(unit__customer__name__icontains=query)
            | Q(repair_code__icontains=query)
        )
    rows = [state(o) for o in results.iterator(chunk_size=150)]
    groups = {
        "open": [o for o in rows if o.live],
        "pending": [o for o in rows if o.stage == "pending"],
        "risk": [o for o in rows if o.exposed],
        "hold": [o for o in rows if o.hold],
        "active": [o for o in rows if o.stage == "started"],
        "closed": [o for o in rows if not o.live],
        "all": rows,
    }
    page = Paginator(groups.get(stage, groups["open"]), 30).get_page(request.GET.get("page"))
    return render(
        request,
        "fleet/board.html",
        dict(
            groups=groups,
            page=page,
            stage=stage,
            query=query,
            form=form,
            customers=Customer.objects.all(),
            codes=WorkOrder.objects.values_list("repair_code", flat=True)
            .order_by("repair_code")
            .distinct(),
        ),
    )


@staff_member_required
@require_http_methods(["GET", "POST"])
def job(request, pk):
    ensure_access(request)
    with transaction.atomic():
        order = state(get_object_or_404(orders().select_for_update(), pk=pk))
        allowed = actions(order)
        action = (
            request.POST.get("action") if request.method == "POST" else request.GET.get("action")
        )
        if action and action not in allowed:
            messages.error(request, "That action is no longer available. Check the latest scope.")
            return redirect("job", pk=pk)
        form = lines = None
        if action:
            bound = request.POST if request.method == "POST" else None
            if action == "estimate":
                form = Estimate(order.latest, bound)
                previous_lines = []
                if order.latest and not order.latest.estimate.drawing_id:
                    previous_lines = [
                        forms.models.model_to_dict(row, fields=Line.Meta.fields)
                        for row in order.latest.estimate.lines.all()
                    ]
                lines = Lines(
                    bound, initial=previous_lines if bound is None else None, prefix="form"
                )
            else:
                form = allowed[action](bound)
                if action == "proposal":
                    form.initial.update(price=max(order.latest.bid, order.latest.required_bid))
            if bound is not None:
                if request.POST.get("version") != order.version:
                    messages.error(request, "The order changed. Review it again before saving.")
                    return redirect("job", pk=pk)
                valid = form.is_valid()
                if lines is not None:
                    valid = lines.is_valid() and valid
                if valid:
                    try:
                        with transaction.atomic():
                            if lines is not None:
                                save_estimate(
                                    order,
                                    request.user,
                                    form.cleaned_data,
                                    [f.instance for f in lines if f.cleaned_data],
                                )
                            else:
                                perform(order, request.user, action, form.cleaned_data)
                        if request.headers.get("X-Fleet"):
                            return JsonResponse({"ok":True,"job":pk})
                        return redirect("job", pk=pk)
                    except ValidationError as exc:
                        form.add_error(None, " ".join(exc.messages))
                    except IntegrityError:
                        messages.error(request, "Order changed. Recheck the current version.")
                        return redirect("job", pk=pk)
    if form and request.headers.get("X-Fleet"):
        labels={"estimate":"Cost estimate","proposal":"Publish proposal","decision":"Record decision","start":"Start work","charge":"Post cost","complete":"Complete work","cancel":"Cancel work order"}
        return schema(form,labels[action],f"{order.reference} · {order.unit}", "Save estimate" if action=="estimate" else labels[action],{"version":order.version,"action":action},lines)
    history = (
        order.unit.orders.exclude(pk=pk)
        .filter(opened__lte=order.opened)
        .prefetch_related("parts", "labor")
    )
    return render(
        request,
        "fleet/job.html",
        dict(
            o=order,
            allowed=allowed,
            action=action,
            form=form,
            lines=lines,
            history=history,
            matches=order.previous_repairs,
        ),
    )
