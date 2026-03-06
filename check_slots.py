import sqlite3

conn = sqlite3.connect('interview_slots.db')
cursor = conn.cursor()

cursor.execute("SELECT slot_date, slot_time, is_booked FROM available_slots ORDER BY slot_date, slot_time")
rows = cursor.fetchall()

for r in rows:
    print(r)

conn.close()
