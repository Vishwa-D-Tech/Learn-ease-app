#!/usr/bin/env python3
"""
Backend Server for React Frontend
---------------------------------
This Flask app:
  - Processes uploaded documents (PDF, DOCX, TXT)
  - Generates embeddings with SBERT
  - Summarizes and creates quizzes using Groq API
"""

import asyncio
import os
import json
import nltk
import pandas as pd
import numpy as np
from flask import Flask, request, jsonify
from flask_cors import CORS
from sentence_transformers import SentenceTransformer
from PyPDF2 import PdfReader
from docx import Document
from groq import Groq
from dotenv import load_dotenv

# -------------------------------------------------
# Setup & Configuration
# -------------------------------------------------
nltk.download('punkt', quiet=True)
load_dotenv()  # ✅ Load environment variables safely

GROQ_API_KEY = os.getenv("GROQ_API_KEY")
DOCUMENTS_FOLDER = os.getenv("DOCUMENTS_FOLDER", "./docs")
EMBEDDINGS_FILE = os.getenv("EMBEDDINGS_FILE", "embeddings_with_content.xlsx")

if not GROQ_API_KEY:
    raise ValueError("❌ GROQ_API_KEY not found. Please set it in your .env file.")

app = Flask(__name__)
CORS(app)

model = SentenceTransformer('all-MiniLM-L6-v2')
client = Groq(api_key=GROQ_API_KEY)
df = pd.DataFrame()

# -------------------------------------------------
# Summarization Functions
# -------------------------------------------------
def fully_summarize(text):
    try:
        prompt = f"Summarize concisely:\n{text}"
        result = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {"role": "system", "content": "You are an expert summarizer."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3,
            max_tokens=300
        )
        return result.choices[0].message.content.strip()
    except Exception as e:
        print(f"Error in summarization: {e}")
        return ""

# -------------------------------------------------
# Document Processing
# -------------------------------------------------
def extract_text_from_pdf(file_obj):
    reader = PdfReader(file_obj)
    return ''.join(page.extract_text() or '' for page in reader.pages)

def extract_text_from_docx(file_obj):
    doc = Document(file_obj)
    return '\n'.join(para.text for para in doc.paragraphs)

async def summarize_chunk(chunk):
    try:
        prompt = f"Summarize briefly: {chunk}"
        response = await asyncio.to_thread(lambda: client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {"role": "system", "content": "You are a concise summarizer."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3,
            max_tokens=50
        ))
        return response.choices[0].message.content.strip()
    except Exception as e:
        print(f"Error in chunk summarization: {e}")
        return ""

async def process_text(content, source_name="uploaded_file"):
    tokens = nltk.word_tokenize(content)
    chunks = [' '.join(tokens[i:i + 300]) for i in range(0, len(tokens), 300)]
    summaries = await asyncio.gather(*[summarize_chunk(c) for c in chunks])
    data = [{
        'fileName': f"{source_name}-part-{i+1}",
        'content': chunk,
        'summary': summary,
        'embeddings': model.encode(chunk).tolist()
    } for i, (chunk, summary) in enumerate(zip(chunks, summaries))]
    return pd.DataFrame(data)

# -------------------------------------------------
# API Routes
# -------------------------------------------------
@app.route('/upload', methods=['POST'])
async def upload_route():
    global df
    if 'file' not in request.files:
        return jsonify({"error": "No file uploaded"}), 400

    file = request.files['file']
    ext = file.filename.rsplit('.', 1)[-1].lower()

    if ext == 'pdf':
        content = extract_text_from_pdf(file)
    elif ext == 'docx':
        content = extract_text_from_docx(file)
    elif ext == 'txt':
        content = file.read().decode('utf-8')
    else:
        return jsonify({"error": "Unsupported file type"}), 400

    df = await process_text(content, file.filename)
    df.to_excel(EMBEDDINGS_FILE, index=False)

    return jsonify({"message": f"Processed {len(df)} chunks successfully."}), 200

@app.route('/chat', methods=['POST'])
def chat_route():
    data = request.get_json()
    user_input = data.get('query', '')
    if not user_input:
        return jsonify({"error": "No query provided"}), 400
    return jsonify({"answer": fully_summarize(user_input)})

@app.route('/quiz', methods=['GET'])
def quiz_route():
    if df.empty:
        return jsonify({"error": "No data available"}), 400
    summaries_text = "\n".join(df["summary"].dropna().tolist())
    return jsonify({"quiz": fully_summarize(summaries_text)})

# -------------------------------------------------
# Run Flask App
# -------------------------------------------------
if __name__ == "__main__":
    app.run(host='0.0.0.0', port=5000, debug=True)

