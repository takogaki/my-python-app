from django import template

from accounts.profile_visibility import visible_age

register = template.Library()
register.simple_tag(visible_age)
