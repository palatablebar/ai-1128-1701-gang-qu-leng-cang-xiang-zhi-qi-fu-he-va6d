from dataclasses import dataclass

from ..berth_features.contracts import ReeferTicketFeatureVector, ReeferTicketFeatureReference


@dataclass(frozen=True, slots=True)
class BerthAssessment:
    key: str
    value: float
    berth_assessment_baseline: float
    feature_evidence: ReeferTicketFeatureVector
    effects: tuple[tuple[str, float], ...]

    def display(self):
        return {
            'estimate': round(self.value, 4), 'baseline': round(self.berth_assessment_baseline, 4),
            'effects': [{'signal': name, 'delta': round(value, 4)} for name, value in self.effects],
            **self.feature_evidence.evidence(),
        }


@dataclass(frozen=True, slots=True)
class BerthAssessmentFit:
    berth_assessment_estimator: object
    reefer_ticket_reference: ReeferTicketFeatureReference
    pooled: float
    berth_assessment_group_reference: dict[str, float]
    berth_assessment_training_size: int

    def baseline_for(self, movement_class):
        return self.berth_assessment_group_reference.get(movement_class, self.pooled)


def names(reefer_tickets):
    return tuple(signal[0] for signal in SIGNALS)
