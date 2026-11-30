import datetime

from django.contrib.auth.models import User
from django.db import models

from jira_integration.models import JiraTicket


class WorkSchedule(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='work_schedule')
    mon = models.BooleanField(default=True)
    tue = models.BooleanField(default=True)
    wed = models.BooleanField(default=True)
    thu = models.BooleanField(default=True)
    fri = models.BooleanField(default=True)
    sat = models.BooleanField(default=False)
    sun = models.BooleanField(default=False)
    # Real time objects: a string default stays a string on a freshly created row (get_or_create) until reloaded.
    start_time = models.TimeField(default=datetime.time(9, 0))
    end_time = models.TimeField(default=datetime.time(18, 0))
    jira_username = models.CharField(max_length=200, blank=True)
    timezone = models.CharField(max_length=64, default='America/Argentina/Cordoba')
    # ISO country code whose holidays do not count (v6.1.0); empty = no holidays, only the weekly schedule.
    country = models.CharField(max_length=2, blank=True, default='AR')
    # Optional region (e.g. "Córdoba") so regional custom holidays apply only to users of that region.
    region = models.CharField(max_length=100, blank=True, default='')

    def __str__(self):
        return f"{self.user.username} schedule"

    @property
    def working_days(self):
        days = []
        for attr, label in [('mon','Mon'),('tue','Tue'),('wed','Wed'),('thu','Thu'),('fri','Fri'),('sat','Sat'),('sun','Sun')]:
            if getattr(self, attr):
                days.append(label)
        return days


class TimeEntry(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='time_entries')
    jira_ticket = models.ForeignKey(JiraTicket, on_delete=models.CASCADE, related_name='time_entries')
    date = models.DateField()
    minutes = models.PositiveIntegerField()
    activity = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date', '-created_at']

    def __str__(self):
        return f"{self.user.username} — {self.jira_ticket.issue_key} — {self.date}"

    @property
    def hours_display(self):
        h, m = divmod(self.minutes, 60)
        if h and m:
            return f"{h}h {m}m"
        if h:
            return f"{h}h"
        return f"{m}m"


class ReportProject(models.Model):
    tag_name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ['tag_name']

    def __str__(self):
        return self.tag_name


class ReportService(models.Model):
    project = models.ForeignKey(ReportProject, on_delete=models.CASCADE, related_name='services')
    tag_name = models.CharField(max_length=100)

    class Meta:
        ordering = ['tag_name']
        unique_together = [('project', 'tag_name')]

    def __str__(self):
        return f"{self.project.tag_name} / {self.tag_name}"


class ReportEnvironment(models.Model):
    service = models.ForeignKey(ReportService, on_delete=models.CASCADE, related_name='environments')
    tag_name = models.CharField(max_length=100)

    class Meta:
        ordering = ['tag_name']
        unique_together = [('service', 'tag_name')]

    def __str__(self):
        return f"{self.service.tag_name} / {self.tag_name}"


class GeneratedTimeReport(models.Model):
    """A period whose personal report was already handled (v5.22.0), so a deleted note is never recreated."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='generated_time_reports')
    file_id = models.CharField(max_length=64)
    kind = models.CharField(max_length=10)
    period_start = models.DateField()
    period_end = models.DateField()
    empty = models.BooleanField(default=False)   # the period had no activity: no note was created
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('user', 'file_id')]
        ordering = ['-period_end']

    def __str__(self):
        return f"{self.user.username} {self.file_id}"


class Holiday(models.Model):
    """A national holiday of a country (v6.1.0): Argentina from api.argentinadatos.com, other countries from Nager.Date.
    The working-hours calculations treat the dates of the user's country as days off; pages read this table, never
    the API."""

    KIND_INAMOVIBLE = 'inamovible'
    KIND_TRASLADABLE = 'trasladable'
    KIND_PUENTE = 'puente'   # "puente turístico no laborable"

    country = models.CharField(max_length=2, default='AR')
    region = models.CharField(max_length=100, blank=True, default='')   # '' = the whole country
    date = models.DateField()
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=20, blank=True)
    custom = models.BooleanField(default=False)   # added by staff; the API sync never touches these
    fetched_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['country', 'date']
        unique_together = [('country', 'region', 'date')]

    def __str__(self):
        return f"{self.country} {self.date} {self.name}"
