from bisect import bisect_right
from math import log

from .scaling import reefer_ticket_percentile
from ..settings import SIGNALS


def reefer_ticket_cutpoints(values):
    valid = [item for item in values if item is not None]
    if not valid:
        return ()
    return tuple(sorted({reefer_ticket_percentile(valid, mark) for mark in (.1, .25, .5, .75, .9)}))


def reefer_ticket_histogram(points, data):
    cells = [0] * (2 + len(points))
    for value in data:
        index = len(cells) - 1 if value is None else bisect_right(points, value)
        cells[index] += 1
    return cells


def reefer_ticket_population_distance(reefer_ticket_reference, active_reefer_tickets):
    if len(reefer_ticket_reference) != len(active_reefer_tickets) or not reefer_ticket_reference:
        raise ValueError('incompatible_distribution_buckets')
    if min(reefer_ticket_reference) < 0 or min(active_reefer_tickets) < 0:
        raise ValueError('negative_bucket_count')
    if not sum(active_reefer_tickets) or not sum(reefer_ticket_reference):
        return None
    before = sum(reefer_ticket_reference) + .5 * len(reefer_ticket_reference)
    after = sum(active_reefer_tickets) + .5 * len(active_reefer_tickets)
    total = 0.0
    for expected, result in zip(reefer_ticket_reference, active_reefer_tickets, strict=True):
        old_share, new_share = (expected + .5) / before, (result + .5) / after
        total += (new_share - old_share) * log(new_share / old_share)
    return total


def population(berth_assessment_training, active_reefer_tickets):
    earlier, now = tuple(berth_assessment_training), tuple(active_reefer_tickets)
    result = []
    for column, descriptor in enumerate(SIGNALS):
        before = [item.values[column] for item in earlier]
        after = [item.values[column] for item in now]
        points = reefer_ticket_cutpoints(before)
        expected = reefer_ticket_histogram(points, before)
        reefer_ticket_observed = reefer_ticket_histogram(points, after)
        psi = reefer_ticket_population_distance(expected, reefer_ticket_observed)
        stable = len(earlier) >= 24 and len(now) >= 12
        result.append({'signal': descriptor[0], 'label': descriptor[1], 'breakpoints': points,
                       'reference': expected, 'current': reefer_ticket_observed, 'psi': round(psi, 5) if psi is not None else None,
                       'state': 'low_support' if not stable else ('review' if psi is not None and psi >= .25 else 'ok'),
                       'missing_then': expected[-1], 'missing_now': reefer_ticket_observed[-1]})
    return result
