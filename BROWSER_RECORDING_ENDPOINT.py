"""
Add this to bot_manager.py to receive browser recordings
"""

from flask import request
import os

@app.route('/upload-recording', methods=['POST'])
def upload_recording():
    """Receive video recording from browser"""
    try:
        video_file = request.files.get('video')
        room_name = request.form.get('room_name')
        
        if not video_file or not room_name:
            return {'error': 'Missing video or room_name'}, 400
        
        # Save to recordings directory
        recordings_dir = 'recordings'
        os.makedirs(recordings_dir, exist_ok=True)
        
        filepath = os.path.join(recordings_dir, f"{room_name}_browser.webm")
        video_file.save(filepath)
        
        print(f"✅ Browser recording saved: {filepath}")
        return {'success': True, 'filepath': filepath}, 200
        
    except Exception as e:
        print(f"ERROR: Failed to save browser recording: {e}")
        return {'error': str(e)}, 500
