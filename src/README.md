# Live SL API helpers

[live_data_api.py](live_data_api.py) uses `httpx` to query [SL Transport](https://www.trafiklab.se/api/other-apis/sl/transport/), [SL Deviations](https://www.trafiklab.se/api/other-apis/sl/deviations/) and [SL Journey Planner](https://www.trafiklab.se/api/other-apis/sl/journey-planner-2/). These endpoints require no API key.

| Function | What it supports |
| --- | --- |
| `find_sites(name)` | Finds sites by name, exact matches first. Use the numeric `id` for departures and disruption filters. |
| `get_departures(site_id, *, line=None, direction=None, mode=None)` | Filters departures by public line number, direction or destination name (or SL direction code), and mode. Keeps scheduled and expected times, cancellation states, and site-wide notices. |
| `get_disruptions(*, site_id=None, line=None, mode=None, include_future=False)` | Filters current notices by listed stop area, public line number, or mode. Set `include_future=True` to include future notices. Check the message text for actual work dates, and query by line for notices without listed stops. |
| `find_journey_stops(name)` | Finds planner stops by name. Use the returned `id` strings for routes. |
| `plan_journey(origin_id, destination_id, *, at=None, arrive_by=False, preference="fastest", max_transfers=None, modes=None, trip_count=3, language="sv")` | Finds a route now or at a given date and time. Set `arrive_by=True` for a deadline. Use `fewest_transfers` or `least_walking` as alternatives to `fastest`, and `max_transfers=0` for direct trips. Supports 1–3 results and Swedish or English responses. |

Departure and disruption modes are `BUS`, `METRO`, `TRAM`, `TRAIN`, `SHIP`, `FERRY`, and `TAXI`. For journeys, pass a list of allowed modes. The planner supports the same labels except `TAXI`, with `NATIONAL_TRAIN` and `ACCESSIBLE_BUS` also available. An allowed mode is available to the planner, so a returned route may use only a subset of the list.

```python
from datetime import datetime
from src.live_data_api import get_departures, plan_journey

departures = get_departures(9117, line="17", mode="METRO")
routes = plan_journey(
    "9091001000009117", "9091001000009192",  # Odenplan → Slussen
    at=datetime(2027, 1, 15, 8, 30),
    arrive_by=True,
    max_transfers=0,
    language="en",
)
```

Times without a timezone are interpreted in Stockholm time. Timed searches can return fewer routes if SL's suggested trips miss the requested time. Verify stop names when a lookup has several matches. The helpers return SL JSON and raise `SLAPIError` on HTTP or response errors. Site data is cached for an hour and disruption notices for a minute per running process.
