"""Queryable community/catalog tables, independent of account-state migrations."""
from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Column, ForeignKey, ForeignKeyConstraint, Index,
                        Integer, JSON, LargeBinary, MetaData, String, Table, Text)

metadata = MetaData()
songs = Table('catalog_songs', metadata,
    Column('id', String(100), primary_key=True), Column('title', Text, nullable=False),
    Column('artist', Text, nullable=False), Column('instrument', Text, nullable=False),
    Column('level', Integer, nullable=False), Column('key', Text, nullable=False),
    Column('bpm', Integer, nullable=False), Column('cover', Text), Column('date', Text),
    Column('badge', Text), Column('color', Text), Column('style', Text, nullable=False),
    Column('language', Text, nullable=False), Column('tags', JSON, nullable=False),
    Column('types', JSON, nullable=False), Column('home', Boolean, nullable=False),
    Column('demo', Boolean, nullable=False), Column('search_text', Text, nullable=False),
    Column('position', Integer, nullable=False), CheckConstraint('level BETWEEN 1 AND 5'))
arrangements = Table('catalog_arrangements', metadata,
    Column('song_id', String(100), ForeignKey('catalog_songs.id', ondelete='CASCADE'), primary_key=True),
    Column('id', String(100), primary_key=True),
    *[Column(name, Text, nullable=False) for name in (
        'performanceId', 'author', 'avatar', 'instrument', 'type', 'key', 'subtitle',
        'badge', 'description', 'sheet')],
    Column('level', Integer, nullable=False), Column('certified', Boolean, nullable=False),
    Column('authorLevel', Integer), Column('demo', Boolean, nullable=False),
    Column('created_at', Text, nullable=False), CheckConstraint('level BETWEEN 1 AND 5'))
# Where a workbench score came from and who is credited; one row per song, kept apart from the
# original catalogue columns so existing rows and migrations stay unchanged.
song_sources = Table('catalog_song_sources', metadata,
    Column('song_id', String(100), ForeignKey('catalog_songs.id', ondelete='CASCADE'), primary_key=True),
    Column('platform', Text, nullable=False), Column('video_id', Text, nullable=False),
    Column('source_url', Text, nullable=False), Column('video_title', Text, nullable=False),
    Column('channel', Text, nullable=False), Column('channel_url', Text, nullable=False),
    Column('duration_seconds', Integer), Column('upload_date', Text), Column('thumbnail', Text, nullable=False),
    Column('lyricist', Text, nullable=False), Column('composer', Text, nullable=False),
    Column('published_by', String(128), nullable=False), Column('published_by_name', Text, nullable=False),
    Column('created_at', Text, nullable=False))
# Who first sang a song that was published as a cover; no row means nobody else is credited. A table of its own
# for the same reason: the rows that exist stay as they are.
original_artists = Table('catalog_original_artists', metadata,
    Column('song_id', String(100), ForeignKey('catalog_songs.id', ondelete='CASCADE'), primary_key=True),
    Column('name', Text, nullable=False))
# Cover art for songs published from an uploaded audio file (YouTube songs hot-link their thumbnail instead).
song_covers = Table('catalog_song_covers', metadata,
    Column('song_id', String(100), ForeignKey('catalog_songs.id', ondelete='CASCADE'), primary_key=True),
    Column('content_type', Text, nullable=False), Column('body', LargeBinary, nullable=False),
    Column('created_at', Text, nullable=False))
# The playable tab behind a workbench arrangement, with the models that made it.
scores = Table('catalog_scores', metadata,
    Column('song_id', String(100), primary_key=True), Column('arrangement_id', String(100), primary_key=True),
    Column('format', Text, nullable=False), Column('body', JSON, nullable=False),
    Column('transcription_model', Text, nullable=False), Column('arrangement_model', Text, nullable=False),
    Column('uid', String(128), nullable=False), Column('created_at', Text, nullable=False),
    ForeignKeyConstraint(['song_id', 'arrangement_id'], ['catalog_arrangements.song_id', 'catalog_arrangements.id'], ondelete='CASCADE'))
# Which workbench version each published score is. One row per source and version, so a retry, a double click or
# two people publishing at once leave a single record with its first publisher. Scores from before this table
# have no row; they are recognised by their content alone.
publications = Table('catalog_publications', metadata,
    Column('platform', String(20), primary_key=True), Column('source_id', String(40), primary_key=True),
    Column('version_id', String(64), primary_key=True),
    Column('song_id', String(100), nullable=False), Column('arrangement_id', String(100), nullable=False),
    Column('label', Text, nullable=False), Column('created_at', Text, nullable=False),
    ForeignKeyConstraint(['song_id', 'arrangement_id'], ['catalog_arrangements.song_id', 'catalog_arrangements.id'], ondelete='CASCADE'))

practice_counts = Table('catalog_practice_counts', metadata,
    Column('song_id', String(100), primary_key=True), Column('arrangement_id', String(100), primary_key=True),
    Column('count', BigInteger, nullable=False), CheckConstraint('count > 0'),
    ForeignKeyConstraint(['song_id', 'arrangement_id'], ['catalog_arrangements.song_id', 'catalog_arrangements.id'], ondelete='CASCADE'))
practice_events = Table('catalog_practice_events', metadata,
    Column('song_id', String(100), primary_key=True), Column('arrangement_id', String(100), primary_key=True),
    Column('event_id', String(32), primary_key=True),
    ForeignKeyConstraint(['song_id', 'arrangement_id'], ['catalog_arrangements.song_id', 'catalog_arrangements.id'], ondelete='CASCADE'))
song_ratings = Table('catalog_song_ratings', metadata,
    Column('song_id', String(100), ForeignKey('catalog_songs.id', ondelete='CASCADE'), primary_key=True),
    Column('uid', String(128), primary_key=True), Column('value', Integer, nullable=False), CheckConstraint('value BETWEEN 1 AND 5'))
arrangement_ratings = Table('catalog_arrangement_ratings', metadata,
    Column('song_id', String(100), primary_key=True), Column('arrangement_id', String(100), primary_key=True),
    Column('uid', String(128), primary_key=True), Column('value', Integer, nullable=False), CheckConstraint('value BETWEEN 1 AND 5'),
    ForeignKeyConstraint(['song_id', 'arrangement_id'], ['catalog_arrangements.song_id', 'catalog_arrangements.id'], ondelete='CASCADE'))

posts = Table('community_posts', metadata,
    Column('id', String(100), primary_key=True),
    Column('song_id', String(100), ForeignKey('catalog_songs.id'), nullable=True),
    Column('uid', String(128), nullable=False), Column('author', Text, nullable=False),
    Column('category', Text, nullable=False), Column('title', Text, nullable=False),
    Column('body', Text, nullable=False), Column('created_at', Text, nullable=False),
    Column('updated_at', Text, nullable=False))
comments = Table('community_comments', metadata,
    Column('id', String(100), primary_key=True),
    Column('post_id', String(100), ForeignKey('community_posts.id', ondelete='CASCADE'), nullable=False),
    Column('parent_id', String(100), ForeignKey('community_comments.id', ondelete='SET NULL')),
    Column('uid', String(128), nullable=False), Column('author', Text, nullable=False),
    Column('text', Text, nullable=False), Column('created_at', Text, nullable=False))


def reaction_table(name, target):
    return Table(name, metadata, Column('uid', String(128), primary_key=True),
        Column('target_id', String(100), ForeignKey(target + '.id', ondelete='CASCADE'), primary_key=True))


post_likes = reaction_table('community_post_likes', 'community_posts')
comment_likes = reaction_table('community_comment_likes', 'community_comments')
bookmarks = reaction_table('community_bookmarks', 'community_posts')
Index('ix_catalog_publications_arrangement', publications.c.song_id, publications.c.arrangement_id)
Index('ix_catalog_search', songs.c.search_text)
Index('ix_community_song_date', posts.c.song_id, posts.c.created_at, posts.c.id)
Index('ix_community_posts_uid', posts.c.uid)
Index('ix_community_comments_post', comments.c.post_id, comments.c.created_at, comments.c.id)
Index('ix_catalog_sources_video', song_sources.c.platform, song_sources.c.video_id, unique=True)
