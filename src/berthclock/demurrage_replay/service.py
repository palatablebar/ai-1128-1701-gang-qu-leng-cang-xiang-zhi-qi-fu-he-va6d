from collections import defaultdict

from ..delay_huber.service import estimate_reefer_ticket_batch
from ..settings import COHORTS, TARGET_MAX, MIN_GROUP, CLASSIFIER
from .contracts import DoubleSignReviewReport, DoubleSignReview
from .validation import berth_assessment_calibration_bins, berth_assessment_metric_name, summarize


def replay_dispute_docket(berth_assessment_fit, double_sign_review_holdout):
    estimates = estimate_reefer_ticket_batch(berth_assessment_fit, (example.reefer_ticket for example in double_sign_review_holdout))
    all_pairs = []
    groups = defaultdict(list)
    for example, berth_assessment in zip(double_sign_review_holdout, estimates, strict=True):
        actual_estimate = (example.target, berth_assessment)
        all_pairs.append(actual_estimate)
        groups[example.reefer_ticket.movement_class].append(actual_estimate)
    combined = summarize(all_pairs)
    acceptable = combined.count >= 16 and combined.berth_assessment_error <= combined.berth_assessment_baseline_error * 1.05
    reason = ('backcheck_ok' if acceptable else 'holdout_too_small' if combined.count < 16
              else 'baseline_better')
    if acceptable and CLASSIFIER and len({actual for actual, _ in all_pairs}) < 2:
        acceptable, reason = False, 'holdout_single_class'
    return DoubleSignReviewReport(combined, {group: summarize(groups[group]) for group in COHORTS},
                     berth_assessment_calibration_bins(all_pairs), acceptable, reason, berth_assessment_metric_name())


def review_berth_assessment(reefer_ticket, berth_assessment, double_sign_review_report):
    evidence = berth_assessment.feature_evidence
    group = double_sign_review_report.groups.get(reefer_ticket.movement_class)
    reason = None
    requires_review = False
    if not evidence.berth_assessment_known_group or evidence.berth_assessment_group_support < MIN_GROUP:
        reason, requires_review = 'unknown_or_sparse_cohort', True
    elif len(evidence.missing) >= 2:
        reason, requires_review = 'insufficient_readings', True
    elif len(evidence.berth_assessment_out_of_reference) >= 2:
        reason, requires_review = 'outlying_signals', True
    elif not double_sign_review_report.usable:
        reason = double_sign_review_report.reason
    elif group.count >= MIN_GROUP and group.berth_assessment_error > group.berth_assessment_baseline_error * 1.25:
        reason = 'local_baseline_better'
    chosen = berth_assessment.berth_assessment_baseline if reason else berth_assessment.value
    band = group.berth_assessment_error_width if group and group.count >= MIN_GROUP else double_sign_review_report.overall.berth_assessment_error_width
    width = band if band is not None else TARGET_MAX
    lower, upper = max(0.0, chosen - width), min(TARGET_MAX, chosen + width)
    # Blend expected severity with the holdout-based upper scenario.
    berth_assessment_exposure = .70 * chosen + .30 * upper if reason is None else upper
    return DoubleSignReview(chosen, lower, upper, reason, requires_review, berth_assessment_exposure)


def double_sign_review_register(reefer_tickets, berth_assessments, double_sign_review_report):
    result = defaultdict(lambda: {'tickets': 0, 'manual': 0, 'fallback': 0, 'flags': {}})
    for row in reefer_tickets:
        decision = review_berth_assessment(row, berth_assessments[row.key], double_sign_review_report)
        group = result[row.movement_class]
        group['tickets'] += 1
        if decision.requires_review:
            group['manual'] += 1
        if decision.fallback is not None:
            group['fallback'] += 1
            group['flags'][decision.fallback] = group['flags'].get(decision.fallback, 0) + 1
    return dict(result)


def demurrage_register_eligibility(double_sign_review_report):
    reasons = []
    if not double_sign_review_report.usable:
        reasons.append(double_sign_review_report.reason)
    if double_sign_review_report.overall.count < 16:
        reasons.append('holdout_under_sixteen')
    if double_sign_review_report.overall.berth_assessment_error > double_sign_review_report.overall.berth_assessment_baseline_error:
        reasons.append('model_worse_than_historical_baseline')
    if any(group.count < MIN_GROUP for group in double_sign_review_report.groups.values()):
        reasons.append('cohort_support_incomplete')
    return {'blocked': bool(reasons), 'reasons': reasons, 'metric': double_sign_review_report.metric,
            'count': double_sign_review_report.overall.count, 'model_loss': double_sign_review_report.overall.berth_assessment_error,
            'baseline_loss': double_sign_review_report.overall.berth_assessment_baseline_error}
