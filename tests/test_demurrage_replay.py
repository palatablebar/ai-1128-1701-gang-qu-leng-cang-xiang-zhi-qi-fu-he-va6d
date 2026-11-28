from dataclasses import replace

import pytest

from berthclock.delay_huber.service import estimate_reefer_ticket
from berthclock.demurrage_replay.service import replay_dispute_docket, review_berth_assessment
from berthclock.demurrage_replay.validation import berth_assessment_calibration_bins, berth_assessment_error_band, loss
from berthclock.settings import CLASSIFIER, QUANTILE, TARGET_MAX


def test_trap_44_empty_reliability_bins_have_no_fake_zero(dispute_docket_desk):
    # TRAP-44
    calibration = berth_assessment_calibration_bins([])
    assert len(calibration) == 5
    assert all(item['size'] == 0 for item in calibration)
    assert all(item['predicted'] is None and item['observed'] is None for item in calibration)
    assert sum(item['size'] for item in dispute_docket_desk.double_sign_review_report.reliability) == len(dispute_docket_desk.reefer_ticket_population.double_sign_review_holdout)


def test_sample_too_small_for_release_quality(dispute_docket_desk, visible):
    tiny = replay_dispute_docket(dispute_docket_desk.berth_assessment_model, dispute_docket_desk.reefer_ticket_population.double_sign_review_holdout[:2])
    assert not tiny.usable
    assert tiny.reason == 'holdout_too_small'
    assert tiny.overall.count == 2
    double_sign_review = review_berth_assessment(visible, estimate_reefer_ticket(dispute_docket_desk.berth_assessment_model, visible), tiny)
    assert double_sign_review.fallback
    assert 0 <= double_sign_review.lower <= double_sign_review.chosen <= double_sign_review.upper <= TARGET_MAX


def test_trap_43_unknown_cohort_cannot_be_automatically_dispatched(dispute_docket_desk, visible):
    # TRAP-43
    unknown = replace(visible, movement_class='迁入待验')
    berth_assessment = estimate_reefer_ticket(dispute_docket_desk.berth_assessment_model, unknown)
    result = review_berth_assessment(unknown, berth_assessment, dispute_docket_desk.double_sign_review_report)
    assert result.requires_review
    assert result.fallback == 'unknown_or_sparse_cohort'
    assert result.chosen == berth_assessment.berth_assessment_baseline


def test_two_missing_signals_route_to_manual_review(dispute_docket_desk, dispute_docket_eligible):
    reefer_ticket = replace(dispute_docket_eligible, values=(None, None, dispute_docket_eligible.values[-1]))
    berth_assessment = estimate_reefer_ticket(dispute_docket_desk.berth_assessment_model, reefer_ticket)
    evidence = review_berth_assessment(reefer_ticket, berth_assessment, dispute_docket_desk.double_sign_review_report)
    assert evidence.fallback == 'insufficient_readings'
    assert evidence.requires_review is True


def test_report_compares_against_the_same_holdout(dispute_docket_desk):
    backtest = dispute_docket_desk.double_sign_review_report
    assert sum(group.count for group in backtest.groups.values()) == backtest.overall.count
    assert backtest.overall.berth_assessment_error >= 0
    assert backtest.overall.berth_assessment_baseline_error > 0
    assert backtest.usable
    assert backtest.overall.berth_assessment_error < backtest.overall.berth_assessment_baseline_error


def test_non_symmetric_quantile_loss_or_symmetric_baseline():
    under, over = loss(1.0, .5), loss(.5, 1.0)
    if QUANTILE is None:
        assert under == over == (.25 if CLASSIFIER else .5)
    else:
        assert under == pytest.approx(.425)
        assert over == pytest.approx(.075)


def test_uncertainty_band_uses_order_statistic():
    assert berth_assessment_error_band([]) is None
    assert berth_assessment_error_band([7, 1, 4, 2], .5) == 4
    assert berth_assessment_error_band([.2], .9) == .2


def test_extreme_probabilities_land_in_last_bin(dispute_docket_desk, visible):
    predicted = replace(estimate_reefer_ticket(dispute_docket_desk.berth_assessment_model, visible), value=TARGET_MAX)
    bins = berth_assessment_calibration_bins([(TARGET_MAX, predicted)])
    assert bins[-1]['size'] == 1
    assert bins[-1]['observed'] == TARGET_MAX
    assert bins[-1]['predicted'] == TARGET_MAX


def test_replace_gate_names_each_blocker_instead_of_boole(dispute_docket_desk):
    from berthclock.demurrage_replay.service import demurrage_register_eligibility
    assert not demurrage_register_eligibility(dispute_docket_desk.double_sign_review_report)['blocked']
    weak = replace(dispute_docket_desk.double_sign_review_report, overall=replace(dispute_docket_desk.double_sign_review_report.overall, berth_assessment_error=dispute_docket_desk.double_sign_review_report.overall.berth_assessment_baseline_error + 1))
    gate = demurrage_register_eligibility(weak)
    assert gate['blocked'] and 'model_worse_than_historical_baseline' in gate['reasons']
    assert gate['count'] == weak.overall.count
    assert gate['model_loss'] == weak.overall.berth_assessment_error
    assert gate['baseline_loss'] == weak.overall.berth_assessment_baseline_error
