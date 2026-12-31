"""Use the same solids, prices and work-order revisions as the engineering desk."""

from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4
from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect
from django.db.models import Exists, OuterRef
from backend.fleet.models import WorkOrder
from backend.fleet.operations import Lines
from backend.purchasing.admin import DrawingForm
from backend.purchasing.models import Drawing, Body, Material, FabricationEstimate
from backend.supply.models import Submission
from backend.supply.views import edit, screen, bound
from .forms_api import schema, JsonResponse


def access(user):
    return dict(
        view=user.has_perm("purchasing.view_drawing"),
        upload=user.has_perm("purchasing.add_drawing"),
        assign=user.has_perms(
            ["purchasing.change_body", "purchasing.change_drawing", "purchasing.view_material"]
        ),
        estimate=user.has_perms(["purchasing.add_fabricationestimate", "purchasing.add_costline"]),
        material=user.has_perm("purchasing.add_material"),
    )


def engineering(user):
    caps = access(user)
    data = dict(caps=caps, drawings=[], batches=[])
    if caps["view"]:
        drawings = (
            Drawing.objects.defer("content")
            .annotate(used=Exists(FabricationEstimate.objects.filter(drawing_id=OuterRef("pk"))))
            .prefetch_related("bodies__material")
            .order_by("-pk")
        )
        data["drawings"] = [
            dict(
                id=d.pk,
                name=d.filename,
                used=d.used,
                created=d.created,
                bodies=[
                    dict(
                        number=b.number,
                        volume=b.volume_mm3,
                        area=b.surface_area_mm2,
                        size=b.bounding_size_mm,
                        kg=b.mass_kg,
                        material=str(b.material) if b.material else None,
                    )
                    for b in d.bodies.all()
                ],
            )
            for d in drawings
        ]
    data["batches"] = [
        dict(
            id=e.pk,
            description=e.description,
            ref=e.order.reference,
            order=e.order_id,
            count=e.copies,
            cost=e.total_cost,
            drawing=e.drawing_id,
        )
        for e in FabricationEstimate.objects.filter(order__isnull=False, bidrevision__isnull=True)
        .exclude(order__status__in=("cancelled", "completed"))
        .select_related("order")
        .order_by("-pk")
    ]
    return data


@screen("operate_service")
def upload(request):
    if not access(request.user)["upload"]:
        raise PermissionDenied
    form = DrawingForm(bound(request), request.FILES or None)

    def save(data):
        drawing = form.save()
        Body.objects.bulk_create(
            [Body(drawing=drawing, number=i, **measure) for i, measure in enumerate(form.bodies, 1)]
        )
        return redirect("/app/#review")

    return edit(
        request,
        form,
        "Import STEP",
        "Use a trusted closed solid or assembly. Geometry is stored in the company database. Confirm units before estimating.",
        save,
        "Inspect drawing",
    )


@screen("operate_service")
def material(request):
    if not access(request.user)["material"]:
        raise PermissionDenied
    cls = forms.modelform_factory(Material, fields=("name", "grade", "density_kg_m3", "source"))
    form = cls(bound(request))

    def save(data):
        form.save()
        return redirect("/app/#review")

    return edit(
        request,
        form,
        "New material",
        "Use density in kg/m³ and cite the material specification or supplier.",
        save,
    )


@screen("operate_service")
def assign(request, pk):
    caps = access(request.user)
    if not caps["view"] or not caps["assign"]:
        raise PermissionDenied
    drawing = get_object_or_404(Drawing.objects.defer("content"), pk=pk)
    form = forms.Form(bound(request))
    bodies = list(drawing.bodies.all())
    for body in bodies:
        key = str(body.number)
        form.fields[key] = forms.ModelChoiceField(
            queryset=Material.objects.filter(density_kg_m3__isnull=False).exclude(source=""),
            label=f"Solid {key} · {body.volume_mm3:,.2f} mm³",
            initial=body.material_id,
        )
        form.fields["version" + key] = forms.IntegerField(
            widget=forms.HiddenInput, initial=body.material_id or 0
        )

    def save(data):
        obj = Drawing.objects.select_for_update().defer("content").get(pk=pk)
        if obj.fabricationestimate_set.exists():
            raise ValidationError("Drawing in use. Import a new revision.")
        for body in obj.bodies.select_for_update():
            key = str(body.number)
            if data["version" + key] != (body.material_id or 0):
                raise ValidationError("Materials changed. Reopen this drawing.")
            body.material = data[key]
            body.save(update_fields=["material"])
        return redirect("/app/#review")

    return edit(
        request,
        form,
        "Assign materials",
        drawing.filename + " · Only sourced materials with a density appear here.",
        save,
    )


class Batch(forms.ModelForm):
    order = forms.ModelChoiceField(
        queryset=WorkOrder.objects.exclude(status__in=("completed", "cancelled")).select_related(
            "unit__customer"
        )
    )

    class Meta:
        model = FabricationEstimate
        fields = ("order", "description", "copies", "markup_percent")


@screen("operate_service")
def batch(request, pk):
    caps = access(request.user)
    if not caps["view"] or not caps["estimate"]:
        raise PermissionDenied
    drawing = get_object_or_404(Drawing.objects.defer("content"), pk=pk)
    form = Batch(bound(request))
    lines = Lines(bound(request), prefix="form")
    if request.method == "POST" and all([form.is_valid(), lines.is_valid()]):
        try:
            with transaction.atomic():
                Submission.objects.create(token=request.POST.get("token"), author=request.user)
                estimate = form.save(commit=False)
                estimate.order = WorkOrder.objects.select_for_update().get(pk=estimate.order_id)
                if estimate.order.status in ("completed", "cancelled"):
                    raise ValidationError("The work order has closed.")
                estimate.drawing = Drawing.objects.select_for_update().defer("content").get(pk=pk)
                rows = [f.instance for f in lines if f.cleaned_data]
                total = sum(row.amount for row in rows)
                if total <= 0:
                    raise ValidationError("Add positive costs for the batch.")
                estimate.total_cost = total
                estimate.selling_price = (total * (1 + estimate.markup_percent / 100)).quantize(
                    Decimal(".01"), rounding=ROUND_HALF_UP
                )
                estimate.full_clean()
                estimate.save()
                for row in rows:
                    row.estimate = estimate
                    row.save()
                return JsonResponse({"ok": True})
        except ValidationError as exc:
            form.add_error(None, " ".join(exc.messages))
        except IntegrityError:
            form.add_error(None, "Already submitted or changed. Recheck pending estimates.")
    return schema(
        form,
        "New fabrication batch",
        drawing.filename
        + " · Use whole-batch costs. Include Stock for purchased blanks. For net CAD pricing, omit Stock and enter other operations. Choose the price source in bid review.",
        "Save for bid review",
        {"token": str(uuid4())},
        lines,
    )
