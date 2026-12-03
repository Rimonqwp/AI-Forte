"""Blank song facts come from the Apple catalog only for a certain match, and never include who wrote the song."""
import pytest
import requests

from workbench import media, song_titles

# Titles, artists and lengths as the iTunes Search API (HK) returned them on 2026-12-03.
ZHISHAO = [('至少還有你', '林憶蓮', 274800), ('至少還有你 (Live)', '林憶蓮', 281008), ('至少還有你 (鋼琴版)', '林憶蓮', 207453), ('至少還有你', '林憶蓮', 274547)]
YESTERDAY = [('Yesterday', 'The Beatles', 125667), ('Yesterday (Remastered 2009)', 'The Beatles', 125667), ('Yesterday (Glee Cast Version)', 'Glee Cast', 153720),
             ('Yesterday', 'Tomoharu Hani', 238480)]


@pytest.fixture
def catalog(monkeypatch):
    def use(tracks):
        monkeypatch.setattr(song_titles, '_store_recordings', lambda term, hour: tuple(tracks))
    return use


def facts(title='至少還有你', artist='', video='至少還有你', duration=275):
    return song_titles.missing_facts({'title': video, 'duration': duration, 'suggestion': {'title': title, 'artist': artist}})


def test_a_certain_match_fills_only_the_blank(catalog):
    catalog(ZHISHAO)
    assert facts() == {'status': 'matched', 'fields': {'artist': '林憶蓮'}}
    assert facts(title='', artist='林憶蓮', video='林憶蓮 - 至少還有你') == {'status': 'matched', 'fields': {'title': '至少還有你'}}
    assert facts(artist='別人') == {'status': 'complete', 'fields': {}}


@pytest.mark.parametrize('case', [
    {'duration': 230}, {'duration': None}, {'video': '至少還有你 演唱會現場'}, {'video': '至少還有你 翻唱 cover'},
    {'title': '', 'video': '某視頻'}, {'title': '', 'artist': '林憶蓮', 'video': '一首歌'}])
def test_another_recording_is_left_alone(catalog, case):
    catalog(ZHISHAO)
    assert facts(**case) == {'status': 'none', 'fields': {}}


def test_a_live_video_matches_only_the_live_track(catalog):
    catalog(ZHISHAO)
    assert facts(video='至少還有你 Live', duration=281)['fields'] == {'artist': '林憶蓮'}


def test_the_same_title_by_several_artists_is_ambiguous(catalog):
    catalog(YESTERDAY)
    assert facts(title='Yesterday', video='Yesterday', duration=126) == {'status': 'ambiguous', 'fields': {}}


def test_a_silent_catalog_is_not_an_error(monkeypatch):
    def fail(*_):
        raise requests.Timeout()
    monkeypatch.setattr(song_titles, '_store_recordings', fail)
    assert facts() == {'status': 'unavailable', 'fields': {}}


def test_credits_never_come_from_a_generic_creator_line():
    assert media.credits_from('Written by: Lennon–McCartney') == {}
    assert media.credits_from('詞：林夕\n曲：Davy Chan\nWritten by: X') == {'lyricist': '林夕', 'composer': 'Davy Chan'}
    assert media.credits_from('作曲：甲') == {'composer': '甲'}
