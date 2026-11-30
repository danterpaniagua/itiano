import re

import nh3
from django import template
from django.utils.html import escape, mark_safe

register = template.Library()

_HTML_RE = re.compile(r'</?[a-z][a-z0-9]*[\s/>]', re.IGNORECASE)


_ALLOWED_TAGS = {
    'a', 'b', 'strong', 'i', 'em', 'u', 's', 'br', 'p', 'div', 'span', 'hr', 'blockquote', 'code', 'pre',
    'ul', 'ol', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'img',
    'table', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td', 'sub', 'sup',
}
_ALLOWED_ATTRIBUTES = {
    'a': {'href', 'title'},
    'img': {'src', 'alt', 'title', 'width', 'height'},
    'th': {'colspan', 'rowspan'},
    'td': {'colspan', 'rowspan'},
}


def sanitize_html(value):
    """Strip scripts, event handlers and unsafe URL schemes from HTML coming from Jira or the ticket form."""
    return nh3.clean(
        value,
        tags=_ALLOWED_TAGS,
        attributes=_ALLOWED_ATTRIBUTES,
        url_schemes={'http', 'https', 'mailto'},
        link_rel='noopener noreferrer',
    )


@register.filter
def render_description(value):
    if not value:
        return ''
    if _HTML_RE.search(value):
        return mark_safe(sanitize_html(value))
    return mark_safe(escape(value).replace('\n', '<br>'))
