import re
import pdfplumber
from youtube_transcript_api import YouTubeTranscriptApi

def extract_youtube_id(url):
    # Match standard watch link or short share link patterns
    pattern = r'(?:v=|\/)([0-9A-Za-z_-]{11}).*'
    match = re.search(pattern, url)
    return match.group(1) if match else None

def get_youtube_transcript(url):
    video_id = extract_youtube_id(url)
    if not video_id:
        return "Error: Invalid YouTube URL"
        
    try:
        # 1. Initialize the new API client
        ytt_api = YouTubeTranscriptApi()
        
        # 2. Fetch and convert the data back into the standard dictionary format
        transcript_list = ytt_api.fetch(video_id).to_raw_data()
        
        # 3. Join the text chunks together
        return " ".join([item['text'] for item in transcript_list])
    except Exception as e:
        return f"Error fetching transcript: {str(e)}"

def get_pdf_text(file_path):
    try:
        text_blocks = []
        with pdfplumber.open(file_path) as pdf:
            # Loop through pages to keep track of page boundaries for citations
            for i, page in enumerate(pdf.pages):
                page_text = page.extract_text()
                if page_text:
                    text_blocks.append(f"[Page {i+1}]\n{page_text}")
        return "\n\n".join(text_blocks)
    except Exception as e:
        return f"Error reading PDF: {str(e)}"

def parse_chat_log(raw_text):
    if not raw_text.strip():
        return "Error: Empty chat log"
    return raw_text.strip()