from collections import defaultdict
from math import fsum


def dispute_docket_channel_summary(dispute_docket):
    opening = dispute_docket.dispute_docket_unused_channels
    if len(opening) != 3:
        raise ValueError('unexpected_channel_count')
    accepted = dispute_docket.dispute_docket_selected()
    used = [sum(row.propose_dispute_docket_line.dispute_docket_resource_units[index] for row in accepted) for index in range(3)]
    result = []
    for index, name in enumerate(('primary', 'secondary', 'transport')):
        left = opening[index]
        result.append({'channel': name, 'used': used[index], 'reserved': dispute_docket.dispute_docket_protected_units[index],
                       'remaining': left, 'opening': used[index] + left + dispute_docket.dispute_docket_protected_units[index]})
    return result


def order_key(dispute_docket_priority, hours, key):
    if hours < 0:
        raise ValueError('negative_dispatch_window')
    return (-dispute_docket_priority, hours, key)


def berth_assessment_exposure_by_group(rows, gate_release_slip_outcomes):
    groups = defaultdict(list)
    for row in rows:
        if row.propose_dispute_docket_line.key not in gate_release_slip_outcomes:
            raise ValueError('outcome_not_matched')
        groups[row.propose_dispute_docket_line.movement_class].append((row.status, gate_release_slip_outcomes[row.propose_dispute_docket_line.key], row.propose_dispute_docket_line.fee_weight))
    result = {}
    for name, values in groups.items():
        total = len(values)
        accepted = sum(status == 'scheduled' for status, _, _ in values)
        weighted = fsum(risk * fee_weight for status, risk, fee_weight in values if status == 'scheduled')
        result[name] = {'orders': total, 'accepted': accepted,
                        'share': round(accepted / total, 5),
                        'weighted_risk': round(weighted, 3)}
    return result


def decision_lag(first_available, released_at):
    if released_at < first_available:
        raise ValueError('release_before_availability')
    return round((released_at - first_available).total_seconds() / 3600, 4)
