"""Bounded worker-only lookup of Telegram group members' public profile fields."""
import json

import httpx
from sqlalchemy import and_, select

from .db import group_management, messages, people, public_author_checks
from .public_authors import LEGACY_WITH_USERNAME, bot_member_name, known_name

PASS_SECONDS = 300
HISTORY_WINDOW = 256
BATCH = 3
SUCCESS_TTL = 86400
UNAVAILABLE_TTL = 21600


def due_authors(archive, gid, stamp):
    # Both the worker budget and the forward scan cursor survive restarts.
    key = 'authors:' + gid
    with archive.transaction() as c:
        archive.require_active(c, gid)
        raw = c.execute(select(group_management.c.value).where(group_management.c.id == key).with_for_update()).scalar()
        state = json.loads(raw) if raw else {}
        if state.get('next_pass', 0) > stamp:
            return []
        cursor = state.get('cursor', 0)
        rows = c.execute(select(messages.c.id, messages.c.sender_id, messages.c.deleted, people.c.name)
            .select_from(messages.outerjoin(people, and_(people.c.group_id == messages.c.group_id,
                                                        people.c.sender_id == messages.c.sender_id)))
            .where(messages.c.group_id == gid, messages.c.id > cursor)
            .order_by(messages.c.id).limit(HISTORY_WINDOW)).mappings().all()
        candidates = {row['sender_id'] for row in rows if not row['deleted'] and
                      (not known_name(row['name']) or LEGACY_WITH_USERNAME.fullmatch(row['name'] or ''))}
        archive.queue_public_authors(c, gid, candidates)
        state.update(cursor=rows[-1]['id'] if rows else cursor, next_pass=stamp + PASS_SECONDS)
        if raw:
            c.execute(group_management.update().where(group_management.c.id == key).values(value=json.dumps(state)))
        else:
            c.execute(group_management.insert().values(id=key, value=json.dumps(state)))
        return c.execute(select(public_author_checks.c.sender_id).where(
            public_author_checks.c.group_id == gid, public_author_checks.c.next_check <= stamp)
            .order_by(public_author_checks.c.next_check, public_author_checks.c.sender_id).limit(BATCH)).scalars().all()


async def lookup_member(http, messaging, chat_id, user_id):
    try:
        response = await http.post(f'https://api.telegram.org/bot{messaging.config.bot_token}/getChatMember',
                                   json={'chat_id':chat_id, 'user_id':user_id})
        try:
            data = response.json()
            data = data if isinstance(data, dict) else {}
        except ValueError:
            data = {}
        if response.status_code == 429 or data.get('error_code') == 429:
            parameters = data.get('parameters')
            retry = parameters.get('retry_after') if isinstance(parameters, dict) else None
            retry = retry if type(retry) is int and retry > 0 else 60
            messaging.pause(retry)
            return '', retry
        if response.status_code >= 500:
            return '', PASS_SECONDS
        if response.status_code == 200 and data.get('ok') is True:
            name = bot_member_name(data.get('result'), user_id)
            if name:
                return name, SUCCESS_TTL
        return '', UNAVAILABLE_TTL
    except httpx.RequestError:
        return '', PASS_SECONDS
