from backend.console.forms_api import schema, JsonResponse
import csv
from decimal import Decimal as D
from functools import wraps
from uuid import uuid4
from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction, IntegrityError
from django.db.models import Sum, Q, F
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from backend.fleet.models import WorkOrder, ServiceEvent
from backend.fleet.operations import state, orders
from .models import Item, Site, Quote, PO, POLine, Balance, Hold, Move, Submission, Invoice, cash
from . import forms, services


def screen(permission="operate_supply"):
    def decorate(view):
        @staff_member_required
        @require_http_methods(["GET", "POST"])
        @wraps(view)
        def gated(request, *args, **kwargs):
            if not request.user.is_superuser and not request.user.has_perm("supply." + permission):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return gated

    return decorate


def show(request, template, **ctx):
    return render(request, "supply/" + template + ".html", dict(company=settings.SHOP_NAME, **ctx))


def edit(request, form, title, summary, save, button="Save", back="/stock/"):
    """Consume the one-use token in the same transaction as the business entry."""
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                Submission.objects.create(token=request.POST.get("token"), author=request.user)
                response = save(form.cleaned_data)
            if request.headers.get("X-Fleet"):
                return JsonResponse({"ok": True, "next": response.url})
            messages.success(request, "Saved · " + title)
            return response
        except IntegrityError:
            form.add_error(
                None,
                "Duplicate reference or already submitted. Review existing entries before trying again.",
            )
        except ValidationError as error:
            form.add_error(None, " ".join(error.messages))
    if request.headers.get("X-Fleet"):
        return schema(form, title, summary, button, {"token": str(uuid4())})
    return show(
        request,
        "form",
        form=form,
        title=title,
        summary=summary,
        token=uuid4(),
        button=button,
        back=back,
    )


def bound(request):
    return request.POST if request.method == "POST" else None


@screen()
def create(request, kind):
    types = {
        "site": (
            forms.SiteForm,
            "New location",
            "Use separate locations for each truck, yard and shop.",
            "inventory",
        ),
        "item": (
            forms.ItemForm,
            "Add catalog item",
            "Use a separate SKU per grade, size and unit. Receipts for a linked material populate purchasing history.",
            "inventory",
        ),
        "supplier": (
            forms.SupplierForm,
            "New supplier",
            "Use the supplier name on your vendor documents.",
            "buying",
        ),
        "quote": (
            forms.QuoteForm,
            "Add supplier quote",
            "Enter one priced line. Use the full amount for all units, excluding freight. Enter zero if there is no freight.",
            "buying",
        ),
        "po": (
            forms.POForm,
            "Create purchase order",
            "Select all quote lines to place together. Printing the order does not send it to the vendor.",
            "buying",
        ),
        "opening": (
            forms.Opening,
            "Opening balance",
            "Use for existing stock only. Enter the full value of this lot and a unique document and line number.",
            "inventory",
        ),
    }
    if kind not in types:
        raise Http404
    cls, title, summary, back = types[kind]
    form = cls(bound(request))
    if kind == "quote":
        for field in ("item", "supplier"):
            if request.GET.get(field, "").isdigit():
                form.initial[field] = request.GET[field]

    def save(data):
        if kind == "po":
            return redirect("po", pk=services.place(request.user, data).pk)
        if kind == "opening":
            services.receive(request.user, data)
        else:
            obj = form.save(commit=False)
            if kind == "quote":
                obj.author = request.user
            obj.save()
        return redirect(back)

    return edit(
        request, form, title, summary, save, back="/buy/" if back == "buying" else "/stock/"
    )


def paginate(request, records):
    return Paginator(records, 40).get_page(request.GET.get("page"))


def balances():
    return Balance.objects.select_related("site", "lot__item", "lot__supplier").order_by(
        "lot__item__sku", "site__name", "lot_id"
    )


@screen()
def inventory(request):
    query = request.GET.get("q", "").strip()
    stock = balances()
    sites = Site.objects.all()
    location = request.GET.get("site", "")
    job = None
    if request.GET.get("job"):
        job = state(get_object_or_404(orders(), pk=integer(request.GET["job"])))
    if location:
        stock = stock.filter(site_id=integer(location))
    if query:
        stock = stock.filter(
            Q(lot__item__sku__icontains=query)
            | Q(lot__item__description__icontains=query)
            | Q(lot__reference__icontains=query)
        )
    catalog = Item.objects.annotate(
        available=Sum(F("lot__balances__on_hand") - F("lot__balances__held"), default=0)
    )
    low = catalog.filter(available__lte=F("minimum"))
    if request.GET.get("low"):
        stock = stock.filter(lot__item_id__in=low.values("pk"))
    if query:
        catalog = catalog.filter(Q(sku__icontains=query) | Q(description__icontains=query))
    if request.GET.get("low"):
        catalog = catalog.filter(available__lte=F("minimum"))
    value = sum((b.value for b in stock.iterator()), D("0.00"))
    jobs = WorkOrder.objects.exclude(status__in=["completed", "cancelled"]).select_related(
        "unit__customer"
    )
    holds = Hold.objects.filter(quantity__gt=0).select_related(
        "balance__lot__item", "balance__site", "order"
    )
    if job:
        holds = holds.filter(order=job)
    return show(
        request,
        "inventory",
        page=paginate(request, stock),
        location=location,
        sites=sites,
        query=query,
        job=job,
        jobs=jobs,
        low=low.count(),
        catalog=catalog[:100],
        holds=holds,
        value=value,
        filters=request.GET.get("low"),
        params=params(request),
    )


def integer(text):
    if not text.isascii() or not text.isdigit() or len(text) > 18:
        raise Http404
    return int(text)


def params(request):
    p = request.GET.copy()
    p.pop("page", None)
    return p.urlencode()


@screen()
def movement(request, pk, kind):
    types = {
        "transfer": "Transfer",
        "count": "Cycle count",
        "vendor-return": "Vendor return",
        "reserve": "Reserve",
        "release": "Release reservation",
        "issue": "Issue to job",
        "return": "Return from job",
    }
    if kind not in types:
        raise Http404
    balance = get_object_or_404(balances(), pk=pk)
    op = kind.replace("-", " ")
    order = None
    back = "/stock/"
    if kind in ("reserve", "release", "issue", "return"):
        order = state(get_object_or_404(orders(), pk=integer(request.GET.get("job", ""))))
        back += f"?job={order.pk}"
    form = forms.Movement(balance, op, order, bound(request))
    note = f"{balance} · {balance.on_hand:g} on hand · {balance.available:g} available · {balance.lot.item.unit}"
    if order:
        note += f" · {order.reference} / {order.unit}"
    if kind == "issue":
        note += ". This posts a job cost automatically."
    if kind == "vendor-return":
        note += ". This records physical removal only. Reconcile vendor credit separately."

    def save(data):
        data["order"] = order
        services.move(request.user, pk, op, data)
        return redirect(back)

    return edit(request, form, types[kind], note, save, button="Post movement", back=back)


def po_list():
    return (
        PO.objects.select_related("supplier", "destination", "author")
        .prefetch_related("lines__quote__item", "lines__receipts")
        .order_by("-pk")
    )


@screen()
def buying(request):
    text = request.GET.get("q", "").strip()
    purchases = po_list()
    quotes = (
        Quote.objects.select_related("supplier", "item")
        .filter(poline__isnull=True)
        .order_by("item__sku", "-pk")
    )
    if text:
        purchases = purchases.filter(
            Q(number__icontains=text)
            | Q(supplier__name__icontains=text)
            | Q(lines__quote__item__sku__icontains=text)
        ).distinct()
        quotes = quotes.filter(
            Q(supplier__name__icontains=text)
            | Q(reference__icontains=text)
            | Q(item__sku__icontains=text)
        )
    active = [po for po in purchases if po.pending]
    open_cost = sum(
        (line.remaining * line.quote.rate for po in active for line in po.lines.all()), D(0)
    )
    return show(
        request,
        "buy",
        page=paginate(request, purchases),
        quotes=quotes[:100],
        params=params(request),
        active=len(active),
        overdue=sum(bool(po.overdue) for po in active),
        commitment=cash(open_cost),
        query=text,
    )


@screen()
def po(request, pk):
    order = get_object_or_404(po_list(), pk=pk)
    actual = sum(
        (r.amount + r.freight for line in order.lines.all() for r in line.receipts.all()), D(0)
    )
    quoted = sum((line.quote.rate * line.received for line in order.lines.all()), D(0))
    return show(request, "po", po=order, actual=cash(actual), variance=cash(actual - quoted))


@screen()
def stop(request, pk):
    order = get_object_or_404(PO, pk=pk)

    def save(data):
        services.stop(request.user, pk, data["reason"])
        return redirect("po", pk=pk)

    return edit(
        request,
        forms.StopForm(bound(request)),
        "Cancel remaining quantities",
        f"{order.number} · Already received lots remain in inventory.",
        save,
        back=f"/buy/{pk}/",
    )


@screen()
def receive(request, pk):
    line = get_object_or_404(POLine, pk=pk)
    quote = line.quote
    form = forms.Receipt(bound(request))
    if not quote.item.material_id or quote.item.unit in ("kg", "lb"):
        del form.fields["weight"]

    def save(data):
        services.receive(request.user, data, pk)
        return redirect("po", pk=line.po_id)

    return edit(
        request,
        form,
        "Receive delivery",
        f"{line.po} → {line.po.destination} · {quote.item} · {line.remaining:g} remaining. Enter the actual delivery cost, not the entire order.",
        save,
        "Receive into stock",
        f"/buy/{line.po_id}/",
    )


@screen()
def ledger(request):
    rows = Move.objects.select_related(
        "balance__lot__item", "balance__site", "author", "destination", "order"
    ).order_by("-pk")
    if request.GET.get("lot"):
        rows = rows.filter(balance__lot_id=integer(request.GET["lot"]))
    q = request.GET.get("q", "").strip()
    if q:
        rows = rows.filter(
            Q(balance__lot__item__sku__icontains=q)
            | Q(note__icontains=q)
            | Q(order__reference__icontains=q)
            | Q(balance__site__name__icontains=q)
        )
    return show(request, "ledger", page=paginate(request, rows), params=params(request), query=q)


def bills():
    return Invoice.objects.select_related("close__order").order_by("-issued", "-pk")


@screen("operate_billing")
def billing(request):
    ready = ServiceEvent.objects.filter(kind="complete", invoices__isnull=True).select_related(
        "order__unit__customer"
    )
    rows = bills()
    text = request.GET.get("q", "").strip()
    if text:
        rows = rows.filter(
            Q(customer__icontains=text)
            | Q(number__icontains=text)
            | Q(close__order__reference__icontains=text)
        )
    unpaid = rows.filter(paid__lt=F("subtotal") + F("tax") - F("credited") - F("tax_credited"))
    late = unpaid.filter(due__lt=timezone.localdate())
    total = sum((b.outstanding for b in unpaid), D("0.00"))
    overdue = sum((b.outstanding for b in late), D("0.00"))
    view = request.GET.get("show")
    return show(
        request,
        "billing",
        page=paginate(request, {"open": unpaid, "late": late}.get(view, rows)),
        ready=ready,
        query=text,
        total=total,
        overdue=overdue,
        params=params(request),
        paid=sum((b.paid for b in rows), D("0.00")),
    )


@screen("operate_billing")
def invoice(request, pk):
    entry = get_object_or_404(ServiceEvent, pk=pk, kind="complete")
    form = forms.Bill(bound(request), initial={"scope": entry.order.correction})

    def save(data):
        bill = services.invoice(request.user, pk, data)
        return redirect("bill", pk=bill.pk)

    return edit(
        request,
        form,
        "Issue invoice",
        f"{entry.note} · {entry.order} · ${entry.amount} before tax. Verify tax and terms before posting.",
        save,
        "Issue invoice",
        "/billing/",
    )


@screen("operate_billing")
def bill(request, pk):
    obj = get_object_or_404(bills(), pk=pk)
    return show(request, "bill", bill=obj)


@screen("operate_billing")
def pay(request, pk):
    obj = get_object_or_404(bills(), pk=pk)

    def save(data):
        services.collect(request.user, pk, data)
        return redirect("bill", pk=pk)

    return edit(
        request,
        forms.Pay(bound(request), initial={"amount": obj.outstanding}),
        "Record payment",
        f"{obj.number} · ${obj.outstanding} outstanding. Only record money received.",
        save,
        "Post receipt",
        f"/billing/{pk}/",
    )


@screen("view_performance")
def performance(request):
    from datetime import date

    qs = bills()
    for key, lookup in [("from", "issued__gte"), ("to", "issued__lte")]:
        if request.GET.get(key):
            try:
                value = date.fromisoformat(request.GET[key])
            except ValueError:
                raise Http404
            qs = qs.filter(**{lookup: value})
    text = request.GET.get("q", "").strip()
    if text:
        qs = qs.filter(customer__icontains=text)
    rows = list(qs.exclude(voided=True).select_related("close__revision"))
    revenue = sum((b.net for b in rows), D("0.00"))
    expenses = sum((b.cost for b in rows), D("0.00"))
    aging = {
        "Current": D(0),
        "1–30 days": D(0),
        "31–60 days": D(0),
        "61–90 days": D(0),
        "91+ days": D(0),
    }
    accounts = {}
    for b in rows:
        days = b.late_days
        bucket = (
            "Current"
            if not days
            else (
                "1–30 days"
                if days <= 30
                else "31–60 days" if days <= 60 else "61–90 days" if days <= 90 else "91+ days"
            )
        )
        aging[bucket] += b.outstanding
        b.variance = b.cost - b.close.revision.cost
        b.short = b.margin is None or b.margin < b.close.revision.target
        a = accounts.setdefault(
            b.customer, dict(count=0, revenue=D(0), profit=D(0), outstanding=D(0))
        )
        a["count"] += 1
        a["revenue"] += b.net
        a["profit"] += b.profit
        a["outstanding"] += b.outstanding
        a["margin"] = a["profit"] * 100 / a["revenue"] if a["revenue"] else None
    if request.GET.get("csv"):
        response = HttpResponse(
            content_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="job-results.csv"'},
        )
        writer = csv.writer(response)
        writer.writerow(
            [
                "Issued",
                "Invoice",
                "Customer",
                "Job",
                "Estimate",
                "Actual",
                "Cost variance",
                "Net sales",
                "Profit",
                "Margin %",
                "Target %",
                "Tax",
                "Payments",
                "Outstanding",
                "Days overdue",
            ]
        )

        def safe(v):
            return (
                "'" + v
                if v.lstrip().startswith(("=", "+", "-", "@")) or v.startswith(("\r", "\n", "\t"))
                else v
            )

        for b in rows:
            writer.writerow(
                [
                    b.issued,
                    safe(b.number),
                    safe(b.customer),
                    safe(b.close.order.reference),
                    b.close.revision.cost,
                    b.cost,
                    b.variance,
                    b.net,
                    b.profit,
                    cash(b.margin) if b.net else "",
                    b.close.revision.target,
                    b.net_tax,
                    b.paid,
                    b.outstanding,
                    b.late_days,
                ]
            )
        return response
    return show(
        request,
        "reports",
        page=paginate(request, rows),
        params=params(request),
        accounts=accounts,
        aging=aging,
        revenue=revenue,
        profit=revenue - expenses,
        margin=(revenue - expenses) * 100 / revenue if revenue else None,
        missed=sum(b.short for b in rows),
        start=request.GET.get("from", ""),
        end=request.GET.get("to", ""),
        query=text,
    )
