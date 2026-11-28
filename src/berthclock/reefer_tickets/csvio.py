import csv
from datetime import datetime, timezone
from math import isfinite
from unicodedata import normalize

from .contracts import ReeferTicket, GateReleaseSlip
from ..settings import SIGNALS, COHORTS, CLASSIFIER

FIELDS = tuple(field[0] for field in SIGNALS)
BASE_FIELDS = (
    'key', 'revision', 'area', 'cohort', 'observed_at', 'received_at', 'due_at',
    'demand', 'impact', 'locked', 'clearance', 'phase',
)
READING_FIELDS = (*BASE_FIELDS, *FIELDS)
RECEIPT_FIELDS = ('key', 'revision', 'confirmed_at', 'received_at', 'value')


NATIVE_READING_COLUMNS = ('container_ticket', 'manifest_edition', 'berth_circuit', 'movement_class', 'gate_stamp', 'customs_arrival', 'claim_deadline', 'review_minutes', 'fee_weight', 'appeal_freeze', 'customs_check', 'work_period') + FIELDS
NATIVE_RECEIPT_COLUMNS = ('container_ticket', 'manifest_edition', 'released_at', 'customs_published', 'billed_hours')


def instant(text: str) -> datetime:
    value = datetime.fromisoformat(text.strip())
    if value.utcoffset() is None:
        raise ValueError('timezone_required')
    return value.astimezone(timezone.utc)


def unsigned(text: str, low: int, high: int, label: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise ValueError(label) from exc
    if not low <= value <= high:
        raise ValueError(label)
    return value


def flag(token: str) -> bool:
    value = token.strip().lower()
    if value not in {'yes', 'no'}:
        raise ValueError('invalid_flag')
    return value == 'yes'


def number(raw: str) -> float:
    value = float(normalize('NFKC', raw.strip()))
    if not isfinite(value):
        raise ValueError('nonfinite_measurement')
    return value


def _reading_cells(row):
    mapped = {}
    for input_name, native_name in zip(READING_FIELDS, NATIVE_READING_COLUMNS, strict=True):
        mapped[native_name] = row[input_name]
    return mapped


def _result_cells(row):
    return {
        'container_ticket': row['key'],
        'manifest_edition': row['revision'],
        'released_at': row['confirmed_at'],
        'customs_published': row['received_at'],
        'billed_hours': row['value'],
    }


def _signal(token, label, low, high):
    text = token.strip()
    if text in ('', 'NA', 'NULL'):
        return None
    measured = number(text)
    if low <= measured <= high:
        return measured
    raise ValueError(f'outside_range:{label}')


def parse_reefer_ticket(row: dict[str, str]) -> ReeferTicket:
    cells = row if 'container_ticket' in row else _reading_cells(row)
    key, berth_circuit = cells['container_ticket'].strip(), cells['berth_circuit'].strip()
    if not key or not berth_circuit or len(key) > 48 or any(c in key for c in '\r\n\t'):
        raise ValueError('invalid_ticket_key')
    work_period = cells['work_period']
    if work_period not in {'history', 'current'}:
        raise ValueError('invalid_phase')
    reefer_ticket_observed, reefer_ticket_received, due = (instant(cells[name]) for name in ('gate_stamp', 'customs_arrival', 'claim_deadline'))
    if reefer_ticket_received < reefer_ticket_observed or due <= reefer_ticket_observed:
        raise ValueError('invalid_date_order')
    gate_hours = _signal(row['gate_hours'], 'gate_hours', 0.0, 36.0)
    yard_hours = _signal(row['yard_hours'], 'yard_hours', 0.0, 80.0)
    reefer_kw = _signal(row['reefer_kw'], 'reefer_kw', 2.0, 18.0)
    movement_class = cells['movement_class'].strip()
    if not movement_class:
        raise ValueError('missing_cohort')
    if work_period == 'history' and movement_class not in COHORTS:
        raise ValueError('unknown_training_cohort')
    return ReeferTicket(
        key=key, manifest_edition=unsigned(cells['manifest_edition'], 1, 999, 'invalid_revision'),
        berth_circuit=berth_circuit, movement_class=movement_class, gate_stamp=reefer_ticket_observed, customs_arrival=reefer_ticket_received, claim_deadline=due,
        values=(gate_hours, yard_hours, reefer_kw), review_minutes=unsigned(cells['review_minutes'], 1, 24, 'invalid_demand'),
        fee_weight=unsigned(cells['fee_weight'], 1, 9, 'invalid_impact'), appeal_freeze=flag(cells['appeal_freeze']),
        customs_check=flag(cells['customs_check']), work_period=work_period,
    )


def parse_gate_release_slip(row: dict[str, str]) -> GateReleaseSlip:
    cells = row if 'container_ticket' in row else _result_cells(row)
    key = cells['container_ticket'].strip()
    confirmed, reefer_ticket_received = (instant(cells[field]) for field in ('released_at', 'customs_published'))
    value = number(cells['billed_hours'])
    if not key or reefer_ticket_received < confirmed or value < 0 or (CLASSIFIER and value not in (0, 1)):
        raise ValueError('invalid_receipt')
    return GateReleaseSlip(key, unsigned(cells['manifest_edition'], 1, 999, 'invalid_revision'), confirmed, reefer_ticket_received, value)


def reefer_ticket_csv_stream(lines, reefer_ticket_columns):
    reader = csv.DictReader(lines, strict=True)
    if not reader.fieldnames:
        raise ValueError('empty_file')
    reader.fieldnames[0] = reader.fieldnames[0].lstrip('\ufeff')
    fields = reader.fieldnames
    if len(fields) != len(set(fields)):
        raise ValueError('invalid_header')
    native = NATIVE_READING_COLUMNS if reefer_ticket_columns == READING_FIELDS else NATIVE_RECEIPT_COLUMNS
    if set(fields) not in (set(native), set(reefer_ticket_columns)):
        raise ValueError('invalid_header')
    return reader


def reefer_ticket_layout_matches(row):
    return None not in row and all(value is not None for value in row.values())


def inbound_key(row):
    return row.get('container_ticket') or row.get('key') or ''
