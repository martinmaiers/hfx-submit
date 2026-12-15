import sys

from django.apps import AppConfig


class SubmissionsConfig(AppConfig):
    name = "submissions"

    def ready(self):
        # `manage.py procrastinate worker` has no start-up hook, so clear crash leftovers here.
        # File work only: no database access while apps load.
        if sys.argv[1:3] == ["procrastinate", "worker"]:
            from . import jobs

            jobs.run_worker_startup()
