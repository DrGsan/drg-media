import asyncio
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from telethon import types
from sqlalchemy import select
from PIL import Image

from family_photo.db import media
from family_photo.telegram import normalize, Synchronizer


def test_normalized_profiles_include_optional_username_without_contact_alias():
    async def author(**fields):
        sender=types.User(id=fields.pop('id',42), **fields)
        source=SimpleNamespace(id=1,date=datetime.now(timezone.utc),sender_id=42,get_sender=AsyncMock(return_value=sender))
        return await normalize(source)
    assert asyncio.run(author(first_name='Анна',last_name='Иванова',username='anna_test'))['sender']=='Анна Иванова (@anna_test)'
    assert asyncio.run(author(first_name='Анна'))['sender']=='Анна'
    assert asyncio.run(author(id=43,first_name='Другой участник'))['sender']=='Участник Telegram'
    assert asyncio.run(author(first_name='Прозвище',last_name='Моё',username='anna_test',contact=True))['sender']=='@anna_test'
    assert asyncio.run(author(first_name='Прозвище',contact=True))['sender']=='Участник Telegram'



def test_public_sender_resolution_of_archived_and_new_messages(archive, client):
    from conftest import photo
    from family_photo.db import messages, people
    gid, other = '-1001', '-1002'
    sid = '42'
    archive.ingest(gid, photo(1, sender='Частное имя', sender_id=sid))
    archive.ingest(gid, photo(2, sender='Автор не уточнён', sender_id=sid))
    archive.ingest(other, photo(1, sender='Имя другого источника', sender_id=sid))
    with archive.engine.begin() as c:
        # Pre-upgrade rows have a raw label with no assertion of provenance.
        c.execute(people.delete().where(people.c.group_id==gid))

    def senders(path):
        return [item['sender'] for item in client.get('/v1/groups/'+gid+path).json['items']]

    def preview():
        return archive.room_previews([{'id':gid,'latest_message_id':2}])[gid]['sender']

    assert senders('/messages') == senders('/media') == ['Участник Telegram']*2
    assert preview() == 'Участник Telegram'
    def message_state():
        return client.post('/v1/groups/'+gid+'/message-states',json={'ids':[1]}).json['items'][0]['fingerprint']
    old_state = message_state()
    before = client.get('/v1/groups/'+gid+'/media-version').json['version']
    archive.save_person(gid, sid, name='Мария Смирнова', avatar_key='avatars/'+'a'*32,
                        avatar_identity='777', checked_at=1)
    assert senders('/messages') == senders('/media') == ['Мария Смирнова']*2
    assert preview() == 'Мария Смирнова'
    assert client.get('/v1/groups/'+gid+'/media-version').json['version'] != before
    item = client.get('/v1/groups/'+gid+'/messages/1').json
    assert item['sender_avatar_version'] == '777'
    assert message_state() == item['version'] != old_state
    archive.save_person(gid, sid, name='Автор не уточнён', checked_at=2)
    archive.ingest(gid, photo(3, sender='Участник Telegram', sender_id=sid))
    assert senders('/messages') == ['Мария Смирнова']*3
    archive.ingest(gid, photo(4, sender='@example_public', sender_id=sid))
    assert senders('/messages') == ['@example_public']*4
    assert archive.history(other)['items'][0]['sender'] == 'Имя другого источника'
    with archive.engine.connect() as c:
        assert c.execute(select(messages.c.sender).where(messages.c.group_id==gid,
                         messages.c.id==1)).scalar_one() == 'Частное имя'


def test_telegram_profile_sources_never_publish_personal_contact_names():
    from family_photo.public_authors import UNKNOWN_AUTHOR, public_name
    for flags in ({'contact': True}, {'mutual_contact': True}):
        entity=types.User(id=42, first_name='Любимая', last_name='мама', **flags)
        assert public_name(entity) == UNKNOWN_AUTHOR
        entity.username='public_example'
        assert public_name(entity) == '@public_example'
    assert public_name(types.User(id=42, first_name='Мария', last_name='Смирнова')) == 'Мария Смирнова'
    assert public_name(None) == UNKNOWN_AUTHOR

def test_group_avatar_rename_change_removal_and_access(config, archive, client, tmp_path, monkeypatch):
    path=tmp_path/'avatar.png';Image.new('RGB',(40,40),'red').save(path)
    entity=SimpleNamespace(title='Новое название',photo=SimpleNamespace(photo_id=123))
    telegram=SimpleNamespace(get_entity=AsyncMock(return_value=entity),download_profile_photo=AsyncMock(return_value=str(path)))
    sync=Synchronizer(config,archive,telegram);asyncio.run(sync.sync_group_profile('-1001'))
    item=next(g for g in client.get('/v1/groups').json['items'] if g['id']=='-1001')
    assert item['title']=='Новое название' and item['has_avatar'] and item['avatar_version']=='123'
    first_key=archive.group_profile('-1001')['avatar_key']
    assert client.get('/v1/groups/-1001/avatar?v=123').status_code==200
    assert client.get('/v1/groups/-1001/avatar?v=wrong').status_code==404
    assert client.get('/v1/groups/-999/avatar').status_code==404
    assert client.get('/v1/groups/-1001/avatar',headers={'Authorization':'wrong'}).status_code==401
    asyncio.run(sync.sync_group_profile('-1001'));assert telegram.get_entity.await_count==1
    archive.save_group_profile('-1001',checked_at=0)
    asyncio.run(sync.sync_group_profile('-1001'));assert telegram.download_profile_photo.await_count==1
    entity.photo.photo_id=124;archive.save_group_profile('-1001',checked_at=0)
    asyncio.run(sync.sync_group_profile('-1001'));assert archive.group_profile('-1001')['avatar_key']!=first_key
    entity.photo=None;archive.save_group_profile('-1001',checked_at=0)
    asyncio.run(sync.sync_group_profile('-1001'));assert client.get('/v1/groups/-1001/avatar').status_code==404
    assert archive.history('-1001')['items']==[]


def test_bound_group_profile_refresh_keeps_id_history_and_originals(config,archive,tmp_path,monkeypatch):
    from conftest import photo
    from family_photo.db import groups
    from sqlalchemy import func
    # The existing export ID is also what site permissions refer to.
    gid='export:abcdef0123456789'
    config=replace(config,group_ids=('-1001',),group_bindings=(('-1001',gid),))
    archive.add_group(gid,'Лёвик',kind='supergroup');archive.ingest(gid,photo())
    with archive.engine.connect() as c:item=dict(c.execute(select(media).where(media.c.group_id==gid)).mappings().one())
    original=tmp_path/'original.jpg';Image.new('RGB',(40,40),'blue').save(original)
    with archive.upload('media') as key:
        archive.objects.put_file(key,original,'image/jpeg');archive.attach_download(item,key,None,original.stat().st_size)
    path=tmp_path/'avatar.png';Image.new('RGB',(40,40),'red').save(path)
    entity=SimpleNamespace(title='Лёвик',photo=SimpleNamespace(photo_id=123))
    telegram=SimpleNamespace(get_entity=AsyncMock(return_value=entity),download_profile_photo=AsyncMock(return_value=str(path)))
    sync=Synchronizer(config,archive,telegram)
    stamp=1700000000;monkeypatch.setattr('family_photo.telegram.time.time',lambda:stamp)
    asyncio.run(sync.sync_group_profile(gid));first=archive.group_profile(gid)['avatar_key']
    # Renaming alone does not download the unchanged avatar again.
    entity.title='Лёвик · семейные фото';stamp+=301
    asyncio.run(sync.sync_group_profile(gid))
    assert archive.group(gid)['title']==entity.title
    assert archive.group_profile(gid)['avatar_key']==first
    assert telegram.download_profile_photo.await_count==1
    telegram.get_entity.assert_awaited_with(-1001)
    # New photo identity changes both content and the versioned browser URL.
    entity.photo.photo_id=124;Image.new('RGB',(40,40),'green').save(path);stamp+=301
    asyncio.run(sync.sync_group_profile(gid))
    second=archive.group_profile(gid)['avatar_key'];assert second!=first
    import io
    with Image.open(io.BytesIO(b''.join(archive.objects.read(second)))) as image:
        red,green,blue=image.getpixel((10,10));assert green>red+50
    archive.collect_garbage()
    assert b''.join(archive.objects.read(key))==original.read_bytes()
    assert archive.history(gid)['items'][0]['media'][0]['id']==item['id']
    # Removing a Telegram avatar also clears its site version and reference.
    entity.photo=None;stamp+=301;asyncio.run(sync.sync_group_profile(gid))
    assert archive.group_profile(gid)['avatar_key'] is None
    assert archive.group_profile(gid)['avatar_identity'] is None
    assert len(archive.history(gid)['items'])==1
    with archive.engine.connect() as c:
        assert c.execute(select(func.count()).select_from(groups).where(groups.c.id==gid)).scalar_one()==1
        assert c.execute(select(media.c.object_key).where(media.c.id==item['id'])).scalar_one()==key


def test_failed_replacement_keeps_old_avatar_and_updates_title_then_retries(config,archive,tmp_path,monkeypatch):
    path=tmp_path/'avatar.png';Image.new('RGB',(40,40),'red').save(path)
    entity=SimpleNamespace(title='Лёвик',photo=SimpleNamespace(photo_id=1))
    telegram=SimpleNamespace(get_entity=AsyncMock(return_value=entity),download_profile_photo=AsyncMock(return_value=str(path)))
    sync=Synchronizer(config,archive,telegram);stamp=1700000000
    monkeypatch.setattr('family_photo.telegram.time.time',lambda:stamp)
    asyncio.run(sync.sync_group_profile('-1001'));old=archive.group_profile('-1001')['avatar_key']
    entity.title='Новое название';entity.photo.photo_id=2;stamp+=301
    telegram.download_profile_photo.return_value=None
    import pytest
    with pytest.raises(ValueError,match='avatar_unavailable'):asyncio.run(sync.sync_group_profile('-1001'))
    assert archive.group('-1001')['title']=='Новое название'
    assert archive.group_profile('-1001')['avatar_key']==old
    asyncio.run(sync.sync_group_profile('-1001'))
    assert telegram.download_profile_photo.await_count==2  # failed calls are throttled too
    telegram.download_profile_photo.return_value=str(path);stamp+=301
    asyncio.run(sync.sync_group_profile('-1001'))
    assert archive.group_profile('-1001')['avatar_identity']=='2'
    assert archive.group_profile('-1001')['avatar_key']!=old


def test_unbound_export_labels_and_legacy_reaction_names_are_private(archive, client):
    from conftest import photo
    gid = '-1001'
    reactions = [{'emoji':'👍','count':2,'people':[{'id':'11','name':'Личное прозвище'},
                                                   {'id':'12','public_name':'Анна'}]}]
    archive.ingest(gid,photo(1,sender='Моя мама',sender_id='export:abc',reactions=reactions))
    item = client.get('/v1/groups/'+gid+'/messages/1').json
    assert item['sender'] == 'Участник Telegram'
    assert item['reactions'][0]['people'] == [{'id':'11','name':'Участник Telegram'},{'id':'12','name':'Анна'}]
    assert client.get('/v1/groups/'+gid+'/media').json['items'][0]['sender'] == 'Участник Telegram'


def test_channel_public_title_belongs_to_author_peer():
    channel = types.Channel(id=77, title='Канал проекта', photo=types.ChatPhotoEmpty(),
                            date=datetime.now(timezone.utc), broadcast=True)
    message = SimpleNamespace(id=1, date=channel.date, sender_id=-1000000000077,
                              get_sender=AsyncMock(return_value=channel))
    assert asyncio.run(normalize(message))['sender'] == 'Канал проекта'
    message.sender_id = 77
    assert asyncio.run(normalize(message))['sender'] == 'Участник Telegram'
