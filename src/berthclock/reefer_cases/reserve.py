"""Duty-shift reserve quoted to the finance desk at demurrage preview time.

The quote answers one question: how much fee-weighted under-estimation margin
has to be set aside for the tickets that are still open when the shift is
frozen.  Three rules decide the amount.

* Evidence is the matured replay holdout only.  Each observation is the
  reading snapshot that was visible when that ticket was dispatched, compared
  with the receipt that matured before the label cutoff.  Late billing records
  are matched afterwards for reconciliation and never enter the rate table.
* The observation unit is the district shift (``dispute_docket_replay_shift``),
  not the single ticket: tickets that share a berth district and a watch
  underestimate together, so one shift is one observation of a co-located low.
* Each district may pool one shared margin across its open tickets.  The
  margin rate is the order statistic of that district's shift rates, so the
  worst historic shift is covered; districts without enough shift evidence
  borrow the port-wide rate and are floored, never left at zero.

A district reserve is ``rate x open fee weight``.  The port total is defined as
the sum of the district reserves, which is what makes the finance
reconciliation exact.
"""

from collections import defaultdict
from math import fsum

from ..delay_huber.service import estimate_reefer_ticket_batch
from ..demurrage_replay.validation import berth_assessment_error_band
from ..settings import RESERVE_COVERAGE, RESERVE_FLOOR_RATE, RESERVE_MIN_SHIFTS
from .service import dispute_docket_replay_shift


def shortfall_rate_table(berth_assessment_fit, double_sign_review_holdout):
    """Weighted under-estimation per district shift and per port shift."""
    pairs = tuple(double_sign_review_holdout)
    estimates = estimate_reefer_ticket_batch(berth_assessment_fit, [pair.reefer_ticket for pair in pairs])
    area_shifts = defaultdict(lambda: defaultdict(lambda: [0, 0.0, 0]))
    port_shifts = defaultdict(lambda: [0, 0.0, 0])
    for pair, berth_assessment in zip(pairs, estimates, strict=True):
        ticket = pair.reefer_ticket
        shift = dispute_docket_replay_shift(ticket)
        shortfall = max(0.0, pair.target - berth_assessment.value)
        for cell in (area_shifts[ticket.berth_circuit][shift], port_shifts[shift]):
            cell[0] += ticket.fee_weight
            cell[1] += ticket.fee_weight * shortfall
            cell[2] += 1
    return area_shifts, port_shifts


def _shift_rates(shifts):
    return sorted(((shift, amount / weight if weight else 0.0) for shift, (weight, amount, _) in shifts.items()),
                  key=lambda item: (item[0], item[1]))


def _aggregate(shifts):
    return (sum(cell[0] for cell in shifts.values()), fsum(cell[1] for cell in shifts.values()),
            sum(cell[2] for cell in shifts.values()))


def _evidence(shifts):
    weight, amount, tickets = _aggregate(shifts)
    rates = sorted(rate for _, rate in _shift_rates(shifts))
    return {
        'shifts': len(rates), 'tickets': tickets, 'weight': weight,
        'aggregate_rate': round(amount / weight, 4) if weight else None,
        'shift_rates': [round(rate, 4) for rate in rates],
    }


def resolve_district_rates(area_shifts, port_rate, min_shifts=RESERVE_MIN_SHIFTS, floor_rate=RESERVE_FLOOR_RATE,
                           coverage=RESERVE_COVERAGE):
    """Pick one shared margin rate per district and name where it came from."""
    fallback = max(port_rate, floor_rate) if port_rate is not None else floor_rate
    resolved = {}
    for area, shifts in area_shifts.items():
        rates = [rate for _, rate in _shift_rates(shifts)]
        if len(rates) >= min_shifts:
            resolved[area] = (berth_assessment_error_band(rates, coverage), 'district')
        elif port_rate is not None:
            resolved[area] = (max(port_rate, floor_rate), 'port')
        else:
            resolved[area] = (floor_rate, 'floor')
    return resolved, fallback


def _carried_late_receipts(open_keys, area_of, forecasts, receipts, as_of):
    """Late bills that arrived after the freeze: read-only check of the forecast."""
    carried = []
    for receipt in sorted(receipts, key=lambda item: (item.key, item.manifest_edition, item.customs_arrival)):
        if receipt.key not in open_keys:
            continue
        if as_of is not None and receipt.customs_arrival <= as_of:
            continue
        forecast = forecasts[receipt.key].chosen
        carried.append({
            'key': receipt.key, 'area': area_of[receipt.key], 'revision': receipt.manifest_edition,
            'received_at': receipt.customs_arrival.isoformat(), 'billed_hours': receipt.value,
            'forecast': round(forecast, 4), 'residual': round(receipt.value - forecast, 4),
            'used_for_reserve': False,
        })
    return tuple(carried)


def quote_shift_reserve(berth_assessment_fit, double_sign_review_holdout, active_reefer_tickets, forecasts,
                        settled=(), late_receipts=(), as_of=None):
    """Return the per-district duty reserve with its evidence and reconciliation."""
    active = sorted(active_reefer_tickets, key=lambda row: row.key)
    settled_keys = set(settled)
    unknown = settled_keys - {row.key for row in active}
    if unknown:
        raise ValueError(f'settled_ticket_not_open:{sorted(unknown)[0]}')
    open_rows = [row for row in active if row.key not in settled_keys]
    settled_rows = [row for row in active if row.key in settled_keys]

    area_shifts, port_shifts = shortfall_rate_table(berth_assessment_fit, double_sign_review_holdout)
    port_rates = [rate for _, rate in _shift_rates(port_shifts)]
    port_evidence = _aggregate(port_shifts)
    port_rate = berth_assessment_error_band(port_rates, RESERVE_COVERAGE) if port_rates else None
    if port_rate is not None:
        port_rate = max(port_rate, RESERVE_FLOOR_RATE)
    resolved, fallback_rate = resolve_district_rates(area_shifts, port_rate)
    if port_rate is None:
        fallback_rate = RESERVE_FLOOR_RATE

    open_weight = defaultdict(int)
    open_count = defaultdict(int)
    for row in open_rows:
        open_weight[row.berth_circuit] += row.fee_weight
        open_count[row.berth_circuit] += 1

    districts = {}
    for area in sorted(open_weight):
        rate, source = resolved.get(area, (fallback_rate, 'port' if port_rate is not None else 'floor'))
        districts[area] = {
            'area': area, 'open_tickets': open_count[area], 'open_weight': open_weight[area],
            'rate': round(rate, 4), 'source': source,
            'reserve': round(rate, 4) * open_weight[area],
            'evidence': _evidence(area_shifts.get(area, {})),
        }

    total = round(fsum(item['reserve'] for item in districts.values()), 2)
    for item in districts.values():
        item['reserve'] = round(item['reserve'], 2)
        item['share'] = round(item['reserve'] / total, 4) if total else 0.0

    port_weight = sum(open_weight.values())
    open_keys = {row.key for row in open_rows}
    area_of = {row.key: row.berth_circuit for row in active}
    per_ticket_full = round(fsum((forecasts[row.key].upper - forecasts[row.key].chosen) * row.fee_weight for row in open_rows), 2)

    return {
        'as_of': as_of.isoformat() if as_of is not None else None,
        'basis': {
            'cost_basis': 'fee_weight', 'observation_unit': 'district_shift',
            'coverage': RESERVE_COVERAGE, 'min_shifts': RESERVE_MIN_SHIFTS, 'floor_rate': RESERVE_FLOOR_RATE,
            'evidence': '成熟回验样本；每次观测取其派工时点可见读数',
            'excluded': '晚到账单仅核对原预测，不进入费率表',
        },
        'port': {
            'open_tickets': len(open_rows), 'open_weight': port_weight,
            'evidence_tickets': port_evidence[2], 'evidence_shifts': len(port_rates),
            'reference_rate': round(port_rate, 4) if port_rate is not None else None,
            'reserve': total,
        },
        'districts': districts,
        'total': total,
        'reconciliation': {
            'districts_total': round(fsum(item['reserve'] for item in districts.values()), 2),
            'port_total': total, 'balanced': abs(round(fsum(item['reserve'] for item in districts.values()), 2) - total) < 1e-9,
            'formula': 'Σ 片区留款 = 全港备付总额',
        },
        'alternatives': {
            'per_ticket_full': per_ticket_full,
            'port_flat': round(port_rate * port_weight, 2) if port_rate is not None else None,
            'shared_district': total,
        },
        'carried': _carried_late_receipts(open_keys, area_of, forecasts, late_receipts, as_of),
        'settled': tuple({'key': row.key, 'area': row.berth_circuit, 'fee_weight': row.fee_weight} for row in settled_rows),
    }
