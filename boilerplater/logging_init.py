import logging
import logging.config
import logging.handlers
import warnings

import rich.logging

from boilerplater.config import BoilerplaterConfig, base_module


def configure_file_handler(loggers: list[logging.Logger]):
    config = BoilerplaterConfig()
    handler_init_kwargs = {
        "filename": config.log_path.as_posix(),
        "maxBytes": 1024 * 512,
        "backupCount": 3,
    }
    handler = logging.handlers.RotatingFileHandler(**handler_init_kwargs)
    handler.setLevel(config.log_level.upper())
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-8s %(name)-30s %(message)s")
    )
    for logger in loggers:
        logger.addHandler(handler)


def configure_rich_handler(loggers: list[logging.Logger]):
    config = BoilerplaterConfig()
    handler_init_kwargs = {
        "level": config.log_level.upper(),
        "markup": True,
        "highlighter": None,
        "locals_max_length": 140,
    }
    handler = rich.logging.RichHandler(**handler_init_kwargs)
    handler.setFormatter(
        logging.Formatter("[#984624]%(name)-30s[/#984624] %(message)s")
    )
    for logger in loggers:
        logger.addHandler(handler)


def configure_logging():
    config = BoilerplaterConfig()
    logger_names = [base_module, "jinja2"]
    loggers = [logging.getLogger(name) for name in logger_names]

    if config.log_ignore_warnings:
        for name in logger_names:
            warnings.filterwarnings(action="ignore", module=name)

    # Remove existing handlers so messages are not repeated
    for logger in loggers:
        logger.setLevel(config.log_level.upper())
        for handler in list(logger.handlers):
            logger.removeHandler(handler)

    if config.log_path:
        configure_file_handler(loggers)

    configure_rich_handler(loggers)
