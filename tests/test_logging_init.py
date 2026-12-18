import logging

import pytest
from rich.logging import RichHandler

from boilerplater.__main__ import config
from boilerplater.logging_init import configure_logging


@pytest.fixture(autouse=True)
def restore_loggers():
    loggers = [logging.getLogger("boilerplater"), logging.getLogger("jinja2")]
    saved = [(logger, logger.level, list(logger.handlers)) for logger in loggers]
    yield
    for logger, level, handlers in saved:
        logger.setLevel(level)
        logger.handlers = handlers


def test_existing_handlers_are_all_replaced():
    logger = logging.getLogger("boilerplater")
    for _ in range(3):
        logger.addHandler(logging.NullHandler())

    configure_logging()

    assert len(logger.handlers) == 1
    assert isinstance(logger.handlers[0], RichHandler)


def test_repeated_calls_do_not_duplicate_handlers():
    configure_logging()
    configure_logging()
    assert len(logging.getLogger("boilerplater").handlers) == 1


def test_lowercase_log_level_is_accepted():
    config.log_level = "debug"
    configure_logging()

    logger = logging.getLogger("boilerplater")
    assert logger.level == logging.DEBUG
    assert logger.handlers[0].level == logging.DEBUG


def test_file_handler_added_when_log_path_set(tmp_path):
    config.manual_log_path = tmp_path / "boilerplater.log"
    configure_logging()

    logger = logging.getLogger("boilerplater")
    assert len(logger.handlers) == 2
    logger.info("hello from test")
    assert "hello from test" in (tmp_path / "boilerplater.log").read_text()
