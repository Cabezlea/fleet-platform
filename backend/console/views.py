from .engineering import engineering
from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.http import FileResponse, JsonResponse, HttpResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from backend.fleet.models import ServiceEvent, Unit
from backend.fleet.operations import state, orders, actions
from backend.supply.views import balances, po_list, bills, edit, bound, screen
from backend.supply.models import Quote, Item, Move
from .finance import Adjust, adjust, Replacement, reissue
from .models import Journal


@staff_member_required
@never_cache
def shell(request):
    path = settings.UI_ROOT / "index.html"
    if not path.exists():
        return HttpResponse(
            "Run npm ci and npm run build in frontend, then restart Django.", status=503
        )
    return FileResponse(path.open("rb"), content_type="text/html")


def summary(order):
    return dict(
        id=order.pk,
        ref=order.reference,
        customer=order.unit.customer.name,
        unit=order.unit.number,
        code=order.repair_code,
        opened=order.opened,
        stage=order.stage,
        label=order.phase,
        live=order.live,
        hold=order.hold,
        lead=order.assignment.note if order.assignment else None,
        risk=order.exposed,
        expired=bool(order.expired),
        cost=order.actual,
        price=getattr(order, "price", None),
        budget=order.latest.cost if order.latest else None,
    )


@staff_member_required
@require_GET
@never_cache
def data(request):
    user = request.user
    can = lambda perm: user.has_perm("supply." + perm)
    result = dict(
        company=settings.SHOP_NAME,
        user=user.get_full_name() or user.username,
        csrf=get_token(request),
        performance=can("view_performance"),
    )
    if can("view_performance"):
        result["results"] = [
            dict(
                number=b.number,
                customer=b.customer,
                issued=b.issued,
                net=b.net,
                cost=b.cost,
                delta=b.cost - b.close.revision.cost if b.close.revision else None,
                profit=b.profit,
                margin=b.margin,
                balance=b.outstanding,
                late=b.late_days,
            )
            for b in bills().exclude(voided=True).select_related("close__revision")
        ]
    if can("operate_service"):
        result["engineering"] = engineering(user)
        result["orders"] = [
            summary(state(o)) for o in orders().order_by("-pk").iterator(chunk_size=150)
        ]
        result["units"] = [
            dict(
                number=u.number,
                customer=u.customer.name,
                kind=u.get_kind_display(),
                vin=u.vin,
                make=u.make,
                model=u.model,
            )
            for u in Unit.objects.select_related("customer").order_by("customer__name", "number")
        ]
    if can("operate_supply"):
        result["inventory"] = [
            dict(
                id=b.pk,
                sku=b.lot.item.sku,
                description=b.lot.item.description,
                site=b.site.name,
                available=b.available,
                held=b.held,
                onHand=b.on_hand,
                value=b.value,
                unit=b.lot.item.unit,
                lot=b.lot.reference,
            )
            for b in balances()
        ]
        result["items"] = [
            dict(id=i.pk, sku=i.sku, description=i.description, minimum=i.minimum, unit=i.unit)
            for i in Item.objects.all()
        ]
        result["quotes"] = [
            dict(
                id=q.pk,
                supplier=q.supplier.name,
                ref=q.reference,
                sku=q.item.sku,
                quantity=q.quantity,
                landed=q.landed,
                rate=q.rate,
                expires=q.expires,
                expired=q.expired,
            )
            for q in Quote.objects.filter(poline__isnull=True)
            .select_related("item", "supplier")
            .order_by("-pk")
        ]
        result["purchase"] = [
            dict(
                id=p.pk,
                ref=p.number,
                supplier=p.supplier.name,
                site=p.destination.name,
                expected=p.expected,
                phase=p.phase,
                total=p.total,
                lines=[
                    dict(
                        id=l.pk, sku=l.quote.item.sku, remaining=l.remaining, unit=l.quote.item.unit
                    )
                    for l in p.lines.all()
                    if l.remaining and not p.closed_at
                ],
            )
            for p in po_list()
        ]
        result["moves"] = [
            dict(
                sku=m.balance.lot.item.sku,
                site=m.balance.site.name,
                who=m.author.username,
                created=m.created,
                action=m.get_kind_display(),
                quantity=m.quantity,
                after=m.after,
                note=m.note,
            )
            for m in Move.objects.select_related(
                "author", "balance__lot__item", "balance__site"
            ).order_by("-pk")[:100]
        ]
    if can("operate_billing"):
        result["ready"] = [
            dict(
                id=e.pk,
                ref=e.note,
                amount=e.amount,
                job=e.order.reference,
                customer=e.order.unit.customer.name,
            )
            for e in ServiceEvent.objects.filter(
                kind="complete", invoices__isnull=True
            ).select_related("order__unit__customer")
        ]
        result["bills"] = [
            dict(
                id=b.pk,
                ref=b.number,
                customer=b.customer,
                job=b.close.order.reference,
                due=b.due,
                issued=b.issued,
                late=b.late_days,
                net=b.net,
                total=b.total,
                paid=b.paid,
                balance=b.outstanding,
                void=b.voided,
                reissue=b.voided and not hasattr(b, "replacement"),
                adjustments=[
                    dict(
                        kind=a.get_kind_display(),
                        ref=a.reference,
                        credit=a.sales + a.tax,
                        cash=a.cash,
                        why=a.explanation,
                        who=a.author.username,
                    )
                    for a in b.corrections.all()
                ],
            )
            for b in bills().select_related("replacement").prefetch_related("corrections__author")
        ]
        result["journal"] = dict(
            entries=[
                dict(
                    id=j.pk,
                    ref=j.invoice.number,
                    event=j.event,
                    date=j.date,
                    remote=j.remote_id,
                    error=j.error,
                    entries=j.entries,
                    target=j.target,
                )
                for j in Journal.objects.select_related("invoice").order_by("-pk")[:250]
            ],
            pending=Journal.objects.filter(remote_id="").count(),
            sent=Journal.objects.exclude(remote_id="").count(),
            errors=Journal.objects.exclude(error="").count(),
        )
    return JsonResponse(result)


@screen("operate_service")
@require_GET
def detail(request, pk):
    o = state(get_object_or_404(orders(), pk=pk))
    return JsonResponse(
        {
            **summary(o),
            "complaint": o.complaint,
            "correction": o.correction,
            "allowed": list(actions(o)),
            "events": [
                dict(
                    who=e.author.username,
                    kind=e.get_kind_display(),
                    note=e.note,
                    amount=e.amount,
                    created=e.created,
                )
                for e in o.log
            ],
            "revisions": [
                dict(
                    number=r.number,
                    reason=r.reason,
                    cost=r.cost,
                    required=r.required_bid,
                    target=r.target,
                    lines=[
                        dict(name=l.specification, qty=l.quantity, unit=l.unit, amount=l.amount)
                        for l in r.estimate.lines.all()
                    ],
                )
                for r in o.reviews.all()
            ],
        }
    )


@screen("operate_billing")
def correction(request, pk):
    bill = get_object_or_404(bills(), pk=pk)

    def save(data):
        adjust(request.user, pk, data)
        return redirect("bill", pk=pk)

    return edit(
        request,
        Adjust(bill, bound(request)),
        "Correct invoice",
        f"{bill.number} · Sales ${bill.net} · Tax ${bill.net_tax} · Paid ${bill.paid}. A credit lowers the balance. A refund records cash already returned outside Fleet. Reversals reopen the balance. For a void leave amounts at zero.",
        save,
        "Post correction",
        f"/billing/{pk}/",
    )


@require_GET
def health(request):
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return HttpResponse(status=204)


@screen("operate_billing")
def replacement(request, pk):
    from django.utils import timezone

    original = get_object_or_404(bills(), pk=pk, voided=True)
    form = Replacement(
        bound(request), initial={"issued": timezone.localdate(), "scope": original.scope}
    )

    def save(data):
        return redirect("bill", pk=reissue(request.user, pk, data).pk)

    return edit(
        request,
        form,
        "Reissue invoice",
        f"Replaces {original.number} for {original.customer}. Closeout ceiling before tax is ${original.close.amount}. Verify the revised scope and tax.",
        save,
        "Issue replacement",
    )
