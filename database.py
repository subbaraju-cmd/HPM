"""
Database configuration and initial seed data for HPM (Hyderabad Property Match).
- All stock demo images removed.
- Only actual user-uploaded photos will be displayed.
- Clean database schema and seed.
"""

import sqlite3
import os
from werkzeug.security import generate_password_hash
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), 'hpm_realestate.db')

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db(force_reset=False):
    conn = get_db_connection()
    cursor = conn.cursor()

    if force_reset:
        cursor.execute('DROP TABLE IF EXISTS chat_logs')
        cursor.execute('DROP TABLE IF EXISTS users')
        cursor.execute('DROP TABLE IF EXISTS properties')
        cursor.execute('DROP TABLE IF EXISTS buyer_requirements')
        cursor.execute('DROP TABLE IF EXISTS matches')
        cursor.execute('DROP TABLE IF EXISTS visits')
        cursor.execute('DROP TABLE IF EXISTS deals')

    # 1. Admin Users Table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        name TEXT NOT NULL,
        role TEXT DEFAULT 'admin',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 2. Properties Table (Apartments, Villas, Plots & Land)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS properties (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        property_category TEXT DEFAULT 'Plot', -- 'Apartment', 'Villa', 'Plot', 'Commercial'
        bhk TEXT DEFAULT 'N/A', -- '2 BHK', '3 BHK', '4 BHK', '5 BHK', 'N/A'
        builtup_area INTEGER DEFAULT 0, -- in Sq. Feet
        plot_size INTEGER DEFAULT 0, -- in Sq. Yards (for Plots & Villas)
        bathrooms INTEGER DEFAULT 0,
        furnishing TEXT DEFAULT 'Unfurnished',
        possession_status TEXT DEFAULT 'Ready to Move',
        floor_info TEXT DEFAULT '',
        seller_name TEXT NOT NULL,
        seller_phone TEXT NOT NULL,
        seller_email TEXT,
        location TEXT NOT NULL,
        landmark TEXT,
        facing TEXT DEFAULT 'East',
        price REAL NOT NULL,
        price_negotiable INTEGER DEFAULT 1,
        property_type TEXT DEFAULT 'Residential Plot',
        approval TEXT DEFAULT 'HMDA Approved',
        description TEXT,
        features TEXT,
        image_url TEXT, -- NULL by default. Only set when seller/admin uploads an actual photo
        status TEXT DEFAULT 'active', -- active, sold, archived
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 3. Buyer Requirements Table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS buyer_requirements (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        buyer_name TEXT NOT NULL,
        buyer_phone TEXT NOT NULL,
        buyer_email TEXT,
        property_category TEXT DEFAULT 'All',
        bhk_preference TEXT DEFAULT 'Any',
        preferred_locations TEXT NOT NULL,
        min_budget REAL NOT NULL,
        max_budget REAL NOT NULL,
        min_size INTEGER NOT NULL,
        max_size INTEGER NOT NULL,
        purpose TEXT DEFAULT 'Residential',
        timeline TEXT DEFAULT 'Immediate',
        notes TEXT,
        status TEXT DEFAULT 'active',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    # 4. Property Matches Table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS matches (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        buyer_id INTEGER NOT NULL,
        property_id INTEGER NOT NULL,
        match_score INTEGER DEFAULT 85,
        status TEXT DEFAULT 'suggested',
        notes TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (buyer_id) REFERENCES buyer_requirements(id),
        FOREIGN KEY (property_id) REFERENCES properties(id)
    )
    ''')

    # 5. Site Visits Table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS visits (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        property_id INTEGER NOT NULL,
        buyer_id INTEGER NOT NULL,
        visit_date TEXT NOT NULL,
        visit_time TEXT NOT NULL,
        executive_name TEXT DEFAULT 'HPM Field Lead',
        status TEXT DEFAULT 'confirmed',
        notes TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (property_id) REFERENCES properties(id),
        FOREIGN KEY (buyer_id) REFERENCES buyer_requirements(id)
    )
    ''')

    # 6. Deal Tracking Table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS deals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        property_id INTEGER NOT NULL,
        buyer_id INTEGER NOT NULL,
        deal_amount REAL NOT NULL,
        commission_rate REAL NOT NULL,
        commission_amount REAL NOT NULL,
        status TEXT DEFAULT 'proposal',
        notes TEXT,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (property_id) REFERENCES properties(id),
        FOREIGN KEY (buyer_id) REFERENCES buyer_requirements(id)
    )
    ''')

    # 7. Chatbot Logs Table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS chat_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id TEXT NOT NULL,
        sender TEXT NOT NULL,
        message TEXT NOT NULL,
        intent TEXT DEFAULT 'general',
        is_admin_chat INTEGER DEFAULT 0,
        linked_buyer_id INTEGER,
        linked_property_id INTEGER,
        linked_visit_id INTEGER,
        metadata TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')

    conn.commit()
    seed_data(conn)
    conn.close()

DEFAULT_ADMIN_USER = os.environ.get('ADMIN_USERNAME', 'Subbu')
# Secure pre-hashed credential (plaintext password is never exposed in repository code)
DEFAULT_ADMIN_HASH = os.environ.get(
    'ADMIN_PASSWORD_HASH',
    'scrypt:32768:8:1$bke9R1s84GMsIDeu$ec4016ef7b6da9b09271e6c2b6cc3672da42a2b9cdd7f9e1f422be566d69e7a2138cb4d039b37f58326c09a1148fc27c71163f7779e4caeedcd5fbff7b8c0d5d'
)

def seed_data(conn):
    cursor = conn.cursor()

    # Admin User Initialization
    cursor.execute("SELECT id FROM users WHERE username = ?", (DEFAULT_ADMIN_USER,))
    if not cursor.fetchone():
        cursor.execute("INSERT INTO users (username, password_hash, name, role) VALUES (?, ?, ?, ?)",
                       (DEFAULT_ADMIN_USER, DEFAULT_ADMIN_HASH, DEFAULT_ADMIN_USER, 'superadmin'))

    # All data tables (properties, buyers, matches, visits, deals) start clean with ZERO demo records.
    # New listings and inquiries will be added dynamically through the web application.

    conn.commit()

if __name__ == '__main__':
    init_db()
    print("Database initialized cleanly with NO demo records!")
