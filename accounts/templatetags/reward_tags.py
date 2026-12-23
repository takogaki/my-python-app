from uuid import uuid4
from django import template

register = template.Library()


@register.simple_tag
def reward_nonce():
    return uuid4().hex
