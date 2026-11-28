from dataclasses import replace
from math import isfinite

import pytest

from berthclock.delay_huber.service import fit, estimate_reefer_ticket, estimate_reefer_ticket_batch
from berthclock.settings import CLASSIFIER, SIGNALS, TARGET_MAX


def test_trap_54_batch_order_does_not_change_a_forecast(dispute_docket_desk):
    # TRAP-54
    live = list(dispute_docket_desk.active_reefer_tickets.values())
    forward = estimate_reefer_ticket_batch(dispute_docket_desk.berth_assessment_model, live)
    reverse = {p.key: p.value for p in estimate_reefer_ticket_batch(dispute_docket_desk.berth_assessment_model, reversed(live))}
    for reefer_ticket, result in zip(live, forward, strict=True):
        direct = estimate_reefer_ticket(dispute_docket_desk.berth_assessment_model, reefer_ticket)
        assert result.key == reefer_ticket.key
        assert result.value == pytest.approx(reverse[reefer_ticket.key])
        assert result.value == pytest.approx(direct.value)


def test_effects_are_one_measurement_at_a_time(dispute_docket_desk, visible):
    result = estimate_reefer_ticket(dispute_docket_desk.berth_assessment_model, visible, attribution=True)
    assert set(label for label, _ in result.effects) == {row[1] for row in SIGNALS}
    magnitudes = [abs(delta) for _, delta in result.effects]
    assert magnitudes == sorted(magnitudes, reverse=True)
    assert all(isfinite(delta) for delta in magnitudes)


def test_model_outcomes_in_declared_units(dispute_docket_desk):
    outputs = estimate_reefer_ticket_batch(dispute_docket_desk.berth_assessment_model, dispute_docket_desk.active_reefer_tickets.values())
    assert all(0 <= item.value <= TARGET_MAX for item in outputs)
    assert len({round(item.value, 5) for item in outputs}) >= 3
    assert all(0 <= item.berth_assessment_baseline <= TARGET_MAX for item in outputs)


def test_empty_inputs_do_not_pass_to_estimator(dispute_docket_desk):
    assert estimate_reefer_ticket_batch(dispute_docket_desk.berth_assessment_model, []) == ()
    with pytest.raises(ValueError, match='insufficient_fit_history'):
        fit(dispute_docket_desk.reefer_ticket_population.berth_assessment_training[:2])


def test_trap_31_nonfinite_training_target_is_rejected(dispute_docket_desk):
    # TRAP-31
    reefer_ticket_history = list(dispute_docket_desk.reefer_ticket_population.berth_assessment_training[:80])
    sample = reefer_ticket_history[0]
    reefer_ticket_history[0] = replace(sample, gate_release_slip=replace(sample.gate_release_slip, value=float('nan')))
    with pytest.raises(ValueError, match='outcome_outside_target'):
        fit(reefer_ticket_history)


def test_unknown_cohort_falls_back_to_pooled_value(dispute_docket_desk, visible):
    watch = replace(visible, movement_class='未纳入校验类别')
    result = estimate_reefer_ticket(dispute_docket_desk.berth_assessment_model, watch)
    assert result.berth_assessment_baseline == dispute_docket_desk.berth_assessment_model.pooled
    assert not result.feature_evidence.berth_assessment_known_group


def test_trap_51_retraining_same_frozen_window_is_reproducible(dispute_docket_desk, visible):
    # TRAP-51
    second = fit(dispute_docket_desk.reefer_ticket_population.berth_assessment_training)
    first_scored = estimate_reefer_ticket(dispute_docket_desk.berth_assessment_model, visible, attribution=True)
    second_scored = estimate_reefer_ticket(second, visible, attribution=True)
    assert first_scored.value == pytest.approx(second_scored.value)
    assert second.berth_assessment_training_size == dispute_docket_desk.berth_assessment_model.berth_assessment_training_size
    assert second.reefer_ticket_reference.reefer_ticket_scales == dispute_docket_desk.berth_assessment_model.reefer_ticket_reference.reefer_ticket_scales


def test_probe_keeps_units_and_respects_contract(dispute_docket_desk, dispute_docket_eligible):
    from berthclock.delay_huber.service import berth_assessment_sensitivity
    result = berth_assessment_sensitivity(dispute_docket_desk.berth_assessment_model, dispute_docket_eligible)
    assert result['base'] == estimate_reefer_ticket(dispute_docket_desk.berth_assessment_model, dispute_docket_eligible).value
    assert result['key'] == dispute_docket_eligible.key
    for series, (_, name, low, high), measured in zip(result['signals'], SIGNALS, dispute_docket_eligible.values, strict=True):
        assert series['signal'] == name
        if measured is None:
            assert not series['samples']
            assert series['swing'] is None
            continue
        assert len(series['samples']) == 4
        for sample in series['samples']:
            assert low <= sample['value'] <= high
            assert 0 <= sample['forecast'] <= TARGET_MAX
            assert sample['shift'] == pytest.approx(sample['forecast'] - result['base'], abs=1e-5)


@pytest.mark.parametrize('fraction', [-1, 0, .51, float('nan')])
def test_probe_rejects_out_of_contract_perturbation(dispute_docket_desk, dispute_docket_eligible, fraction):
    from berthclock.delay_huber.service import berth_assessment_sensitivity
    with pytest.raises(ValueError, match='invalid_perturbation_fraction'):
        berth_assessment_sensitivity(dispute_docket_desk.berth_assessment_model, dispute_docket_eligible, (fraction,))


def test_worst_case_list_never_claims_cases_where_baseline_was_better(dispute_docket_desk):
    from berthclock.delay_huber.service import worst_cases
    results = worst_cases(dispute_docket_desk.berth_assessment_model, dispute_docket_desk.reefer_ticket_population.double_sign_review_holdout)
    assert len(results) <= 6
    assert all(row['miss'] > 0 for row in results)
    assert [row['miss'] for row in results] == sorted((row['miss'] for row in results), reverse=True)
    assert all(row['miss'] == round(abs(row['residual']), 3) for row in results)
    with pytest.raises(ValueError, match='invalid_failure_limit'):
        worst_cases(dispute_docket_desk.berth_assessment_model, dispute_docket_desk.reefer_ticket_population.double_sign_review_holdout, 0)


def test_no_fabricated_spot_group_is_accepted(dispute_docket_desk):
    from berthclock.delay_huber.service import spot_effect
    from berthclock.delay_huber.spotcheck import group_effect
    with pytest.raises(ValueError, match='unknown_spot_group'):
        group_effect(dispute_docket_desk.berth_assessment_model, dispute_docket_desk.active_reefer_tickets.values(), '不存在的分类')
    double_sign_review_report = spot_effect(dispute_docket_desk.berth_assessment_model, dispute_docket_desk.active_reefer_tickets.values(), next(iter(dispute_docket_desk.active_reefer_tickets.values())).movement_class)
    assert all(isinstance(item['mean_shift'], float) for item in double_sign_review_report['groups'])
