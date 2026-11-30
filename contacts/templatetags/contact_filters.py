import json

from django import template

register = template.Library()


@register.filter
def to_json(value):
    """JSON text for an HTML attribute. Not marked safe: autoescape encodes the quotes, so it cannot break out."""
    return json.dumps(value or {})
