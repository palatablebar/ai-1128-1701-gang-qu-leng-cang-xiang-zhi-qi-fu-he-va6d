import json
from datetime import datetime, timezone

from .contracts import PublishError, DemurrageRegisterEntry, StalePlan
from .export import canonical, digest
from .storage import DemurrageRegister, version

HEAD = 'version, document, issued_at, operator, budget, item_count'


def active_reefer_tickets(demurrage_register: DemurrageRegister):
    with demurrage_register.connection() as database:
        return version(database)


def demurrage_register_history(demurrage_register: DemurrageRegister, limit=30, before=None):
    if not 1 <= limit <= 100 or (before is not None and before < 1):
        raise PublishError('invalid_history_window')
    with demurrage_register.connection() as database:
        if before is None:
            rows = database.execute(f'SELECT {HEAD} FROM releases ORDER BY version DESC LIMIT ?', (limit,)).fetchall()
        else:
            rows = database.execute(f'SELECT {HEAD} FROM releases WHERE version < ? ORDER BY version DESC LIMIT ?',
                                    (before, limit)).fetchall()
    return [DemurrageRegisterEntry(**dict(record)).present() for record in rows]


def read_demurrage_register(demurrage_register: DemurrageRegister, requested):
    with demurrage_register.connection() as database:
        row = database.execute(f'SELECT {HEAD}, body FROM releases WHERE version = ?', (requested,)).fetchone()
    if row is None:
        return None
    metadata = dict(row)
    document = json.loads(metadata.pop('body'))
    return {'release': DemurrageRegisterEntry(**metadata).present(), 'plan': document}


def sign_dispute_docket(demurrage_register: DemurrageRegister, dispute_docket, claimed_digest, expected_version, operator):
    operator = operator.strip()
    if not operator or len(operator) > 40 or not operator.isprintable():
        raise PublishError('invalid_operator')
    fingerprint = digest(dispute_docket)
    if claimed_digest != fingerprint:
        raise StalePlan('plan_changed')
    scheduled = sum(row['status'] == 'scheduled' for row in dispute_docket['rows'])
    if scheduled == 0:
        raise PublishError('nothing_to_publish')
    body = canonical(dispute_docket)
    with demurrage_register.transaction() as database:
        existing = database.execute(f'SELECT {HEAD} FROM releases WHERE document = ?', (fingerprint,)).fetchone()
        if existing:
            return DemurrageRegisterEntry(**dict(existing), replay=True).present()
        latest = version(database)
        if latest != expected_version:
            raise StalePlan('register_changed')
        demurrage_register_entry = DemurrageRegisterEntry(latest + 1, fingerprint, datetime.now(timezone.utc).isoformat(), operator, dispute_docket['budget'], scheduled)
        database.execute(f'INSERT INTO releases ({HEAD}, body) VALUES (?, ?, ?, ?, ?, ?, ?)',
                         (demurrage_register_entry.version, demurrage_register_entry.document, demurrage_register_entry.issued_at, demurrage_register_entry.operator,
                          demurrage_register_entry.budget, demurrage_register_entry.item_count, body))
    return demurrage_register_entry.present()


def compare_demurrage_register_entries(demurrage_register, left_version, right_version):
    from .export import compare_plans
    left, right = read_demurrage_register(demurrage_register, left_version), read_demurrage_register(demurrage_register, right_version)
    if left is None or right is None:
        return None
    return {'from': left['release'], 'to': right['release'], 'changed': compare_plans(left['plan'], right['plan'])}


def summarize_demurrage_register(demurrage_register, version_number):
    from .export import demurrage_register_signed_summary
    data = read_demurrage_register(demurrage_register, version_number)
    return None if data is None else demurrage_register_signed_summary(data['release'], data['plan'])
