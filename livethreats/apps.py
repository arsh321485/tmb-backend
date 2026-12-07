import logging
import os
import threading
import time

from django.apps import AppConfig

logger = logging.getLogger(__name__)

CHECK_INTERVAL_SECONDS = 60


class LivethreatsConfig(AppConfig):
    name = "livethreats"

    def ready(self):
        # Same pattern as exercises/apps.py's drill-escalation thread --
        # no Celery/cron in this project, so a daemon thread inside the
        # same process polls each source on its own schedule.
        #
        # RUN_MAIN guard: Django's autoreloader spawns a watcher process
        # that also imports every app -- without this the thread would
        # start twice (once in the watcher, once in the real server).
        if os.environ.get("RUN_MAIN") != "true":
            return

        def _loop():
            from .collector import refresh_due_sources
            from .geo import refresh_geo_db_if_stale

            while True:
                try:
                    refreshed = refresh_due_sources()
                    if refreshed:
                        logger.info("Refreshed live threat source(s): %s", ", ".join(refreshed))
                except Exception:
                    logger.exception("Live threats collector tick failed")

                try:
                    refresh_geo_db_if_stale()
                except Exception:
                    logger.exception("Geo DB refresh check failed")

                time.sleep(CHECK_INTERVAL_SECONDS)

        threading.Thread(target=_loop, daemon=True, name="live-threats-collector").start()
