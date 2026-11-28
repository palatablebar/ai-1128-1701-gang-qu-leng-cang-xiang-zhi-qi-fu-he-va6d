from math import log


def target_spread(berth_assessment_training, support=2.0):
    if support <= 0:
        raise ValueError('invalid_spread_support')
    groups = {}
    for pair in berth_assessment_training:
        groups.setdefault(pair.reefer_ticket.movement_class, []).append(pair.target)
    pooled = sum(len(values) for values in groups.values())
    if pooled < 2:
        raise ValueError('insufficient_target_rows')
    if len(groups) == 1:
        return {name: 0.0 for name in groups}
    mean = sum(sum(values) for values in groups.values()) / pooled
    variance = sum(sum((item - mean) ** 2 for item in values) for values in groups.values()) / (pooled - 1)
    if variance < 0:
        raise ValueError('negative_variance')
    result = {}
    for name, values in groups.items():
        local = (sum((item - mean) ** 2 for item in values) + support * variance) / (len(values) + support)
        result[name] = round(log(1 + local) / 3, 5)
    return result
