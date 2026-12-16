# Download documents
To download the SL official documents run this command
```
python3 data/download.py
```      

These are Swedish and English versions of SL's general purchase and travel conditions. They cover:       
* Buying tickets, ticket validity and passenger responsibilities.
* Rules for travelling with SL.
* Refunds and compensation when journeys are disrupted.
* SL's and passengers' rights and obligations.
     
They're useful RAG sources for questions about travel rules and conditions, rather than live departures or delays.     


## How it works 
data/download.py runs three steps when you call python3 data/download.py:
1. Download the PDFs. download_documents() reads data/sources.json for the URLs and filenames. It checks that each response starts with %PDF-, saves the files in data/raw/, and writes metadata.json with the source URLs and download details.
2. Export the chapters. export_documents() calls extract_chapters() for each PDF. It reads the table of contents, finds each chapter heading on its listed page, and takes the text up to the next chapter heading. Each chapter becomes a JSON file in data/documents_sv/ or data/documents_en/, with its title, text, page numbers, and source details.
3. Clean up. Once all chapter files are written, main() deletes the downloaded PDFs and the raw metadata file. It removes data/raw/ if it’s empty. If extraction fails, the raw files stay available for debugging.  

For example, the Swedish ticket chapter becomes data/documents_sv/02-trafikutbud-biljetter-och-priser.json. That file is ready to feed into the next RAG step, where you can split long chapters into smaller chunks and index them.  