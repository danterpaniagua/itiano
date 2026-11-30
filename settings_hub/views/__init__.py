"""Settings hub views, split by area (v6.3.0). Everything is re-exported so `views.X` keeps working."""
from timetracking import holidays  # noqa: F401  (tests patch settings_hub.views.holidays.ensure_country)

from .common import *  # noqa: F401,F403
from .tickets import *  # noqa: F401,F403
from .vault_settings import *  # noqa: F401,F403
from .user import *  # noqa: F401,F403
from .app import *  # noqa: F401,F403
from .time_report import *  # noqa: F401,F403
from .jira import *  # noqa: F401,F403
from .notifications import *  # noqa: F401,F403
from .common import StaffRequiredMixin, _DAYS, _region_groups  # noqa: F401
