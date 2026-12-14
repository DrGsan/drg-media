import asyncio
import os
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from sqlalchemy import event, select
from telethon import types

from family_photo.db import media, messages
from family_photo.telegram import Synchronizer


def _media_row(i, *, state='ready', stored=True):
    return dict(id=str(i), group_id='-1001', message_id=i, created=1700000000,
                identity=str(i), kind='photo', mime='image/jpeg', name='sample.jpg',
                state=state, object_key='media/' + str(i) if stored else None)


def test_cleanup_skips_database_without_downloads(config, archive):
    sync = Synchronizer(config, archive, None)
    with patch.object(archive.engine, 'connect', wraps=archive.engine.connect) as connections:
        assert sync.clean_downloads() == {}
        sync.download_cache.root.mkdir()
        assert sync.clean_downloads() == {'temporary_removed': 0, 'temporary_bytes': 0}
        with sync.download_cache.open(SimpleNamespace(id=1), 1, config.data_dir/'fallback') as cp:
            (cp.directory/'checkpoint.json').write_text(r'{"identity":"\ud800"}')
        assert sync.clean_downloads()['temporary_removed'] == 0
        connections.assert_not_called()


def test_cleanup_only_queries_checkpoints_and_respects_leases(config, archive):
    sync = Synchronizer(config, archive, None)
    cache = sync.download_cache
    with archive.engine.begin() as c:
        c.execute(media.insert(), [
            _media_row(i, state='pending' if i == 2 else 'ready', stored=i != 3)
            for i in range(1, 21)
        ])
    paths = {}
    for i in range(1, 5):
        with cache.open(SimpleNamespace(id=i), 1, config.data_dir/'fallback') as cp:
            cp.write(b'x')
            paths[i] = cp.directory
    (paths[4]/'checkpoint.json').write_text('{')
    os.utime(paths[4], (1, 1))
    statements = []

    @event.listens_for(archive.engine, 'before_cursor_execute')
    def capture(conn, cursor, statement, params, context, many):
        if 'telegram_media' in statement:
            statements.append(params)

    with cache.open(SimpleNamespace(id=5), 1, config.data_dir/'fallback') as active:
        active.write(b'x')
        assert sync.clean_downloads()['temporary_removed'] == 2
        assert active.directory.is_dir()
        assert not paths[1].exists() and not paths[4].exists()
        assert paths[2].is_dir() and paths[3].is_dir()
    assert len(statements) == 1
    params = statements[0]
    values = set(params.values() if isinstance(params, dict) else params)
    assert {'1', '2', '3'} <= values <= {'ready', '1', '2', '3', '5'}
    assert sync.clean_downloads()['temporary_removed'] == 1


def test_cleanup_handles_more_checkpoints_than_one_batch(config, archive):
    sync = Synchronizer(config, archive, None)
    cache = sync.download_cache
    ids = {str(i) for i in range(1001)}
    with archive.engine.begin() as c:
        c.execute(media.insert(), [_media_row(i) for i in range(len(ids))])
    with patch.object(cache, 'checkpoint_identities', return_value=ids), patch.object(cache, 'clean') as clean:
        sync.clean_downloads()
        clean.assert_called_once_with(ids)


def test_replay_reads_old_content_only_to_retain_reaction_people(config, archive):
    sync = Synchronizer(config, archive, None)
    message = SimpleNamespace(id=1, date=datetime.fromtimestamp(1700000000, timezone.utc),
                              raw_text='Example', sender_id=42, get_sender=AsyncMock(return_value=None))
    reaction = SimpleNamespace(reaction=types.ReactionEmoji('👍'), count=2)
    people = [{'id': '11'}, {'id': '12'}]

    def saved_reactions():
        with archive.engine.connect() as c:
            key = c.execute(select(messages.c.content_key)).scalar_one()
        return archive.objects.read_json(key)['reactions']

    async def scenario():
        message.reactions = SimpleNamespace(results=[reaction])
        await sync.apply('-1001', message, reaction_people={'👍': people})
        with patch.object(archive.objects, 'read_json', wraps=archive.objects.read_json) as reads:
            await sync.apply('-1001', message)
            assert reads.call_count == 1
        assert saved_reactions()[0]['people'] == people
        message.reactions = None
        with patch.object(archive.objects, 'read_json', wraps=archive.objects.read_json) as reads:
            await sync.apply('-1001', message)
            await sync.apply('-1001', message)
            reads.assert_not_called()
        assert saved_reactions() == []

    asyncio.run(scenario())
