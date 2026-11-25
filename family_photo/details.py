"""Reusable sender photos and custom emoji; no Telegram URLs reach consumers."""
import time
from pathlib import Path
from sqlalchemy import select, and_
from sqlalchemy.dialects import sqlite, postgresql
from .public_authors import known_name, message_author, UNKNOWN_AUTHOR
from .db import people, public_author_checks, emoji_assets,garbage

class Details:
    def person_profile(self, c, gid, sid, page):
        if page is not None:
            return page.people.get((gid, str(sid)))
        return c.execute(select(people).where(
            people.c.group_id == gid, people.c.sender_id == str(sid))).mappings().first()

    def person(self, c, row, *, page=None):
        profile = self.person_profile(c, row['group_id'], row['sender_id'], page)
        name = message_author(row['sender_id'], profile and profile['name'])
        result = {'sender': name}
        if profile:
            result.update(sender_avatar_version=profile['avatar_identity'], sender_has_avatar=bool(profile['avatar_key']))
        return result

    def reactor(self, c, gid, person, *, page=None):
        profile = self.person_profile(c, gid, person['id'], page)
        # Older inline labels carry no provenance. Fresh reaction lists identify
        # the public peer explicitly, even before its group profile is cached.
        result = {key: value for key, value in person.items() if key not in ('name', 'public_name')}
        name = known_name(profile and profile['name']) or known_name(person.get('public_name'))
        if name or person.get('name') or profile:
            result['name'] = name or UNKNOWN_AUTHOR
        if profile:
            result.update(avatar_version=profile['avatar_identity'], has_avatar=bool(profile['avatar_key']))
        return result

    @staticmethod
    def queue_public_authors(c, gid, sender_ids):
        ids = {str(sid) for sid in sender_ids}
        ids = sorted(sid for sid in ids if sid.isascii() and sid.isdecimal() and 0 < int(sid) < 2**52)
        if ids:
            insert = (postgresql if c.dialect.name == 'postgresql' else sqlite).insert
            c.execute(insert(public_author_checks).on_conflict_do_nothing(
                index_elements=[public_author_checks.c.group_id, public_author_checks.c.sender_id]),
                [{'group_id':gid, 'sender_id':sid, 'next_check':0} for sid in ids])

    @staticmethod
    def observe_public_sender(c, gid, sid, name):
        if not known_name(name):
            Details.queue_public_authors(c, gid, [sid])
            return
        if not str(sid).lstrip('-').isdigit():
            return
        insert = (postgresql if c.dialect.name == 'postgresql' else sqlite).insert
        statement = insert(people).values(group_id=gid, sender_id=str(sid), name=name)
        # Profile enrichment owns the avatar and timestamps.
        c.execute(statement.on_conflict_do_update(
            index_elements=[people.c.group_id, people.c.sender_id],
            set_={'name': name}, where=people.c.name != name))

    def emoji(self,c,gid,eid,*,page=None):
        value=page.emojis.get((gid,str(eid))) if page is not None else c.execute(select(emoji_assets).where(emoji_assets.c.group_id==gid,emoji_assets.c.document_id==str(eid))).mappings().first()
        return {'state':value['state'],'mime':value['mime'],'has_thumbnail':bool(value['thumb_key'])} if value else {'state':'pending'}

    def save_person(self,gid,sid,**values):
        where=and_(people.c.group_id==gid,people.c.sender_id==str(sid))
        with self.transaction() as c:
            self.require_active(c,gid)
            insert = (postgresql if c.dialect.name == 'postgresql' else sqlite).insert
            c.execute(insert(people).values(group_id=gid,sender_id=str(sid)).on_conflict_do_nothing(
                index_elements=[people.c.group_id, people.c.sender_id]))
            old = c.execute(select(people).where(where).with_for_update()).mappings().one()
            if 'name' in values and not known_name(values['name']) and known_name(old['name']):
                values.pop('name')
            if 'avatar_key' in values and old['avatar_key'] != values['avatar_key']:
                self.gc(c,old['avatar_key'])
            if values:
                c.execute(people.update().where(where).values(**values))
            if values.get('avatar_key'):c.execute(garbage.delete().where(garbage.c.key==values['avatar_key']))

    def store_person_avatar(self,gid,sid,name,path,identity):
        from .telegram import make_thumbnail
        with self.objects.workspace() as temporary:
            target=Path(temporary)/'avatar.jpg';make_thumbnail(Path(path),target,'photo')
            with self.upload('avatars') as key:
                self.objects.put_file(key,target,'image/jpeg')
                self.save_person(gid,sid,name=name,avatar_key=key,avatar_identity=identity,checked_at=int(time.time()))

    def queue_emoji(self,gid,ids):
        with self.transaction() as c:
            self.require_active(c,gid)
            for eid in set(str(value) for value in ids):
                where=and_(emoji_assets.c.group_id==gid,emoji_assets.c.document_id==eid)
                if not c.execute(select(emoji_assets.c.document_id).where(where)).first():c.execute(emoji_assets.insert().values(group_id=gid,document_id=eid))

    def save_emoji(self,gid,eid,**values):
        where=and_(emoji_assets.c.group_id==gid,emoji_assets.c.document_id==str(eid))
        with self.transaction() as c:
            self.require_active(c,gid)
            old=c.execute(select(emoji_assets).where(where)).mappings().first()
            if not old:return
            for field in ('object_key','thumb_key'):
                if field in values and old[field]!=values[field]:self.gc(c,old[field])
            c.execute(emoji_assets.update().where(where).values(**values))
            for field in ('object_key','thumb_key'):
                if values.get(field):c.execute(garbage.delete().where(garbage.c.key==values[field]))
