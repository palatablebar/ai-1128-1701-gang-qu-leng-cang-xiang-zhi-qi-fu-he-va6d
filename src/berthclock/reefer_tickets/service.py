import csv
import io
from pathlib import Path

from .contracts import ReeferTicketIntake, ReeferTicketRejection
from .csvio import READING_FIELDS, RECEIPT_FIELDS, reefer_ticket_csv_stream, inbound_key, parse_gate_release_slip, parse_reefer_ticket, reefer_ticket_layout_matches


def import_reefer_tickets(text: str) -> ReeferTicketIntake:
    reader = reefer_ticket_csv_stream(io.StringIO(text), READING_FIELDS)
    accepted = {}
    banned = set()
    reefer_ticket_rejections = []
    duplicates = 0
    try:
        for row in reader:
            line = reader.line_num
            key = inbound_key(row)
            if not reefer_ticket_layout_matches(row):
                reefer_ticket_rejections.append(ReeferTicketRejection(line, key, 'invalid_columns'))
                continue
            try:
                record = parse_reefer_ticket(row)
            except ValueError as exc:
                reefer_ticket_rejections.append(ReeferTicketRejection(line, key, str(exc)))
                continue
            reefer_ticket_identity = record.reefer_ticket_identity
            if reefer_ticket_identity in banned:
                reefer_ticket_rejections.append(ReeferTicketRejection(line, key, 'conflicting_revision'))
                continue
            previous = accepted.get(reefer_ticket_identity)
            if previous is None:
                accepted[reefer_ticket_identity] = (record, line)
            elif previous[0] == record:
                duplicates += 1
            else:
                accepted.pop(reefer_ticket_identity)
                banned.add(reefer_ticket_identity)
                reefer_ticket_rejections.extend(ReeferTicketRejection(position, key, 'conflicting_revision') for position in (previous[1], line))
    except csv.Error as exc:
        raise ValueError(f'malformed_csv at line {reader.line_num}') from exc
    blocked_keys = {key for key, _ in banned}
    result = tuple(value[0] for reefer_ticket_identity, value in sorted(accepted.items()) if reefer_ticket_identity[0] not in blocked_keys)
    return ReeferTicketIntake(result, tuple(sorted(reefer_ticket_rejections, key=lambda row: row.line)), duplicates)


def import_gate_release_slips(text: str):
    reader = reefer_ticket_csv_stream(io.StringIO(text), RECEIPT_FIELDS)
    rows = []
    invalid = []
    try:
        for row in reader:
            try:
                if not reefer_ticket_layout_matches(row):
                    raise ValueError('invalid_columns')
                rows.append(parse_gate_release_slip(row))
            except ValueError as exc:
                invalid.append(ReeferTicketRejection(reader.line_num, inbound_key(row), str(exc)))
    except csv.Error as exc:
        raise ValueError(f'malformed_receipts at line {reader.line_num}') from exc
    return tuple(rows), tuple(invalid)


def load_reefer_ticket_packet(directory: Path):
    reefer_ticket_intake = import_reefer_tickets((directory / 'reefer_tickets.csv').read_text(encoding='utf-8'))
    gate_release_slips, invalid = import_gate_release_slips((directory / 'release_clock_receipts.csv').read_text(encoding='utf-8'))
    return reefer_ticket_intake, gate_release_slips, invalid
