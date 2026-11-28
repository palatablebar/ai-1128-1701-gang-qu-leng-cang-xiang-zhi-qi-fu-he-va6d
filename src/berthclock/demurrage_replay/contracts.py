from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Metrics:
    count: int
    berth_assessment_error: float | None
    berth_assessment_baseline_error: float | None
    signed_error: float | None
    berth_assessment_error_width: float | None

    def serialize(self):
        return {
            'count': self.count, 'model_loss': self.berth_assessment_error,
            'baseline_loss': self.berth_assessment_baseline_error, 'signed_error': self.signed_error,
            'residual_band': self.berth_assessment_error_width,
        }


@dataclass(frozen=True, slots=True)
class DoubleSignReviewReport:
    overall: Metrics
    groups: dict[str, Metrics]
    reliability: tuple[dict, ...]
    usable: bool
    reason: str
    metric: str

    def serialize(self):
        return {'overall': self.overall.serialize(), 'groups': {key: value.serialize() for key, value in self.groups.items()},
                'reliability': list(self.reliability), 'usable': self.usable, 'reason': self.reason, 'metric': self.metric}


@dataclass(frozen=True, slots=True)
class DoubleSignReview:
    chosen: float
    lower: float
    upper: float
    fallback: str | None
    requires_review: bool
    action_risk: float

    def serialize(self):
        return {
            'forecast': round(self.chosen, 4), 'lower': round(self.lower, 4),
            'upper': round(self.upper, 4), 'fallback': self.fallback,
            'requires_review': self.requires_review, 'action_risk': round(self.action_risk, 4),
        }
