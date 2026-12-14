"""Synthetic objects and per-operation counts. No external storage."""
import gzip
import io
import json
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image
from sqlalchemy import event, select

from family_photo.animations import classify
from family_photo.db import export_files, export_jobs, media, site_uploads
from family_photo.objects import Objects
from family_photo.preview_dimensions import backfill
from family_photo.stickers import read_animation


KEY = 'media/' + 'a' * 32
LIMIT = 1024 * 1024


def sticker_source(config, data, reported):
    s3 = Mock()
    stream = io.BytesIO(data)
    stream.read = Mock(wraps=stream.read)
    s3.head_object.return_value = {'ContentLength': len(data)}
    response = {'Body': stream}
    if reported is not None:
        response['ContentLength'] = reported
    s3.get_object.return_value = response
    return Objects(replace(config, storage='s3', bucket='synthetic', prefix='test'), s3), stream


def test_sticker_uses_one_get_and_closes_the_stream(config):
    animation = {'w': 512, 'h': 512, 'fr': 30, 'ip': 0, 'op': 60, 'layers': []}
    data = gzip.compress(json.dumps(animation).encode()).ljust(LIMIT, b'\0')
    objects, stream = sticker_source(config, data, len(data))
    assert read_animation(objects, KEY) == animation
    assert stream.closed
    objects.s3.get_object.assert_called_once_with(Bucket='synthetic', Key='test/' + KEY)
    objects.s3.head_object.assert_not_called()


@pytest.mark.parametrize('reported', [LIMIT + 1, None, 100])
def test_oversized_sticker_is_rejected_even_without_reliable_headers(config, reported):
    objects, stream = sticker_source(config, b'x' * (2 * LIMIT), reported)
    with pytest.raises(ValueError, match='Sticker too large'):
        read_animation(objects, KEY)
    assert stream.closed
    if reported == LIMIT + 1:
        stream.read.assert_not_called()
    else:
        assert sum(call.args[0] for call in stream.read.call_args_list) == LIMIT + 1


def test_oversized_local_sticker_closes_file_without_reading_it(config, monkeypatch):
    objects = Objects(replace(config, storage='local'))
    path = objects.root / KEY
    path.parent.mkdir()
    with path.open('wb') as file:
        file.truncate(128 * LIMIT)
    with path.open('rb') as file:
        source = Mock(wraps=file)
        monkeypatch.setattr('family_photo.objects.open', lambda *args: source, raising=False)
        with pytest.raises(ValueError, match='Sticker too large'):
            read_animation(objects, KEY)
        assert file.closed
        source.read.assert_not_called()


def test_local_usage_stats_each_file_once_and_excludes_links(config, monkeypatch):
    objects = Objects(replace(config, storage='local'))
    folder = objects.root / 'media'
    folder.mkdir()
    files = [folder / f'{i:032x}' for i in range(128)]
    for path in files:
        path.write_bytes(b'123')
    (objects.root / 'alias').symlink_to(files[0])
    (objects.root / 'linked-folder').symlink_to(folder, target_is_directory=True)
    (objects.root / 'dangling').symlink_to(folder / 'missing')
    calls = []
    def counted(original):
        def check(path, *args, **kwargs):
            if path.parent == folder:
                calls.append(path)
            return original(path, *args, **kwargs)
        return check

    for name in ('stat', 'is_symlink', 'is_file'):
        monkeypatch.setattr(Path, name, counted(getattr(Path, name)))
    usage = objects.usage()
    assert usage['objects'] == 128
    assert usage['media_bytes'] == usage['objects_bytes'] == 384
    assert len(calls) == 128


def test_preview_backfill_reads_per_distinct_key_and_decodes_each_upload_once(archive, monkeypatch):
    image = io.BytesIO()
    Image.new('RGB', (40, 30)).save(image, 'JPEG')
    records = [dict(id=f'{i:032x}', group_id='-1001', created=1, object_key=KEY,
                    thumb_key=f'thumbnails/{i % 8:032x}') for i in range(64)]
    with archive.engine.begin() as c:
        c.execute(media.insert(), [
            dict(row, message_id=i, identity=str(i), kind='video', mime='video/mp4',
                 name='synthetic', state='ready') for i, row in enumerate(records)])
        c.execute(site_uploads.insert(), [
            dict(row, actor_id='test', value=json.dumps({'synthetic': i})) for i, row in enumerate(records)])
    loads = json.loads
    decoded = []

    def counted(raw, *args, **kwargs):
        if isinstance(raw, str) and raw.startswith('{"synthetic":'):
            decoded.append(raw)
        return loads(raw, *args, **kwargs)

    def get(**params):
        assert params['Key'].split('/')[-2] == 'thumbnails'
        assert params['Range'] == 'bytes=0-524287'
        return {'Body': io.BytesIO(image.getvalue())}

    s3 = Mock()
    s3.get_object.side_effect = get
    objects = Objects(replace(archive.objects.config, storage='s3', bucket='synthetic'), s3)
    with monkeypatch.context() as patch:
        patch.setattr(json, 'loads', counted)
        result = backfill(archive.engine, objects, batch_size=64)
    assert result == dict(examined=64, updated=64, unavailable=0, uploads_examined=64, uploads_updated=64)
    with archive.engine.connect() as c:
        assert set(c.execute(select(media.c.width, media.c.height))) == {(40, 30)}
        actual = [loads(row.value) for row in c.execute(select(site_uploads.c.value).order_by(site_uploads.c.id))]
        assert actual == [dict(synthetic=i, width=40, height=30) for i in range(64)]
    assert (s3.get_object.call_count, len(decoded)) == (16, 64)


def test_preview_failure_is_counted_per_row_and_retried_next_batch(archive, monkeypatch):
    with archive.engine.begin() as c:
        c.execute(site_uploads.insert(), [
            dict(id=str(i), group_id='-1001', created=1, object_key=KEY, thumb_key='thumbnails/' + 'a' * 32,
                 actor_id='test', value='{}') for i in range(4)])
    image = io.BytesIO()
    Image.new('RGB', (40, 30)).save(image, 'JPEG')
    calls = []

    def transient_failure(key, **kwargs):
        calls.append(key)
        if len(calls) == 1:
            raise OSError('synthetic outage')
        yield image.getvalue()

    monkeypatch.setattr(archive.objects, 'read', transient_failure)
    result = backfill(archive.engine, archive.objects, batch_size=2)
    assert (len(calls), result['uploads_updated'], result['unavailable']) == (2, 2, 2)
    retry = backfill(archive.engine, archive.objects, batch_size=2)
    assert (len(calls), retry['uploads_updated'], retry['unavailable']) == (3, 2, 0)


def test_reclassification_checks_source_pins_once_for_all_exports(archive):
    with archive.engine.begin() as c:
        c.execute(media.insert().values(id='media-id', group_id='-1001', created=1, object_key=KEY,
                  message_id=1, identity='gif', kind='video', mime='video/mp4', name='clip', state='ready'))
        c.execute(export_jobs.insert(), [
            dict(id=str(i), actor_id='test', value=json.dumps(dict(
                groups=['-1001' if i == 3 else '-1002'], videos=True,
                state='queued' if i < 3 else 'ready'))) for i in range(15)])
        c.execute(export_files.insert().values(job_id='0', ordinal=1, object_key=KEY, name='clip', size=1))
    lookups = []

    def count_pins(conn, cursor, statement, params, context, many):
        if statement.startswith('SELECT') and 'photo_export_files.job_id' in statement.partition('FROM')[0]:
            lookups.append(statement)

    event.listen(archive.engine, 'before_cursor_execute', count_pins)
    try:
        assert len(classify(archive, [dict(identity='gif', mime='video/mp4', object_key=KEY)])) == 1
    finally:
        event.remove(archive.engine, 'before_cursor_execute', count_pins)
    with archive.engine.connect() as c:
        retired = {row.id for row in c.execute(select(export_jobs))
                   if json.loads(row.value)['state'] == 'cleaning'}
        assert retired == {'0', '3'}
    assert len(lookups) == 1
