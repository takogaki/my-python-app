from django import template

from videos.forms import SearchableRecruitFieldsForm

register = template.Library()


@register.inclusion_tag("videos/recruit_search_fields.html", takes_context=True)
def recruit_search_fields(context):
    recruit = context.get("recruit")
    draft = context.get("draft_fields") or {}
    initial = {}
    for name in SearchableRecruitFieldsForm.base_fields:
        value = getattr(recruit, name, None)
        if name in draft:
            value = draft[name][0]
            if name == "verified_only":
                value = value in ("on", "True", "true", "1")
        elif draft.get("search_fields") and name == "verified_only":
            value = False
        initial[name] = value
    return {"search_fields_form": SearchableRecruitFieldsForm(initial=initial)}
