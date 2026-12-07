import concurrent.futures
import sqlite3

import pytest

from sentinel.community import CommunityStore, extract_entities, normalize_entity


def test_normalization_and_context():
    assert normalize_entity('https://EXAMPLE.com/A?utm_source=x&item=1#x') == {
        'type': 'url', 'value': 'https://example.com/A?item=1'}
    assert normalize_entity('@friend') == {'type': 'social', 'value': '@friend'}
    assert normalize_entity('LINE: @friend') == {'type': 'line', 'value': 'friend'}
    assert normalize_entity('+886 912-345-678') == {'type': 'phone', 'value': '0912345678'}
    assert normalize_entity('001234567890', 'bank')['value'] == '001234567890'
    assert normalize_entity('0x' + 'Ab' * 20)['value'] == '0x' + 'ab' * 20
    entities = extract_entities('LINE ID: friend @social 電話 0912-345-678 銀行帳號 001234567890 https://EXAMPLE.com/a')
    assert {'type': 'line', 'value': 'friend'} in entities
    assert {'type': 'social', 'value': '@social'} in entities
    assert {'type': 'bank', 'value': '001234567890'} in entities
    assert normalize_entity('friend', 'line')['type'] == 'line'


@pytest.mark.parametrize('query,kind', [('hello world', None), ('javascript:alert(1)', 'url'), ('123', 'phone'), ('12xx', 'bank'), ('bad handle!', 'line'), ('T' + '1' * 33, 'wallet'), ('x', 'unknown')])
def test_invalid_entities(query, kind):
    with pytest.raises(ValueError):
        normalize_entity(query, kind)


def test_threshold_dedup_and_moderation(tmp_path):
    store = CommunityStore(tmp_path / 'community.db')
    entity = normalize_entity('@suspect')
    assert store.lookup(entity)['reports']['status'] == 'not_reported'
    assert store.report([entity], 'browser1', 'case-secret') == 1
    assert store.report([entity, entity], 'browser1', 'case-other') == 0
    assert store.lookup(entity)['reports']['count'] == 0
    assert store.lookup(entity)['reports']['status'] == 'below_threshold'
    store.report([entity], 'browser2', 'case2')
    store.report([entity], 'browser3', 'case3')
    result = store.lookup(entity)
    assert result['reports']['count'] == 3
    assert result['official'] == []
    assert result['official_status'] == 'not_connected'
    assert result['moderation']['unverified'] is True
    ticket = store.appeal(entity, 'private appeal', 'private@example.com')
    assert len(ticket) >= 32
    assert store.appeal_status(ticket)['status'] == 'pending'
    assert store.lookup(entity)['reports']['count'] == 3
    row = store.list_items()['appeals'][0]
    assert row['text'] == 'private appeal'
    assert store.review('appeal', row['id'], 'accepted', 'operator note')
    assert store.appeal_status(ticket)['status'] == 'accepted'
    assert 'contact' not in store.appeal_status(ticket)
    assert store.lookup(entity)['reports']['count'] == 0
    report = store.list_items()['reports'][0]
    assert store.review('report', report['id'], 'dismissed', 'not proven')
    assert store.lookup(entity)['reports']['count'] == 0
    assert store.review('appeal', row['id'], 'rejected')
    assert store.lookup(entity)['reports']['status'] == 'below_threshold'
    assert store.review('report', report['id'], 'upheld')
    assert store.lookup(entity)['reports']['count'] == 3
    with pytest.raises(ValueError):
        store.review('report', report['id'], 'accepted')


def test_private_persistence_and_retention(tmp_path):
    now = [2_000_000_000.0]
    path = tmp_path / 'private.db'
    store = CommunityStore(path, clock=lambda: now[0])
    identity, cookie = store.reporter_cookie()
    assert store.reporter_cookie(cookie) == (identity, cookie)
    assert store.reporter_cookie(cookie + 'x')[0] != identity
    entity = normalize_entity('@highly_private_handle')
    store.report([entity], identity, 'private-case')
    ticket = store.appeal(entity, 'sensitive appeal text', 'private@address.test')
    raw = path.read_bytes()
    for secret in [b'highly_private_handle', b'private-case', b'sensitive appeal text', b'private@address.test', identity.encode()]:
        assert secret not in raw
    assert store.key_path.stat().st_mode & 0o777 == 0o660
    reopened = CommunityStore(path, clock=lambda: now[0])
    assert reopened.reporter_cookie(cookie) == (identity, cookie)
    assert reopened.appeal_status(ticket)['status'] == 'pending'
    now[0] += 30 * 86400 + 1
    assert reopened.lookup(entity)['reports']['status'] == 'not_reported'
    assert reopened.appeal_status(ticket) is None
    assert reopened.list_items() == {'reports': [], 'appeals': []}
    with sqlite3.connect(path) as conn:
        assert conn.execute('select count(*) from reports').fetchone()[0] == 0


def test_concurrent_key_creation(tmp_path):
    path = tmp_path / 'concurrent.db'
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        stores = list(pool.map(lambda _: CommunityStore(path), range(16)))
    _, cookie = stores[0].reporter_cookie()
    assert all(store.reporter_cookie(cookie)[1] == cookie for store in stores)


def test_invalid_report_is_atomic(tmp_path):
    store = CommunityStore(tmp_path / 'atomic.db')
    with pytest.raises(ValueError):
        store.report([normalize_entity('@valid'), {'type': 'bank', 'value': 'invalid'}], 'reporter', 'case')
    assert store.list_items()['reports'] == []


def test_numeric_bank_query_and_boundaries():
    assert normalize_entity('001234567890') == {'type': 'bank', 'value': '001234567890'}
    assert normalize_entity('0912345678')['type'] == 'phone'
    assert {'type': 'bank', 'value': '001234567890'} in extract_entities('帳號：001234567890')
    assert extract_entities('myaddress@example.com') == []
    assert extract_entities('LINE: @friend') == [{'type': 'line', 'value': 'friend'}]


def test_private_review_notes_and_appeal_validation(tmp_path):
    store = CommunityStore(tmp_path / 'privacy.db')
    entity = normalize_entity('@suspect')
    for text, contact in [('', 'a@b.test'), ('x' * 5001, 'a@b.test')]:
        with pytest.raises(ValueError):
            store.appeal(entity, text, contact)
    ticket = store.appeal(entity, 'private text', 'private contact')
    row = store.list_items()['appeals'][0]
    assert store.review('appeal', row['id'], 'rejected', 'private moderation reason')
    assert b'private moderation reason' not in store.path.read_bytes()
    assert store.list_items()['appeals'][0]['note'] == 'private moderation reason'
    assert store.appeal_status(ticket + 'x') is None
    assert store.appeal_status('arbitrary') is None


def _open_cookie(args):
    path, cookie = args
    return CommunityStore(path).reporter_cookie(cookie)


def test_multiprocess_key_initialization(tmp_path):
    # Separate processes exercise flock semantics, including a cold database/key.
    import multiprocessing

    path = tmp_path / 'process.db'
    with concurrent.futures.ProcessPoolExecutor(max_workers=4, mp_context=multiprocessing.get_context('fork')) as pool:
        results = list(pool.map(_open_cookie, [(path, None)] * 8))
        cookie = results[0][1]
        checked = list(pool.map(_open_cookie, [(path, cookie)] * 8))
    assert all(result == results[0] for result in checked)


def test_lookup_bare_hostname_and_explicit_line_boundaries():
    assert normalize_entity('Example.COM/path?item=1')['value'] == 'https://example.com/path?item=1'
    assert normalize_entity('friend', 'social') == {'type': 'social', 'value': '@friend'}
    assert extract_entities('pipelinefriend lineage') == []
    assert extract_entities('LINE：friend') == [{'type': 'line', 'value': 'friend'}]
    assert len(extract_entities(' '.join('@user' + str(i) for i in range(200)))) <= 100


def test_phone_landline_and_suppressed_lookup_status(tmp_path):
    assert normalize_entity("02-2345-6789") == {"type": "phone", "value": "0223456789"}
    assert normalize_entity("+886-2-2345-6789") == {"type": "phone", "value": "0223456789"}
    store = CommunityStore(tmp_path / "community.sqlite3")
    entity = {"type": "line", "value": "example_account"}
    ticket = store.appeal(entity, "請核對帳號來源", "")
    appeal = store.list_items()["appeals"][0]
    store.review("appeal", appeal["id"], "accepted", "核對完成暫停公開")
    assert store.lookup(entity)["reports"]["status"] == "suppressed"
    assert store.appeal_status(ticket)["status"] == "accepted"


def test_shared_database_reopen_does_not_chmod_another_service_file(tmp_path, monkeypatch):
    path = tmp_path / "shared.sqlite3"
    CommunityStore(path)
    def deny_chmod(*_):
        raise PermissionError("shared group writer is not the database owner")
    monkeypatch.setattr("sentinel.community.os.fchmod", deny_chmod)
    assert CommunityStore(path).lookup(normalize_entity("@demo"))["reports"]["count"] == 0
