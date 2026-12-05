from django import template
from django.utils.safestring import mark_safe

register = template.Library()

ICONS = {
    "grid": '<path d="M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 4-6 8-6s8 2 8 6"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2 20c0-4 3-6 7-6s7 2 7 6M16 5a3.5 3.5 0 010 6M18 14c3 .5 4 3 4 6"/>',
    "book": '<path d="M3 5c3-1 6-1 9 1 3-2 6-2 9-1v14c-3-1-6-1-9 1-3-2-6-2-9-1zM12 6v14"/>',
    "layers": '<path d="M12 3l9 5-9 5-9-5zM3 13l9 5 9-5M3 17.500l9 5 9-5"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    "bell": '<path d="M6 9a6 6 0 0112 0c0 6 2 7 2 8H4c0-1 2-2 2-8M10 21h4"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2"/><circle cx="12" cy="12" r="7"/>',
    "logout": '<path d="M10 3H5v18h5M15 8l4 4-4 4M19 12H9"/>',
    "school": '<path d="M4 21V9l8-5 8 5v12zM10 21v-5h4v5"/><circle cx="12" cy="11" r="1.500"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 018 0v4"/>',
    "eye": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/>',
    "card": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 10h18"/>',
    "at": '<circle cx="12" cy="12" r="4"/><path d="M16 8v6a3 3 0 006 0v-2a10 10 0 10-4 8"/>',
    "key": '<circle cx="8" cy="15" r="5"/><path d="M12 12l9-9M17 7l3 3"/>',
    "shield": '<path d="M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6z"/>',
    "award": '<circle cx="12" cy="9" r="6"/><path d="M9 14l-2 8 5-3 5 3-2-8"/>',
    "heart": '<path d="M12 20S3 14 3 8a5 5 0 019-3 5 5 0 019 3c0 6-9 12-9 12z"/>',
    "code": '<path d="M8 6l-6 6 6 6M16 6l6 6-6 6"/>',
    "pen": '<path d="M4 20l4-1L20 7l-3-3L5 16z"/>',
    "bulb": '<path d="M9 18h6M10 22h4M12 2a7 7 0 00-4 13v3h8v-3a7 7 0 00-4-13z"/>',
    "trend": '<path d="M3 17l6-6 4 4 8-8M15 7h6v6"/>',
    "chip": '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M10 10h4v4h-4zM9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
    "brain": '<path d="M12 4a4 4 0 00-7 3 4 4 0 00-1 7 4 4 0 004 6c2 1 4 0 4-2zM12 8h7M12 12h5l2 3M12 17h6"/><circle cx="20" cy="8" r="1"/><circle cx="19" cy="17" r="1"/>',
    "chevron": '<path d="M6 9l6 6 6-6"/>',
    "check": '<path d="M5 12l5 5 9-10"/>',
    "x-circle": '<circle cx="12" cy="12" r="9"/><path d="M9 9l6 6M15 9l-6 6"/>',
}


@register.simple_tag
def icon(name, size=18):
    return mark_safe(
        f'<svg class="icon" width="{int(size)}" height="{int(size)}" viewBox="0 0 24 24" '
        'fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
        f'stroke-linejoin="round" aria-hidden="true">{ICONS.get(name, "")}</svg>')
