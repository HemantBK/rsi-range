"""Test-session rules for this repository: a skipped, xfailed or xpassed test is never a pass. Any of them makes the whole
session fail, with the reason printed, so a missing file or tool cannot quietly turn a check into a pass or a skip."""
import pytest

_NOT_RUN: list[str] = []


def _note(report):
    if report.skipped or getattr(report, "wasxfail", None) is not None:
        _NOT_RUN.append(f"{report.nodeid}: {report.longrepr if report.skipped else 'xfail/xpass: ' + str(report.wasxfail)}")


def pytest_runtest_logreport(report):
    _note(report)


def pytest_collectreport(report):
    _note(report)


def pytest_sessionfinish(session, exitstatus):
    if _NOT_RUN:
        print("\nNOT RUN (counted as a failure):\n  " + "\n  ".join(_NOT_RUN))
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
