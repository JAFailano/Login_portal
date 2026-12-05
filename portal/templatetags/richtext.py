"""A small, safe format for announcement text: **bold**, *italic*, __underline__, "- " lists.

Everything typed is escaped first, so HTML or scripts show as plain text.
"""
import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()
LINK = re.compile(r"(https?://[^\s<>\"']+)")
MARKS = [(re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*"), r"<b>\1</b>"),
         (re.compile(r"__(?=\S)(.+?)(?<=\S)__"), r"<u>\1</u>"),
         (re.compile(r"\*(?=\S)(.+?)(?<=\S)\*"), r"<i>\1</i>")]


def inline(line):
    pieces = []
    for index, part in enumerate(LINK.split(line)):
        if index % 2:  # a web address
            address = part.rstrip(".,;:!?)")
            safe = str(escape(address))
            pieces.append(f'<a href="{safe}" target="_blank" rel="noopener noreferrer">{safe}</a>'
                          + str(escape(part[len(address):])))
        else:
            text = str(escape(part))
            for pattern, replacement in MARKS:
                text = pattern.sub(replacement, text)
            pieces.append(text)
    return "".join(pieces)


@register.filter
def richtext(value):
    html, items, lines = [], [], []

    def flush():
        if lines:
            html.append("<p>" + "<br>".join(lines) + "</p>")
            lines.clear()
        if items:
            html.append("<ul>" + "".join(f"<li>{item}</li>" for item in items) + "</ul>")
            items.clear()

    for line in str(value or "").splitlines():
        if line.startswith("- "):
            if lines:
                flush()
            items.append(inline(line[2:]))
        elif not line.strip():
            flush()
        else:
            if items:
                flush()
            lines.append(inline(line))
    flush()
    return mark_safe("".join(html))


@register.filter
def plaintext(value):
    """The same text without the format marks, for short previews."""
    text = re.sub(r"(?m)^- ", "", str(value or ""))
    return re.sub(r"\*\*|__|(?<!\w)\*|\*(?!\w)", "", text)
