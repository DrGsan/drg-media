"""All three download routes must handle the same single byte ranges."""
from unittest.mock import Mock
from urllib.parse import quote

from sqlalchemy import select

from family_photo.db import media
from test_copies_exports import ready, setup_job
from test_site_messaging import ACTOR, GID, OTHER, messaging, upload


def check_ranges(client, url, body, mime, disposition, *, etag=None):
    size = len(body)
    for header, start, end in (
        (None, 0, size - 1),
        ('bytes=2-5', 2, 5),
        ('bytes=7-', 7, size - 1),
        ('bytes=-3', size - 3, size - 1),
        (f'bytes=-{size + 1}', 0, size - 1),
        (f'bytes=0-{size}', 0, size - 1),
    ):
        response = client.get(url, headers={'Range': header} if header else {})
        assert response.status_code == (206 if header else 200)
        assert response.data == body[start:end + 1]
        assert response.headers['Content-Length'] == str(end - start + 1)
        assert response.headers['Accept-Ranges'] == 'bytes'
        assert response.headers.get('Content-Range') == (f'bytes {start}-{end}/{size}' if header else None)
        assert response.mimetype == mime
        assert response.headers['Content-Disposition'] == disposition
        assert response.headers.get('ETag') == etag
        assert response.headers.get('Content-Security-Policy') == (None if mime == 'application/zip' else "sandbox; default-src 'none'")

    for header in ('bytes=-', 'bytes=-0', 'bytes=6-1', f'bytes={size}-', 'bytes=0-1,4-5', 'items=1-2'):
        response = client.get(url, headers={'Range': header})
        assert response.status_code == 416 and response.data == b''
        assert response.headers['Content-Range'] == f'bytes */{size}'
        assert not any(name in response.headers for name in (
            'Accept-Ranges', 'Content-Disposition', 'ETag', 'Content-Security-Policy'))


def test_archive_media_ranges(client, archive, config):
    body = b'0123456789'
    ready(archive, config, body=body)
    with archive.engine.connect() as c:
        fid = c.execute(select(media.c.id)).scalar_one()
    check_ranges(client, f'/v1/groups/-1001/media/{fid}?download=1', body,
                 'image/jpeg', "attachment; filename*=UTF-8''photo.jpg")


def test_large_media_reads_only_requested_bytes(client, archive, config, monkeypatch):
    key = ready(archive, config)
    with archive.engine.connect() as c:
        fid = c.execute(select(media.c.id)).scalar_one()
    url = f'/v1/groups/{GID}/media/{fid}'
    size = 2**32 + 100
    read = Mock(return_value=iter([b'ab', b'cd']))
    monkeypatch.setattr(archive.objects, 'size', lambda key: size)
    monkeypatch.setattr(archive.objects, 'read', read)

    response = client.get(url, headers={'Range': f'bytes={size}-'})
    assert response.status_code == 416
    assert response.headers['Content-Range'] == f'bytes */{size}'
    read.assert_not_called()

    response = client.get(url, headers={'Range': 'bytes=-4'})
    assert response.status_code == 206 and response.data == b'abcd'
    assert response.headers['Content-Length'] == '4'
    assert response.headers['Content-Range'] == f'bytes {size - 4}-{size - 1}/{size}'
    read.assert_called_once_with(key, size - 4, size - 1)


def test_site_upload_ranges(client, messaging):
    body = b'0123456789'
    item = upload(messaging[0], body=body)
    url = f"/v1/groups/{GID}/site-uploads/{item['id']}?actor_id={ACTOR}"
    check_ranges(client, url, body, 'application/octet-stream',
                 "attachment; filename*=UTF-8''" + quote(item['name'], safe=''))


def test_pending_upload_checks_owner_before_range(client, messaging, archive, monkeypatch):
    item = upload(messaging[0])
    url = f"/v1/groups/{GID}/site-uploads/{item['id']}?actor_id={OTHER}"
    size = Mock(wraps=archive.objects.size)
    monkeypatch.setattr(archive.objects, 'size', size)
    response = client.get(url, headers={'Range': 'bytes=6-1'})
    assert response.status_code == 404
    assert 'Content-Range' not in response.headers
    size.assert_not_called()


def test_export_ranges(client, archive, config):
    _, jobs, job, _ = setup_job(config, archive)
    jobs.tick()
    jid = job['id']
    body = b''.join(archive.objects.read(jobs.read(jid)['object_key']))
    check_ranges(client, f'/v1/exports/{jid}/download?actor_id={ACTOR}', body,
                 'application/zip', f'attachment; filename="drg-media-{jid}.zip"', etag=f'"{jid}"')
