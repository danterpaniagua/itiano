"""Sync the holidays of every country in use (v6.1.0). Idempotent; run it from host cron, monthly is enough:

    0 4 1 * * root cd /path/to/itiano && docker compose exec -T app python manage.py sync_holidays >> logs/sync_holidays.log 2>&1
"""
from django.core.management.base import BaseCommand, CommandError

from timetracking import holidays
from timetracking.countries import country_name


class Command(BaseCommand):
    help = ('Fetch the holidays (Argentina: api.argentinadatos.com, other countries: Nager.Date) of Argentina and of every '
            'country selected by a user, and store them (used by the working-hours rules).')

    def add_arguments(self, parser):
        parser.add_argument('--years', nargs='+', type=int, help='Years to sync (default: first Jira event year .. next year).')
        parser.add_argument('--countries', nargs='+', help='ISO codes to sync (default: AR plus the countries users selected).')
        parser.add_argument('--dry-run', action='store_true', help='Report what would change without writing.')

    def handle(self, *args, **opts):
        countries = [c.upper() for c in opts['countries']] if opts['countries'] else None
        report = holidays.sync_all(years=opts['years'], countries=countries, dry_run=opts['dry_run'])
        failed = []
        for country, years in report.items():
            for year, stats in years.items():
                label = f'{country} ({country_name(country)}) {year}'
                if stats['error']:
                    failed.append(f'{country} {year}')
                    self.stderr.write(f'{label}: ERROR {stats["error"]}')
                else:
                    self.stdout.write(
                        f'{label}: created {stats["created"]}, updated {stats["updated"]}, removed {stats["removed"]}, '
                        f'unchanged {stats["unchanged"]}'
                    )
        if opts['dry_run']:
            self.stdout.write(self.style.WARNING('Dry run: nothing written.'))
        if failed:
            raise CommandError(f'Failed (stored data kept): {failed}')
