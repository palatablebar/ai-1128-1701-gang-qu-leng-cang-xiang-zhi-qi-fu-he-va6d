from collections import defaultdict


def index_reefer_tickets(reefer_tickets):
    ledger = defaultdict(list)
    for item in reefer_tickets:
        ledger[item.key].append(item)
    for entries in ledger.values():
        entries.sort(key=lambda item: item.manifest_edition, reverse=True)
    return ledger


def reefer_ticket_available_at(versions, moment):
    for dispute_docket_candidate in versions:
        if dispute_docket_candidate.customs_arrival <= moment and dispute_docket_candidate.gate_stamp <= moment:
            return dispute_docket_candidate
    return None


def reefer_ticket_first_arrival(versions):
    return min(versions, key=lambda item: (item.customs_arrival, item.manifest_edition))


def gate_release_slip_index(gate_release_slips):
    ledger = defaultdict(list)
    for result in gate_release_slips:
        ledger[result.key, result.manifest_edition].append(result)
    return {key: sorted(values, key=lambda item: (item.customs_arrival, item.gate_release_slip_confirmed_at, item.value))
            for key, values in ledger.items()}


def match_gate_release_slip(record, results, horizon):
    dispute_docket_candidates = results.get(record.reefer_ticket_identity)
    if dispute_docket_candidates is None:
        return None, 'no_receipt'
    arrived = [item for item in dispute_docket_candidates if item.customs_arrival <= horizon]
    if not arrived:
        return None, 'late_receipt'
    valid = [item for item in arrived if item.gate_release_slip_confirmed_at > record.gate_stamp]
    if not valid:
        return None, 'premature_receipt'
    if len({item.value for item in valid}) != 1:
        return None, 'conflicting_receipts'
    return valid[-1], None
