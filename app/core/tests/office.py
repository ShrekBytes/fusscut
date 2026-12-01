"""The office the tests are written for: a Friday and Saturday weekend, weeks from Sunday, Dhaka time.
None of it is the default, so tests that pass here also prove the office settings are read."""
from core.models import Workspace

TEST_OFFICE = {"time_zone": "Asia/Dhaka", "weekend": "4,5", "week_start": 6}


def set_up_office(**change):
    Workspace.objects.update_or_create(pk=1, defaults={**TEST_OFFICE, **change})
