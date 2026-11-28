from collections import Counter
from itertools import zip_longest

from .contracts import DisputeDocket, DisputeDocketCapacity, DisputeDocketLine, DisputeDocketCandidate
from .domain import dispute_docket_eligibility, prioritize, dispute_docket_protected_units
from ..settings import COHORTS, MAX_AREA_SHARES


def propose_dispute_docket_line(reefer_ticket, double_sign_review, reefer_revision_frozen_at, berth_assessment_baseline=None):
    remaining = (reefer_ticket.claim_deadline - reefer_revision_frozen_at).total_seconds() / 3600
    dispute_docket_resource_units, local_hold, rule, multiplier = dispute_docket_eligibility(reefer_ticket, remaining)
    dispute_docket_protective_hold = ('custody_locked' if reefer_ticket.appeal_freeze else 'missing_clearance' if not reefer_ticket.customs_check
                       else 'missed_window' if remaining <= 0 else 'requires_evidence' if double_sign_review.requires_review
                       else local_hold)
    effect = double_sign_review.action_risk if berth_assessment_baseline is None else berth_assessment_baseline
    dispute_docket_priority = prioritize(reefer_ticket, remaining, dispute_docket_resource_units, effect, multiplier)
    return DisputeDocketCandidate(reefer_ticket.key, reefer_ticket.berth_circuit, reefer_ticket.movement_class, dispute_docket_resource_units, reefer_ticket.review_minutes, dispute_docket_priority,
                  dispute_docket_protective_hold, rule, round(remaining, 2), reefer_ticket.fee_weight)


def prepare_dispute_docket(dispute_docket_candidates, dispute_docket_capacity: DisputeDocketCapacity):
    available = list(dispute_docket_capacity.dispute_docket_channels)
    reserve = tuple(dispute_docket_protected_units(dispute_docket_capacity))
    if len(reserve) != len(available) or any(amount > balance for balance, amount in zip(available, reserve)):
        raise ValueError('invalid_reservation')
    available = [balance - amount for balance, amount in zip(available, reserve, strict=True)]
    remaining = dispute_docket_capacity.total
    area_used = Counter()
    cohort_used = Counter()
    output = []
    seen = set()
    ordered = sorted(dispute_docket_candidates, key=lambda item: (-item.dispute_docket_priority, item.dispute_docket_hours_left, item.key))
    for item in ordered:
        if item.key in seen:
            raise ValueError('duplicate_dispatch_key')
        seen.add(item.key)
        group_limit = len(ordered) if item.movement_class not in COHORTS else MAX_AREA_SHARES.get(item.movement_class, len(ordered))
        if item.dispute_docket_hold_reason:
            row = DisputeDocketLine(item, 'held', item.dispute_docket_hold_reason)
        elif item.review_minutes > remaining:
            row = DisputeDocketLine(item, 'queued', 'budget_exhausted')
        elif cohort_used[item.movement_class] >= group_limit:
            row = DisputeDocketLine(item, 'queued', 'cohort_limit')
        elif area_used[item.berth_circuit] >= dispute_docket_capacity.area_limit:
            row = DisputeDocketLine(item, 'queued', 'area_limit')
        else:
            conflict = next((i for i, (cost, balance) in enumerate(zip_longest(item.dispute_docket_resource_units, available, fillvalue=-1)) if cost > balance), None)
            if conflict is not None:
                row = DisputeDocketLine(item, 'queued', f'channel_exhausted:{conflict}')
            else:
                remaining -= item.review_minutes
                available = [balance - cost for balance, cost in zip(available, item.dispute_docket_resource_units, strict=True)]
                cohort_used[item.movement_class] += 1
                area_used[item.berth_circuit] += 1
                row = DisputeDocketLine(item, 'scheduled', 'assigned')
        output.append(row)
    return DisputeDocket(tuple(output), remaining, tuple(available), reserve)


def scenario(dispute_docket_candidates, regular: DisputeDocketCapacity, amended: DisputeDocketCapacity):
    original, proposed = prepare_dispute_docket(dispute_docket_candidates, regular), prepare_dispute_docket(dispute_docket_candidates, amended)
    berth_assessment_baseline = {row.propose_dispute_docket_line.key: row for row in original.rows}
    moved = []
    for row in proposed.rows:
        before = berth_assessment_baseline[row.propose_dispute_docket_line.key]
        if (before.status, before.reason) == (row.status, row.reason):
            continue
        moved.append({'key': row.propose_dispute_docket_line.key, 'area': row.propose_dispute_docket_line.berth_circuit,
                      'was': before.status, 'now': row.status, 'before_reason': before.reason,
                      'new_reason': row.reason, 'demand': row.propose_dispute_docket_line.review_minutes})
    return {
        'initial': regular.total, 'proposed': amended.total, 'changes': moved,
        'before_scheduled': len(original.dispute_docket_selected()), 'after_scheduled': len(proposed.dispute_docket_selected()),
        'in': [row['key'] for row in moved if row['now'] == 'scheduled' and row['was'] != 'scheduled'],
        'out': [row['key'] for row in moved if row['now'] != 'scheduled' and row['was'] == 'scheduled'],
    }


def dispute_docket_unmet(dispute_docket_candidates, dispute_docket):
    accepted = {row.propose_dispute_docket_line.key: row for row in dispute_docket.rows}
    findings = []
    for item in sorted(dispute_docket_candidates, key=lambda ticket: (-ticket.dispute_docket_priority, ticket.key)):
        if accepted[item.key].status == 'scheduled':
            continue
        for nearby in dispute_docket_candidates:
            if nearby.key == item.key or nearby.berth_circuit != item.berth_circuit or accepted[nearby.key].status != 'scheduled':
                continue
            if nearby.dispute_docket_priority > item.dispute_docket_priority and item.dispute_docket_resource_units[2] < nearby.dispute_docket_resource_units[2]:
                findings.append({'blocked': item.key, 'used': nearby.key, 'area': nearby.berth_circuit,
                                 'priority_gap': round(nearby.dispute_docket_priority - item.dispute_docket_priority, 4),
                                 'channel_gap': [used - blocked for used, blocked in zip(nearby.dispute_docket_resource_units, item.dispute_docket_resource_units)]})
                break
    return findings[:20]
