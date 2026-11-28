from collections import defaultdict
from math import isfinite
from statistics import fmean, median

import numpy as np

from ..berth_features.service import encode_reefer_ticket, fit_reefer_ticket_reference
from ..settings import CLASSIFIER, SIGNALS, TARGET_MAX
from .contracts import BerthAssessmentFit, BerthAssessment
from .estimator import fit_berth_assessment_estimator


def historical_reference(gate_release_slip_outcomes):
    return median(gate_release_slip_outcomes)


def fit(reefer_ticket_history):
    pairs = tuple(reefer_ticket_history)
    if len(pairs) < 24:
        raise ValueError('insufficient_fit_history')
    reefer_ticket_reference = fit_reefer_ticket_reference(pair.reefer_ticket for pair in pairs)
    gate_release_slip_outcomes = [pair.target for pair in pairs]
    if CLASSIFIER and len(set(gate_release_slip_outcomes)) < 2:
        raise ValueError('single_class_history')
    if not all(isfinite(value) and 0 <= value <= TARGET_MAX for value in gate_release_slip_outcomes):
        raise ValueError('outcome_outside_target')
    pooled = historical_reference(gate_release_slip_outcomes)
    grouped = defaultdict(list)
    for pair in pairs:
        grouped[pair.reefer_ticket.movement_class].append(pair.target)
    baselines = {group: (historical_reference(values) * len(values) + 6 * pooled) / (len(values) + 6)
                 for group, values in grouped.items()}
    matrix = np.asarray([encode_reefer_ticket(reefer_ticket_reference, pair.reefer_ticket).vector for pair in pairs], dtype=float)
    berth_assessment_model = fit_berth_assessment_estimator(matrix, np.asarray(gate_release_slip_outcomes))
    return BerthAssessmentFit(berth_assessment_model, reefer_ticket_reference, pooled, baselines, len(pairs))


def bulk(berth_assessment_fit, entries):
    array = np.asarray(entries, dtype=float)
    berth_assessment = berth_assessment_fit.berth_assessment_estimator.predict_proba(array)[:, 1] if CLASSIFIER else berth_assessment_fit.berth_assessment_estimator.predict(array)
    return np.clip(berth_assessment, 0, TARGET_MAX).tolist()


def estimate_reefer_ticket(berth_assessment_fit, reefer_ticket, attribution=False):
    actual = encode_reefer_ticket(berth_assessment_fit.reefer_ticket_reference, reefer_ticket)
    variants = [actual.vector]
    if attribution:
        for index, scale in enumerate(berth_assessment_fit.reefer_ticket_reference.reefer_ticket_scales):
            variants.append(encode_reefer_ticket(berth_assessment_fit.reefer_ticket_reference, reefer_ticket, (index, scale.center)).vector)
    predicted, *counterfactual = bulk(berth_assessment_fit, variants)
    if not isfinite(predicted):
        raise ValueError('nonfinite_prediction')
    differences = [(signal[1], predicted - result) for signal, result in zip(SIGNALS, counterfactual)]
    ordered = tuple(sorted(differences, key=lambda item: (-abs(item[1]), item[0])))
    return BerthAssessment(reefer_ticket.key, predicted, berth_assessment_fit.baseline_for(reefer_ticket.movement_class), actual, ordered)


def estimate_reefer_ticket_batch(berth_assessment_fit, reefer_tickets):
    rows = tuple(reefer_tickets)
    if not rows:
        return ()
    encodings = [encode_reefer_ticket(berth_assessment_fit.reefer_ticket_reference, reefer_ticket) for reefer_ticket in rows]
    values = bulk(berth_assessment_fit, [item.vector for item in encodings])
    return tuple(BerthAssessment(row.key, value, berth_assessment_fit.baseline_for(row.movement_class), reefer_ticket_vector, ())
                 for row, value, reefer_ticket_vector in zip(rows, values, encodings, strict=True))


def berth_assessment_sensitivity(berth_assessment_fit, reefer_ticket, fractions=(.1, .25)):
    from .sensitivity import signed_perturbations, summarize_perturbation
    base = estimate_reefer_ticket(berth_assessment_fit, reefer_ticket).value
    result = []
    for field, reefer_ticket_observed, raw_probes, probes in signed_perturbations(reefer_ticket, berth_assessment_fit.reefer_ticket_reference, fractions):
        variations = estimate_reefer_ticket_batch(berth_assessment_fit, probes)
        result.append({'signal': field, **summarize_perturbation(base, variations, raw_probes, fractions, reefer_ticket_observed)})
    return {'key': reefer_ticket.key, 'base': base, 'signals': result}


def spot_effect(berth_assessment_fit, reefer_tickets, chosen):
    from .spotcheck import group_effect
    return group_effect(berth_assessment_fit, reefer_tickets, chosen)


def worst_cases(berth_assessment_fit, double_sign_review_holdout, limit=6):
    if not 1 <= limit <= 20:
        raise ValueError('invalid_failure_limit')
    rows = []
    for pair in double_sign_review_holdout:
        result = estimate_reefer_ticket(berth_assessment_fit, pair.reefer_ticket)
        error = abs(result.value - pair.target)
        berth_assessment_baseline = abs(result.berth_assessment_baseline - pair.target)
        if error > berth_assessment_baseline:
            rows.append({'key': pair.reefer_ticket.key, 'cohort': pair.reefer_ticket.movement_class,
                         'estimate': round(result.value, 3), 'baseline': round(result.berth_assessment_baseline, 3),
                         'residual': round(result.value - pair.target, 3), 'miss': round(error, 3)})
    return sorted(rows, key=lambda row: (-row['miss'], row['key']))[:limit]
