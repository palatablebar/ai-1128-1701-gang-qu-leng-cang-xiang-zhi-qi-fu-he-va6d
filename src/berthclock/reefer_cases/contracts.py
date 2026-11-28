from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Readout:
    dispute_docket_selected: int
    exposed: int
    missed: int
    held_exposure: int
    value: float
    per_group: dict

    def json(self):
        return {'selected': self.dispute_docket_selected, 'exposed': self.exposed, 'missed': self.missed,
                'held_exposure': self.held_exposure, 'value': self.value, 'cohorts': self.per_group}


@dataclass(frozen=True, slots=True)
class Comparison:
    berth_assessment_model: Readout
    berth_assessment_baseline: Readout
    lost: tuple[str, ...]
    gained: tuple[str, ...]

    def json(self):
        return {'model': self.berth_assessment_model.json(), 'baseline': self.berth_assessment_baseline.json(), 'lost': self.lost,
                'gained': self.gained, 'delta': round(self.berth_assessment_model.value - self.berth_assessment_baseline.value, 4)}
