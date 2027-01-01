"""Three modules repeat a scheduler cron slot as a constant. Moving a job without the constant would make
a message wait for a send that has already happened, so the two must be equal."""
import ast
from datetime import datetime, time, timedelta
from pathlib import Path

import agents.market_intelligence.close_digest as close_digest
import agents.market_intelligence.ep_detector as ep_detector
import agents.market_intelligence.evening_lines as evening_lines
import agents.market_intelligence.scheduler as sched


def _registered_time(job_id: str) -> time:
    """The (hour, minute) of the one `add_job(..., CronTrigger(...), id=<job_id>)` in scheduler.py."""
    found = []
    for node in ast.walk(ast.parse(Path(sched.__file__).read_text())):
        if not (isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "add_job"):
            continue
        ident = next((k.value for k in node.keywords if k.arg == "id"), None)
        value = (ident.value if isinstance(ident, ast.Constant)
                 else getattr(sched, ident.id, None) if isinstance(ident, ast.Name) else None)
        if value != job_id:
            continue
        cron = {k.arg: ast.literal_eval(k.value) for k in node.args[1].keywords if k.arg in ("hour", "minute")}
        found.append(time(cron["hour"], cron["minute"]))
    assert len(found) == 1, (job_id, found)
    return found[0]


def test_close_message_slot():
    assert _registered_time("close_digest") == close_digest.SEND_AT


def test_evening_brief_slot():
    assert _registered_time(sched.JOB_EVENING_BRIEFING) == evening_lines.BRIEF_AT


def test_downgrade_digest_slot(monkeypatch):
    slot = datetime.combine(datetime(2027, 1, 5), _registered_time(sched.JOB_CATALYST_DOWNGRADE_DIGEST))
    for moment, past in ((slot - timedelta(minutes=1), False), (slot, True)):
        class _Clock(datetime):
            @classmethod
            def now(cls, tz=None, _at=moment):
                return _at.replace(tzinfo=tz)

        monkeypatch.setattr(ep_detector, "datetime", _Clock)
        assert ep_detector._past_downgrade_digest() is past, moment
