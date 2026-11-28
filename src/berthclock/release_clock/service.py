from collections import Counter
from datetime import timedelta

from .contracts import ReeferTicketWindowedPopulation, ReeferTicketEvidence, ReeferRevisionWindow
from .vintages import index_reefer_tickets, reefer_ticket_first_arrival, match_gate_release_slip, gate_release_slip_index, reefer_ticket_available_at
from ..settings import HISTORIC_SNAPSHOT_HOURS


def reconstruct_reefer_ticket_history(reefer_tickets, gate_release_slips, reefer_revision_window: ReeferRevisionWindow):
    historic = []
    double_sign_review_holdout = []
    live = []
    excluded = Counter()
    evidence = gate_release_slip_index(gate_release_slips)
    for key, versions in sorted(index_reefer_tickets(reefer_tickets).items()):
        original = reefer_ticket_first_arrival(versions)
        if len({row.work_period for row in versions}) > 1:
            excluded['mixed_phase_revision'] += 1
            continue
        if original.work_period == 'current':
            row = reefer_ticket_available_at(versions, reefer_revision_window.reefer_revision_frozen_at)
            if row is None:
                excluded['future_ticket'] += 1
            else:
                live.append(row)
            continue
        if original.gate_stamp >= reefer_revision_window.double_sign_review_holdout_end:
            excluded['outside_backcheck'] += 1
            continue
        berth_assessment_fitting = original.gate_stamp < reefer_revision_window.berth_assessment_fit_end
        if not berth_assessment_fitting and original.gate_stamp < reefer_revision_window.double_sign_review_holdout_start:
            excluded['embargo'] += 1
            continue
        label_cutoff = reefer_revision_window.berth_assessment_fit_end if berth_assessment_fitting else reefer_revision_window.double_sign_review_holdout_end
        at_dispatch = min(label_cutoff, original.gate_stamp + timedelta(hours=HISTORIC_SNAPSHOT_HOURS))
        record = reefer_ticket_available_at(versions, at_dispatch)
        if record is None:
            excluded['snapshot_absent'] += 1
            continue
        gate_release_slip_evidence, reason = match_gate_release_slip(record, evidence, label_cutoff)
        if gate_release_slip_evidence is None:
            excluded[reason] += 1
            continue
        (historic if berth_assessment_fitting else double_sign_review_holdout).append(ReeferTicketEvidence(record, gate_release_slip_evidence))
    sequence = lambda item: (item.reefer_ticket.gate_stamp, item.reefer_ticket.key)
    return ReeferTicketWindowedPopulation(tuple(sorted(historic, key=sequence)), tuple(sorted(double_sign_review_holdout, key=sequence)), tuple(live), dict(excluded), reefer_revision_window)


def trace_reefer_revision(reefer_ticket_population: ReeferTicketWindowedPopulation, key: str):
    for role, items in [('training', reefer_ticket_population.berth_assessment_training), ('holdout', reefer_ticket_population.double_sign_review_holdout)]:
        for pair in items:
            if pair.reefer_ticket.key == key:
                return {
                    'role': role, 'revision': pair.reefer_ticket.manifest_edition,
                    'snapshot_received': pair.reefer_ticket.customs_arrival.isoformat(),
                    'receipt_received': pair.gate_release_slip.customs_arrival.isoformat(),
                    'known_target': pair.target,
                }
    for item in reefer_ticket_population.active_reefer_tickets:
        if item.key == key:
            return {'role': 'current', 'revision': item.manifest_edition, 'snapshot_received': item.customs_arrival.isoformat()}
    return None


def reefer_ticket_offered_versions(reefer_ticket_population, reefer_tickets, key):
    dispute_docket_selected = trace_reefer_revision(reefer_ticket_population, key)
    events = []
    for row in sorted((r for r in reefer_tickets if r.key == key), key=lambda item: (item.customs_arrival, item.manifest_edition)):
        if row.customs_arrival > reefer_ticket_population.reefer_revision_window.reefer_revision_frozen_at:
            continue
        events.append({'revision': row.manifest_edition, 'received_at': row.customs_arrival.isoformat(),
                       'observed_at': row.gate_stamp.isoformat(), 'locked': row.appeal_freeze,
                       'selected': dispute_docket_selected is not None and dispute_docket_selected['revision'] == row.manifest_edition})
    return events


def reefer_ticket_dispatch_history(reefer_ticket_population, reefer_tickets, berth_circuit, limit=18):
    if limit < 1 or limit > 50:
        raise ValueError('invalid_history_limit')
    candidates = sorted((row for row in reefer_tickets if row.work_period == 'history' and row.berth_circuit == berth_circuit),
                        key=lambda row: row.gate_stamp, reverse=True)
    rows = []
    for row in candidates[:limit]:
        known = next((pair for pair in (*reefer_ticket_population.berth_assessment_training, *reefer_ticket_population.double_sign_review_holdout) if pair.reefer_ticket.key == row.key), None)
        rows.append({'key': row.key, 'observed_at': row.gate_stamp.isoformat(),
                     'revision': row.manifest_edition, 'status': 'matured' if known else 'waiting_evidence',
                     'cohort': row.movement_class, 'impact': row.fee_weight})
    return {'area': berth_circuit, 'rows': rows}


def compare_reefer_revisions(first, second):
    if first.key != second.key:
        raise ValueError('different_work_orders')
    if second.manifest_edition <= first.manifest_edition:
        raise ValueError('revision_not_forward')
    def tracked(ticket):
        return {'area': ticket.berth_circuit, 'cohort': ticket.movement_class, 'demand': ticket.review_minutes, 'impact': ticket.fee_weight,
                'locked': ticket.appeal_freeze, 'clearance': ticket.customs_check, 'phase': ticket.work_period}
    prior, later = tracked(first), tracked(second)
    differences = [{'field': field, 'before': initial, 'after': later[field]}
                   for field, initial in prior.items() if initial != later[field]]
    if first.values != second.values:
        differences.append({'field': 'readings', 'before': len(first.values), 'after': len(second.values)})
    created, reefer_ticket_received = second.gate_stamp - first.gate_stamp, second.customs_arrival - first.customs_arrival
    return {'key': first.key, 'from': first.manifest_edition, 'to': second.manifest_edition, 'changes': differences,
            'observed_gap_hours': round(created.total_seconds() / 3600, 6),
            'received_gap_hours': round(reefer_ticket_received.total_seconds() / 3600, 6),
            'corrects_after_entry': reefer_ticket_received > created}
