# Module 16 – Monitoring Dashboard
Version 0.16.0. Additive module; overlay in numeric order for testing/deployment. Previous module folders remain unchanged.

This is an offline HTML dashboard renderer, not a live web server. It consumes Module 15 daily Report, optional Module 12 health snapshots and Module 13 alert transition events. It does not connect to SQL, send emails, run scripts or write files. No additional dependencies. Caller controls authorized data collection and storage of sensitive reports.

```python
from monitoring_service.dashboard import render_dashboard
# report is a daily Report obtained from authorized Module 15 read_daily
page = render_dashboard(report, instance_id=1, collector='COL-03')
# Caller may save page as UTF-8 in an approved restricted local folder.
```

Instance and collector filters apply at generation time; health and alert events are explicitly unfiltered. Stale/non-success metric values are masked. Coverage counts are not server health, and alert transitions are not an active-alert inventory. Truncated reports are explicitly marked. Limits: 1000 overview rows, 20000 metric rows, 1000 alert events. No external assets. HTML escaping and restrictive content security policy. No direct script execution. Do not upload generated reports to public GitHub.

Pending: live refresh, authenticated multi-user dashboard, historical charts, persistent alert inventory, log/report browsing, Windows deployment, and Module 21 script library. Module 17 repository maintenance is next. No SQL changes. Actual SQL, browser deployment and Windows Python 3.12 testing remain pending. Module 08/09/10/15 partial work and six collector restrictions remain unchanged.
