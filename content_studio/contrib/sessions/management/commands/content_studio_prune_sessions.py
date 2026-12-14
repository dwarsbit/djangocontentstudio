from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Delete sessions that ended or expired more than 30 days ago."

    def handle(self, *args, **options):
        from content_studio.contrib.sessions.tracking import prune

        deleted = prune()
        self.stdout.write(f"Deleted {deleted} old sessions.")
