"""uvicorn's access line carries the query string, so tokens are blanked in it."""

import logging

from infrastructure.common.observability import redact_access_logs


def test_a_share_token_never_reaches_the_access_log() -> None:
    redact_access_logs()
    logger = logging.getLogger("uvicorn.access")
    record = logger.makeRecord(
        logger.name,
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "GET", "/api/v1/files/shared?token=s3cret&x=1", "1.1", 200),
        None,
    )

    logger.filter(record)

    assert "s3cret" not in record.getMessage()
    assert "?token=[redacted]&x=1" in record.getMessage()
