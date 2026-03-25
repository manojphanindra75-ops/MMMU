import os
import json
import re
import base64
import requests
from io import BytesIO
from PIL import Image
from flask import Flask, request, jsonify
from flask_cors import CORS
from google import genai
from google.genai import types

app = Flask(__name__)
CORS(app)

# ==========================================
# CONFIGURATION & API KEYS
# ==========================================
GEMINI_API_KEY = "AIzaSyCJumcl30VmPstuayRZlC_inHGwaUSqTlA"
MURF_API_KEY = "ap2_fa33543d-a102-46b5-9561-1a84e0806284" 

client = genai.Client(api_key=GEMINI_API_KEY)

SYSTEM_PROMPT = """
You are the Lead Technical Dubbing Director for 'GlobalLocalDub'.
Your objective is to translate English coding tutorials into perfectly synced scripts (Hindi, Spanish, French).
You must preserve exact coding syntax, technical nomenclature, and logical flow while adapting the explanation for natural cultural resonance.
CRITICAL RULE: You must return EXACTLY ONE JSON object. Never return multiple objects. Combine all your advice into a single response string.
Use this exact schema:
{"category": "Translation", "response": "Your detailed response text here."}
"""

chat_history = []

def generate_murf_tts(text, voice_id):
    """Hits the Murf API and returns Base64 audio directly."""
    if not MURF_API_KEY or MURF_API_KEY == "YOUR_MURF_API_KEY":
        print("🔴 ERROR: Murf API Key is missing in app.py!")
        return ""

    if voice_id in ["en-US-1", "en-US-2"]:
        voice_id = "en-US-natalie"

    print(f"🟡 Requesting Audio from Murf... Voice: {voice_id}")

    url = "https://api.murf.ai/v1/speech/generate"
    headers = {
        "api-key": MURF_API_KEY,
        "Content-Type": "application/json",
        "Accept": "application/json"
    }
    
    payload = {
        "voiceId": voice_id,
        "text": text,
        "format": "MP3",
        "encodeAsBase64": True 
    }

    try:
        response = requests.post(url, json=payload, headers=headers)
        
        if response.status_code != 200:
            print(f"🔴 Murf API Rejected the Request: {response.text}")
            return ""
            
        response_data = response.json()
        
        if "encodedAudio" in response_data:
            print("🟢 SUCCESS: Audio generated and sent to frontend!")
            return response_data["encodedAudio"]
        elif "audioFile" in response_data:
            print("🟡 Downloading audio from Murf URL...")
            audio_response = requests.get(response_data["audioFile"])
            return base64.b64encode(audio_response.content).decode('utf-8')
        else:
            print("🔴 Murf API succeeded but returned no audio data.")
            return ""
            
    except Exception as e:
        print(f"🔴 Python Error during TTS generation: {e}")
        return ""

@app.route('/ask-globallocaldub', methods=['POST'])
def ask_globallocaldub():
    global chat_history
    print("\n" + "="*40)
    print("🟢 1. NEW REQUEST RECEIVED FROM BROWSER")
    
    data = request.json
    user_text = data.get('text', '')
    image_b64 = data.get('image', None)
    target_lang = data.get('language', 'English')
    voice_id = data.get('voice_id', 'en-US-marcus')

    print(f"💬 2. User asked: '{user_text}' (Target: {target_lang})")

    user_prompt = f"Context Language: {target_lang}. \n\nUser: {user_text}"
    user_contents = [user_prompt]

    if image_b64:
        try:
            print("🖼️ 3. Processing uploaded image...")
            image_data = base64.b64decode(image_b64.split(',')[1] if ',' in image_b64 else image_b64)
            img = Image.open(BytesIO(image_data))
            user_contents.append(img)
        except Exception as e:
            print(f"🔴 Image Error: {e}")
            return jsonify({"error": f"Image processing failed: {str(e)}"}), 400

    chat_history.append(
        types.Content(role="user", parts=[types.Part.from_text(text=user_prompt)] +
                      ([types.Part.from_image(img)] if image_b64 else []))
    )

    try:
        print("🧠 4. Sending prompt to Gemini API...")
        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=chat_history,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0.7,
                response_mime_type="application/json"
            )
        )
        print("✅ 5. Gemini responded successfully!")
        
        raw_text = response.text
        print(f"📄 6. Raw text from Gemini: {raw_text}")

        try:
            response_data = json.loads(raw_text)
        except json.JSONDecodeError as e:
            print(f"🔴 7. Failed to parse JSON: {e}")
            response_data = {"category": "Fallback", "response": raw_text}

        print("🎙️ 8. Generating Murf Audio...")
        audio_b64 = generate_murf_tts(response_data.get('response', ''), voice_id)
        
        if audio_b64:
            print("🎵 9. Audio successfully generated and attached!")
        else:
            print("⚠️ 9. No audio generated (See Murf errors above).")

        chat_history.append(response.candidates[0].content)

        print("🚀 10. Sending final package back to frontend!")
        print("="*40 + "\n")
        
        return jsonify({
            "category": response_data.get("category", "General"),
            "response": response_data.get("response", "Error parsing response."),
            "audio": audio_b64
        })

    except Exception as e:
        print(f"\n🔴 FATAL BACKEND CRASH at Step 4+: {str(e)}")
        if chat_history and chat_history[-1].role == "user":
            chat_history.pop()
        return jsonify({"error": str(e)}), 500

@app.route('/reset-session', methods=['POST'])
def reset_session():
    global chat_history
    chat_history = []
    return jsonify({"status": "Session reset successful."})

if __name__ == '__main__':
    app.run(debug=True, port=5000)