from collections import Counter

from .contracts import ReeferTicketFeatureVector, ReeferTicketFeatureReference
from .scaling import fit_reefer_ticket_scales, reefer_ticket_clip_scaled
from .indicators import DERIVED_SIGNALS, derived_profile
from ..settings import SIGNALS, COHORTS


def fit_reefer_ticket_reference(reefer_tickets) -> ReeferTicketFeatureReference:
    rows = tuple(reefer_tickets)
    if len(rows) < 12:
        raise ValueError('too_few_training_tickets')
    names = tuple(signal[0] for signal in SIGNALS)
    out = (*names, *(f'missing:{name}' for name in names),
           *(item[0] for item in DERIVED_SIGNALS),
           *(f'cohort:{name}' for name in COHORTS))
    return ReeferTicketFeatureReference(fit_reefer_ticket_scales(rows), dict(Counter(r.movement_class for r in rows)), out)


def describe_berth_assessment_inputs(reefer_ticket_reference: ReeferTicketFeatureReference):
    return {
        'cohort_support': reefer_ticket_reference.support,
        'feature_order': reefer_ticket_reference.names,
        'training_bounds': {
            name: {'center': stats.center, 'scale': stats.span, 'p05': stats.lower,
                   'p95': stats.upper, 'nonmissing': stats.nonmissing}
            for (name, *_), stats in zip(SIGNALS, reefer_ticket_reference.reefer_ticket_scales, strict=True)
        },
    }


def encode_reefer_ticket(reefer_ticket_reference: ReeferTicketFeatureReference, reefer_ticket, replacement=None):
    values = list(reefer_ticket.values)
    if replacement is not None:
        index, value = replacement
        values[index] = value
    normalized = []
    missing = []
    beyond = []
    reefer_ticket_missing_flags = []
    for item, scale, (name, *_) in zip(values, reefer_ticket_reference.reefer_ticket_scales, SIGNALS, strict=True):
        if item is None:
            missing.append(name)
            normalized.append(0.0)
            reefer_ticket_missing_flags.append(1.0)
        else:
            normalized.append(reefer_ticket_clip_scaled(scale.position(item)))
            reefer_ticket_missing_flags.append(0.0)
            if not scale.covers(item):
                beyond.append(name)
    interactions = [trace['feature'] for trace in derived_profile(reefer_ticket_reference.reefer_ticket_scales, values)]
    known = reefer_ticket.movement_class in reefer_ticket_reference.support
    cohort_encoding = [float(known and reefer_ticket.movement_class == name) for name in COHORTS]
    return ReeferTicketFeatureVector(tuple([*normalized, *reefer_ticket_missing_flags, *interactions, *cohort_encoding]), tuple(missing), tuple(beyond), known,
                    reefer_ticket_reference.support.get(reefer_ticket.movement_class, 0))


def drift_report(berth_assessment_training, active_reefer_tickets):
    from .drift import population
    return population((pair.reefer_ticket for pair in berth_assessment_training), active_reefer_tickets)


def dispersion_report(reefer_ticket_population):
    from .dispersion import target_spread
    labels = {pair.reefer_ticket.movement_class for pair in reefer_ticket_population.berth_assessment_training}
    spread = target_spread(reefer_ticket_population.berth_assessment_training)
    return {'support': len(reefer_ticket_population.berth_assessment_training), 'total_groups': len(labels),
            'groups': {name: {'value': value, 'supported': name in labels} for name, value in sorted(spread.items())}}


def explain_indicators(reefer_ticket_reference, reefer_ticket):
    return derived_profile(reefer_ticket_reference.reefer_ticket_scales, reefer_ticket.values)
