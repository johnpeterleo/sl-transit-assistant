import sys
from pathlib import Path

import gradio as gr

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.chat import respond
from src.llm import probe_message


DESCRIPTION = """
Fråga på svenska eller engelska. Avgångar, resvägar och störningar hämtas direkt från SL.

Questions about ticket prices, travel rules, and delay compensation will use SL's official documents once that search is connected.
""".strip()

EXAMPLES = [
    "När går nästa tunnelbana från Odenplan?",
    "When is the next bus from Slussen?",
    "Hur tar jag mig från Odenplan till Slussen?",
    "Are there disruptions at T-Centralen?",
    "Vad kostar en enkelbiljett?",
]


def build_demo():
    return gr.ChatInterface(
        fn=respond,
        title="SL Copilot",
        description=DESCRIPTION,
        examples=EXAMPLES,
        cache_examples=False,
        chatbot=gr.Chatbot(placeholder="Avgångar, resvägar och störningar."),
        textbox=gr.Textbox(placeholder="Fråga på svenska eller engelska"),
        analytics_enabled=False,
        flagging_mode="never",
        fill_height=True,
        autofocus=True,
    )


def main():
    print(probe_message())
    build_demo().launch(server_name="127.0.0.1", server_port=7860, inbrowser=False)


if __name__ == "__main__":
    main()
