from dataclasses import replace
from datetime import timedelta

import pytest

from berthclock.reefer_cases.reserve import quote_shift_reserve, resolve_district_rates, shortfall_rate_table
from berthclock.reefer_tickets.contracts import GateReleaseSlip
from berthclock.settings import RESERVE_FLOOR_RATE, RESERVE_MIN_SHIFTS


def _quote(dispute_docket_desk, **overrides):
    arguments = dict(
        berth_assessment_fit=dispute_docket_desk.berth_assessment_model,
        double_sign_review_holdout=dispute_docket_desk.reefer_ticket_population.double_sign_review_holdout,
        active_reefer_tickets=dispute_docket_desk.active_reefer_tickets.values(),
        forecasts=dispute_docket_desk.forecasts,
        as_of=dispute_docket_desk.reefer_revision_window.reefer_revision_frozen_at,
    )
    arguments.update(overrides)
    return quote_shift_reserve(**arguments)


def test_shift_reserve_district_totals_match_the_port_total(dispute_docket_desk):
    quote = _quote(dispute_docket_desk)
    assert quote['districts']
    assert sum(item['reserve'] for item in quote['districts'].values()) == pytest.approx(quote['total'])
    assert quote['reconciliation']['districts_total'] == quote['port']['reserve'] == quote['total']
    assert quote['reconciliation']['balanced'] is True
    assert sum(item['share'] for item in quote['districts'].values()) == pytest.approx(1.0, abs=1e-3)
    assert all(0 < item['share'] < 1 for item in quote['districts'].values())


def test_district_reserve_is_shared_not_one_ledger_per_ticket(dispute_docket_desk):
    quote = _quote(dispute_docket_desk)
    for item in quote['districts'].values():
        assert item['reserve'] == pytest.approx(round(item['rate'] * item['open_weight'], 2))
        assert item['open_weight'] == sum(row.fee_weight for row in dispute_docket_desk.active_reefer_tickets.values()
                                          if row.berth_circuit == item['area'])
    # One shared margin per district is strictly cheaper than reserving the full
    # band for every ticket, and dearer than a single port-wide flat rate.
    assert quote['alternatives']['shared_district'] < quote['alternatives']['per_ticket_full']
    assert quote['alternatives']['shared_district'] > quote['alternatives']['port_flat']


def test_district_rate_uses_worst_shift_not_ticket_average(dispute_docket_desk):
    quote = _quote(dispute_docket_desk)
    district_rows = [item for item in quote['districts'].values() if item['source'] == 'district' and item['evidence']['shifts'] >= RESERVE_MIN_SHIFTS]
    assert district_rows
    for item in district_rows:
        rates = item['evidence']['shift_rates']
        assert rates == sorted(rates)
        assert item['rate'] > item['evidence']['aggregate_rate']
        assert item['rate'] == pytest.approx(rates[-1])


def test_matured_samples_group_co_located_lows_by_shift(dispute_docket_desk):
    area_shifts, port_shifts = shortfall_rate_table(dispute_docket_desk.berth_assessment_model,
                                                    dispute_docket_desk.reefer_ticket_population.double_sign_review_holdout)
    holdout = dispute_docket_desk.reefer_ticket_population.double_sign_review_holdout
    assert sum(cell[2] for shifts in area_shifts.values() for cell in shifts.values()) == len(holdout)
    assert sum(cell[2] for cell in port_shifts.values()) == len(holdout)
    port_fraction = set(port_shifts)
    observed = {(area, shift) for area, shifts in area_shifts.items() for shift in shifts}
    assert len(observed) == sum(len(shifts) for shifts in area_shifts.values())
    assert {shift for area, shifts in area_shifts.items() for shift in shifts} == port_fraction
    for area_shifts_rates in area_shifts.values():
        for weight, amount, tickets in area_shifts_rates.values():
            assert weight > 0 and amount >= 0 and tickets > 0


def test_settled_tickets_leave_the_reserve(dispute_docket_desk):
    quote = _quote(dispute_docket_desk)
    target = next(iter(sorted(quote['districts'])))
    key = next(key for key, row in dispute_docket_desk.active_reefer_tickets.items() if row.berth_circuit == target)
    weight = dispute_docket_desk.active_reefer_tickets[key].fee_weight
    after = _quote(dispute_docket_desk, settled=(key,))
    assert after['port']['open_tickets'] == quote['port']['open_tickets'] - 1
    assert after['port']['open_weight'] == quote['port']['open_weight'] - weight
    assert after['districts'][target]['open_weight'] == quote['districts'][target]['open_weight'] - weight
    assert after['total'] < quote['total']
    assert any(item['key'] == key for item in after['settled'])
    assert sum(item['reserve'] for item in after['districts'].values()) == pytest.approx(after['total'])


def test_settling_unknown_ticket_is_refused(dispute_docket_desk):
    with pytest.raises(ValueError, match='settled_ticket_not_open'):
        _quote(dispute_docket_desk, settled=('missing-ticket',))
    with pytest.raises(TypeError, match='settled_keys_must_be_a_sequence'):
        dispute_docket_desk.settle_reefer_tickets(next(iter(dispute_docket_desk.active_reefer_tickets)))


def test_sparse_district_borrows_port_rate_and_keeps_a_floor():
    port_rate = 1.4
    area_shifts = {
        'dense': {(1, 0): [10, 20.0, 3], (1, 1): [10, 5.0, 2], (2, 0): [10, 1.0, 2]},
        'sparse': {(1, 0): [10, 30.0, 1]},
    }
    resolved, fallback = resolve_district_rates(area_shifts, port_rate, min_shifts=3, floor_rate=RESERVE_FLOOR_RATE)
    assert resolved['dense'][1] == 'district'
    assert resolved['sparse'] == (port_rate, 'port')
    assert fallback == pytest.approx(port_rate)
    resolved, fallback = resolve_district_rates(area_shifts, None, min_shifts=3, floor_rate=RESERVE_FLOOR_RATE)
    assert resolved['sparse'] == (RESERVE_FLOOR_RATE, 'floor')
    assert fallback == RESERVE_FLOOR_RATE


def test_port_rate_is_floored_when_history_is_flat():
    area_shifts = {'fresh': {(1, 0): [10, 0.0, 1], (1, 1): [10, 0.0, 2], (2, 0): [10, 0.0, 1]}}
    resolved, fallback = resolve_district_rates(area_shifts, None, min_shifts=3, floor_rate=RESERVE_FLOOR_RATE)
    assert resolved['fresh'] == (pytest.approx(0.0), 'district')
    assert fallback == RESERVE_FLOOR_RATE


def test_quote_holds_a_floor_for_a_district_with_thin_history(dispute_docket_desk):
    fake = replace(dispute_docket_desk.reefer_ticket_population.double_sign_review_holdout[0],
                   reefer_ticket=replace(dispute_docket_desk.reefer_ticket_population.double_sign_review_holdout[0].reefer_ticket, berth_circuit='新区-9'))
    holdout = tuple(dispute_docket_desk.reefer_ticket_population.double_sign_review_holdout) + (fake,)
    quote = _quote(dispute_docket_desk, double_sign_review_holdout=holdout)
    assert all(item['rate'] >= RESERVE_FLOOR_RATE for item in quote['districts'].values())


def test_late_bill_only_checks_the_forecast_and_never_moves_the_reserve(dispute_docket_desk):
    quote = _quote(dispute_docket_desk)
    key = next(iter(sorted(quote['districts'])))
    ticket = next(row for row in dispute_docket_desk.active_reefer_tickets.values() if row.berth_circuit == key)
    moment = dispute_docket_desk.reefer_revision_window.reefer_revision_frozen_at + timedelta(hours=6)
    late = GateReleaseSlip(ticket.key, ticket.manifest_edition, moment, moment, 42.0)
    with_late = _quote(dispute_docket_desk, late_receipts=(late,))
    assert with_late['total'] == quote['total']
    assert with_late['districts'] == quote['districts']
    assert with_late['carried'] and with_late['carried'][0]['key'] == ticket.key
    assert with_late['carried'][0]['used_for_reserve'] is False
    assert with_late['carried'][0]['billed_hours'] == 42.0
    assert with_late['carried'][0]['residual'] == pytest.approx(42.0 - dispute_docket_desk.forecasts[ticket.key].chosen, abs=1e-4)


def test_bill_already_visible_at_freeze_is_not_carried(dispute_docket_desk):
    quote = _quote(dispute_docket_desk)
    ticket = next(iter(dispute_docket_desk.active_reefer_tickets.values()))
    moment = dispute_docket_desk.reefer_revision_window.reefer_revision_frozen_at - timedelta(hours=1)
    early = GateReleaseSlip(ticket.key, ticket.manifest_edition, moment, moment, 10.0)
    assert _quote(dispute_docket_desk, late_receipts=(early,))['carried'] == ()
    assert quote['carried'] == ()


def test_preview_names_the_reserve_and_the_costing_basis(dispute_docket_desk):
    preview = dispute_docket_desk.preview_dispute_docket()
    assert preview['reserve'] == _quote(dispute_docket_desk)
    assert preview['reserve']['basis']['cost_basis'] == 'fee_weight'
    assert preview['reserve']['basis']['excluded']


def test_settlement_state_is_reflected_by_the_desk(dispute_docket_desk):
    key = next(iter(sorted(dispute_docket_desk.active_reefer_tickets)))
    try:
        before = dispute_docket_desk.shift_reserve()
        assert all(item['key'] != key for item in before['settled'])
        after = dispute_docket_desk.settle_reefer_tickets([key])
        assert any(item['key'] == key for item in after['settled'])
        assert after['total'] == dispute_docket_desk.shift_reserve()['total']
        assert after['port']['open_tickets'] == before['port']['open_tickets'] - 1
    finally:
        dispute_docket_desk.reefer_ticket_settlements.discard(key)
