"""Read live stops, departures, disruptions and routes from SL."""

from copy import deepcopy
from datetime import datetime, timezone
from threading import Lock
from time import monotonic
from zoneinfo import ZoneInfo

import httpx


TRANSPORT_URL = "https://transport.integration.sl.se/v1"
DEVIATIONS_URL = "https://deviations.integration.sl.se/v1"
PLANNER_URL = "https://journeyplanner.integration.sl.se/v2"
STOCKHOLM = ZoneInfo("Europe/Stockholm")

TRANSPORT_MODES = {"BUS", "METRO", "TRAM", "TRAIN", "SHIP", "FERRY", "TAXI"}
ROUTE_PREFERENCES = {
    "fastest": "leasttime",
    "fewest_transfers": "leastinterchange",
    "least_walking": "leastwalking",
}
PLANNER_MODES = {
    "TRAIN": (0,),
    "METRO": (2,),
    "TRAM": (4,),
    "BUS": (5, 10),
    "SHIP": (9,),
    "FERRY": (9,),
    "NATIONAL_TRAIN": (14,),
    "ACCESSIBLE_BUS": (19,),
}

_list_cache = {}
_cache_lock = Lock()


class SLAPIError(RuntimeError):
    """SL could not return a usable response."""


def _get_json(url, params=None):
    try:
        response = httpx.get(url, params=params, timeout=10.0)
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        raise SLAPIError(f"SL returned HTTP {error.response.status_code} for {url}") from error
    except httpx.RequestError as error:
        raise SLAPIError(f"Could not reach SL at {url}: {error}") from error

    try:
        return response.json()
    except ValueError as error:
        raise SLAPIError(f"SL returned invalid JSON for {url}") from error


def _get_cached_list(url, seconds, *, params=None):
    # Keep one shared response per endpoint while this process is running.
    cache_key = (url, tuple(sorted((params or {}).items())))
    with _cache_lock:
        cached = _list_cache.get(cache_key)
        if cached is not None:
            expires_at, items = cached
            if monotonic() < expires_at:
                return deepcopy(items)

        items = _get_json(url, params=params)
        if not isinstance(items, list):
            raise SLAPIError(f"Expected a list from SL at {url}")
        _list_cache[cache_key] = (monotonic() + seconds, items)
        return deepcopy(items)


def _stop_query(query):
    query = query.strip()
    if not query:
        raise ValueError("Enter a stop name.")
    return query


def _normalize_mode(mode):
    if mode is None:
        return None
    mode = mode.strip().upper()
    if mode not in TRANSPORT_MODES:
        raise ValueError(f"Unknown SL transport mode: {mode!r}")
    return mode


def _sites():
    return _get_cached_list(f"{TRANSPORT_URL}/sites", seconds=3600, params={"expand": True})


def find_sites(query: str) -> list[dict]:
    """Find Transport sites by name. Use their short numeric id for departures."""
    search = _stop_query(query).casefold()
    sites = _sites()
    matches = [site for site in sites if search in site["name"].casefold()]
    # Put exact matches before partial ones, but let the caller choose.
    matches.sort(key=lambda site: site["name"].casefold() != search)
    return matches


def get_departures(
    site_id: int, *, line: str | int | None = None,
    direction: str | int | None = None, mode: str | None = None,
) -> dict:
    """Filter by public line number, direction/destination name or code, and mode.

    Keep SL's original scheduled, expected and state fields, including cancellations.
    Stop deviations are returned for the entire site.
    """
    if isinstance(site_id, bool) or not isinstance(site_id, int) or site_id <= 0:
        raise ValueError("Departure queries need a positive numeric site ID from find_sites().")

    mode = _normalize_mode(mode)
    line = str(line).strip().casefold() if line is not None else None
    direction = str(direction).strip().casefold() if direction is not None else None
    data = _get_json(f"{TRANSPORT_URL}/sites/{site_id}/departures")
    if not isinstance(data, dict) or not isinstance(data.get("departures"), list):
        raise SLAPIError("SL Transport returned no departure list.")

    matches = []
    for departure in data["departures"]:
        departure_line = departure.get("line") or {}
        if line is not None and str(departure_line.get("designation", "")).casefold() != line:
            continue
        if mode is not None and departure_line.get("transport_mode") != mode:
            continue
        if direction is not None:
            direction_values = (
                departure.get("direction"), departure.get("destination"),
                departure.get("direction_code"),
            )
            if not any(
                value is not None and str(value).strip().casefold() == direction
                for value in direction_values
            ):
                continue
        matches.append(departure)
    return {**data, "departures": matches}


def get_disruptions(
    *, site_id: int | None = None, line: str | int | None = None,
    mode: str | None = None, include_future: bool = False,
) -> list[dict]:
    """Filter notices by listed stop area, public line number, or transport mode.

    Include future notices with include_future. The publish interval describes
    the notice, while the actual dates of planned work may be in its text.
    """
    mode = _normalize_mode(mode)
    line = str(line).strip().casefold() if line is not None else None
    stop_area_ids = None
    if site_id is not None:
        site = next((site for site in _sites() if site["id"] == site_id), None)
        if site is None:
            raise ValueError(f"Unknown Transport site ID: {site_id}")
        stop_area_ids = set(site.get("stop_areas") or [])

    # Fetch one network-wide feed so different filters share the one-minute cache.
    notices = _get_cached_list(f"{DEVIATIONS_URL}/messages", seconds=60, params={"future": True})
    now = datetime.now(STOCKHOLM)
    matches = []
    for notice in notices:
        publish = notice.get("publish") or {}
        start = publish.get("from")
        end = publish.get("upto")
        if end and datetime.fromisoformat(end) <= now:
            continue
        if not include_future and start and datetime.fromisoformat(start) > now:
            continue

        scope = notice.get("scope") or {}
        if stop_area_ids is not None and not any(
            area["id"] in stop_area_ids for area in scope.get("stop_areas", [])
        ):
            continue
        if line is not None or mode is not None:
            if not any(
                (line is None or str(item.get("designation", "")).casefold() == line)
                and (mode is None or item.get("transport_mode") == mode)
                for item in scope.get("lines", [])
            ):
                continue
        matches.append(notice)
    return matches


def find_journey_stops(query: str) -> list[dict]:
    """Find stops by name. Use their planner id strings when planning a journey."""
    data = _get_json(
        f"{PLANNER_URL}/stop-finder",
        params={"name_sf": _stop_query(query), "any_obj_filter_sf": 2, "type_sf": "any"},
    )
    if not isinstance(data, dict) or not isinstance(data.get("locations", []), list):
        raise SLAPIError("SL Journey Planner returned an invalid stop lookup response.")
    return data.get("locations", [])


def _journeys_at_requested_time(journeys, requested_time, arrive_by):
    """Keep routes whose reported times satisfy the requested bound."""
    field = "arrivalTime" if arrive_by else "departureTime"
    requested_time = requested_time.astimezone(timezone.utc)
    matches = []
    for journey in journeys:
        legs = journey.get("legs") or []
        if not legs:
            continue
        stop = legs[-1]["destination"] if arrive_by else legs[0]["origin"]
        timestamp = stop.get(f"{field}Estimated") or stop.get(f"{field}Planned")
        if not timestamp:
            continue
        actual_time = datetime.fromisoformat(timestamp)
        if actual_time.tzinfo is None:
            actual_time = actual_time.replace(tzinfo=STOCKHOLM)
        actual_time = actual_time.astimezone(timezone.utc)
        if arrive_by and actual_time > requested_time:
            continue
        if not arrive_by and actual_time < requested_time:
            continue
        matches.append(journey)
    return matches


def plan_journey(
    origin_id: str,
    destination_id: str,
    *,
    trip_count: int = 3,
    language: str = "sv",
    at: datetime | None = None,
    arrive_by: bool = False,
    preference: str = "fastest",
    max_transfers: int | None = None,
    modes: tuple[str, ...] | list[str] | None = None,
) -> dict:
    """Plan using stop IDs from find_journey_stops().

    A naive 'at' time is local Stockholm time. An aware time is converted to
    Stockholm time. 'modes' allows the selected modes without requiring each one.
    Timed queries can return fewer routes if the reported times miss the bound.
    """
    origin_id = _stop_query(origin_id)
    destination_id = _stop_query(destination_id)
    if origin_id == destination_id:
        raise ValueError("Choose different origin and destination stops.")
    if trip_count not in (1, 2, 3):
        raise ValueError("Choose between 1 and 3 journeys.")
    if language not in {"sv", "en"}:
        raise ValueError("Choose 'sv' or 'en' for the journey response.")
    if arrive_by and at is None:
        raise ValueError("Provide a date and time for an arrive-by search.")
    if preference not in ROUTE_PREFERENCES:
        raise ValueError(f"Choose a route preference from {', '.join(ROUTE_PREFERENCES)}.")
    if max_transfers is not None and (
        type(max_transfers) is not int or not 0 <= max_transfers <= 9
    ):
        raise ValueError("Choose between 0 and 9 maximum transfers.")

    params = {
        "type_origin": "any",
        "name_origin": origin_id,
        "type_destination": "any",
        "name_destination": destination_id,
        "calc_number_of_trips": 3 if at is not None else trip_count,
        "language": language,
        "route_type": ROUTE_PREFERENCES[preference],
    }
    if at is not None:
        local_time = at.replace(tzinfo=STOCKHOLM) if at.tzinfo is None else at.astimezone(STOCKHOLM)
        params["itd_date"] = local_time.strftime("%Y%m%d")
        params["itd_time"] = local_time.strftime("%H%M")
        params["itd_trip_date_time_dep_arr"] = "arr" if arrive_by else "dep"
        if not arrive_by:
            params["calc_one_direction"] = True
    if max_transfers is not None:
        params["max_changes"] = max_transfers
    if modes is not None:
        if not modes or isinstance(modes, str):
            raise ValueError("Pass at least one mode in a list or tuple.")
        selected_numbers = set()
        for mode in modes:
            name = mode.strip().upper()
            if name not in PLANNER_MODES:
                raise ValueError(f"Unknown Journey Planner mode: {name!r}")
            selected_numbers.update(PLANNER_MODES[name])
        for numbers in PLANNER_MODES.values():
            for number in numbers:
                params[f"incl_mot_{number}"] = number in selected_numbers

    data = _get_json(f"{PLANNER_URL}/trips", params=params)
    if not isinstance(data, dict):
        raise SLAPIError("SL Journey Planner returned an invalid journey response.")
    # Keep system messages so the caller can explain why a trip could not be found.
    if at is not None:
        journeys = _journeys_at_requested_time(data.get("journeys") or [], local_time, arrive_by)
        return {**data, "journeys": journeys[:trip_count]}
    return data
