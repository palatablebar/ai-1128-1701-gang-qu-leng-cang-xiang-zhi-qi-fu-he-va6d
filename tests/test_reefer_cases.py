from collections import Counter
from dataclasses import replace

import pytest

from berthclock.dispute_queue.service import prepare_dispute_docket, propose_dispute_docket_line
from berthclock.reefer_cases.accounting import berth_assessment_observed_risk, balance_dispute_docket, settle_dispute_docket
from berthclock.reefer_cases.service import compare, dispute_docket_replay_batches
from berthclock.settings import DEFAULT_BUDGET, EXPOSURE_LIMIT, HIGH_FIRST, TARGET_MAX


def actual_plan(dispute_docket_desk, budget):
    dispute_docket_capacity = dispute_docket_desk.dispute_docket_capacity(budget)
    choices = [propose_dispute_docket_line(reefer_ticket, dispute_docket_desk.forecasts[key], dispute_docket_desk.reefer_revision_window.reefer_revision_frozen_at) for key, reefer_ticket in dispute_docket_desk.active_reefer_tickets.items()]
    return prepare_dispute_docket(choices, dispute_docket_capacity), dispute_docket_capacity


@pytest.mark.parametrize('available', [0, 1, 4, DEFAULT_BUDGET, 55, 150])
def test_conservation_and_channel_balances(dispute_docket_desk, available):
    sheet, budget = actual_plan(dispute_docket_desk, available)
    audit = balance_dispute_docket(sheet, budget)
    counts = Counter(item.status for item in sheet.rows)
    assert audit['counts'] == {key: counts[key] for key in ('scheduled', 'held', 'queued')}
    assert audit['spent'] + audit['unused'] == available
    assert all(x + y + z == n for x, y, z, n in zip(audit['channels_used'], audit['channels_remaining'], audit['reserved'], audit['opening']))


def test_manual_overbooking_cannot_reconcile(dispute_docket_desk):
    schedule, dispute_docket_capacity = actual_plan(dispute_docket_desk, DEFAULT_BUDGET)
    bad = replace(schedule, remaining=schedule.remaining + 1)
    with pytest.raises(ValueError, match='dispatch_capacity_mismatch'):
        balance_dispute_docket(bad, dispute_docket_capacity)


def test_channel_debit_mismatch_is_identified(dispute_docket_desk):
    schedule, cap = actual_plan(dispute_docket_desk, DEFAULT_BUDGET)
    modified = replace(schedule, dispute_docket_unused_channels=(schedule.dispute_docket_unused_channels[0] + 1, *schedule.dispute_docket_unused_channels[1:]))
    with pytest.raises(ValueError, match='channel_balance_mismatch:0'):
        balance_dispute_docket(modified, cap)


def test_loss_orientation_matches_business_meaning():
    assert berth_assessment_observed_risk(0) == (0 if HIGH_FIRST else TARGET_MAX)
    assert berth_assessment_observed_risk(TARGET_MAX) == (TARGET_MAX if HIGH_FIRST else 0)


def test_zero_budget_has_no_realized_priority_value(dispute_docket_desk):
    dispute_docket_comparison = compare(dispute_docket_desk.berth_assessment_model, dispute_docket_desk.double_sign_review_report, dispute_docket_desk.reefer_ticket_population.double_sign_review_holdout, dispute_docket_desk.dispute_docket_capacity(0))
    assert dispute_docket_comparison.berth_assessment_model.value == dispute_docket_comparison.berth_assessment_baseline.value == 0
    assert dispute_docket_comparison.berth_assessment_model.missed == dispute_docket_comparison.berth_assessment_model.exposed
    assert dispute_docket_comparison.gained == dispute_docket_comparison.lost == ()


def test_replay_never_compares_different_work_orders(dispute_docket_desk):
    days = list(dispute_docket_replay_batches(dispute_docket_desk.berth_assessment_model, dispute_docket_desk.double_sign_review_report, dispute_docket_desk.reefer_ticket_population.double_sign_review_holdout, dispute_docket_desk.dispute_docket_capacity(4)))
    assert len(days) > 1
    for dispute_docket_candidate, prior, outcome in days:
        assert {row.propose_dispute_docket_line.key for row in dispute_docket_candidate.rows} == {row.propose_dispute_docket_line.key for row in prior.rows} == set(outcome)
        assert settle_dispute_docket(dispute_docket_candidate, outcome).exposed == settle_dispute_docket(prior, outcome).exposed


def test_unpaired_actual_does_not_silently_become_zero(dispute_docket_desk):
    sheet, _ = actual_plan(dispute_docket_desk, DEFAULT_BUDGET)
    with pytest.raises(ValueError, match='outcome_not_matched'):
        settle_dispute_docket(sheet, {})


def test_held_high_value_is_visible_and_never_counted_as_caught(dispute_docket_desk):
    sheet, _ = actual_plan(dispute_docket_desk, 0)
    gate_release_slip_outcomes = {row.propose_dispute_docket_line.key: (TARGET_MAX if HIGH_FIRST else 0) for row in sheet.rows}
    audit = settle_dispute_docket(sheet, gate_release_slip_outcomes)
    assert audit.held_exposure > 0
    assert audit.exposed == len(sheet.rows) == audit.missed
    assert audit.value == audit.dispute_docket_selected == 0


def test_district_spend_reconciles_with_the_total_and_separates_waiting_exposure(dispute_docket_desk):
    dispute_docket = dispute_docket_desk.dispute_docket(4)
    totals = dispute_docket['districts']
    assert sum(value['spent'] for value in totals.values()) == dispute_docket['audit']['spent']
    assert sum(value['held'] for value in totals.values()) == dispute_docket['audit']['counts']['held']
    assert sum(value['queued'] for value in totals.values()) == dispute_docket['audit']['counts']['queued']
    assert any(value['unserved_priority'] > 0 for value in totals.values())
    for channel, dispute_docket_consumed in enumerate(dispute_docket['audit']['channels_used']):
        assert sum(value['channel_use'][channel] for value in totals.values()) == dispute_docket_consumed


def test_budget_curve_is_monotonic_in_capacity_and_uses_same_order_population(dispute_docket_desk):
    from berthclock.reefer_cases.service import dispute_docket_budget_curve
    curve = dispute_docket_budget_curve(dispute_docket_desk.berth_assessment_model, dispute_docket_desk.double_sign_review_report, dispute_docket_desk.reefer_ticket_population.double_sign_review_holdout, 25, 5)
    assert [row['budget'] for row in curve] == [0, 5, 10, 15, 20, 25]
    assert all(row['selected'] >= row['exposed'] - row['missed'] >= 0 for row in curve)
    with pytest.raises(ValueError, match='invalid_curve_range'):
        dispute_docket_budget_curve(dispute_docket_desk.berth_assessment_model, dispute_docket_desk.double_sign_review_report, dispute_docket_desk.reefer_ticket_population.double_sign_review_holdout, 0, 5)


def test_channel_accounting_has_three_independent_ledgers(dispute_docket_desk):
    from berthclock.reefer_cases.audit import dispute_docket_channel_summary
    dispute_docket = dispute_docket_desk.dispute_docket()
    double_sign_review_report = dispute_docket_desk.dispute_docket_channel_audit()
    total = dispute_docket_desk.dispute_docket_capacity(dispute_docket['budget'])
    assert {item['channel'] for item in double_sign_review_report['channels']} == {'primary','secondary','transport'}
    assert all(item['used'] + item['remaining'] + item['reserved'] == item['opening'] for item in double_sign_review_report['channels'])
    assert [item['opening'] for item in double_sign_review_report['channels']] == list(total.dispute_docket_channels)


def test_exposure_per_group_does_not_mix_observed_groups(dispute_docket_desk):
    from berthclock.reefer_cases.audit import berth_assessment_exposure_by_group
    from berthclock.dispute_queue.service import prepare_dispute_docket, propose_dispute_docket_line
    choices = [propose_dispute_docket_line(row, dispute_docket_desk.forecasts[key], dispute_docket_desk.reefer_revision_window.reefer_revision_frozen_at) for key,row in list(dispute_docket_desk.active_reefer_tickets.items())[:18]]
    sheet = prepare_dispute_docket(choices, dispute_docket_desk.dispute_docket_capacity(12))
    gate_release_slip_outcomes = {row.propose_dispute_docket_line.key: 1.0 for row in sheet.rows}
    double_sign_review_report = berth_assessment_exposure_by_group(sheet.rows, gate_release_slip_outcomes)
    assert sum(item['orders'] for item in double_sign_review_report.values()) == 18
    assert all(item['accepted'] <= item['orders'] for item in double_sign_review_report.values())
    assert all(-1e-6 <= item['share'] <= 1 for item in double_sign_review_report.values())
    assert sum(item['accepted'] for item in double_sign_review_report.values()) == len(sheet.dispute_docket_selected())


def test_negative_wait_window_or_release_before_availability_is_refused():
    from berthclock.reefer_cases.audit import decision_lag, order_key
    from datetime import datetime, timezone
    with pytest.raises(ValueError, match='negative_dispatch_window'):
        order_key(1, -1, 'bad')
    with pytest.raises(ValueError, match='release_before_availability'):
        decision_lag(datetime(2026,10,1,tzinfo=timezone.utc), datetime(2026,9,30,tzinfo=timezone.utc))
    assert order_key(2, 4, 'b') < order_key(1, 1, 'a')
