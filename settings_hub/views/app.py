from django.shortcuts import render
from django.views import View
from .common import StaffRequiredMixin


class AppSettingsHubView(StaffRequiredMixin, View):
    def get(self, request):
        return render(request, 'settings_hub/app_hub.html')
