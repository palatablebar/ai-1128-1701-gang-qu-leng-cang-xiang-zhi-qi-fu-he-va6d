from dataclasses import dataclass


class PublishError(ValueError):
    pass


class StalePlan(PublishError):
    pass


@dataclass(frozen=True, slots=True)
class DemurrageRegisterEntry:
    version: int
    document: str
    issued_at: str
    operator: str
    budget: int
    item_count: int
    replay: bool = False

    def present(self):
        return {
            'version': self.version, 'document': self.document, 'issued_at': self.issued_at,
            'operator': self.operator, 'budget': self.budget, 'item_count': self.item_count,
            'replay': self.replay,
        }
