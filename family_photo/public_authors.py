"""Shared Telegram labels never use the reader's private contact nickname."""

import hashlib

UNKNOWN_AUTHOR = 'Участник Telegram'
UNKNOWN_LABELS = {'', UNKNOWN_AUTHOR, 'Автор не уточнён', 'Неизвестный отправитель'}


def known_name(value):
    value = (value or '').strip()
    return value if value not in UNKNOWN_LABELS else ''


def public_name(entity):
    username = (getattr(entity, 'username', '') or '').strip().lstrip('@')
    if getattr(entity, 'contact', False) or getattr(entity, 'mutual_contact', False):
        return '@' + username if username else UNKNOWN_AUTHOR
    parts = [getattr(entity, field, '') or '' for field in ('first_name', 'last_name')]
    name = ' '.join(part.strip() for part in parts if part.strip()) or getattr(entity, 'title', '')
    if name and username:
        return f'{name} (@{username})'
    return name or ('@' + username if username else UNKNOWN_AUTHOR)


def message_author(sender_id, profile_name):
    # Export hashes and old free-form message labels do not establish a Telegram identity.
    if not str(sender_id).lstrip('-').isdigit():
        return UNKNOWN_AUTHOR
    return known_name(profile_name) or UNKNOWN_AUTHOR


def author_version(fingerprint, name):
    # Existing notices use this opaque version to refresh old shared author labels.
    suffix = hashlib.sha256(name.encode()).hexdigest()[:16]
    return f'{fingerprint}:author:{suffix}'
