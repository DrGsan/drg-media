"""Shared Telegram labels never use the reader's private contact nickname."""

import hashlib
import re
import unicodedata

UNKNOWN_AUTHOR = 'Участник Telegram'
UNKNOWN_LABELS = {'', 'участник telegram', 'автор не уточнен', 'неизвестный отправитель',
                  'telegram participant', 'author unspecified', 'unknown sender'}
LEGACY_WITH_USERNAME = re.compile(r'.+ \(@[a-zA-Z0-9_]+\)$')


def known_name(value):
    value = value.strip() if isinstance(value, str) else ''
    key = ' '.join(unicodedata.normalize('NFKC', value).casefold().replace('ё','е').split())
    return value if key not in UNKNOWN_LABELS else ''


def profile_label(username, first_name, last_name):
    username = username.strip().lstrip('@') if isinstance(username, str) else ''
    if username:
        return '@' + username
    first = first_name.strip() if isinstance(first_name, str) else ''
    last = last_name.strip() if isinstance(last_name, str) else ''
    return known_name(first + (' ' + last if last else '')) if first else ''


def public_name(entity):
    username = getattr(entity, 'username', None)
    if getattr(entity, 'contact', False) or getattr(entity, 'mutual_contact', False):
        return profile_label(username, None, None) or UNKNOWN_AUTHOR
    return (profile_label(username, getattr(entity, 'first_name', None), getattr(entity, 'last_name', None))
            or known_name(getattr(entity, 'title', None)) or UNKNOWN_AUTHOR)


def bot_member_name(member, user_id):
    if not isinstance(member, dict):
        return ''
    status = member.get('status')
    if status not in ('creator', 'administrator', 'member') and not (status == 'restricted' and member.get('is_member') is True):
        return ''
    user = member.get('user')
    if (not isinstance(user, dict) or type(user.get('id')) is not int or user['id'] != user_id
            or type(user.get('is_bot')) is not bool or not isinstance(user.get('first_name'), str)):
        return ''
    return profile_label(user.get('username'), user.get('first_name'), user.get('last_name'))


def message_author(sender_id, profile_name):
    # Export hashes and old free-form message labels do not establish a Telegram identity.
    if not str(sender_id).lstrip('-').isdigit():
        return UNKNOWN_AUTHOR
    return known_name(profile_name) or UNKNOWN_AUTHOR


def author_version(fingerprint, name):
    # Existing notices use this opaque version to refresh old shared author labels.
    suffix = hashlib.sha256(name.encode()).hexdigest()[:16]
    return f'{fingerprint}:author:{suffix}'
