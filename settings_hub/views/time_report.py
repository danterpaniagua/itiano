import datetime as dt
from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views import View
from itsm.models import Tag
from timetracking import auto_reports, holidays, tag_report
from timetracking.map_views import format_map_date
from timetracking.countries import CODES as COUNTRY_CODES, COUNTRIES, canonical_region, country_name
from timetracking.models import Holiday, ReportEnvironment, ReportProject, ReportService, WorkSchedule
from ..models import get_app_setting, AppSetting
from .common import StaffRequiredMixin, _region_groups


class TimeReportSettingsView(StaffRequiredMixin, View):
    def _save_auto_reports(self, request):
        current = auto_reports.load_settings()
        weekly, monthly, other = 'weekly' in request.POST, 'monthly' in request.POST, 'other' in request.POST
        days, anchor = current['other_days'], current['other_anchor']
        days_text = request.POST.get('other_days', '').strip()
        anchor_text = request.POST.get('other_anchor', '').strip()
        if other:
            try:
                days = int(days_text)
                if not auto_reports.MIN_OTHER_DAYS <= days <= auto_reports.MAX_OTHER_DAYS:
                    raise ValueError
            except ValueError:
                messages.error(request, f'"Other" needs a whole number of days from {auto_reports.MIN_OTHER_DAYS} to {auto_reports.MAX_OTHER_DAYS}.')
                return
            anchor = auto_reports.parse_anchor(anchor_text) if anchor_text else (anchor or timezone.localdate())
            if anchor is None:
                messages.error(request, 'Enter the start date as dd/mmm/yyyy (for example 03/Nov/2026).')
                return
        for name, value in (('weekly', weekly), ('monthly', monthly), ('other', other)):
            AppSetting.objects.update_or_create(key=auto_reports.KEYS[name], defaults={'value': '1' if value else '0'})
        AppSetting.objects.update_or_create(key=auto_reports.KEYS['other_days'], defaults={'value': str(days)})
        AppSetting.objects.update_or_create(
            key=auto_reports.KEYS['other_anchor'], defaults={'value': anchor.isoformat() if anchor else ''},
        )
        messages.success(request, 'Auto report creation saved.')

    def _ctx(self):
        all_tags = list(Tag.objects.order_by('name'))
        projects = list(ReportProject.objects.all())
        existing_proj_names = {p.tag_name for p in projects}
        for proj in projects:
            svc_names = {s.tag_name for s in proj.services.all()}
            proj.available_svc_tags = [t for t in all_tags if t.name not in svc_names]
            for svc in proj.services.all():
                env_names = {e.tag_name for e in svc.environments.all()}
                svc.available_env_tags = [t for t in all_tags if t.name not in env_names]
        return {
            'projects': projects,
            'project_available_tags': [t for t in all_tags if t.name not in existing_proj_names],
            'stuck_threshold_hours': get_app_setting('stuck_threshold_hours', '16'),
            'trend_min_baseline_seconds': get_app_setting('trend_min_baseline_seconds', '300'),
            'time_report_default_tags': ', '.join(tag_report.default_tags()),
            **self._auto_ctx(),
        }

    def _auto_ctx(self):
        auto = auto_reports.load_settings()
        last_run = None
        try:
            last_run = dt.datetime.fromisoformat(get_app_setting(auto_reports.LAST_RUN_KEY, ''))
        except ValueError:
            pass
        return {
            'auto': auto,
            'auto_anchor_text': format_map_date(auto['other_anchor']) if auto['other_anchor'] else '',
            'auto_last_run': last_run,
        }

    def get(self, request):
        return render(request, 'settings_hub/time_report_settings.html', self._ctx())

    def post(self, request):
        action = request.POST.get('action')

        if action == 'set_stuck_threshold':
            value = request.POST.get('stuck_threshold_hours', '').strip()
            try:
                hours = float(value)
                if hours <= 0:
                    raise ValueError
            except ValueError:
                messages.error(request, 'Stuck threshold must be a positive number of hours.')
            else:
                AppSetting.objects.update_or_create(
                    key='stuck_threshold_hours', defaults={'value': str(hours)}
                )
                messages.success(request, 'Stuck threshold saved.')

        elif action == 'set_default_tags':
            tags = tag_report.parse_tags(request.POST.get('time_report_default_tags', ''))
            if not tags:
                messages.error(request, 'Enter at least one tag for the Time Report default.')
            else:
                AppSetting.objects.update_or_create(
                    key='time_report_default_tags', defaults={'value': ', '.join(tags)}
                )
                messages.success(request, 'Default tags for the Time Report saved.')

        elif action == 'set_auto_reports':
            self._save_auto_reports(request)

        elif action == 'set_trend_min_baseline':
            value = request.POST.get('trend_min_baseline_seconds', '').strip()
            try:
                seconds = int(value)
                if seconds < 0:
                    raise ValueError
            except ValueError:
                messages.error(request, 'Trend minimum baseline must be a non-negative number of seconds.')
            else:
                AppSetting.objects.update_or_create(
                    key='trend_min_baseline_seconds', defaults={'value': str(seconds)}
                )
                messages.success(request, 'Trend minimum baseline saved.')

        elif action == 'add_project':
            for name in request.POST.getlist('tag_name'):
                name = name.strip()
                if name:
                    ReportProject.objects.get_or_create(tag_name=name)

        elif action == 'remove_project':
            ReportProject.objects.filter(pk=request.POST.get('project_id')).delete()

        elif action == 'add_service':
            try:
                proj = ReportProject.objects.get(pk=request.POST.get('project_id'))
                for name in request.POST.getlist('tag_name'):
                    name = name.strip()
                    if name:
                        ReportService.objects.get_or_create(project=proj, tag_name=name)
            except ReportProject.DoesNotExist:
                pass

        elif action == 'remove_service':
            ReportService.objects.filter(pk=request.POST.get('service_id')).delete()

        elif action == 'add_env':
            try:
                svc = ReportService.objects.get(pk=request.POST.get('service_id'))
                for name in request.POST.getlist('tag_name'):
                    name = name.strip()
                    if name:
                        ReportEnvironment.objects.get_or_create(service=svc, tag_name=name)
            except ReportService.DoesNotExist:
                pass

        elif action == 'remove_env':
            ReportEnvironment.objects.filter(pk=request.POST.get('env_id')).delete()

        return redirect('settings-time-report')


class HolidaysSettingsView(StaffRequiredMixin, View):
    """Holidays per country (v6.1.0): which dates never count as working time for users of that country."""

    def get(self, request):
        stored = {}
        custom = []
        for holiday in Holiday.objects.all():
            if holiday.custom:
                custom.append(holiday)
                continue
            stored.setdefault(holiday.country, {}).setdefault(holiday.date.year, []).append(holiday)
        years = sorted(set(holidays.default_years()) | {y for per_year in stored.values() for y in per_year})
        users_per_country = {}
        for country in WorkSchedule.objects.order_by().values_list('country', flat=True):
            users_per_country[country] = users_per_country.get(country, 0) + 1
        sections = []
        for code in holidays.active_countries():
            per_year = stored.get(code, {})
            sections.append({
                'code': code,
                'name': country_name(code),
                'users': users_per_country.get(code, 0),
                'has_data': bool(per_year),
                'groups': [{'year': y, 'items': per_year.get(y, [])} for y in years],
            })
        custom.sort(key=lambda h: (h.date, h.country, h.region), reverse=True)
        return render(request, 'settings_hub/holidays_settings.html', {
            'sections': sections,
            'custom_holidays': custom,
            'countries': COUNTRIES,
            'region_groups': _region_groups(),
            'holidays_last_sync': holidays.last_sync(),
            'users_without_country': users_per_country.get('', 0),
        })

    def _add_custom(self, request):
        country = request.POST.get('country', '').strip().upper()
        name = request.POST.get('name', '').strip()
        try:
            day = dt.date.fromisoformat(request.POST.get('date', '').strip())
        except ValueError:
            messages.error(request, 'Enter a valid date.')
            return
        region = canonical_region(country, request.POST.get('region', ''))
        if country not in COUNTRY_CODES:
            messages.error(request, 'Choose a country from the list.')
        elif region is None:
            messages.error(request, 'Choose a region from the list (it must belong to the country).')
        elif not name or len(name) > 200:
            messages.error(request, 'The name is required (up to 200 characters).')
        elif Holiday.objects.filter(country=country, region=region, date=day).exists():
            messages.error(request, 'There is already a holiday for that country, region and date.')
        else:
            Holiday.objects.create(country=country, region=region, date=day, name=name, kind='custom', custom=True)
            messages.success(request, f'Added "{name}" ({country_name(country)}{" · " + region if region else ""}, {day:%d/%m/%Y}).')

    def post(self, request):
        action = request.POST.get('action')
        if action == 'add_custom':
            self._add_custom(request)
        elif action == 'delete_custom':
            deleted, _ = Holiday.objects.filter(pk=request.POST.get('holiday_id'), custom=True).delete()
            if deleted:
                messages.success(request, 'Custom holiday deleted.')
        if action == 'sync_holidays':
            report = holidays.sync_all()
            failed = [f'{c} {y}' for c, years in report.items() for y, stats in years.items() if stats['error']]
            changed = sum(s['created'] + s['updated'] + s['removed'] for years in report.values() for s in years.values())
            if failed:
                messages.error(request, f'Could not fetch: {", ".join(failed)}; the stored holidays were kept.')
            if len(failed) < sum(len(years) for years in report.values()):
                messages.success(request, f'Holidays synced ({changed} change{"s" if changed != 1 else ""}).')
        return redirect('settings-holidays')
