"""
{% load money %} then {{ amount|inr }} gives "₹1,500" or "₹1,50,000.50".

Indian digit grouping (lakhs: 1,50,000), and no ".00" on whole rupees,
since gym fees are almost always whole numbers. Django's own number
formatting groups in thousands (150,000), which reads wrong in India.
"""

from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


def group_indian(whole: str) -> str:
    if len(whole) <= 3:
        return whole
    head, last3 = whole[:-3], whole[-3:]
    pairs = []
    while len(head) > 2:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    if head:
        pairs.insert(0, head)
    return ",".join(pairs + [last3])


@register.filter
def inr(value):
    try:
        amount = Decimal(value if value is not None else 0).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        return value
    sign = "-" if amount < 0 else ""
    whole, _, paise = f"{abs(amount):.2f}".partition(".")
    text = group_indian(whole)
    if paise != "00":
        text += "." + paise
    return f"{sign}₹{text}"
