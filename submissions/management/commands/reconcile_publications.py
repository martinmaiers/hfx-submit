"""Compare local publication state with Zenodo. Dry run unless `--apply` (issue #37)."""

from datetime import timedelta

from django.core.management.base import BaseCommand

from submissions import reconcile


class Command(BaseCommand):
    help = "Report (and with --apply, fix safe) mismatches between submissions and Zenodo."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="fix safe mismatches")
        parser.add_argument(
            "--stale-minutes",
            type=int,
            default=60,
            help="re-enqueue a step with no progress for this long (default 60)",
        )

    def handle(self, *args, apply=False, stale_minutes=60, **options):
        findings = reconcile.reconcile(apply=apply, stale=timedelta(minutes=stale_minutes))
        for f in findings:
            self.stdout.write(str(f))
        mode = "applied" if apply else "dry run"
        self.stdout.write(f"{len(findings)} finding(s) ({mode})")
