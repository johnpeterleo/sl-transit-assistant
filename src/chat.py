"""Two-step grounded chat pipeline for SL Copilot.

1. Call the LLM to decide which source(s) to query: live SL API, RAG, both, or none.
2. Fetch the requested data, then call the LLM to answer strictly from that context.
"""

from datetime import datetime
import json
import re

from src.live_data_api import STOCKHOLM
from src.llm import LLMError
from src.llm import complete as complete_with_model
from src.sl_tools import clean_str, run_api_call


SUPPORT_PHONE = "08-600 10 00"
SUPPORT_PHONE_INTL = "+46 8 600 10 00"
SOURCES = {"api", "rag", "both", "none"}

_CONTACT = {
    "sv": f"Kontakta SL:s kundtjänst på {SUPPORT_PHONE} ({SUPPORT_PHONE_INTL} från utlandet) eller besök sl.se.",
    "en": f"Please contact SL customer service at {SUPPORT_PHONE} ({SUPPORT_PHONE_INTL} from abroad) or visit sl.se.",
}
FALLBACK = {
    "sv": f"Jag har inte tillräcklig information för att svara på din fråga. {_CONTACT['sv']}",
    "en": f"I don't have the information needed to answer your question. {_CONTACT['en']}",
}
NO_RAG_FALLBACK = {
    "sv": f"Jag har inte tillgång till SL:s dokument ännu och kan därför inte svara på din fråga. {_CONTACT['sv']}",
    "en": f"I don't have access to SL's documents yet, so I can't answer your question. {_CONTACT['en']}",
}
UNAVAILABLE = {
    "sv": f"Språkmodellen är inte tillgänglig just nu, så jag kan inte svara på din fråga. Försök igen om en stund, eller kontakta SL:s kundtjänst på {SUPPORT_PHONE} ({SUPPORT_PHONE_INTL} från utlandet) eller sl.se.",
    "en": f"The language model is not available right now, so I can't answer your question. Please try again in a moment, or contact SL customer service at {SUPPORT_PHONE} ({SUPPORT_PHONE_INTL} from abroad) or sl.se.",
}

PLANNER_PROMPT = """You plan information retrieval for SL Copilot (Stockholm public transport).
Return exactly one JSON object and nothing else.
Use conversation history only to resolve follow-ups (e.g. a stop or line already mentioned).

Schema:
{
  "language": "sv" or "en",
  "source": "api" or "rag" or "both" or "none",
  "api_calls": [ ... ],
  "rag_query": string or null
}

Allowed api_calls objects:
1. Departures from a stop:
   {"tool": "departures", "stop": string, "line": string|null, "mode": string|null, "direction": string|null}
2. Disruptions / delays / cancellations:
   {"tool": "disruptions", "stop": string|null, "line": string|null, "mode": string|null, "include_future": boolean}
3. Route / journey between two stops:
   {"tool": "journey", "origin": string, "destination": string, "at": "YYYY-MM-DD HH:MM"|null, "arrive_by": boolean, "max_transfers": integer|null, "modes": [string]|null}

Rules:
- "language": match the user's latest message ("sv" for Swedish, "en" for English).
- "source":
  - "api": live departures, disruptions, cancellations, or routes/journeys.
  - "rag": ticket prices, fares, travel rules, discounts, refunds, delay compensation, accessibility, SL terms.
  - "both": needs both live SL data AND SL official documents (e.g. delayed train + compensation rule, or route + ticket rule).
  - "none": unrelated to SL public transport, or cannot be answered by SL API or documents.
- "mode" / "modes": use "BUS", "METRO", "TRAM", "TRAIN", "SHIP", "FERRY", or "TAXI" (or null).
- "line": one line number like "17" or "4", or metro color "green", "red", or "blue", otherwise null.
- "direction": exact destination name only if explicitly asked, otherwise null.
- "max_transfers": 0 only if the user asks for a direct trip / no transfers, otherwise null.
- "at": local Stockholm time in "YYYY-MM-DD HH:MM" only if the user specifies a date or time, otherwise null.
- Do not invent stop names, line numbers, or times. Use null for missing details.
- For "rag" or "both", set "rag_query" to a short search query describing what SL document info is needed.
- For "rag" or "none", set "api_calls" to []."""

ANSWER_PROMPT = f"""You are SL Copilot, an assistant for Stockholm's public transport (SL).
Answer the user strictly and ONLY using the facts in CONTEXT below.

Strict rules:
- Never use outside or prior knowledge. Do NOT guess or invent times, lines, fares, rules, URLs, or phone numbers.
- Conversation history is only for understanding what the user refers to, NOT as a factual source.
- Reply in Swedish if language is "sv", or in English if language is "en".
- Be clear and concise. Report cancellations, delays, and disruptions faithfully if present.
- If CONTEXT says a stop is "ambiguous", list the candidate stop names and ask the user which one they mean.
- If CONTEXT says a stop was "not_found" or required fields (stop, origin, destination) are missing, say so clearly.
- If CONTEXT shows an API error, explain that SL's live data could not be reached right now and suggest trying again or calling SL customer service at {SUPPORT_PHONE} ({SUPPORT_PHONE_INTL} from abroad).
- If CONTEXT does not contain enough information to answer the question (or any part of it, including when documents are not connected or returned no results), explicitly say you do not have that information and refer the user to SL customer service at {SUPPORT_PHONE} ({SUPPORT_PHONE_INTL} from abroad) or sl.se."""


def search_documents(query: str, language: str = "sv"):
    """RAG integration hook.

    To be replaced with the retriever from the RAG branch:
    - return a list of relevant chunks (strings or dicts)
    - return [] when the search finds no relevant information
    - return None while RAG is not connected
    """
    return None


def _detect_language(text):
    words = set(re.findall(r"[^\W\d_]+", text.casefold()))
    sv = len(words & {"och", "från", "fran", "till", "när", "nar", "nästa", "nasta", "går", "gar", "hur", "vad", "finns", "inte", "vid", "på", "pa", "biljett", "pris", "störning", "störningar", "avgång", "tunnelbana", "buss", "tåg", "tag", "ersättning", "kostar"})
    en = len(words & {"the", "from", "to", "when", "next", "how", "what", "where", "are", "there", "bus", "ticket", "price", "route", "disruption", "disruptions", "delay", "departure", "departures", "metro", "train", "refund", "compensation"})
    return "en" if en > sv else "sv"


def _message_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            item if isinstance(item, str) else str(item.get("text") or "")
            for item in content
            if isinstance(item, (str, dict))
        )
    return ""


def _history_text(history):
    lines = []
    for item in (history or [])[-6:]:
        if isinstance(item, dict):
            text = " ".join(_message_text(item.get("content")).split())[:500]
            if text:
                lines.append(f"{item.get('role') or 'user'}: {text}")
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            for role, content in (("user", item[0]), ("assistant", item[1])):
                text = " ".join(_message_text(content).split())[:500]
                if text:
                    lines.append(f"{role}: {text}")
    return "\n".join(lines)


def _load_plan(raw, default_language):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE)
    start = text.find("{")
    if start < 0:
        raise ValueError("Planner did not return JSON.")
    data, _ = json.JSONDecoder().raw_decode(text[start:])
    if not isinstance(data, dict):
        raise ValueError("Planner JSON must be an object.")

    lang_raw = str(data.get("language") or "").strip().casefold()
    if lang_raw.startswith("sv") or lang_raw == "swedish":
        language = "sv"
    elif lang_raw.startswith("en") or lang_raw == "english":
        language = "en"
    else:
        language = default_language

    source = str(data.get("source") or "").strip().casefold()
    if source not in SOURCES:
        raise ValueError(f"Unknown source: {source!r}")

    raw_calls = data.get("api_calls")
    if isinstance(raw_calls, dict):
        api_calls = [raw_calls]
    elif isinstance(raw_calls, list):
        api_calls = [item for item in raw_calls if isinstance(item, dict)]
    else:
        api_calls = []

    return {
        "language": language,
        "source": source,
        "api_calls": api_calls[:4],
        "rag_query": clean_str(data.get("rag_query"), limit=300),
    }


def _run_rag(rag_search, query, language):
    try:
        docs = rag_search(query, language=language)
    except Exception as error:
        return "error", str(error)
    if docs is None:
        return "not_connected", None
    if not docs:
        return "no_results", None
    return "ok", docs


def _build_messages(system_prompt, body_parts):
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": "\n\n".join(body_parts)},
    ]


def respond(message, history=None, complete=None, rag_search=None):
    """Gradio chat handler using a 2-call grounded LLM pipeline."""
    message = (message if isinstance(message, str) else "" if message is None else str(message)).strip()[:2000]
    default_lang = _detect_language(message) if message else "sv"
    if not message:
        return FALLBACK[default_lang]

    complete = complete or complete_with_model
    rag_search = rag_search or search_documents
    now_str = datetime.now(STOCKHOLM).strftime("%Y-%m-%d %H:%M")
    prior = _history_text(history)

    # LLM Call 1: analyze the prompt and choose source(s) + parameters.
    planner_parts = [f"Current Stockholm time: {now_str}"]
    if prior:
        planner_parts.append(f"Conversation history:\n{prior}")
    planner_parts.append(f"Current question:\n{message}")
    try:
        raw_plan = complete(_build_messages(PLANNER_PROMPT, planner_parts), json_mode=True, max_tokens=350)
        if not isinstance(raw_plan, str):
            raise ValueError("Planner returned non-text output.")
        plan = _load_plan(raw_plan, default_lang)
    except LLMError:
        return UNAVAILABLE[default_lang]
    except (ValueError, TypeError):
        return FALLBACK[default_lang]

    language, source = plan["language"], plan["source"]
    if source == "none":
        return FALLBACK[language]

    # Step 2: retrieve information from the selected source(s).
    api_results = [run_api_call(call, language) for call in plan["api_calls"]] if source in {"api", "both"} else []
    rag_status, rag_docs = _run_rag(rag_search, plan["rag_query"] or message, language) if source in {"rag", "both"} else (None, None)

    if source == "rag" and rag_status != "ok":
        return NO_RAG_FALLBACK[language] if rag_status == "not_connected" else FALLBACK[language]
    if source == "api" and not api_results:
        return FALLBACK[language]
    if source == "both" and not api_results and rag_status != "ok":
        return NO_RAG_FALLBACK[language] if rag_status == "not_connected" else FALLBACK[language]

    context = {}
    if source in {"api", "both"}:
        context["live_api"] = api_results
    if source in {"rag", "both"}:
        rag_entry = {"status": rag_status}
        if rag_docs is not None:
            rag_entry["results" if rag_status == "ok" else "error"] = rag_docs
        context["documents"] = rag_entry

    # LLM Call 2: generate the final response strictly from CONTEXT.
    answer_parts = [f"Language: {language}", f"Current Stockholm time: {now_str}"]
    if prior:
        answer_parts.append(f"Conversation history (for reference only, not facts):\n{prior}")
    answer_parts.extend([
        f"User question:\n{message}",
        f"CONTEXT:\n{json.dumps(context, ensure_ascii=False, indent=2)}",
    ])
    try:
        reply = complete(_build_messages(ANSWER_PROMPT, answer_parts), json_mode=False, max_tokens=700)
    except LLMError:
        return UNAVAILABLE[language]
    if not isinstance(reply, str) or not reply.strip():
        return FALLBACK[language]
    return reply.strip()
