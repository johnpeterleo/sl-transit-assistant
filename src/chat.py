from src.answers import answer
from src.llm import LLMError
from src.llm import complete as complete_with_model
from src.router import (
    fallback_decision,
    fill_missing,
    parse_decision,
    router_messages,
)


def respond(message, history=None, complete=None):
    """Gradio passes the user text and the previous messages.

    `complete` is the model call. Tests pass their own. The app uses vLLM.
    """
    if history is None:
        history = []
    if not isinstance(message, str):
        message = "" if message is None else str(message)
    message = message.strip()[:2000]
    if not message:
        return answer(fallback_decision("help"))
    if complete is None:
        complete = complete_with_model
    try:
        raw = complete(router_messages(message, history))
        if not isinstance(raw, str):
            raise ValueError("Router returned a non-text decision.")
        decision = fill_missing(parse_decision(raw, message), message)
    except (LLMError, ValueError, TypeError):
        decision = fallback_decision(message)
    return answer(decision)
