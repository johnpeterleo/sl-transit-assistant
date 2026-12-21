#Run live SL API tool calls and compact responses for the LLM context

from datetime import datetime
import re

from src.live_data_api import (
    PLANNER_MODES,
    SLAPIError,
    STOCKHOLM,
    TRANSPORT_MODES,
    find_journey_stops,
    find_sites,
    get_departures,
    get_disruptions,
    plan_journey,
)


MODE_ALIASES = {
    "metro": "METRO", "tunnelbana": "METRO", "subway": "METRO", "tube": "METRO",
    "bus": "BUS", "buss": "BUS",
    "tram": "TRAM", "spårvagn": "TRAM", "sparvagn": "TRAM",
    "train": "TRAIN", "tåg": "TRAIN", "tag": "TRAIN",
    "pendeltåg": "TRAIN", "pendeltag": "TRAIN", "commuter": "TRAIN",
    "ship": "SHIP", "båt": "SHIP", "bat": "SHIP",
    "ferry": "FERRY", "färja": "FERRY", "farja": "FERRY",
    "taxi": "TAXI", "national_train": "NATIONAL_TRAIN", "accessible_bus": "ACCESSIBLE_BUS",
}
COLOR_LINES = {
    "green": ("17", "18", "19"), "grön": ("17", "18", "19"), "gröna": ("17", "18", "19"),
    "gron": ("17", "18", "19"), "grona": ("17", "18", "19"),
    "red": ("13", "14"), "röd": ("13", "14"), "röda": ("13", "14"),
    "rod": ("13", "14"), "roda": ("13", "14"),
    "blue": ("10", "11"), "blå": ("10", "11"), "bla": ("10", "11"),
}


def clean_str(value, limit=120):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not value.is_integer():
            return None
        value = str(int(value))
    if not isinstance(value, str):
        return None
    cleaned = " ".join(value.strip().split())
    if not cleaned or cleaned.casefold() in {"null", "none", "n/a", "undefined"}:
        return None
    return cleaned[:limit]


def _norm(value):
    return re.sub(r"[\s\-]+", " ", str(value)).casefold().strip()


def _name_variants(name):
    variants, seen = [], set()
    for candidate in (name, name.replace("-", " "), name.replace(" ", "-")):
        cleaned = " ".join(candidate.split())
        key = cleaned.casefold()
        if cleaned and key not in seen:
            seen.add(key)
            variants.append(cleaned)
    return variants


def _normalize_mode(value, allowed=TRANSPORT_MODES):
    cleaned = clean_str(value, limit=40)
    if not cleaned:
        return None
    mapped = MODE_ALIASES.get(cleaned.casefold(), cleaned.upper())
    return mapped if mapped in allowed else None


def _parse_lines(value):
    cleaned = clean_str(value, limit=40)
    if not cleaned:
        return ()
    folded = cleaned.casefold()
    if not re.search(r"\d", folded):
        for color, lines in COLOR_LINES.items():
            if re.search(rf"\b{re.escape(color)}\b", folded):
                return lines
    match = re.search(r"\d{1,3}[A-Za-z]?", cleaned)
    return (match.group(0),) if match else ()


def _format_time(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value
    parsed = parsed.replace(tzinfo=STOCKHOLM) if parsed.tzinfo is None else parsed.astimezone(STOCKHOLM)
    return parsed.strftime("%Y-%m-%d %H:%M")


def _parse_at(value):
    cleaned = clean_str(value, limit=40)
    if not cleaned:
        return None, False
    try:
        parsed = datetime.fromisoformat(cleaned.replace(" ", "T"))
    except ValueError:
        return cleaned, False
    parsed = parsed.replace(tzinfo=STOCKHOLM) if parsed.tzinfo is None else parsed.astimezone(STOCKHOLM)
    return parsed, True


def _minutes(seconds):
    if isinstance(seconds, (int, float)) and not isinstance(seconds, bool):
        return max(round(seconds / 60), 1)
    return None


def _stop_label(stop):
    return stop.get("disassembledName") or stop.get("name") or ""


def _place_name(stop):
    parent = stop.get("parent") or {}
    return parent.get("disassembledName") or parent.get("name") or stop.get("name") or ""


def _choose_match(query, matches, exact_fn, label_fn):
    if not matches:
        return None, {"status": "not_found", "query": query}
    exact = [m for m in matches if exact_fn(m)]
    if len(exact) == 1:
        return exact[0], None
    if len(matches) == 1:
        return matches[0], None
    return None, {"status": "ambiguous", "query": query, "candidates": [label_fn(m) for m in matches[:8]]}


def _resolve_site(query):
    matches, seen = [], set()
    for variant in _name_variants(query):
        for site in find_sites(variant):
            sid = site.get("id")
            if sid not in seen:
                seen.add(sid)
                matches.append(site)
    names = [s.get("name", "") for s in matches]
    return _choose_match(
        query,
        matches,
        lambda s: _norm(s.get("name", "")) == _norm(query),
        lambda s: f"{s.get('name')} ({s.get('id')})" if names.count(s.get("name", "")) > 1 else s.get("name"),
    )


def _resolve_journey_stop(query):
    matches, seen = [], set()
    for variant in _name_variants(query):
        for stop in find_journey_stops(variant):
            sid = stop.get("id")
            if sid and sid not in seen:
                seen.add(sid)
                matches.append(stop)
        if matches:
            break
    target = _norm(query)
    return _choose_match(
        query,
        matches,
        lambda s: _norm(_stop_label(s)) == target or _norm(s.get("name", "")) == target,
        lambda s: _stop_label(s) or str(s.get("id")),
    )


def _pick_variant(notice, language):
    variants = [v for v in notice.get("message_variants") or [] if isinstance(v, dict)]
    for wanted in (language, "sv", "en"):
        for item in variants:
            if item.get("language") == wanted and (item.get("header") or item.get("details")):
                return item
    return variants[0] if variants else {}


def _compact_departures(site_name, payload, lines, mode, direction):
    raw = (payload.get("departures") if isinstance(payload, dict) else None) or []
    items = []
    for dep in raw[:10]:
        line = dep.get("line") or {}
        devs = [
            " ".join(d["message"].split())[:200]
            for d in dep.get("deviations") or []
            if isinstance(d, dict) and isinstance(d.get("message"), str) and d["message"].strip()
        ]
        entry = {
            "line": line.get("designation"),
            "mode": line.get("transport_mode"),
            "destination": dep.get("destination") or dep.get("direction"),
            "scheduled": _format_time(dep.get("scheduled")),
            "expected": _format_time(dep.get("expected")),
            "display": dep.get("display"),
            "state": dep.get("state"),
            "stop_point": (dep.get("stop_point") or {}).get("designation"),
            "deviations": devs[:2] or None,
        }
        items.append({k: v for k, v in entry.items() if v is not None})

    stop_notes = []
    for item in (payload.get("stop_deviations") if isinstance(payload, dict) else None) or []:
        msg = item.get("message") if isinstance(item, dict) else None
        if isinstance(msg, str) and msg.strip():
            cleaned = " ".join(msg.split())[:300]
            if cleaned not in stop_notes:
                stop_notes.append(cleaned)
        if len(stop_notes) == 5:
            break

    return {
        "tool": "departures",
        "status": "ok",
        "stop": site_name,
        "filters": {k: v for k, v in {"lines": list(lines) or None, "mode": mode, "direction": direction}.items() if v},
        "total_matching": len(raw),
        "departures": items,
        "stop_deviations": stop_notes,
    }


def _compact_disruptions(notices, language, place, lines, mode, include_future):
    def _importance(notice):
        level = (notice.get("priority") or {}).get("importance_level")
        return level if isinstance(level, int) and not isinstance(level, bool) else 99

    items = []
    for notice in sorted(notices, key=_importance)[:8]:
        variant = _pick_variant(notice, language)
        scope = notice.get("scope") or {}
        publish = notice.get("publish") or {}
        items.append({
            "header": " ".join(str(variant.get("header") or "").split()) or None,
            "details": " ".join(str(variant.get("details") or "").split())[:500] or None,
            "lines": [str(x["designation"]) for x in scope.get("lines") or [] if isinstance(x, dict) and x.get("designation") is not None][:6],
            "stops": [x["name"] for x in scope.get("stop_areas") or [] if isinstance(x, dict) and x.get("name")][:6],
            "published_from": _format_time(publish.get("from")),
            "published_upto": _format_time(publish.get("upto")),
        })

    return {
        "tool": "disruptions",
        "status": "ok",
        "stop": place,
        "filters": {k: v for k, v in {"lines": list(lines) or None, "mode": mode, "include_future": include_future or None}.items() if v},
        "total_matching": len(notices),
        "disruptions": items,
    }


def _compact_journeys(origin, destination, payload):
    journeys = []
    for journey in (payload.get("journeys") or [])[:3]:
        legs = []
        for leg in journey.get("legs") or []:
            if not isinstance(leg, dict):
                continue
            orig, dest = leg.get("origin") or {}, leg.get("destination") or {}
            trans = leg.get("transportation") or {}
            legs.append({
                "from": _place_name(orig),
                "to": _place_name(dest),
                "departure_planned": _format_time(orig.get("departureTimePlanned")),
                "departure_estimated": _format_time(orig.get("departureTimeEstimated")),
                "arrival_planned": _format_time(dest.get("arrivalTimePlanned")),
                "arrival_estimated": _format_time(dest.get("arrivalTimeEstimated")),
                "duration_minutes": _minutes(leg.get("duration")),
                "product": (trans.get("product") or {}).get("name"),
                "line": trans.get("disassembledName"),
                "towards": (trans.get("destination") or {}).get("name"),
            })
        journeys.append({
            "duration_minutes": _minutes(journey.get("tripRtDuration") or journey.get("tripDuration")),
            "transfers": journey.get("interchanges"),
            "legs": legs,
        })
    return {
        "tool": "journey",
        "status": "ok",
        "origin": origin,
        "destination": destination,
        "journeys": journeys,
        "system_messages": [
            str(m["text"]) for m in (payload.get("systemMessages") or [])
            if isinstance(m, dict) and m.get("text")
        ][:3],
    }


def _run_departures(call):
    stop_query = clean_str(call.get("stop"))
    if not stop_query:
        return {"status": "missing_parameter", "missing": "stop"}
    site, err = _resolve_site(stop_query)
    if err:
        return err
    lines = _parse_lines(call.get("line"))
    mode = _normalize_mode(call.get("mode"))
    direction = clean_str(call.get("direction"))
    payload = get_departures(int(site["id"]), line=lines[0] if len(lines) == 1 else None, direction=direction, mode=mode)
    if len(lines) > 1:
        wanted = {line.casefold() for line in lines}
        payload = {
            **payload,
            "departures": [
                d for d in payload.get("departures") or []
                if str((d.get("line") or {}).get("designation", "")).casefold() in wanted
            ],
        }
    return _compact_departures(site.get("name") or stop_query, payload, lines, mode, direction)


def _run_disruptions(call, language):
    stop_query = clean_str(call.get("stop"))
    place, site_id = None, None
    if stop_query:
        site, err = _resolve_site(stop_query)
        if err:
            return err
        place, site_id = site.get("name") or stop_query, int(site["id"])
    lines = _parse_lines(call.get("line"))
    mode = _normalize_mode(call.get("mode"))
    include_future = bool(call.get("include_future"))
    if not lines:
        notices = get_disruptions(site_id=site_id, mode=mode, include_future=include_future)
    else:
        notices, seen = [], set()
        for line in lines:
            for notice in get_disruptions(site_id=site_id, line=line, mode=mode, include_future=include_future):
                key = notice.get("deviation_case_id", id(notice))
                if key not in seen:
                    seen.add(key)
                    notices.append(notice)
    return _compact_disruptions(notices, language, place, lines, mode, include_future)


def _run_journey(call, language):
    origin_query, dest_query = clean_str(call.get("origin")), clean_str(call.get("destination"))
    if not origin_query or not dest_query:
        return {"status": "missing_parameter", "missing": [k for k, v in (("origin", origin_query), ("destination", dest_query)) if not v]}
    origin, err = _resolve_journey_stop(origin_query)
    if err:
        return err
    destination, err = _resolve_journey_stop(dest_query)
    if err:
        return err
    if origin["id"] == destination["id"]:
        return {"status": "same_stop", "stop": _stop_label(origin)}

    notes = []
    at_dt, ok = _parse_at(call.get("at"))
    if at_dt is not None and not ok:
        notes.append(f"Could not parse requested time '{at_dt}'; searched for current time instead.")
        at_dt = None
    arrive_by = bool(call.get("arrive_by")) and at_dt is not None
    if call.get("arrive_by") and at_dt is None:
        notes.append("No valid time was provided for an arrive-by search; searched for departing now instead.")

    raw_max = call.get("max_transfers")
    max_transfers = raw_max if isinstance(raw_max, int) and not isinstance(raw_max, bool) and 0 <= raw_max <= 9 else None

    modes = None
    if isinstance(call.get("modes"), list):
        valid = []
        for item in call["modes"]:
            mapped = _normalize_mode(item, PLANNER_MODES)
            if mapped:
                valid.append(mapped)
            elif item:
                notes.append(f"Mode '{item}' is not supported by the journey planner and was ignored.")
        modes = valid or None

    payload = plan_journey(
        origin["id"], destination["id"],
        language=language, at=at_dt, arrive_by=arrive_by, max_transfers=max_transfers, modes=modes,
    )
    result = _compact_journeys(_stop_label(origin) or origin_query, _stop_label(destination) or dest_query, payload)
    if notes:
        result["notes"] = notes
    return result


def run_api_call(call, language):
    """Execute one planned SL API call and return a compact result dict."""
    tool = str(call.get("tool") or "").strip().casefold()
    try:
        if tool == "departures":
            return {"tool": "departures", **_run_departures(call)}
        if tool == "disruptions":
            return {"tool": "disruptions", **_run_disruptions(call, language)}
        if tool == "journey":
            return {"tool": "journey", **_run_journey(call, language)}
        return {"tool": tool or "unknown", "status": "error", "error": f"Unknown API tool: {tool!r}"}
    except (SLAPIError, ValueError) as error:
        return {"tool": tool or "unknown", "status": "error", "error": str(error)}
