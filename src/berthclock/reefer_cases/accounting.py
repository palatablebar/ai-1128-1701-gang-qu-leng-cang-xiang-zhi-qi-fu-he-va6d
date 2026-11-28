from collections import Counter, defaultdict
from math import fsum

from ..settings import HIGH_FIRST, TARGET_MAX, EXPOSURE_LIMIT
from .contracts import Readout


def berth_assessment_observed_risk(value):
    return value if HIGH_FIRST else TARGET_MAX - value


def balance_dispute_docket(dispute_docket, dispute_docket_capacity):
    statuses = [row.status for row in dispute_docket.rows]
    admitted = tuple(row.propose_dispute_docket_line for row in dispute_docket.dispute_docket_selected())
    if any(state not in ('held', 'scheduled', 'queued') for state in statuses):
        raise ValueError('invalid_decision_status')
    spent = dispute_docket_capacity.total - dispute_docket.remaining
    if spent != sum(job.review_minutes for job in admitted) or not 0 <= spent <= dispute_docket_capacity.total:
        raise ValueError('dispatch_capacity_mismatch')
    zone = Counter(job.berth_circuit for job in admitted)
    dispute_docket_consumed = []
    for index, opening in enumerate(dispute_docket_capacity.dispute_docket_channels):
        ending = dispute_docket.dispute_docket_unused_channels[index]
        expected = opening - ending - dispute_docket.dispute_docket_protected_units[index]
        debit = sum(job.dispute_docket_resource_units[index] for job in admitted)
        if ending < 0 or debit != expected:
            raise ValueError(f'channel_balance_mismatch:{index}')
        dispute_docket_consumed.append(debit)
    if zone and zone.most_common(1)[0][1] > dispute_docket_capacity.area_limit:
        raise ValueError('area_cap_mismatch')
    return {'counts': dict(scheduled=statuses.count('scheduled'), held=statuses.count('held'), queued=statuses.count('queued')),
            'capacity': dispute_docket_capacity.total, 'spent': spent, 'unused': dispute_docket.remaining,
            'channels_used': tuple(dispute_docket_consumed), 'channels_remaining': dispute_docket.dispute_docket_unused_channels,
            'reserved': dispute_docket.dispute_docket_protected_units, 'opening': dispute_docket_capacity.dispute_docket_channels}


def settle_dispute_docket(schedule, gate_release_slip_outcomes):
    by_cohort = defaultdict(list)
    for issued in schedule.rows:
        request = issued.propose_dispute_docket_line
        try:
            adverse_outcome = berth_assessment_observed_risk(gate_release_slip_outcomes[request.key])
        except KeyError as missing:
            raise ValueError('outcome_not_matched') from missing
        by_cohort[request.movement_class].append((issued.status, adverse_outcome, request.fee_weight))
    stats = {}
    uncovered = Counter()
    captured = []
    for category, items in by_cohort.items():
        high = [(state, value * weight) for state, value, weight in items if value >= EXPOSURE_LIMIT]
        served = [weighted for state, weighted in high if state == 'scheduled']
        uncovered.update(state for state, _ in high if state != 'scheduled')
        captured.extend(served)
        stats[category] = {'observed': len(items), 'high_risk': len(high), 'caught': len(served)}
    exposure_count = sum(rollup['high_risk'] for rollup in stats.values())
    return Readout(len(schedule.dispute_docket_selected()), exposure_count, uncovered.total(), uncovered['held'],
                   round(fsum(captured), 4), stats)


def dispute_docket_totals(dispute_docket):
    districts = {}
    for row in dispute_docket.rows:
        ticket = row.propose_dispute_docket_line
        item = districts.setdefault(ticket.berth_circuit, {'scheduled': 0, 'held': 0, 'queued': 0, 'unserved_priority': 0.0,
                                                 'spent': 0, 'channel_use': [0] * len(ticket.dispute_docket_resource_units)})
        item[row.status] += 1
        if row.status == 'scheduled':
            item['spent'] += ticket.review_minutes
            for index, cost in enumerate(ticket.dispute_docket_resource_units):
                item['channel_use'][index] += cost
        elif row.status == 'queued':
            item['unserved_priority'] += ticket.dispute_docket_priority
    for item in districts.values():
        item['unserved_priority'] = round(item['unserved_priority'], 4)
    return dict(sorted(districts.items()))
