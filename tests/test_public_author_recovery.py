import asyncio
import json
import time
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs

import httpx
import pytest
from telethon import types

from conftest import message, photo
from family_photo.db import people, public_author_checks
from family_photo.public_authors import UNKNOWN_AUTHOR
from family_photo.telegram import Synchronizer, normalize


GROUP = '-1001'
OTHER_GROUP = '-1002'


@pytest.fixture
def after_pass_interval(monkeypatch):
    stamp = int(time.time())
    def advance():
        monkeypatch.setattr(time, 'time', lambda: stamp + 301)
    return advance


def enrich(config, archive, replies, *, group=GROUP):
    """Each pass gets a fresh worker and in-memory HTTP transport."""
    calls = []

    def reply(request):
        assert request.url.path.rsplit('/', 1)[-1] == 'getChatMember'
        if request.headers.get('content-type', '').startswith('application/json'):
            fields = json.loads(request.content)
        else:
            fields = {k: values[0] for k, values in parse_qs(request.content.decode()).items()}
        pair = (str(fields['chat_id']), int(fields['user_id']))
        calls.append(pair)
        status, body = replies(*pair)
        return httpx.Response(status, json=body)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as http:
            worker = Synchronizer(config, archive, SimpleNamespace())
            await worker.sync_public_authors(group, http=http)

    asyncio.run(run())
    return calls


def member(uid, *, status='member', **profile):
    return 200, {'ok': True, 'result': {
        'status': status, 'user': {'id': uid, 'is_bot': False, **profile},
    }}


@pytest.mark.parametrize(('public_profile', 'expected'), [
    ({'first_name': 'Астра'}, 'Астра'),
    ({'first_name': 'Астра', 'last_name': 'Примерова'}, 'Астра Примерова'),
    ({'first_name': 'Астра', 'last_name': 'Примерова', 'username': 'synthetic_astra'}, '@synthetic_astra'),
    ({'first_name': 'Астра (@not_a_verified_handle)'}, 'Астра (@not_a_verified_handle)'),
])
def test_public_bot_profile_for_a_contact_without_reader_username(
        config, archive, client, public_profile, expected, after_pass_interval):
    saved_contact = types.User(id=42, first_name='Частное домашнее прозвище', contact=True)
    event = SimpleNamespace(id=1, date=datetime.now(timezone.utc), sender_id=42,
                            get_sender=AsyncMock(return_value=saved_contact))
    archived = asyncio.run(normalize(event))
    assert archived['sender'] == UNKNOWN_AUTHOR
    archive.ingest(GROUP, photo(1) | archived)
    archive.ingest(OTHER_GROUP, photo(1, sender_id='42', sender='Имя из другой группы'))
    calls = enrich(config, archive, lambda gid, uid: member(uid, **public_profile))

    assert calls == [(GROUP, 42)]
    assert client.get(f'/v1/groups/{GROUP}/messages/1').json['sender'] == expected
    assert client.get(f'/v1/groups/{GROUP}/media').json['items'][0]['sender'] == expected
    assert archive.history(OTHER_GROUP)['items'][0]['sender'] == 'Имя из другой группы'
    after_pass_interval()
    assert enrich(config, archive, lambda gid, uid: pytest.fail('repeated member lookup')) == []


def test_verified_profile_updates_archived_combined_label_outside_recent_history(config, archive, client):
    archive.ingest(GROUP, photo(1, sender_id='42', sender='Астра (@old_example)'))
    for mid in range(2, 56):
        archive.ingest(GROUP, message(mid, sender_id='88', sender='@recent_example'))

    def reply(gid, uid):
        if uid == 42:
            return member(uid, first_name='Астра', username='new_example')
        return member(uid, first_name='Флора', username='recent_example')

    assert (GROUP, 42) in enrich(config, archive, reply)
    assert client.get(f'/v1/groups/{GROUP}/messages/1').json['sender'] == '@new_example'
    assert client.get(f'/v1/groups/{GROUP}/media').json['items'][0]['sender'] == '@new_example'


def test_old_unknown_author_in_a_bound_archive_without_an_existing_profile(config, archive):
    archived_group = 'export:1234567890abcdef'
    config = replace(config, group_bindings=((GROUP, archived_group),))
    archive.add_group(archived_group, 'Тестовый архив', kind='supergroup')
    archive.ingest(archived_group, message(1, sender_id='42', sender=UNKNOWN_AUTHOR))
    for mid in range(2, 56):
        archive.ingest(archived_group, message(mid, sender_id='88', sender='@recent_example'))
    # Reproduce the pre-upgrade state: no queued lookups and no profile for the older sender.
    with archive.engine.begin() as db:
        db.execute(public_author_checks.delete().where(public_author_checks.c.group_id == archived_group))
        db.execute(people.delete().where(people.c.group_id == archived_group, people.c.sender_id == '42'))

    calls = enrich(config, archive, lambda chat_id, uid: member(uid, first_name='Флора'),
                   group=archived_group)
    assert (GROUP, 42) in calls
    assert archive.history(archived_group, before=2)['items'][0]['sender'] == 'Флора'


@pytest.mark.parametrize('invalid_reply', [
    member(43, first_name='Чужой профиль'),
    member(True, first_name='Некорректный ID'),
    member(42, status='left', first_name='Бывший участник'),
    member(42, status='kicked', first_name='Удалённый участник'),
    (200, {'ok': True, 'result': {'status': 'member'}}),
    (403, {'ok': False, 'error_code': 403, 'description': 'Forbidden'}),
])
def test_unverified_profile_never_relabels_archived_sender(config, archive, client, invalid_reply,
                                                          after_pass_interval):
    archive.ingest(GROUP, message(sender=UNKNOWN_AUTHOR))
    assert enrich(config, archive, lambda gid, uid: invalid_reply) == [(GROUP, 42)]
    assert client.get(f'/v1/groups/{GROUP}/messages/1').json['sender'] == UNKNOWN_AUTHOR
    after_pass_interval()
    assert enrich(config, archive, lambda gid, uid: pytest.fail('uncached negative result')) == []


def test_member_lookup_budget(config, archive):
    for mid in range(1, 10):
        archive.ingest(GROUP, message(mid, sender_id=str(100+mid), sender=UNKNOWN_AUTHOR))

    calls = enrich(config, archive, lambda gid, uid: member(uid, first_name=f'Участник {uid}'))
    assert 1 <= len(calls) <= 3
    assert len(calls) == len(set(calls))


def test_rate_limit_stops_further_requests_and_survives_worker_restart(config, archive,
                                                                      after_pass_interval):
    for mid in range(1, 5):
        archive.ingest(GROUP, message(mid, sender_id=str(100+mid), sender=UNKNOWN_AUTHOR))
    limited = enrich(config, archive, lambda gid, uid: (
        429, {'ok': False, 'error_code': 429, 'parameters': {'retry_after': 86400}}))
    assert len(limited) == 1
    after_pass_interval()
    assert enrich(config, archive, lambda gid, uid: pytest.fail('retried before retry_after')) == []
