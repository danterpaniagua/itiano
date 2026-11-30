import datetime as dt
import zoneinfo
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from contacts.models import Contact, ContactChannel
from core.models import UserProfile
from jira_integration.models import JiraEvent
from timetracking import holidays
from timetracking.countries import CODES as COUNTRY_CODES, COUNTRIES, canonical_region
from timetracking.models import WorkSchedule
from .common import _DAYS, _region_groups


def _jira_accounts():
    seen = {}
    # MongoDB: fetch only the assignee sub-document (payloads are large) and skip the database sort (in-memory sorts
    # are capped at 32 MB). Insertion order is received order, so walking it backwards keeps "latest name wins".
    assignees = list(JiraEvent.objects.order_by().values_list('payload__issue__fields__assignee', flat=True))
    for assignee in reversed(assignees):
        assignee = assignee or {}
        aid = assignee.get('accountId', '')
        name = assignee.get('displayName', '')
        if aid and aid not in seen:
            seen[aid] = name
    return [{'accountId': k, 'displayName': v} for k, v in seen.items()]


class UserSettingsView(LoginRequiredMixin, View):
    def _get_schedule(self, user):
        schedule, _ = WorkSchedule.objects.get_or_create(user=user)
        return schedule

    def _get_profile(self, user):
        profile, _ = UserProfile.objects.get_or_create(user=user)
        return profile

    def _ctx(self, request, schedule, editing_channel=None):
        active_days = {attr for attr, _ in _DAYS if getattr(schedule, attr)}
        contact = getattr(request.user, 'contact', None)
        channels = list(contact.channels.all()) if contact else []
        profile = self._get_profile(request.user)
        return {
            'schedule': schedule,
            'countries': COUNTRIES,
            'region_groups': _region_groups(),
            'days': _DAYS,
            'active_days': active_days,
            'contact': contact,
            'channels': channels,
            'channel_types': ContactChannel.TYPES,
            'editing_channel': editing_channel,
            'user_obj': request.user,
            'profile': profile,
            'avatar_url': profile.avatar_url(),
            'jira_accounts': _jira_accounts(),
        }

    def get(self, request):
        schedule = self._get_schedule(request.user)
        return render(request, 'settings_hub/user_settings.html', self._ctx(request, schedule))

    def post(self, request):
        schedule = self._get_schedule(request.user)
        profile = self._get_profile(request.user)

        if 'remove_avatar' in request.POST:
            if profile.avatar:
                profile.avatar.delete(save=True)
            messages.success(request, 'Avatar removed.')
            return redirect('settings-user')

        if 'avatar' in request.FILES:
            if profile.avatar:
                profile.avatar.delete(save=False)
            profile.avatar = request.FILES['avatar']
            profile.save(update_fields=['avatar'])
            messages.success(request, 'Avatar updated.')
            return redirect('settings-user')

        section = request.POST.get('section', '')

        if section == 'profile':
            user = request.user
            user.first_name = request.POST.get('first_name', '').strip()
            user.last_name = request.POST.get('last_name', '').strip()
            user.save(update_fields=['first_name', 'last_name'])
            messages.success(request, 'Profile saved.')
            return redirect('settings-user')

        if section == 'schedule':
            for attr, _ in _DAYS:
                setattr(schedule, attr, attr in request.POST)
            tz = request.POST.get('timezone', 'UTC').strip() or 'UTC'
            try:
                zoneinfo.ZoneInfo(tz)
                schedule.timezone = tz
            except (zoneinfo.ZoneInfoNotFoundError, KeyError):
                messages.error(request, f'Invalid timezone: {tz}')
                return render(request, 'settings_hub/user_settings.html', self._ctx(request, schedule))
            start = request.POST.get('start_time', '').strip()
            end = request.POST.get('end_time', '').strip()
            try:
                schedule.start_time = dt.time.fromisoformat(start)
            except ValueError:
                messages.error(request, 'Start time is invalid.')
                return render(request, 'settings_hub/user_settings.html', self._ctx(request, schedule))
            try:
                schedule.end_time = dt.time.fromisoformat(end)
            except ValueError:
                messages.error(request, 'End time is invalid.')
                return render(request, 'settings_hub/user_settings.html', self._ctx(request, schedule))
            if schedule.start_time >= schedule.end_time:
                messages.error(request, 'End time must be after start time.')
                return render(request, 'settings_hub/user_settings.html', self._ctx(request, schedule))
            country = request.POST.get('country', '').strip().upper()
            if country and country not in COUNTRY_CODES:
                messages.error(request, 'Choose a country from the list.')
                return render(request, 'settings_hub/user_settings.html', self._ctx(request, schedule))
            schedule.country = country
            region = canonical_region(country, request.POST.get('region', ''))
            if region is None:
                messages.error(request, 'Choose a region from the list (it must belong to the selected country).')
                return render(request, 'settings_hub/user_settings.html', self._ctx(request, schedule))
            schedule.region = region
            schedule.save()
            holidays.ensure_country(country)
            messages.success(request, 'Schedule saved.')
            return redirect('settings-user')

        if section == 'jira':
            profile.jira_account_id = request.POST.get('jira_account_id', '').strip()
            profile.save(update_fields=['jira_account_id'])
            messages.success(request, 'Jira account saved.')
            return redirect('settings-user')

        messages.error(request, 'Invalid request.')
        return redirect('settings-user')


class UserChannelCreateView(LoginRequiredMixin, View):
    def post(self, request):
        contact = getattr(request.user, 'contact', None)
        if not contact:
            contact = Contact.objects.create(
                user=request.user,
                first_name=request.user.first_name or request.user.username,
                last_name=request.user.last_name or '',
            )
        ch_type = request.POST.get('type', '').strip()
        label = request.POST.get('label', '').strip()
        value = request.POST.get('value', '').strip()
        valid_types = {t for t, _ in ContactChannel.TYPES}
        if ch_type not in valid_types:
            messages.error(request, 'Invalid channel type.')
            return redirect('settings-user')
        ContactChannel.objects.create(contact=contact, type=ch_type, label=label, value=value)
        messages.success(request, 'Channel added.')
        return redirect('settings-user')


class UserChannelEditView(LoginRequiredMixin, View):
    def _get_channel(self, request, pk):
        contact = getattr(request.user, 'contact', None)
        if not contact:
            raise PermissionDenied
        return get_object_or_404(ContactChannel, pk=pk, contact=contact)

    def get(self, request, pk):
        channel = self._get_channel(request, pk)
        return render(request, 'settings_hub/user_channel_form.html', {
            'channel': channel,
            'channel_types': ContactChannel.TYPES,
        })

    def post(self, request, pk):
        channel = self._get_channel(request, pk)
        ch_type = request.POST.get('type', '').strip()
        label = request.POST.get('label', '').strip()
        value = request.POST.get('value', '').strip()
        valid_types = {t for t, _ in ContactChannel.TYPES}
        if ch_type not in valid_types:
            messages.error(request, 'Invalid channel type.')
            return redirect('settings-user')
        channel.type = ch_type
        channel.label = label
        channel.value = value
        channel.save(update_fields=['type', 'label', 'value'])
        messages.success(request, 'Channel updated.')
        return redirect('settings-user')


class UserChannelDeleteView(LoginRequiredMixin, View):
    def post(self, request, pk):
        contact = getattr(request.user, 'contact', None)
        if not contact:
            raise PermissionDenied
        channel = get_object_or_404(ContactChannel, pk=pk, contact=contact)
        channel.delete()
        messages.success(request, 'Channel removed.')
        return redirect('settings-user')
