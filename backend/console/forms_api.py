"""Serialize the same validated forms used by the fallback staff screens."""

from django import forms
from django.http import JsonResponse


def fields(form):
    result = []
    for bound in form:
        field = bound.field
        widget = field.widget
        value = bound.value()
        kind = getattr(widget, "input_type", "text")
        choices = None
        if isinstance(field, forms.ChoiceField):
            choices = [(str(k), str(v)) for k, v in field.choices]
            kind = "multi" if isinstance(field, forms.MultipleChoiceField) else "select"
        elif isinstance(widget, forms.Textarea):
            kind = "textarea"
        elif isinstance(field, forms.DateField):
            kind = "date"
        elif isinstance(field, forms.BooleanField):
            kind = "checkbox"
        if isinstance(field, forms.FileField):
            value = ""
        if bound.is_hidden:
            kind = "hidden"
        result.append(
            dict(
                name=bound.html_name,
                label=bound.label,
                kind=kind,
                required=field.required,
                choices=choices,
                help=str(field.help_text),
                value=value if value is not None else "",
                errors=list(bound.errors),
            )
        )
    return result


def schema(form, title, summary, button, hidden=None, lines=None):
    errors = list(form.non_field_errors())
    result = dict(
        title=title,
        summary=str(summary),
        button=button,
        fields=fields(form),
        hidden=hidden or {},
        errors=errors,
    )
    if lines is not None:
        errors.extend(lines.non_form_errors())
        result.update(lines=[fields(row) for row in lines], prototype=fields(lines.empty_form))
        for row in lines:
            errors.extend(row.non_field_errors())
    return JsonResponse(result)
