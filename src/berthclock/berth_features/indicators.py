from math import isfinite

from .scaling import reefer_ticket_clip_scaled

DERIVED_SIGNALS = (('aggregate_dwell', '堆存与闸口实际占用小时', (0, 1)), ('powered_berth_share', '制冷负荷按堆存时间折算', (1, 2)))


def _indicators(values):
    gate_hours, yard_hours, reefer_kw = values
    aggregate_dwell = gate_hours + yard_hours
    powered_berth_share = reefer_kw * yard_hours / 80
    return aggregate_dwell, powered_berth_share


def derived_profile(reefer_ticket_scales, values):
    centers = tuple(scale.center for scale in reefer_ticket_scales)
    filled = tuple(center if raw is None else raw for raw, center in zip(values, centers, strict=True))
    raw_indicators = _indicators(filled)
    reference_indicators = _indicators(centers)
    width = 116
    return tuple({'signal': name, 'label': label, 'value': round(value, 5),
                   'uses_imputation': any(values[index] is None for index in indices),
                   'feature': reefer_ticket_clip_scaled((value - center) / max(minimum_width, abs(center)))}
                 for (name, label, indices), value, center, minimum_width in zip(
                     DERIVED_SIGNALS, raw_indicators, reference_indicators, (width / 6, .5), strict=True)
                 if isfinite(value))
