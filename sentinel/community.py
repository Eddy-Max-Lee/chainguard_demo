"""Private, local community submissions. Reports never represent an official verdict."""

import fcntl
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from sentinel.intelligence_store import canonical_url, stamp
from sentinel.wallet_addresses import address_key, extract_addresses

LINE = r"(?<![a-zA-Z0-9_])LINE(?:\s*(?:ID|帳號))?(?:\s*[:：=]\s*|\s+|(?=@))@?([a-zA-Z0-9_.-]{2,40})(?![a-zA-Z0-9_.-])"
PHONE = r"(?<!\d)(?:\+886[ -]?[2-9](?:[ -]?\d){7,8}|0[2-9](?:[ -]?\d){7,8})(?!\d)"
BANK = r"(?:銀行帳號|銀行帳戶|帳號|bank\s*(?:account)?)\s*[:：=]?\s*([0-9][0-9 -]{6,24}[0-9])"


def normalize_entity(query, kind=None):
    """Return a canonical typed identifier; ambiguous plain tokens need an explicit kind."""
    if not isinstance(query, str) or not query.strip() or len(query) > 2048:
        raise ValueError('invalid entity')
    value = query.strip()
    if kind is not None and kind not in {'url', 'wallet', 'line', 'social', 'phone', 'bank'}:
        raise ValueError('invalid entity type')
    bare_host = re.fullmatch(r'(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}(?::[0-9]{1,5})?(?:[/?#][^\s]*)?', value)
    if (kind is None or kind == 'url') and bare_host:
        value = 'https://' + value
    if kind == 'url' or (kind is None and re.match(r'https?://', value, re.I)):
        normalized = canonical_url(value)
        if normalized and not re.search(r'[\s\x00-\x1f\x7f]', value):
            return {'type': 'url', 'value': normalized}
    elif kind == 'line' or (kind is None and re.fullmatch(LINE, value, re.I)):
        match = re.fullmatch(LINE, value, re.I)
        value = match.group(1) if match else value.removeprefix('@')
        if re.fullmatch(r'[a-zA-Z0-9_.-]{2,40}', value):
            return {'type': 'line', 'value': value.lower()}
    elif kind == 'social' or (kind is None and value.startswith('@')):
        if kind == 'social' and not value.startswith('@'):
            value = '@' + value
        if re.fullmatch(r'@[a-zA-Z0-9_.-]{1,50}', value):
            return {'type': 'social', 'value': value.lower()}
    elif kind == 'phone' or (kind is None and re.fullmatch(PHONE, value)):
        value = re.sub(r'[ -]', '', value)
        if value.startswith('+886'):
            value = '0' + value[4:]
        if re.fullmatch(r'(?:09\d{8}|0[2-8]\d{7,8})', value):
            return {'type': 'phone', 'value': value}
    elif kind == 'bank' or (kind is None and re.fullmatch(r'[0-9]{10,16}', value)):
        value = re.sub(r'[ -]', '', value)
        if re.fullmatch(r'\d{8,24}', value):
            return {'type': 'bank', 'value': value}
    else:
        items = extract_addresses(value)
        if len(items) == 1 and items[0]['address'].lower() == value.lower():
            if items[0]['validation'] != 'checksum_invalid':
                return {'type': 'wallet', 'value': address_key(items[0])}
    raise ValueError('invalid entity')


def extract_entities(text):
    """Discover explicitly contextual identifiers, without treating bare handles as LINE IDs."""
    if not isinstance(text, str):
        raise ValueError('invalid text')
    text = text[:200_000]
    found = []
    occupied = []
    for pattern, kind, group in [
        (r'https?://[^\s<>"\u3000]+', 'url', 0),
        (LINE, 'line', 1), (BANK, 'bank', 1), (PHONE, 'phone', 0),
        (r'(?<![\w@])@[a-zA-Z0-9_.-]{1,50}', 'social', 0),
    ]:
        for match in re.finditer(pattern, text, re.I):
            if any(start <= match.start() < end for start, end in occupied):
                continue
            value = match.group(group).rstrip('。，,;；!！)）')
            try:
                entity = normalize_entity(value, kind)
            except ValueError:
                continue
            occupied.append(match.span())
            if entity not in found:
                found.append(entity)
                if len(found) >= 100:
                    return found
    for item in extract_addresses(text):
        try:
            entity = normalize_entity(item['address'], 'wallet')
        except ValueError:
            continue
        if entity not in found:
            found.append(entity)
            if len(found) >= 100:
                return found
    return found


def _entity(entity):
    if not isinstance(entity, dict) or set(entity) != {'type', 'value'}:
        raise ValueError('invalid entity')
    return normalize_entity(entity['value'], entity['type'])


def _text(value, maximum, required=True):
    if not isinstance(value, str) or len(value) > maximum or (required and not value.strip()):
        raise ValueError('invalid submission')
    return value.strip()


class CommunityStore:
    RETENTION = 30 * 86400

    def __init__(self, path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.key_path = self.path.with_suffix(self.path.suffix + '.key')
        # Readers hold the same process-wide file lock until a complete key has been
        # written and fsynced. No process can observe a partially initialized key.
        lock_path = self.key_path.with_suffix(self.key_path.suffix + '.lock')
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o660)
        with os.fdopen(fd, 'rb') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not self.key_path.exists():
                key_fd = os.open(self.key_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o660)
                with os.fdopen(key_fd, 'wb') as handle:
                    os.fchmod(handle.fileno(), 0o660)
                    handle.write(AESGCM.generate_key(bit_length=256))
                    handle.flush()
                    os.fsync(handle.fileno())
            self._key = self.key_path.read_bytes()
            if len(self._key) != 32:
                raise ValueError('invalid community encryption key')
        self._cipher = AESGCM(self._key)
        try:
            db_fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o660)
        except FileExistsError:
            pass
        else:
            try:
                os.fchmod(db_fd, 0o660)
            finally:
                os.close(db_fd)
        with self.connect() as conn:
            conn.executescript('''
                CREATE TABLE IF NOT EXISTS reports (
                    id TEXT PRIMARY KEY, entity_hash TEXT NOT NULL, reporter_hash TEXT NOT NULL,
                    payload BLOB NOT NULL, created REAL NOT NULL, status TEXT NOT NULL,
                    reviewed REAL, note BLOB,
                    UNIQUE(entity_hash, reporter_hash));
                CREATE TABLE IF NOT EXISTS appeals (
                    id TEXT PRIMARY KEY, entity_hash TEXT NOT NULL, ticket_hash TEXT UNIQUE NOT NULL,
                    payload BLOB NOT NULL, created REAL NOT NULL, status TEXT NOT NULL,
                    reviewed REAL, note BLOB);
                CREATE INDEX IF NOT EXISTS reports_entity ON reports(entity_hash);
                CREATE INDEX IF NOT EXISTS appeals_entity ON appeals(entity_hash);
            ''')
        self.prune()

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA secure_delete=ON')
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _hash(self, purpose, value):
        return hmac.new(self._key, (purpose + '\0' + value).encode(), hashlib.sha256).hexdigest()

    def _entity_hash(self, entity):
        return self._hash('entity', json.dumps(entity, sort_keys=True))

    def _encrypt(self, data):
        nonce = os.urandom(12)
        return nonce + self._cipher.encrypt(nonce, json.dumps(data, ensure_ascii=False).encode(), b'community-v1')

    def _decrypt(self, data):
        return json.loads(self._cipher.decrypt(data[:12], data[12:], b'community-v1'))

    def reporter_cookie(self, cookie=None):
        """Return (identity, signed_cookie); invalid or absent cookies create a fresh identity."""
        if isinstance(cookie, str) and len(cookie) < 256:
            identity, _, signature = cookie.partition('.')
            if re.fullmatch(r'[A-Za-z0-9_-]{43}', identity) and hmac.compare_digest(
                self._hash('cookie', identity), signature
            ):
                return identity, cookie
        identity = secrets.token_urlsafe(32)
        return identity, identity + '.' + self._hash('cookie', identity)

    def prune(self):
        with self.connect() as conn:
            for table in ('reports', 'appeals'):
                conn.execute(f'DELETE FROM {table} WHERE created<=?', (self.clock() - self.RETENTION,))

    def report(self, entities, reporter, case_id):
        if not isinstance(entities, list) or not 1 <= len(entities) <= 100:
            raise ValueError('invalid entities')
        entities = [_entity(item) for item in entities]
        reporter = _text(reporter, 256)
        case_id = _text(case_id, 256)
        self.prune()
        count = 0
        with self.connect() as conn:
            for entity in entities:
                cursor = conn.execute(
                    'INSERT OR IGNORE INTO reports VALUES(?,?,?,?,?,?,NULL,NULL)',
                    (secrets.token_hex(16), self._entity_hash(entity), self._hash('reporter', reporter),
                     self._encrypt({'entity': entity, 'case_id': case_id}), self.clock(), 'pending'),
                )
                count += cursor.rowcount
        return count

    def lookup(self, entity):
        entity_hash = self._entity_hash(_entity(entity))
        self.prune()
        with self.connect() as conn:
            reports = conn.execute(
                "SELECT count(*) AS count,max(created) AS latest FROM reports WHERE entity_hash=? AND status!='dismissed'", (entity_hash,)
            ).fetchone()
            appeals = {row['status'] for row in conn.execute('SELECT status FROM appeals WHERE entity_hash=?', (entity_hash,))}
        suppressed = 'accepted' in appeals
        count = 0 if suppressed else reports['count']
        visible = count >= 3
        return {
            'official': [], 'official_status': 'not_connected',
            'reports': {'count': count if visible else 0,
                        'status': 'suppressed' if suppressed else ('reported' if visible else ('below_threshold' if count else 'not_reported')),
                        'last_at': stamp(reports['latest']) if visible else None},
            'moderation': {'appeal_pending': 'pending' in appeals, 'suppressed': suppressed, 'unverified': True},
        }

    def appeal(self, entity, text, contact):
        entity = _entity(entity)
        text, contact = _text(text, 5000), _text(contact, 320, required=False)
        self.prune()
        ticket = secrets.token_urlsafe(32)
        with self.connect() as conn:
            conn.execute('INSERT INTO appeals VALUES(?,?,?,?,?,?,NULL,NULL)', (
                secrets.token_hex(16), self._entity_hash(entity), self._hash('ticket', ticket),
                self._encrypt({'entity': entity, 'text': text, 'contact': contact}), self.clock(), 'pending',
            ))
        return ticket

    def appeal_status(self, ticket):
        if not isinstance(ticket, str) or len(ticket) > 256:
            return None
        self.prune()
        with self.connect() as conn:
            row = conn.execute('SELECT status,created,reviewed FROM appeals WHERE ticket_hash=?', (self._hash('ticket', ticket),)).fetchone()
        return None if row is None else {
            'ticket': ticket, 'status': row['status'], 'created_at': stamp(row['created']),
            'reviewed_at': stamp(row['reviewed']) if row['reviewed'] is not None else None,
        }

    def list_items(self, limit=100):
        limit = max(1, min(int(limit), 500))
        self.prune()
        result = {}
        with self.connect() as conn:
            for table in ('reports', 'appeals'):
                result[table] = [
                    {'id': row['id'], 'status': row['status'], 'created_at': stamp(row['created']),
                     'reviewed_at': stamp(row['reviewed']) if row['reviewed'] is not None else None,
                     'note': self._decrypt(row['note']) if row['note'] else '',
                     **self._decrypt(row['payload'])}
                    for row in conn.execute(f'SELECT * FROM {table} ORDER BY created DESC,id LIMIT ?', (limit,))
                ]
        return result

    def review(self, kind, id, decision, note=''):
        if kind not in {'report', 'appeal'} or decision not in (
            {'dismissed', 'upheld'} if kind == 'report' else {'accepted', 'rejected'}
        ):
            raise ValueError('invalid review decision')
        note = _text(note, 2000, required=False)
        self.prune()
        with self.connect() as conn:
            cursor = conn.execute(f'UPDATE {kind}s SET status=?,reviewed=?,note=? WHERE id=?',
                                  (decision, self.clock(), self._encrypt(note), id))
        return bool(cursor.rowcount)
