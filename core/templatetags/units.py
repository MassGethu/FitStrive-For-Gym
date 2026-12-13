"""
{{ weight|kg }}: a weight without needless zeros, so 42.50 shows as 42.5 and
40.00 as 40. Django's floatformat:"-2" keeps both decimals whenever any is
needed (42.50), which reads oddly for plates.
"""

from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


@register.filter
def kg(value):
    if value in (None, ""):
        return ""
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return value
    # normalize() drops trailing zeros; :f stops 40 turning into "4E+1".
    return f"{number.normalize():f}"
