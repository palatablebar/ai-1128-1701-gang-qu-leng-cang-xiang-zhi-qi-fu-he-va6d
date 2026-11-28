from ..settings import SIGNALS


def physical_projection(reefer_ticket, berth_assessment, dispute_docket_channels, centers=(18.0, 40.0, 10.0)):
    reefer_tickets = tuple(value if value is not None else fallback for value, fallback in zip(reefer_ticket.values, centers, strict=True))
    gate_hours, yard_hours, cooling_kw = reefer_tickets
    handling_minutes = 8 + 2 * dispute_docket_channels[1]
    electricity_proxy = cooling_kw * yard_hours
    disputed_hours = max(0, berth_assessment - gate_hours)
    total_minutes = handling_minutes + min(30, disputed_hours * .4) + (8 if electricity_proxy > 480 else 0)
    return {'claim_minutes': total_minutes, 'refrigeration_kwh_proxy': electricity_proxy,
            'disputed_hours': disputed_hours, 'signoff_seats': dispute_docket_channels[1]}


def dispute_docket_dispatch_evidence(reefer_ticket, berth_assessment, assigned, centers, enabled=True):
    """Return the native proof attached to a decision and its immutable release."""
    substituted = tuple(spec[1] for value, spec in zip(reefer_ticket.values, SIGNALS, strict=True) if value is None)
    if not enabled:
        physical = {}
    else:
        physical = physical_projection(reefer_ticket, berth_assessment, assigned, centers)
    return {'name': '冷藏箱复核工时', 'unit': '复核分钟', 'missing_inputs': substituted,
             'quantities': {metric: round(quantity, 4) for metric, quantity in physical.items()}}
