import pytest
from dataclasses import replace

from berthclock.workflow import DisputeDocketDesk


@pytest.fixture(scope='session')
def dispute_docket_desk():
    return DisputeDocketDesk()


@pytest.fixture
def visible(dispute_docket_desk):
    return next(iter(dispute_docket_desk.active_reefer_tickets.values()))


@pytest.fixture
def dispute_docket_eligible(dispute_docket_desk):
    return next(dispute_docket_desk.active_reefer_tickets[item['key']] for item in dispute_docket_desk.dispute_docket()['rows'] if item['status'] == 'scheduled')
