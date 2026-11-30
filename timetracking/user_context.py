from django.core.exceptions import ObjectDoesNotExist


def jira_account_id_of(user):
    """The user's Jira account id (stripped), or '' when the user has no profile or no id set."""
    try:
        return (user.userprofile.jira_account_id or '').strip()
    except ObjectDoesNotExist:
        return ''
