"""Logging setup: one folder per day, with info.log and error.log inside."""
import logging
from datetime import date

import config


def get_logger():
    """Return the shared logger, creating the log files on first use."""
    log = logging.getLogger("pulseops")
    # already configured earlier in this process, just reuse it
    if log.handlers:
        return log
    log.setLevel(logging.INFO)

    # logs/2025-01-31/info.log and logs/2025-01-31/error.log
    day_dir = config.LOG_DIR / date.today().isoformat()
    day_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")

    # info.log gets everything from INFO upwards
    info_file = logging.FileHandler(day_dir / "info.log", encoding="utf-8")
    info_file.setLevel(logging.INFO)
    info_file.setFormatter(fmt)

    # error.log only gets errors, so problems are easy to find
    error_file = logging.FileHandler(day_dir / "error.log", encoding="utf-8")
    error_file.setLevel(logging.ERROR)
    error_file.setFormatter(fmt)

    log.addHandler(info_file)
    log.addHandler(error_file)
    return log
