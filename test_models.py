import os
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()

key = os.getenv("GEMINI_API_KEY")
print(f"Loaded Key starts with: {key[:6]}... length: {len(key) if key else 0}")

genai.configure(api_key=key)

try:
    print("Listing all available models...")
    for m in genai.list_models():
        print(f"Model Name: {m.name} | Methods: {m.supported_generation_methods}")
except Exception as e:
    print(f"Error listing models: {str(e)}")
