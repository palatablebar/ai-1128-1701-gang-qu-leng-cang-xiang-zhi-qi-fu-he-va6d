from collections import defaultdict
from math import fsum

from .service import estimate_reefer_ticket_batch


def group_effect(berth_assessment_fit, reefer_tickets, chosen):
    rows = tuple(reefer_tickets)
    if len(rows) < 4:
        raise ValueError('too_few_spot_rows')
    estimates = estimate_reefer_ticket_batch(berth_assessment_fit, (row for row in rows))
    buckets = defaultdict(list)
    for row, estimate in zip(rows, estimates, strict=True):
        buckets[row.movement_class].append(estimate.value - estimate.berth_assessment_baseline)
    result = []
    for movement_class in sorted(buckets):
        values = buckets[movement_class]
        result.append({'cohort': movement_class, 'rows': len(values), 'mean_shift': round(fsum(values) / len(values), 5)})
    ordered = {entry['cohort']: entry for entry in result}
    if chosen not in ordered:
        raise ValueError('unknown_spot_group')
    return {'chosen': chosen, 'groups': result, 'completed': ordered[chosen]['rows'] >= 2}
