import json
import logging
import sys

from image2mesh_common.logging import JsonFormatter


def _record(msg: str, **extra: object) -> logging.LogRecord:
    logger = logging.getLogger("t")
    rec = logger.makeRecord("t", logging.INFO, __file__, 1, msg, (), None, extra=extra)
    return rec


def test_formats_single_json_line_with_context() -> None:
    out = JsonFormatter("api").format(_record("hello", context={"request_id": "r1"}))
    data = json.loads(out)
    assert data["msg"] == "hello"
    assert data["service"] == "api"
    assert data["request_id"] == "r1"
    assert data["level"] == "INFO"
    assert "\n" not in out


def test_context_cannot_overwrite_core_fields() -> None:
    data = json.loads(JsonFormatter("api").format(_record("m", context={"service": "evil"})))
    assert data["service"] == "api"


def test_exception_is_logged_for_operators() -> None:
    try:
        raise ValueError("boom")
    except ValueError:
        rec = logging.getLogger("t").makeRecord(
            "t", logging.ERROR, __file__, 1, "failed", (), sys.exc_info()
        )
    data = json.loads(JsonFormatter("api").format(rec))
    assert "ValueError: boom" in data["exc"]
