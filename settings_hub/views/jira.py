from django.contrib import messages
from django.shortcuts import redirect, render
from django.views import View
from django.contrib.auth.models import User
from core.models import Team
from ..models import get_app_setting, AppSetting, JiraStatusConfig
from bson import ObjectId
from .common import StaffRequiredMixin
from jira_integration import rank


class JiraSettingsView(StaffRequiredMixin, View):
    def _ctx(self):
        notify_usernames = [
            u.strip() for u in get_app_setting('jira_reconcile_notify_users', '').split(',') if u.strip()
        ]
        notify_team_ids = [
            ObjectId(t.strip()) for t in get_app_setting('jira_reconcile_notify_teams', '').split(',') if ObjectId.is_valid(t.strip())
        ]
        return {
            'jira_base_url': get_app_setting('jira_base_url'),
            'jira_reconcile_projects': get_app_setting('jira_reconcile_projects', 'GITIN'),
            'jira_reconcile_notify_users': notify_usernames,
            'jira_reconcile_notify_teams': notify_team_ids,
            'jira_reconcile_lookback_hours': get_app_setting('jira_reconcile_lookback_hours', '24'),
            'jira_reconcile_last_count': get_app_setting('jira_reconcile_last_count', '300'),
            'jira_rank_field': rank.rank_field(),
            'jira_rank_cutover': (rank.cutover_date().isoformat() if rank.cutover_date() else ''),
            'all_users': User.objects.order_by('username'),
            'all_teams': Team.objects.order_by('name'),
            'jira_statuses': JiraStatusConfig.objects.all(),
            'category_choices': JiraStatusConfig.CATEGORY_CHOICES,
        }

    def get(self, request):
        return render(request, 'settings_hub/jira_settings.html', self._ctx())

    def post(self, request):
        if 'rank_settings_form' in request.POST:
            field_id = request.POST.get('jira_rank_field', '').strip()
            cutover = rank.parse_date(request.POST.get('jira_rank_cutover', ''))
            if not rank.valid_field_id(field_id):
                messages.error(request, 'The Rank field id must look like customfield_10019.')
            elif cutover is None:
                messages.error(request, 'Enter the cut-over as a valid date (YYYY-MM-DD).')
            else:
                rank.save_settings(field_id, cutover)
                messages.success(request, 'Rank order settings saved.')
            return redirect('settings-jira')

        if 'jira_reconcile_projects' in request.POST:
            projects = request.POST.get('jira_reconcile_projects', '').strip()
            AppSetting.objects.update_or_create(
                key='jira_reconcile_projects', defaults={'value': projects}
            )
            messages.success(request, 'Reconcile projects saved.')
            return redirect('settings-jira')

        if 'notify_users_form' in request.POST:
            usernames = request.POST.getlist('jira_reconcile_notify_users')
            AppSetting.objects.update_or_create(
                key='jira_reconcile_notify_users', defaults={'value': ','.join(usernames)}
            )
            posted_team_ids = [t for t in request.POST.getlist('jira_reconcile_notify_teams') if ObjectId.is_valid(t)]
            valid_team_ids = set(map(str, Team.objects.filter(
                pk__in=posted_team_ids
            ).values_list('pk', flat=True)))
            team_ids = [t for t in posted_team_ids if t in valid_team_ids]
            AppSetting.objects.update_or_create(
                key='jira_reconcile_notify_teams', defaults={'value': ','.join(team_ids)}
            )
            messages.success(request, 'Reconcile notification recipients saved.')
            return redirect('settings-jira')

        if 'reconcile_defaults_form' in request.POST:
            lookback_raw = request.POST.get('jira_reconcile_lookback_hours', '').strip()
            count_raw = request.POST.get('jira_reconcile_last_count', '').strip()
            if not (lookback_raw.isdigit() and int(lookback_raw) > 0
                     and count_raw.isdigit() and int(count_raw) > 0):
                messages.error(request, 'Lookback hours and last count must both be positive whole numbers.')
                return redirect('settings-jira')
            AppSetting.objects.update_or_create(
                key='jira_reconcile_lookback_hours', defaults={'value': lookback_raw}
            )
            AppSetting.objects.update_or_create(
                key='jira_reconcile_last_count', defaults={'value': count_raw}
            )
            messages.success(request, 'Reconcile defaults saved.')
            return redirect('settings-jira')

        url = request.POST.get('jira_base_url', '').strip().rstrip('/')
        AppSetting.objects.update_or_create(key='jira_base_url', defaults={'value': url})
        messages.success(request, 'Base URL saved.')
        return redirect('settings-jira')


class JiraStatusAddView(StaffRequiredMixin, View):
    def post(self, request):
        name = request.POST.get('status_name', '').strip()
        category = request.POST.get('category', 'other').strip()
        is_terminal = request.POST.get('is_terminal') == 'on'
        valid_cats = {c for c, _ in JiraStatusConfig.CATEGORY_CHOICES}
        if not name:
            messages.error(request, 'Status name is required.')
        elif category not in valid_cats:
            messages.error(request, 'Invalid category.')
        elif JiraStatusConfig.objects.filter(status_name__iexact=name).exists():
            messages.error(request, f'"{name}" is already configured.')
        else:
            JiraStatusConfig.objects.create(status_name=name, category=category, is_terminal=is_terminal)
            messages.success(request, f'"{name}" added.')
        return redirect('settings-jira')


class JiraStatusDeleteView(StaffRequiredMixin, View):
    def post(self, request, pk):
        JiraStatusConfig.objects.filter(pk=pk).delete()
        return redirect('settings-jira')


class JiraStatusToggleTerminalView(StaffRequiredMixin, View):
    def post(self, request, pk):
        status = JiraStatusConfig.objects.filter(pk=pk).first()
        if status:
            status.is_terminal = not status.is_terminal
            status.save(update_fields=['is_terminal'])
        return redirect('settings-jira')
