import sqlite3
import hashlib
from datetime import datetime

DB_NAME = "knowledge_base.db"

def get_connection():
    return sqlite3.connect(DB_NAME)

def init_db():
    with get_connection() as conn:
        cursor = conn.cursor()
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic_name TEXT NOT NULL,
                source_hash TEXT UNIQUE NOT NULL,
                metadata_url TEXT
            )
        """)
        
        # UPGRADED: Added a 'version' column to track history
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS topic_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic_name TEXT NOT NULL,
                version INTEGER NOT NULL,
                content_markdown TEXT NOT NULL,
                timestamp DATETIME NOT NULL
            )
        """)
        conn.commit()

def calculate_text_hash(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()

def save_source(topic_name, text_content, metadata_url):
    source_hash = calculate_text_hash(text_content)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM sources WHERE source_hash = ?", (source_hash,))
        if cursor.fetchone():
            return True # Duplicate
            
        cursor.execute("""
            INSERT INTO sources (topic_name, source_hash, metadata_url)
            VALUES (?, ?, ?)
        """, (topic_name, source_hash, metadata_url))
        conn.commit()
        return False

def save_topic_note(topic_name, new_markdown):
    """Calculates the next version number and saves a new copy."""
    with get_connection() as conn:
        cursor = conn.cursor()
        # Find the highest version number currently existing for this topic
        cursor.execute("SELECT MAX(version) FROM topic_notes WHERE topic_name = ?", (topic_name,))
        result = cursor.fetchone()
        next_version = (result[0] or 0) + 1
        
        cursor.execute("""
            INSERT INTO topic_notes (topic_name, version, content_markdown, timestamp)
            VALUES (?, ?, ?, ?)
        """, (topic_name, next_version, new_markdown, datetime.now()))
        conn.commit()

def get_latest_topic_note(topic_name):
    """Pulls only the most recent version of the notes for synthesis."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT content_markdown FROM topic_notes 
            WHERE topic_name = ? 
            ORDER BY version DESC LIMIT 1
        """, (topic_name,))
        result = cursor.fetchone()
        return result[0] if result else ""

def get_topic_versions(topic_name):
    """Fetches a list of all saved versions for the Time Machine UI."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT version, timestamp FROM topic_notes 
            WHERE topic_name = ? 
            ORDER BY version DESC
        """, (topic_name,))
        return cursor.fetchall()

def get_specific_version(topic_name, version_num):
    """Pulls a specific historical version of the notes."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT content_markdown FROM topic_notes 
            WHERE topic_name = ? AND version = ?
        """, (topic_name, version_num))
        result = cursor.fetchone()
        return result[0] if result else ""

def get_all_topics():
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT topic_name FROM sources")
        return [row[0] for row in cursor.fetchall()]

def delete_specific_version(topic_name, version_num):
    """Permanently deletes a specific version AND clears the latest source hash."""
    with get_connection() as conn:
        cursor = conn.cursor()
        
        # 1. Delete the bad notes version from the Time Machine
        cursor.execute("""
            DELETE FROM topic_notes 
            WHERE topic_name = ? AND version = ?
        """, (topic_name, version_num))
        
        # 2. Delete the most recently added source hash for this topic
        # This makes the engine "forget" it saw the video, allowing you to re-ingest it immediately
        cursor.execute("""
            DELETE FROM sources 
            WHERE id = (SELECT MAX(id) FROM sources WHERE topic_name = ?)
        """, (topic_name,))
        
        conn.commit()