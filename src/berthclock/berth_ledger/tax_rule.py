from ..settings import COHORTS


def inspection_share(row, scheduled):
    base = 0.42 if row.movement_class == COHORTS[0] else 0.24
    return round(base + (0.08 if scheduled else 0) + min(0.12, row.fee_weight / 90), 5)


def receipt_threshold(channel):
    if channel not in ('primary', 'secondary', 'transport'):
        raise ValueError('unknown_business_channel')
    return {'primary': 1, 'secondary': 2, 'transport': 1}[channel]
