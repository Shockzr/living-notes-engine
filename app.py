import streamlit as st
import ingestion
import database
import llm_engine
import io
import markdown
from xhtml2pdf import pisa
from docx import Document

# --- NATIVE CONVERTER FUNCTIONS ---

def convert_md_to_pdf(md_text):
    """Converts Markdown text to a styled PDF in memory."""
    html_content = markdown.markdown(md_text)
    pdf_buffer = io.BytesIO()
    
    # Add some basic CSS so the PDF looks professional and clean
    styled_html = f"""
    <html>
        <head>
            <style>
                body {{ font-family: Helvetica, sans-serif; line-height: 1.6; padding: 20px; font-size: 14px; }}
                h1, h2, h3 {{ color: #2C3E50; margin-bottom: 10px; }}
                p {{ margin-bottom: 15px; }}
                li {{ margin-bottom: 5px; }}
            </style>
        </head>
        <body>
            {html_content}
        </body>
    </html>
    """
    
    pisa.CreatePDF(io.StringIO(styled_html), dest=pdf_buffer)
    return pdf_buffer.getvalue()


def convert_md_to_docx(md_text):
    """Parses Markdown text and natively builds a Word Document in memory."""
    doc = Document()
    doc.add_heading('Master Study Guide', 0)
    
    # A simple parser to make sure headers and bullets format correctly in Word
    for line in md_text.split('\n'):
        if line.startswith('### '):
            doc.add_heading(line.replace('### ', '').replace('**', ''), level=3)
        elif line.startswith('## '):
            doc.add_heading(line.replace('## ', '').replace('**', ''), level=2)
        elif line.startswith('# '):
            doc.add_heading(line.replace('# ', '').replace('**', ''), level=1)
        elif line.startswith('* ') or line.startswith('- '):
            # Clean up bold tags inside bullets for the Word export
            clean_line = line[2:].replace('**', '')
            doc.add_paragraph(clean_line, style='List Bullet')
        elif line.strip() == '':
            continue
        else:
            # Clean up bold tags in regular text for the Word export
            clean_line = line.replace('**', '')
            doc.add_paragraph(clean_line)
            
    docx_buffer = io.BytesIO()
    doc.save(docx_buffer)
    return docx_buffer.getvalue()


# --- DATABASE INIT ---
database.init_db()

# --- STREAMLIT UI ---
st.set_page_config(page_title="Living Study Guide Engine", layout="wide")
st.title("🧠 Living Study Guide Engine (Version Controlled)")

available_topics = database.get_all_topics()
tab1, tab2 = st.tabs(["📥 Add Knowledge to Topic", "📖 View & Download Notes"])

with tab1:
    st.subheader("Expand Your Knowledge Base")
    
    col1, col2 = st.columns(2)
    with col1:
        new_topic = st.text_input("Create a New Topic (e.g., 'Linear Regression'):")
    with col2:
        existing_topic = st.selectbox("Or Add to Existing Topic:", [""] + available_topics)
        
    active_topic = new_topic if new_topic else existing_topic
    
    st.divider()
    
    source_type = st.radio("Select Source Type:", ["YouTube Video", "PDF Document"], horizontal=True)
    
    youtube_url = None
    uploaded_pdf = None
    
    if source_type == "YouTube Video":
        youtube_url = st.text_input("🔗 Enter YouTube Video URL:")
    else:
        uploaded_pdf = st.file_uploader("📄 Upload PDF Document", type=["pdf"])
    
    if st.button("Synthesize into Notes", type="primary"):
        if not active_topic:
            st.warning("Please provide a topic name!")
        elif source_type == "YouTube Video" and not youtube_url:
            st.warning("Please provide a YouTube URL!")
        elif source_type == "PDF Document" and not uploaded_pdf:
            st.warning("Please upload a PDF file!")
        else:
            with st.spinner("Extracting content..."):
                if source_type == "YouTube Video":
                    raw_text = ingestion.get_youtube_transcript(youtube_url)
                    source_identifier = youtube_url
                else:
                    raw_text = ingestion.get_pdf_text(uploaded_pdf)
                    source_identifier = uploaded_pdf.name
                
            if "Error" in raw_text:
                st.error(raw_text)
            else:
                is_duplicate = database.save_source(active_topic, raw_text, source_identifier)
                
                if is_duplicate:
                    st.info("You already added this exact source to your database!")
                else:
                    with st.spinner("AI is synthesizing notes and managing citations..."):
                        current_notes = database.get_latest_topic_note(active_topic)
                        updated_notes = llm_engine.process_master_pipeline(current_notes, raw_text, source_identifier)
                        database.save_topic_note(active_topic, updated_notes)
                            
                    st.success(f"✅ Source successfully integrated into: **{active_topic}**")

with tab2:
    st.subheader("Your Master Study Guides")
    
    if not available_topics:
        st.info("Your database is empty. Add a source in the first tab!")
    else:
        selected_topic = st.selectbox("Select a Topic to Review:", available_topics)
        
        if selected_topic:
            versions = database.get_topic_versions(selected_topic)
            
            if not versions:
                st.info("No notes found for this topic.")
            else:
                version_options = {f"Version {v[0]} (Created: {v[1][:16]})": v[0] for v in versions}
                selected_version_label = st.selectbox("⏳ Time Machine (Revision History):", list(version_options.keys()))
                
                selected_version_num = version_options[selected_version_label]
                master_note = database.get_specific_version(selected_topic, selected_version_num)
                
                # Upgrade to 4 columns to fit all the new buttons cleanly
                col1, col2, col3, col4 = st.columns([1, 1, 1, 1])
                
                with col1:
                    st.download_button(
                        label="⬇️ Download (.md)",
                        data=master_note if master_note else "Empty Document",
                        file_name=f"{selected_topic.replace(' ', '_')}_v{selected_version_num}.md",
                        mime="text/markdown",
                        use_container_width=True
                    )
                    
                with col2:
                    if master_note:
                        pdf_data = convert_md_to_pdf(master_note)
                        st.download_button(
                            label="📄 Download PDF",
                            data=pdf_data,
                            file_name=f"{selected_topic.replace(' ', '_')}_v{selected_version_num}.pdf",
                            mime="application/pdf",
                            use_container_width=True
                        )
                        
                with col3:
                    if master_note:
                        docx_data = convert_md_to_docx(master_note)
                        st.download_button(
                            label="📝 Download Word",
                            data=docx_data,
                            file_name=f"{selected_topic.replace(' ', '_')}_v{selected_version_num}.docx",
                            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                            use_container_width=True
                        )
                    
                with col4:
                    if st.button("🗑️ Delete Version", type="primary", use_container_width=True):
                        database.delete_specific_version(selected_topic, selected_version_num)
                        st.success(f"Version {selected_version_num} permanently deleted!")
                        st.rerun() 
                        
                st.divider()
                
                if master_note:
                    st.markdown(master_note)
                else:
                    st.warning("⚠️ This version is completely empty. The AI likely encountered a JSON parsing error. Please delete this version and try synthesizing again.")