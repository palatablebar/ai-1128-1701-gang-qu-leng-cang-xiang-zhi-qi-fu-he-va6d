from math import floor
from statistics import median

from .contracts import Scale
from ..settings import SIGNALS


def reefer_ticket_percentile(items, rank):
    if not items:
        raise ValueError('quantile_of_empty_signal')
    if not 0 <= rank <= 1:
        raise ValueError('invalid_quantile')
    ordered = sorted(items)
    offset = (len(ordered) - 1) * rank
    left = floor(offset)
    right = min(left + 1, len(ordered) - 1)
    return ordered[left] + (ordered[right] - ordered[left]) * (offset - left)


def reefer_ticket_scale_for(values, field):
    name, _, low, high = field
    finite = [v for v in values if v is not None]
    if not finite:
        raise ValueError(f'training_signal_empty:{name}')
    mid = median(finite)
    spread = reefer_ticket_percentile(finite, 0.75) - reefer_ticket_percentile(finite, 0.25)
    spread = max(spread, (high - low) / 120)
    return Scale(mid, spread, reefer_ticket_percentile(finite, 0.05), reefer_ticket_percentile(finite, 0.95), len(finite))


def fit_reefer_ticket_scales(reefer_tickets):
    result = []
    for i, field in enumerate(SIGNALS):
        result.append(reefer_ticket_scale_for((row.values[i] for row in reefer_tickets), field))
    return tuple(result)


def reefer_ticket_clip_scaled(normalized, high=5.0):
    return max(-high, min(high, normalized))
