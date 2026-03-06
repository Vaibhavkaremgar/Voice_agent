"""
Flask Slot Booking Application
Handles candidate slot booking and LiveKit room/token generation
"""

from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
import sqlite3
from datetime import datetime
import uuid
import urllib.parse
import requests
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from livekit.api import AccessToken, VideoGrants
from init_database import ensure_schema, refresh_slot_window

app = Flask(__name__)
CORS(app)

# ===============================
# CONFIGURATION
# ===============================

LIVEKIT_URL = "ws://localhost:7880"
FRONTEND_MEET_URL = "http://localhost:3000"

LIVEKIT_API_KEY = "devkey"
LIVEKIT_API_SECRET = "devsecret_123456789012345678901234567890"

N8N_WEBHOOK_URL = "http://localhost:5678/webhook/slot-booked"

#  Gmail SMTP 
# Steps to get App Password:
# 1. Go to https://myaccount.google.com/security
# 2. Enable 2-Step Verification
# 3. Go to https://myaccount.google.com/apppasswords
# 4. Create app password  select "Mail"  copy the 16-char password
# 5. Paste it below (no spaces)
GMAIL_SENDER       = "vaibhavkar0009@gmail.com"
GMAIL_APP_PASSWORD = "qxtr jsmm omww aryk"

#  Default predefined opener questions 
# These are used ONLY if the booking page URL does not include &openers=...
# HR can override these per candidate by adding ?openers=Q1|Q2|Q3 to the link
DEFAULT_OPENER_QUESTIONS = [
    "Tell me about yourself and your background.",
    "Why are you interested in this role?",
    "Walk me through your most recent work experience.",
]

# ===============================
# DATABASE
# ===============================

def get_db():
    conn = sqlite3.connect('interview_slots.db')
    conn.row_factory = sqlite3.Row
    return conn

# ===============================
# LIVEKIT TOKEN
# ===============================

def generate_livekit_token(room_name, identity):
    token = (
        AccessToken(LIVEKIT_API_KEY, LIVEKIT_API_SECRET)
        .with_identity(identity)
        .with_grants(
            VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=True,
                can_subscribe=True
            )
        )
        .to_jwt()
    )
    return token

# ===============================
# EMAIL
# ===============================

def send_interview_email(candidate_name, candidate_email, slot_date, slot_time, meeting_link):
    """
    Sends a formatted HTML confirmation email to the candidate
    via Gmail SMTP using an App Password. No third-party service needed.
    """
    try:
        subject = "Your Interview Has Been Scheduled"

        body_plain = f"""
Hi {candidate_name},

Your interview has been successfully scheduled.

  Date : {slot_date}
  Time : {slot_time}
  Link : {meeting_link}

Please join using the link above. Make sure your microphone is working before joining.

Best regards,
HR Team
        """.strip()

        body_html = f"""
<!DOCTYPE html>
<html>
<body style="font-family:Arial,sans-serif;color:#333;max-width:600px;margin:auto;padding:24px;">
  <h2 style="color:#2c3e50;margin-bottom:4px;">Interview Scheduled &#10003;</h2>
  <p style="color:#777;margin-top:0;">You're all set for your upcoming interview.</p>
  <p>Hi <strong>{candidate_name}</strong>,</p>
  <p>Your interview slot has been confirmed. Here are the details:</p>
  <table style="border-collapse:collapse;width:100%;margin:20px 0;border:1px solid #e0e0e0;">
    <tr style="background:#f7f7f7;">
      <td style="padding:12px 16px;font-weight:bold;width:28%;border-bottom:1px solid #e0e0e0;">Date</td>
      <td style="padding:12px 16px;border-bottom:1px solid #e0e0e0;">{slot_date}</td>
    </tr>
    <tr>
      <td style="padding:12px 16px;font-weight:bold;border-bottom:1px solid #e0e0e0;">Time</td>
      <td style="padding:12px 16px;border-bottom:1px solid #e0e0e0;">{slot_time}</td>
    </tr>
    <tr style="background:#f7f7f7;">
      <td style="padding:12px 16px;font-weight:bold;">Meeting Link</td>
      <td style="padding:12px 16px;">
        <a href="{meeting_link}"
           style="display:inline-block;background:#2980b9;color:white;
                  padding:8px 18px;border-radius:4px;text-decoration:none;font-weight:bold;">
          Join Interview
        </a>
      </td>
    </tr>
  </table>
  <p><strong>Before you join:</strong></p>
  <ul style="line-height:1.8;">
    <li>Test your microphone in advance</li>
    <li>Join from a quiet environment</li>
    <li>Be ready 2 minutes before your scheduled time</li>
  </ul>
  <hr style="margin:30px 0;border:none;border-top:1px solid #eee;">
  <p style="font-size:12px;color:#aaa;text-align:center;">
    This is an automated message from the HR team. Please do not reply to this email.
  </p>
</body>
</html>
        """.strip()

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"]    = f"HR Team <{GMAIL_SENDER}>"
        msg["To"]      = candidate_email
        msg.attach(MIMEText(body_plain, "plain"))
        msg.attach(MIMEText(body_html,  "html"))

        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(GMAIL_SENDER, GMAIL_APP_PASSWORD)
            server.sendmail(GMAIL_SENDER, candidate_email, msg.as_string())

        print(f"✅ Interview email sent to {candidate_email}")
        return True

    except smtplib.SMTPAuthenticationError:
        print(f"❌ Gmail auth failed — check GMAIL_APP_PASSWORD in config")
        return False
    except Exception as e:
        print(f"❌ Failed to send email to {candidate_email}: {e}")
        return False

@app.route('/')
def booking_page():
    # Pull all candidate details from URL params HR embedded in the booking link
    # HR sends: ?name=John&email=john@x.com&resume=...&jd=...&openers=Q1|Q2|Q3
    raw_openers = request.args.get('openers', '').strip()
    # If HR didn't include openers in the link, fall back to server defaults
    if not raw_openers:
        raw_openers = "|".join(DEFAULT_OPENER_QUESTIONS)

    return render_template(
        'booking.html',
        email   = request.args.get('email',  ''),
        name    = request.args.get('name',   ''),
        resume  = request.args.get('resume', ''),
        jd      = request.args.get('jd',     ''),
        openers = raw_openers,
    )

@app.route('/api/available-slots', methods=['GET'])
def get_available_slots():
    try:
        conn = get_db()
        cursor = conn.cursor()
        ensure_schema(cursor)
        conn.commit()
        refresh_slot_window(cursor, conn)

        cursor.execute('''
            SELECT slot_id, slot_date, slot_time 
            FROM available_slots 
            WHERE is_booked = 0
            ORDER BY slot_date, slot_time
        ''')

        slots = [
            {
                'slot_id': row['slot_id'],
                'slot_date': row['slot_date'],
                'slot_time': row['slot_time']
            }
            for row in cursor.fetchall()
        ]

        conn.close()

        return jsonify({'success': True, 'slots': slots})

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/book-slot', methods=['POST'])
def book_slot():
    try:
        data = request.json

        slot_id         = data.get('slot_id')
        candidate_email = data.get('email')
        candidate_name  = data.get('name')
        resume_text     = data.get('resume', '')
        jd_text         = data.get('jd', '')
        # openers comes from the booking page (which got it from the HR booking URL)
        # pipe-separated string: "Tell me about yourself.|Why this role?|..."
        openers_raw     = data.get('openers', '')
        if not openers_raw.strip():
            openers_raw = "|".join(DEFAULT_OPENER_QUESTIONS)

        if not all([slot_id, candidate_email, candidate_name]):
            return jsonify({'success': False, 'error': 'Missing required fields'}), 400

        conn = get_db()
        cursor = conn.cursor()
        ensure_schema(cursor)
        conn.commit()
        refresh_slot_window(cursor, conn)

        cursor.execute(
            'SELECT * FROM available_slots WHERE slot_id = ? AND is_booked = 0',
            (slot_id,)
        )
        slot = cursor.fetchone()

        if not slot:
            conn.close()
            return jsonify({'success': False, 'error': 'Slot not available'}), 400

        room_name = f"interview-{uuid.uuid4().hex[:12]}"
        token     = generate_livekit_token(room_name, candidate_email)

        #  Build enriched meeting link 
        # Everything the bot and frontend need is embedded directly in the URL.
        # When candidate clicks the link, no extra DB lookup is needed.
        meeting_link = (
            f"{FRONTEND_MEET_URL}/custom"
            f"?liveKitUrl={urllib.parse.quote(LIVEKIT_URL, safe='')}"
            f"&token={token}"
            f"&name={urllib.parse.quote(candidate_name)}"
            f"&email={urllib.parse.quote(candidate_email)}"
            f"&resume={urllib.parse.quote(resume_text)}"
            f"&jd={urllib.parse.quote(jd_text)}"
            f"&openers={urllib.parse.quote(openers_raw)}"
        )

        #  Persist to DB 
        cursor.execute('''
            UPDATE available_slots 
            SET is_booked = 1,
                candidate_email = ?,
                candidate_name = ?,
                livekit_room_name = ?,
                livekit_token = ?,
                resume_text = ?,
                jd_text = ?,
                booked_at = ?
            WHERE slot_id = ?
        ''', (
            candidate_email,
            candidate_name,
            room_name,
            token,
            resume_text,
            jd_text,
            datetime.now().isoformat(),
            slot_id
        ))

        cursor.execute('''
            INSERT INTO interview_sessions 
            (slot_id, candidate_email, room_name, status)
            VALUES (?, ?, ?, 'scheduled')
        ''', (slot_id, candidate_email, room_name))

        conn.commit()
        conn.close()

        #  Send confirmation email to candidate 
        send_interview_email(
            candidate_name  = candidate_name,
            candidate_email = candidate_email,
            slot_date       = slot['slot_date'],
            slot_time       = slot['slot_time'],
            meeting_link    = meeting_link,
        )

        #  Push to n8n webhook 
        try:
            webhook_data = {
                'slot_id'         : slot_id,
                'candidate_email' : candidate_email,
                'candidate_name'  : candidate_name,
                'slot_date'       : slot['slot_date'],
                'slot_time'       : slot['slot_time'],
                'room_name'       : room_name,
                'token'           : token,
                'meeting_link'    : meeting_link,
                'resume'          : resume_text,
                'jd'              : jd_text,
                'opener_questions': openers_raw.split('|'),
            }
            requests.post(N8N_WEBHOOK_URL, json=webhook_data, timeout=5)
        except Exception as webhook_error:
            print(f"⚠️ n8n webhook error: {webhook_error}")

        return jsonify({
            'success'     : True,
            'message'     : 'Slot booked successfully',
            'room_name'   : room_name,
            'token'       : token,
            'meeting_link': meeting_link,
            'slot_date'   : slot['slot_date'],
            'slot_time'   : slot['slot_time'],
        })

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/room-info/<room_name>', methods=['GET'])
def get_room_info(room_name):
    """Get candidate info for a room (used by bot_manager)"""
    try:
        conn = get_db()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT candidate_name, candidate_email, resume_text, jd_text
            FROM available_slots
            WHERE livekit_room_name = ?
        ''', (room_name,))
        row = cursor.fetchone()
        conn.close()

        if row:
            return jsonify({
                'success': True,
                'name'   : row['candidate_name'],
                'email'  : row['candidate_email'],
                'resume' : row['resume_text'] or '',
                'jd'     : row['jd_text'] or '',
            })
        return jsonify({'success': False, 'error': 'Room not found'}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/health')
def health():
    return jsonify({'status': 'healthy', 'service': 'slot-booking-app'})

if __name__ == '__main__':
    print("🚀 Starting Slot Booking Application on port 5000...")
    print(f"📡 LiveKit URL: {LIVEKIT_URL}")
    print(f"🖥  Frontend URL: {FRONTEND_MEET_URL}")
    print(f"🔗 n8n Webhook: {N8N_WEBHOOK_URL}")
    print(f"📧 Email sender: {GMAIL_SENDER}")
    app.run(host='0.0.0.0', port=5000, debug=True)
