# sl-transit-assistant

## Quick start
Install direnv if needed
```bash
brew install direnv
eval "$(direnv hook zsh)"
```

Create a virtual environment
```bash
python3 -m venv .venv
echo 'source .venv/bin/activate' > .envrc
direnv allow
```     
   
Install dependencies
```bash
.venv/bin/python -m pip install -r requirements.txt
```      

To download the SL official documents run this command
```bash
python3 data/download.py
```      

## Project structure

```text
sl-transit-assistant/
├── README.md
├── requirements.txt
├── .gitignore
├── data/
│   ├── README.md
│   ├── download.py
│   ├── sources.json
│   ├── documents_en/                          # 13 English chapter files
│   │   ├── 01-applicability-of-these-terms-and-conditions.json
│   │   ├── 03-ticket-checks-and-surcharges.json
│   │   └── ...
│   └── documents_sv/                          # 13 Swedish chapter files
│       ├── 01-för-vem-och-när-gäller-villkoren.json
│       ├── 03-biljettkontroll-och-tilläggsavgift.json
│       └── ...
├── src/
│   └── main.py
├── test/
│   └── test.py
└── results/
    └── .gitkeep
```

## Data format

`python3 data/download.py` downloads the PDFs to `data/raw/`, exports one JSON file per chapter, and removes the downloaded PDFs after a successful export.

Example chapter file (`data/documents_en/03-ticket-checks-and-surcharges.json`, shortened):

```json
{
  "chapter": 3,
  "title": "Ticket checks and surcharges",
  "text": "...",
  "pages": [15, 16, 17],
  "source": {
    "title": "SL general terms and conditions",
    "language": "en",
    "filename": "sl_conditions_en.pdf",
    "source_page": "https://sl.se/kundservice/villkor/sls-allmanna-villkor",
    "url": "https://assets.ctfassets.net/9t2ujbulz1j7/1UOAnmX8RPu12Vp9eZYRED/18020b27e57398139dbc42ea92c8dfe4/SL_-_General_terms_and_conditions_2026-11-23.pdf"
  }
}
```

The `text` field contains the full extracted chapter text for RAG. The page numbers and source URL are available for citations. The generated chapter folders are ignored by Git.

## Problem Description
People who use public transport have to look up routes, delays, travel rules, delay compensation, etc. in the SL app or on the website. Sometimes, finding specific information on the website can take time, as there are several pages and a lot of information available. Using regular chatbots like ChatGPT may not be suitable for this purpose, as they do not have updated information in real time. To make this easier, we intend to build SL-Copilot, an AI chatbot that gives users specific answers to their questions based on information from the website. The chatbot will support prompts in both English and Swedish.

## Tools
* Qwen2.5-3B-Instruct to understand the user’s prompt. 
* vLLM to run and serve the language model efficiently.
* Gradio to build a simple chat interface for users to interact with the chatbot.
* GitHub Actions to automate tasks like updating the document database and running tests.

## Data
To download the initial RAG documents, run from the project root:

```bash
python3 data/download.py
```

This downloads the Swedish and English travel
conditions PDFs linked from [SL's official conditions page](https://sl.se/kundservice/villkor/sls-allmanna-villkor).
The source list is in `data/sources.json`. The PDFs are saved temporarily in
`data/raw/` and extracted with `pypdf`. The chapter JSON files in
`data/documents_sv/` and `data/documents_en/` include the source URLs and page
numbers. The script removes the PDFs after a successful export.

The PDF URLs are a snapshot of the links verified on 2026-12-16. Check the source
page periodically and update `sources.json` when SL publishes new versions.
This is only the initial conditions collection; ticket and compensation webpages
still need to be added. Chunking and indexing follow chapter export.

We will use two main sources of data:
* SL APIs: Used to retrieve real-time transport information, such as departure times, routes and traffic disruptions.
* SL official documents: We will download PDF documents from SL's website containing information about ticket prices, travel rules and delay compensation. These documents will be used for the RAG component.

## Methodology and Algorithm
The chatbot will first use Qwen2.5-3B-Instruct to understand the user's question and determine what type of information is needed.         

Depending on the question, it will use one of two approaches:       
* Live information retrieval: For questions about departures, routes and traffic disruptions, the chatbot will retrieve information directly from SL's APIs.
* Retrieval-Augmented Generation (RAG): For questions about ticket prices, travel rules and delay compensation, the chatbot will search SL's official PDF documents. We will use embeddings and cosine similarity for semantic search, combined with BM25 for keyword search. The results will be combined using Reciprocal Rank Fusion (RRF) to identify the most relevant information.
   
The retrieved information will then be passed to the language model to generate an answer.    

## Contact 
John Christensen - johnchristensen@outlook.com

Lidya Nasser - 

Nuh Saidi Buhero - 


