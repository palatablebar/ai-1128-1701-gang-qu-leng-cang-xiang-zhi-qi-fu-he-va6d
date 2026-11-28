from bisect import bisect_right
from math import ceil
from statistics import fmean

from ..settings import CLASSIFIER, QUANTILE, TARGET_MAX
from .contracts import Metrics


def loss(actual, berth_assessment):
    difference = actual - berth_assessment
    if CLASSIFIER:
        return difference ** 2
    if QUANTILE is not None:
        return max(difference * QUANTILE, difference * (QUANTILE - 1))
    return abs(difference)


def berth_assessment_metric_name():
    return 'Brier' if CLASSIFIER else ('Pinball p85' if QUANTILE else 'MAE')


def berth_assessment_error_band(berth_assessment_residuals, coverage=.9):
    if not berth_assessment_residuals:
        return None
    ordered = sorted(berth_assessment_residuals)
    rank = min(len(ordered), ceil((len(ordered) + 1) * coverage))
    return ordered[max(0, rank - 1)]


def summarize(scored):
    data = list(scored)
    count = len(data)
    if not count:
        return Metrics(0, None, None, None, None)
    target, berth_assessment = zip(*data, strict=True)
    values = [item.value for item in berth_assessment]
    baseline_series = [item.berth_assessment_baseline for item in berth_assessment]
    berth_assessment_error = fmean(map(loss, target, values))
    historical_loss = fmean(map(loss, target, baseline_series))
    berth_assessment_residuals = [modelled - expected for modelled, expected in zip(values, target, strict=True)]
    return Metrics(count, berth_assessment_error, historical_loss, fmean(berth_assessment_residuals), berth_assessment_error_band([abs(e) for e in berth_assessment_residuals]))


def berth_assessment_calibration_bins(pairs):
    breakpoints = [TARGET_MAX * level / 5 for level in range(6)]
    predicted_sum, realised_sum, counts = [0.0] * 5, [0.0] * 5, [0] * 5
    for target, result in pairs:
        index = min(4, bisect_right(breakpoints, result.value) - 1)
        counts[index] += 1
        predicted_sum[index] += result.value
        realised_sum[index] += target
    result = []
    for index, support in enumerate(counts):
        result.append({'low': breakpoints[index], 'high': breakpoints[index + 1], 'size': support,
                       'observed': realised_sum[index] / support if support else None,
                       'predicted': predicted_sum[index] / support if support else None})
    return tuple(result)
