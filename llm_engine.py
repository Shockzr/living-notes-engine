import time
from google import genai
from google.genai import types
import re
import json
import os
from dotenv import load_dotenv


load_dotenv()
client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))


def parse_markdown(markdown_text):
    """
    Slices a flat markdown string into a structured List of Objects.
    Looks for headers formatted as: **1. SECTION TITLE:**
    """
    if not markdown_text.strip():
        return []

    section_pattern = r"(^\*\*.*?\:\*\*)"
    parts = re.split(section_pattern, markdown_text, flags=re.MULTILINE)
    sections = []
    
    if parts[0].strip():
        sections.append({
            "id": "preamble",
            "title": "PREAMBLE",
            "content": parts[0].strip()
        })
        
    for i in range(1, len(parts), 2):
        raw_title = parts[i].strip()
        content = parts[i+1].strip() if i+1 < len(parts) else ""
        clean_id = raw_title.replace("*", "").replace(":", "").strip().replace(" ", "_").lower()
        
        sections.append({
            "id": clean_id,
            "title": raw_title,
            "content": content
        })
        
    return sections

def reassemble_document(sections_list):
    """
    Stitches the List of Objects back into a single Markdown string for the database.
    """
    doc_parts = []
    for sec in sections_list:
        section_text = ""
        if sec['title'] != 'PREAMBLE':
            section_text += sec['title'] + "\n" 
            
        section_text += sec['content']
        doc_parts.append(section_text)
        
    return "\n\n".join(doc_parts).strip()


def generate_with_fallback(prompt, require_json=False):
    """
    A high-availability load balancer. Attempts to route the prompt through a chain of models.
    If a model hits a Quota Limit, it automatically falls back to the next available model.
    """
    # The Fallback Chain based exactly on your Google Studio Dashboard
    fallback_chain = [
        'models/gemini-2.5-flash',       # Primary: High quality, experimental (Quota: 20/day)
        'models/gemini-2.0-flash',       # Fallback 1: Stable powerhouse (Massive quota)
        'models/gemini-3.5-flash'         # Backup newer model (10/day)
    ]
    
    for model_name in fallback_chain:
        for attempt in range(3):
            try:
                if require_json:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=types.GenerateContentConfig(response_mime_type="application/json")
                    )
                    return json.loads(response.text.strip())
                else:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt
                    )
                    return response.text.strip()
                    
            except json.JSONDecodeError:
                print(f"[{model_name}] Attempt {attempt + 1}: Invalid JSON. Retrying...")
                time.sleep(2)
                continue
                
            except Exception as e:
                error_msg = str(e)
                if "429" in error_msg or "Quota" in error_msg or "RESOURCE_EXHAUSTED" in error_msg:
                    print(f"⚠️ {model_name} exhausted quota! Rerouting to next model...")
                    break # Breaks the 3-strike loop, moves to the NEXT model in the chain
                else:
                    print(f"[{model_name}] API Error: {e}")
                    if attempt < 2:
                        time.sleep(3)
                        continue
                    break # If it's a completely different error, stop trying this model
                    
    print("🚨 FATAL: All fallback models have been exhausted!")
    return [] if require_json else ""


def triage_transcript(transcript, sections_list):
    """
    Acts as a traffic cop and highlighter, routing data via the Load Balancer.
    """
    available_sections = [{"id": s["id"], "title": s["title"]} for s in sections_list if s["id"] != "preamble"]
    
    prompt = f"""
    You are a ruthless, highly organized document routing assistant. 
    
    AVAILABLE SECTIONS IN OUR STUDY GUIDE:
    {json.dumps(available_sections, indent=2)}
    
    NEW TRANSCRIPT TO ROUTE:
    {transcript}
    
    YOUR TASK:
    Analyze the transcript and decide which existing sections need to be updated.
    
    CRITICAL RULES:
    1. AVOID KNOWLEDGE DUPLICATION. Route info to EXISTING sections if the broad topic matches.
    2. Only use "NEW" if the transcript introduces a fundamentally different core concept.
    3. STRICT TITLES: If creating a "new_title", it MUST be formatted with double asterisks, uppercase letters, and end with a colon. (Example: "**1. INTRODUCTION:**"). Do NOT output plain text titles.
    
    OUTPUT FORMAT (Valid JSON Array ONLY):
    [
      {{
        "section_id": "exact_id_here", 
        "new_title": "",
        "extracted_quotes": "Copy and paste the EXACT, VERBATIM sentences/paragraphs from the transcript that belong in this section. Do NOT summarize. Preserve all original context.",
        "confidence": 0.95, 
        "reason": "Matches existing topic."
      }}
    ]
    """
    return generate_with_fallback(prompt, require_json=True)


def update_specific_section(section_title, existing_content, transcript_chunk, source_url):
    """
    Weaves new facts into an existing section, routing data via the Load Balancer.
    """
    prompt = f"""
    You are a highly focused academic editor updating ONE specific section of a study guide.
    
    SECTION TITLE: {section_title}
    
    EXISTING SECTION TEXT:
    {existing_content if existing_content else "(This is a brand new section. Write it from scratch.)"}
    
    NEW SOURCE MATERIAL (Contains many different topics):
    {transcript_chunk}
    
    YOUR TASK:
    Update the existing section text by seamlessly weaving in NEW facts.
    
    CRITICAL RULES:
    1. STAY ON TOPIC: You must extract and add ONLY the information from the NEW SOURCE MATERIAL that directly relates to the SECTION TITLE ({section_title}). 
    2. IGNORE EVERYTHING ELSE. If a piece of info belongs in a different section, do NOT include it here.
    3. Do NOT write any # or ## headers. Output ONLY the paragraph/bullet point text.
    4. CITATIONS: Append a clean Markdown link: [[Source]]({source_url}) to the end of every newly added factual sentence.
    5. Strictly preserve all existing [[Source]](...) citations exactly as they are.
    6. If the new info supports a fact that already has a citation, stack them cleanly: [[Source]](old_url) [[Source]]({source_url}).
    7. No conversational filler. Just the updated markdown text.
    """
    
    new_text = generate_with_fallback(prompt, require_json=False)
    return new_text if new_text else existing_content


def process_master_pipeline(current_markdown, new_transcript, source_url):
    """
    The main engine. Parses the document, triages and extracts quotes, 
    updates specific sections, and reassembles the markdown.
    """
    sections = parse_markdown(current_markdown)
    
    print("Triaging transcript and extracting quotes...")
    triage_results = triage_transcript(new_transcript, sections)
    TRUST_THRESHOLD = 0.70
    
    for route in triage_results:
        target_id = route.get("section_id")
        confidence = route.get("confidence", 0)
        
        highly_focused_text = route.get("extracted_quotes", "")
        
        if not highly_focused_text or highly_focused_text.strip() == "":
            print(f"Skipping {target_id} - no relevant text extracted.")
            continue
            
        if target_id != "NEW" and confidence >= TRUST_THRESHOLD:
            for sec in sections:
                if sec["id"] == target_id:
                    print(f"Updating existing section: {sec['title']}")
                    sec["content"] = update_specific_section(sec["title"], sec["content"], highly_focused_text, source_url)
                    break
        else:
            new_title = route.get("new_title", "**NEW TOPIC:**")
            print(f"Creating new section: {new_title}")
            new_content = update_specific_section(new_title, "", highly_focused_text, source_url)
            
            sections.append({
                "id": new_title.replace("*", "").replace(":", "").strip().replace(" ", "_").lower(),
                "title": new_title,
                "content": new_content
            })
            
    print("Reassembling document...")
    return reassemble_document(sections)