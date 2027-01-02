from django.core.management.base import BaseCommand

from ...delivery import deliver_due, prune_deliveries
from ...tasks import PRUNING_TASK, RETRIES_TASK, record_run


class Command(BaseCommand):
    help = (
        "Attempt the webhook deliveries that are due: new deliveries no task "
        "worker sent, and retries of failed attempts. Then remove the "
        "finished deliveries older than WEBHOOK_DELIVERY_RETENTION days. With "
        "Huey installed, its worker does this by itself; otherwise run it "
        "periodically, for example every minute from cron."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="The maximum number of deliveries to attempt.",
        )

    def handle(self, *args, limit=None, **options):
        try:
            attempted = deliver_due(limit=limit)
        except Exception as error:
            record_run(RETRIES_TASK, error)
            raise
        record_run(RETRIES_TASK)

        try:
            pruned = prune_deliveries()
        except Exception as error:
            record_run(PRUNING_TASK, error)
            raise
        record_run(PRUNING_TASK)

        self.stdout.write(
            f"Attempted {attempted} webhook deliveries, "
            f"removed {pruned} old deliveries."
        )
