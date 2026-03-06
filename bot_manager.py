"""
Bot Manager Service
Auto-joins AI bot immediately when candidate joins
NO TIME RESTRICTIONS
"""

from flask import Flask, request, jsonify
from flask_cors import CORS
import json
import sqlite3
from datetime import datetime
import subprocess
import threading
import os
import sys
from pathlib import Path

app = Flask(__name__)
CORS(app)
app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024  # 500 MB max upload

# ===============================
# CONFIGURATION
# ===============================

LIVEKIT_API_KEY = "devkey"
BOT_SCRIPT_PATH = "livekit-python-agent/test_connect.py"
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
MAX_CONCURRENT_INTERVIEWS = 2  # Limit for 8GB RAM system

# ===============================
# CONCURRENCY TRACKING
# ===============================

active_bots = {}  # {room_name: process_pid}
active_bots_lock = threading.Lock()


# ===============================
# DATABASE
# ===============================

def get_db():
    conn = sqlite3.connect('interview_slots.db')
    conn.row_factory = sqlite3.Row
    return conn


# ===============================
# WEBHOOK VALIDATION (DEV MODE)
# ===============================

def validate_webhook_signature(request):
    # In development allow all
    return True


# ===============================
# BOT LAUNCHER
# ===============================

def get_active_bot_count():
    """Clean up dead processes and return active count"""
    with active_bots_lock:
        dead_rooms = []
        for room, pid in active_bots.items():
            try:
                # Check if process is still running
                process = subprocess.Popen(['tasklist', '/FI', f'PID eq {pid}'], 
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                output, _ = process.communicate()
                if str(pid) not in output.decode():
                    dead_rooms.append(room)
            except:
                dead_rooms.append(room)
        
        for room in dead_rooms:
            print(f"🧹 Cleaning up finished bot for room: {room}")
            del active_bots[room]
        
        return len(active_bots)


def launch_bot(room_name, resume_text, jd_text, openers_text=''):
    try:
        bot_script_abs = os.path.join(PROJECT_ROOT, BOT_SCRIPT_PATH)
        cmd = [
            sys.executable,
            '-u',
            bot_script_abs,
            '--room',    room_name,
            '--resume',  resume_text,
            '--jd',      jd_text,
            '--openers', openers_text,
        ]

        print(f"🤖 Launching bot:")
        print(" ".join(cmd))

        process = subprocess.Popen(
            cmd,
            cwd=PROJECT_ROOT,
            stdout=None,
            stderr=None,
            text=True
        )

        with active_bots_lock:
            active_bots[room_name] = process.pid

        print(f"✅ Bot launched for room: {room_name} (PID: {process.pid})")
        print(f"📊 Active interviews: {len(active_bots)}/{MAX_CONCURRENT_INTERVIEWS}")
        return process.pid

    except Exception as e:
        print(f"❌ Error launching bot: {e}")
        return None


# ===============================
# LIVEKIT WEBHOOK
# ===============================

@app.route('/webhook/livekit', methods=['POST'])
def livekit_webhook():
    try:
        if not validate_webhook_signature(request):
            return jsonify({'error': 'Invalid signature'}), 401

        data = request.json
        event_type = data.get('event')

        print(f"📨 Received webhook: {event_type}")

        if event_type == 'participant_joined':
            room_name = data.get('room', {}).get('name')
            participant = data.get('participant', {})
            participant_identity = participant.get('identity')

            print(f"👤 Participant joined: {participant_identity} in room {room_name}")

            # Ignore bot joins
            if participant_identity and participant_identity.startswith('bot-'):
                print("⏭️ Bot joined event ignored")
                return jsonify({'status': 'bot_event_ignored'})

            # Lookup interview session
            conn = get_db()
            cursor = conn.cursor()

            cursor.execute('''
                SELECT s.slot_id, s.resume_text, s.jd_text,
                       sess.session_id, sess.bot_joined
                FROM available_slots s
                JOIN interview_sessions sess ON s.slot_id = sess.slot_id
                WHERE s.livekit_room_name = ?
            ''', (room_name,))

            result = cursor.fetchone()

            if not result:
                print(f"❓ No session found for room: {room_name}")
                conn.close()
                return jsonify({'status': 'session_not_found'})

            session_id           = result['session_id']
            resume_text          = result['resume_text'] or ''
            jd_text              = result['jd_text'] or ''
            bot_already_joined   = result['bot_joined']

            if bot_already_joined:
                print(f"⏭️ Bot already joined for session {session_id}")
                conn.close()
                return jsonify({'status': 'bot_already_joined'})

            # Check concurrency limit
            active_count = get_active_bot_count()
            if active_count >= MAX_CONCURRENT_INTERVIEWS:
                print(f"⚠️ Concurrency limit reached ({active_count}/{MAX_CONCURRENT_INTERVIEWS})")
                conn.close()
                return jsonify({
                    'status': 'capacity_full',
                    'message': f'Maximum {MAX_CONCURRENT_INTERVIEWS} concurrent interviews in progress'
                }), 503

            print("🟢 Auto-launching bot immediately (NO TIME CHECK)")

            def launch_bot_async():
                # openers are stored in the DB as pipe-separated via slot_booking_app
                # We read them back here so bot gets them even if link params differ
                bot_pid = launch_bot(room_name, resume_text, jd_text)

                if bot_pid:
                    conn_inner = get_db()
                    cursor_inner = conn_inner.cursor()
                    cursor_inner.execute('''
                        UPDATE interview_sessions
                        SET bot_joined = 1,
                            interview_started = ?,
                            status = 'in_progress'
                        WHERE session_id = ?
                    ''', (datetime.now().isoformat(), session_id))
                    conn_inner.commit()
                    conn_inner.close()

            thread = threading.Thread(target=launch_bot_async)
            thread.daemon = True
            thread.start()

            conn.close()

            return jsonify({'status': 'bot_launched', 'room': room_name})

        elif event_type == 'participant_left':
            print(f"👋 Participant left: {data.get('participant', {}).get('identity')}")

        elif event_type == 'room_finished':
            print(f"🏁 Room finished: {data.get('room', {}).get('name')}")

        return jsonify({'status': 'received'})

    except Exception as e:
        print(f"❌ Webhook error: {e}")
        return jsonify({'error': str(e)}), 500


# ===============================
# END INTERVIEW API
# ===============================

@app.route('/api/end-interview', methods=['POST'])
def end_interview():
    try:
        data = request.json
        room_name = data.get('room_name')
        transcript = data.get('transcript', '')
        score = data.get('score', 0)

        if not room_name:
            return jsonify({'error': 'room_name required'}), 400

        conn = get_db()
        cursor = conn.cursor()

        cursor.execute('''
            UPDATE interview_sessions
            SET interview_ended = ?,
                transcript = ?,
                score = ?,
                status = 'completed'
            WHERE room_name = ?
        ''', (datetime.now().isoformat(), transcript, score, room_name))

        conn.commit()
        conn.close()

        print(f"✅ Interview ended for room: {room_name}, Score: {score}")

        return jsonify({'success': True})

    except Exception as e:
        print(f"❌ Error ending interview: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/health')
def health():
    return jsonify({'status': 'healthy', 'service': 'bot-manager'})


def _load_latest_session_transcript(room_name: str):
    sessions_dir = Path(PROJECT_ROOT) / "sessions"
    if not sessions_dir.exists():
        return None

    newest = None
    newest_mtime = -1.0
    for session_file in sessions_dir.glob("*.json"):
        try:
            mtime = session_file.stat().st_mtime
            if mtime > newest_mtime:
                with open(session_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if data.get("room_name") == room_name:
                    newest = data
                    newest_mtime = mtime
        except Exception:
            continue

    if not newest:
        return None

    transcript = newest.get("transcript", [])
    if not isinstance(transcript, list):
        transcript = []

    return {
        "source": "session",
        "session_id": newest.get("session_id"),
        "saved_at": newest.get("saved_at"),
        "transcript": transcript,
    }


def _load_db_transcript(room_name: str):
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT transcript, interview_ended
            FROM interview_sessions
            WHERE room_name = ?
            ORDER BY interview_ended DESC
            LIMIT 1
            """,
            (room_name,),
        )
        row = cursor.fetchone()
        conn.close()

        if not row:
            return None

        transcript = row["transcript"]
        if not transcript:
            return None

        try:
            parsed = json.loads(transcript)
            if isinstance(parsed, list):
                return {
                    "source": "database",
                    "saved_at": row["interview_ended"],
                    "transcript": parsed,
                }
        except Exception:
            return {
                "source": "database",
                "saved_at": row["interview_ended"],
                "transcript_text": transcript,
            }
    except Exception:
        return None


@app.route('/api/transcript/live', methods=['GET'])
def get_live_transcript():
    room_name = request.args.get('room_name', '').strip()
    if not room_name:
        return jsonify({'error': 'room_name required'}), 400

    room_name = os.path.basename(room_name)

    session_payload = _load_latest_session_transcript(room_name)
    if session_payload:
        return jsonify({'success': True, **session_payload})

    db_payload = _load_db_transcript(room_name)
    if db_payload:
        return jsonify({'success': True, **db_payload})

    return jsonify({'success': True, 'source': 'none', 'transcript': []})


@app.route('/upload-recording', methods=['POST'])
def upload_recording():
    """
    Receive video recording from browser (BrowserRecorder.tsx).
    Supports two modes:
      1. Full upload  — single POST with complete webm blob (small files)
      2. Chunked upload — POST with chunk_index + total_chunks (large files)
    Final file saved to: recordings/{room_name}_browser.webm
    """
    try:
        video_file = request.files.get('video')
        room_name  = request.form.get('room_name', '').strip()

        if not video_file or not room_name:
            return jsonify({'error': 'Missing video or room_name'}), 400

        # Sanitise room_name so it can't escape the recordings dir
        room_name = os.path.basename(room_name)

        recordings_dir = os.path.join(PROJECT_ROOT, 'recordings')
        os.makedirs(recordings_dir, exist_ok=True)

        chunk_index  = request.form.get('chunk_index')
        total_chunks = request.form.get('total_chunks')

        if chunk_index is not None:
            #  CHUNKED MODE: save each chunk individually 
            # Finalization (assembly) is done by /upload-recording/finalize
            chunk_index = int(chunk_index)
            chunk_path  = os.path.join(recordings_dir, f"{room_name}_chunk_{chunk_index:04d}.webm")
            video_file.save(chunk_path)
            size_kb = os.path.getsize(chunk_path) / 1024
            print(f"📦 Chunk {chunk_index} saved for room: {room_name} ({size_kb:.1f} KB)")
            return jsonify({'success': True, 'chunk': chunk_index}), 200

        else:
            #  FULL UPLOAD MODE (single blob) 
            final_path = os.path.join(recordings_dir, f"{room_name}_browser.webm")
            video_file.save(final_path)
            size_mb = os.path.getsize(final_path) / (1024 * 1024)
            print(f"✅ Browser recording saved: {final_path} ({size_mb:.1f} MB)")
            return jsonify({'success': True, 'filepath': final_path, 'size_mb': round(size_mb, 1)}), 200

    except Exception as e:
        print(f"ERROR: Failed to save browser recording: {e}")
        import traceback; traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/upload-recording/finalize', methods=['POST'])
def finalize_recording():
    """
    Called by BrowserRecorder after all chunks are uploaded.
    Assembles chunks into final .webm file.
    """
    try:
        data = request.json or {}
        room_name   = os.path.basename(data.get('room_name', '').strip())
        total_chunks = int(data.get('total_chunks', 0))

        if not room_name or total_chunks == 0:
            return jsonify({'error': 'room_name and total_chunks required'}), 400

        recordings_dir = os.path.join(PROJECT_ROOT, 'recordings')
        final_path = os.path.join(recordings_dir, f"{room_name}_browser.webm")

        missing = []
        with open(final_path, 'wb') as final:
            for i in range(total_chunks):
                cp = os.path.join(recordings_dir, f"{room_name}_chunk_{i:04d}.webm")
                if os.path.exists(cp):
                    with open(cp, 'rb') as cf:
                        final.write(cf.read())
                    os.remove(cp)
                else:
                    missing.append(i)
                    print(f"WARNING: Missing chunk {i} for room {room_name}")

        size_mb = round(os.path.getsize(final_path) / (1024 * 1024), 1)
        print(f"✅ Browser recording assembled: {final_path} ({size_mb} MB) | missing chunks: {missing}")
        return jsonify({'success': True, 'size_mb': size_mb, 'missing_chunks': missing}), 200

    except Exception as e:
        print(f"ERROR: Failed to finalize recording: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/upload-recording/status', methods=['GET'])
def upload_recording_status():
    """Check if a recording exists for a given room."""
    room_name = request.args.get('room_name', '').strip()
    if not room_name:
        return jsonify({'error': 'room_name required'}), 400
    room_name  = os.path.basename(room_name)
    recordings_dir = os.path.join(PROJECT_ROOT, 'recordings')
    path = os.path.join(recordings_dir, f"{room_name}_browser.webm")
    exists = os.path.exists(path)
    size_mb = round(os.path.getsize(path) / (1024 * 1024), 1) if exists else 0
    return jsonify({'exists': exists, 'size_mb': size_mb, 'path': path if exists else None})


@app.route('/upload-recording/egress', methods=['POST'])
def upload_egress_recording():
    """
    Receive server-side LiveKit egress recording and save it alongside browser recording.
    Final file saved to: recordings/{room_name}_egress.mp4
    """
    try:
        video_file = request.files.get('video')
        room_name = request.form.get('room_name', '').strip()

        if not video_file or not room_name:
            return jsonify({'error': 'Missing video or room_name'}), 400

        room_name = os.path.basename(room_name)
        recordings_dir = os.path.join(PROJECT_ROOT, 'recordings')
        os.makedirs(recordings_dir, exist_ok=True)

        final_path = os.path.join(recordings_dir, f"{room_name}_egress.mp4")
        video_file.save(final_path)
        size_mb = os.path.getsize(final_path) / (1024 * 1024)

        print(f"✅ Egress recording saved: {final_path} ({size_mb:.1f} MB)")
        return jsonify({'success': True, 'filepath': final_path, 'size_mb': round(size_mb, 1)}), 200

    except Exception as e:
        print(f"ERROR: Failed to save egress recording: {e}")
        import traceback; traceback.print_exc()
        return jsonify({'error': str(e)}), 500


if __name__ == '__main__':
    print("🤖 Starting Bot Manager Service on port 5001...")
    print(f"📍 Bot script path: {BOT_SCRIPT_PATH}")
    print("🚀 Time restriction disabled — bot joins immediately")
    app.run(host='0.0.0.0', port=5001, debug=True)
