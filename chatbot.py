"""
AI & Guided Real Estate Chatbot Engine for Hyderabad Property Match (HPM).

Supports:
- Natural-language intent & entity extraction (INR Lakhs/Crores, BHK, Hyderabad localities, categories, facing, sizes)
- Multi-turn guided state machine stored in Flask session
- Property Search & Recommendations
- Buyer Requirement Capture (+ automatic matching in `matches` table)
- Seller Property Listing Intake
- Site Visit Booking (+ automatic buyer record linking in `buyer_requirements` & `visits`)
- Commission Calculation (reusing HPM 2% < 1 Cr / 1% >= 1 Cr per side rule) & FAQ
- Admin operational commands (protected by admin session check)
- Optional external LLM enhancement via GEMINI_API_KEY / OPENAI_API_KEY with automatic rule-based fallback
"""

import json
import os
import re
import urllib.request
import urllib.error
from datetime import datetime, timedelta
from database import get_db_connection

HYDERABAD_LOCATIONS = [
    'Kokapet', 'Gachibowli', 'Tellapur', 'Kondapur', 'Kompally',
    'Miyapur', 'Manikonda', 'Patancheru', 'Shamshabad', 'Mokila',
    'Kollur', 'Narsingi', 'Puppalguda', 'Financial District',
    'Hitec City', 'Madhapur', 'Jubilee Hills', 'Banjara Hills',
    'Bachupally', 'Shankarpally', 'Medchal', 'Nallagandla', 'Attapur',
    'LB Nagar', 'Uppal', 'Adibatla', 'Tukkuguda', 'Maheshwaram'
]

DEFAULT_QUICK_REPLIES = [
    {"label": "Find a Property", "value": "Find a Property"},
    {"label": "Post Buyer Requirement", "value": "Post Buyer Requirement"},
    {"label": "List My Property", "value": "List My Property"},
    {"label": "Book a Site Visit", "value": "Book a Site Visit"},
    {"label": "Commission Calculator", "value": "Commission Calculator"},
    {"label": "Talk to Support / FAQ", "value": "Talk to Support / FAQ"},
]

ADMIN_QUICK_REPLIES = [
    {"label": "Show Pending Visits", "value": "show pending visits"},
    {"label": "Today's Buyer Leads", "value": "today's buyer leads"},
    {"label": "Deal Summary", "value": "deal summary"},
]


def currency_inr(value):
    """Format INR currency consistently with HPM helper."""
    try:
        val = float(value)
        if val >= 10000000:
            cr = val / 10000000
            return f"₹ {int(cr)} Cr" if f"{cr:.2f}".endswith('.00') else f"₹ {cr:.2f}".rstrip('0').rstrip('.') + " Cr"
        elif val >= 100000:
            lakh = val / 100000
            return f"₹ {int(lakh)} Lakhs" if f"{lakh:.2f}".endswith('.00') else f"₹ {lakh:.2f}".rstrip('0').rstrip('.') + " Lakhs"
        else:
            return f"₹ {val:,.0f}"
    except (ValueError, TypeError):
        return str(value)


def calculate_commission(price):
    """Below 1 Crore = 2%, 1 Crore and Above = 1%."""
    try:
        val = float(price)
        rate = 1.0 if val >= 10000000 else 2.0
        amount = (val * rate) / 100.0
        return rate, amount
    except (ValueError, TypeError):
        return 2.0, 0.0


def parse_inr_amounts(text):
    """
    Parse INR prices/budgets from natural text.
    Examples: '80L', '80 lakhs', '1.5 Cr', '80L to 1.5Cr', '1-3 Cr', '50-80L', '9000000', '₹1,20,00,000'.
    Returns list of float values in INR.
    """
    if not text:
        return []

    cleaned = text.replace(',', '').replace('₹', ' ').strip()

    # Check compact hyphenated/range format with trailing unit, e.g. "50-80L", "1-3 Cr", "80 to 100 lakhs"
    range_unit_match = re.search(
        r'(\d+(?:\.\d+)?)\s*(?:-|to|–)\s*(\d+(?:\.\d+)?)\s*(cr|crore|crores|l|lac|lacs|lakh|lakhs)\b',
        cleaned,
        re.IGNORECASE
    )
    if range_unit_match:
        v1 = float(range_unit_match.group(1))
        v2 = float(range_unit_match.group(2))
        unit = range_unit_match.group(3).lower()
        mult = 10000000.0 if unit.startswith('cr') else 100000.0
        return [v1 * mult, v2 * mult]

    amounts = []
    # Match explicit numbers with optional units
    pattern = re.compile(
        r'(\d+(?:\.\d+)?)\s*(cr|crore|crores|l|lac|lacs|lakh|lakhs|k)?\b',
        re.IGNORECASE
    )
    for m in pattern.finditer(cleaned):
        num_str = m.group(1)
        unit = (m.group(2) or '').lower()
        num = float(num_str)
        if unit.startswith('cr'):
            amounts.append(num * 10000000.0)
        elif unit in ('l', 'lac', 'lacs', 'lakh', 'lakhs'):
            amounts.append(num * 100000.0)
        elif unit == 'k':
            if num >= 100:
                amounts.append(num * 1000.0)
        else:
            # Bare large numbers >= 100,000 are likely INR prices (skip 2 BHK, 300 sq yds, property #1)
            if num >= 100000:
                amounts.append(num)
    return amounts


def extract_phone(text):
    """Extract and validate an Indian/international phone number (10 to 13 digits)."""
    if not text:
        return None
    # Remove spaces, hyphens, parentheses, leading +
    digits = re.sub(r'\D', '', text)
    if len(digits) == 10 and digits[0] in '6789012345':
        return digits
    if len(digits) == 11 and digits.startswith('0'):
        return digits[1:]
    if len(digits) == 12 and digits.startswith('91'):
        return digits[2:]
    if 10 <= len(digits) <= 13:
        return digits
    return None


def is_valid_phone(text):
    digits = re.sub(r'\D', '', text or '')
    return 10 <= len(digits) <= 13


def is_skip(text):
    return (text or '').strip().lower() in ('skip', 'none', 'na', 'n/a', 'no', '-', 'pass')


def normalize_visit_date(text):
    """Normalize dates like 'tomorrow', 'today', 'this saturday', '2026-12-20'."""
    raw = (text or '').strip()
    low = raw.lower()
    today = datetime.now().date()
    if low == 'today':
        return today.strftime('%Y-%m-%d')
    if low == 'tomorrow':
        return (today + timedelta(days=1)).strftime('%Y-%m-%d')
    if 'saturday' in low:
        days_ahead = (5 - today.weekday()) % 7
        if days_ahead == 0:
            days_ahead = 7
        return (today + timedelta(days=days_ahead)).strftime('%Y-%m-%d')
    if 'sunday' in low:
        days_ahead = (6 - today.weekday()) % 7
        if days_ahead == 0:
            days_ahead = 7
        return (today + timedelta(days=days_ahead)).strftime('%Y-%m-%d')
    return raw


def extract_entities(text):
    """Extract real estate entities (category, bhk, location, facing, budget, size, property_id) from text."""
    entities = {}
    low = (text or '').lower()

    # Category
    if any(w in low for w in ('apartment', 'apartments', 'flat', 'flats', 'penthouse')):
        entities['category'] = 'Apartment'
    elif any(w in low for w in ('villa', 'villas', 'triplex', 'duplex', 'independent house')):
        entities['category'] = 'Villa'
    elif any(w in low for w in ('plot', 'plots', 'land', 'open land', 'square yard', 'sq yd', 'sq.yd')):
        entities['category'] = 'Plot'
    elif 'commercial' in low or 'office' in low or 'shop' in low:
        entities['category'] = 'Commercial'

    # BHK
    bhk_match = re.search(r'(\d)\s*\+?\s*bhk', low)
    if bhk_match:
        num = bhk_match.group(1)
        entities['bhk'] = f"{num} BHK" if '+' not in bhk_match.group(0) else f"{num}+ BHK"

    # Locations
    matched_locs = []
    for loc in HYDERABAD_LOCATIONS:
        if loc.lower() in low:
            matched_locs.append(loc)
    if matched_locs:
        entities['locations'] = matched_locs
        entities['location'] = matched_locs[0]

    # Facing
    if 'north-east' in low or 'northeast' in low or 'north east' in low:
        entities['facing'] = 'North-East'
    elif re.search(r'\beast\b', low):
        entities['facing'] = 'East'
    elif re.search(r'\bnorth\b', low):
        entities['facing'] = 'North'
    elif re.search(r'\bwest\b', low):
        entities['facing'] = 'West'
    elif re.search(r'\bsouth\b', low):
        entities['facing'] = 'South'

    # Property ID reference like "#1", "property 3", "id 2", "/property/4"
    prop_id_match = re.search(r'(?:property|unit|listing|id|#)\s*#?\s*(\d+)\b|/property/(\d+)', low)
    if prop_id_match:
        pid = prop_id_match.group(1) or prop_id_match.group(2)
        entities['property_id'] = int(pid)

    # Sizes like "1800 sft", "300 sq yds"
    size_matches = re.findall(r'(\d+)\s*(?:sft|sqft|sq\.?\s*ft|sq\.?\s*yds?|yards?)', low)
    if size_matches:
        nums = [int(s) for s in size_matches]
        if len(nums) >= 2:
            entities['min_size'] = min(nums[0], nums[1])
            entities['max_size'] = max(nums[0], nums[1])
        else:
            entities['size'] = nums[0]

    # Budget / Price amounts
    amounts = parse_inr_amounts(text)
    if amounts:
        if len(amounts) >= 2:
            entities['min_price'] = min(amounts[0], amounts[1])
            entities['max_price'] = max(amounts[0], amounts[1])
        else:
            amt = amounts[0]
            if any(w in low for w in ('under', 'below', 'less than', 'upto', 'up to', 'max', 'within')):
                entities['max_price'] = amt
            elif any(w in low for w in ('above', 'over', 'more than', 'min', 'atleast', 'at least')):
                entities['min_price'] = amt
            else:
                entities['price'] = amt

    return entities


def detect_intent(text, is_admin=False):
    """Rule-based NLU intent detection."""
    low = (text or '').strip().lower()

    if low in ('reset', 'start over', 'restart', 'clear', 'menu', 'cancel', 'exit', 'stop'):
        return 'reset'

    # Quick-chip exact matches first
    if low in ('find a property', 'search property', 'search properties', 'browse properties', 'all active properties', 'show all active', 'all properties'):
        return 'search_property'
    if low in ('post buyer requirement', 'submit buyer requirement', 'buyer requirement'):
        return 'buyer_requirement'
    if low in ('list my property', 'list property', 'sell property', 'sell my property', 'post property'):
        return 'seller_listing'
    if low in ('book a site visit', 'book site visit', 'schedule visit', 'book visit'):
        return 'book_visit'
    if low in ('commission calculator', 'calculate commission', 'brokerage calculator'):
        return 'commission_calc'
    if low in ('talk to support / faq', 'faq', 'support', 'help'):
        return 'faq_support'

    # Admin operational commands
    if any(k in low for k in ('pending visit', 'show visit', 'site visits list', 'all visits', 'upcoming visits')):
        return 'admin_visits'
    if any(k in low for k in ("today's buyer", 'todays buyer', 'buyer leads', 'show leads', 'recent buyers', 'chat leads')):
        return 'admin_leads'
    if any(k in low for k in ('deal summary', 'deals summary', 'pipeline summary', 'show deals')):
        return 'admin_deals'
    if is_admin and any(k in low for k in ('admin summary', 'dashboard summary', 'inventory summary', 'chatbot stats')):
        return 'admin_summary'

    # Site visit intent
    if any(k in low for k in ('book visit', 'book a visit', 'site visit', 'schedule visit', 'schedule a visit', 'visit property', 'visit unit', 'walkthrough')):
        return 'book_visit'

    # Seller intent
    if any(k in low for k in ('list my', 'sell my', 'i want to sell', 'submit property', 'list a property', 'post my property', 'owner listing')):
        return 'seller_listing'

    # Commission / calculator intent
    if any(k in low for k in ('commission', 'brokerage', 'fee', 'charges', 'percentage', '1%', '2%')):
        return 'commission_calc'

    # Buyer requirement capture intent
    if any(k in low for k in ('post requirement', 'save requirement', 'buyer requirement', 'submit requirement', 'register requirement', 'my requirement')):
        return 'buyer_requirement'

    # FAQ / How HPM Works / Approvals / Contact
    if any(k in low for k in ('how it works', 'how hpm works', 'process', 'steps')):
        return 'faq_how_it_works'
    if any(k in low for k in ('rera', 'hmda', 'ghmc', 'dtcp', 'approval', 'legal', 'document', 'verification')):
        return 'faq_approvals'
    if any(k in low for k in ('contact', 'phone', 'call', 'whatsapp', 'address', 'office', 'hub', 'email', 'support')):
        return 'faq_contact'

    # Property Search intent (entities or buy/find keywords)
    entities = extract_entities(text)
    if any(k in low for k in ('find', 'search', 'show', 'looking for', 'available', 'any ', 'bhk', 'flat', 'apartment', 'villa', 'plot', 'land', 'buy')):
        return 'search_property'
    if entities.get('category') or entities.get('locations') or entities.get('bhk') or entities.get('max_price') or entities.get('min_price'):
        return 'search_property'

    if low in ('hi', 'hello', 'hey', 'namaste', 'good morning', 'good afternoon', 'good evening'):
        return 'greeting'

    return 'general'


def serialize_property(row):
    """Convert SQLite Row/dict to clean JSON-safe dictionary for rich chat cards."""
    size_label = ""
    if row['builtup_area'] and int(row['builtup_area']) > 0:
        size_label = f"{row['builtup_area']} Sft"
    if row['plot_size'] and int(row['plot_size']) > 0:
        plot_str = f"{row['plot_size']} Sq. Yds"
        size_label = f"{size_label} / {plot_str}" if size_label else plot_str

    return {
        'id': row['id'],
        'title': row['title'],
        'property_category': row['property_category'],
        'bhk': row['bhk'] if row['bhk'] not in ('N/A', 'Plot', '') else None,
        'location': row['location'],
        'facing': row['facing'],
        'approval': row['approval'],
        'size': size_label or 'Specs on listing',
        'price': row['price'],
        'formatted_price': currency_inr(row['price']),
        'image_url': row['image_url'],
        'url': f"/property/{row['id']}"
    }


def query_active_properties(filters):
    """Query active properties safely with parameterized SQLite statements."""
    conn = get_db_connection()
    cursor = conn.cursor()

    query = "SELECT * FROM properties WHERE status = 'active'"
    params = []

    category = filters.get('category')
    if category and category not in ('All', 'Any'):
        query += " AND property_category = ?"
        params.append(category)

    bhk = filters.get('bhk')
    if bhk and bhk not in ('All', 'Any'):
        if bhk == '4+ BHK':
            query += " AND (bhk LIKE '%4 BHK%' OR bhk LIKE '%5 BHK%' OR bhk LIKE '%4+%')"
        else:
            query += " AND bhk LIKE ?"
            params.append(f"%{bhk}%")

    locations = filters.get('locations') or ([] if not filters.get('location') else [filters['location']])
    if locations:
        loc_clauses = " OR ".join(["location LIKE ?" for _ in locations])
        query += f" AND ({loc_clauses})"
        params.extend([f"%{loc}%" for loc in locations])

    facing = filters.get('facing')
    if facing and facing != 'Any':
        query += " AND facing LIKE ?"
        params.append(f"%{facing}%")

    min_price = filters.get('min_price')
    max_price = filters.get('max_price')
    if not min_price and not max_price and filters.get('price'):
        # Single price target -> allow +/- 25% flexibility
        target = float(filters['price'])
        min_price = target * 0.75
        max_price = target * 1.25

    if min_price:
        query += " AND price >= ?"
        params.append(float(min_price))
    if max_price:
        query += " AND price <= ?"
        params.append(float(max_price))

    min_size = filters.get('min_size') or filters.get('size')
    max_size = filters.get('max_size')
    if min_size:
        val = int(min_size) * (0.8 if filters.get('size') and not filters.get('min_size') else 1)
        query += " AND (builtup_area >= ? OR plot_size >= ?)"
        params.extend([int(val), int(val)])
    if max_size:
        query += " AND (builtup_area <= ? OR plot_size <= ?)"
        params.extend([int(max_size), int(max_size)])

    query += " ORDER BY id DESC LIMIT 5"
    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()
    return [serialize_property(r) for r in rows]


def log_chat_message(session_id, sender, message, intent='general', is_admin=False,
                     linked_buyer_id=None, linked_property_id=None, linked_visit_id=None, metadata=None):
    """Persist chat interaction to `chat_logs` table safely."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        meta_str = json.dumps(metadata) if metadata else None
        cursor.execute("""
            INSERT INTO chat_logs (
                session_id, sender, message, intent, is_admin_chat,
                linked_buyer_id, linked_property_id, linked_visit_id, metadata
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            session_id,
            sender,
            (message or '')[:2000],
            intent,
            1 if is_admin else 0,
            linked_buyer_id,
            linked_property_id,
            linked_visit_id,
            meta_str
        ))
        conn.commit()
        conn.close()
    except Exception:
        pass


def optional_llm_reply(user_message, context_summary=""):
    """
    Optional external LLM response if GEMINI_API_KEY or OPENAI_API_KEY is configured in environment.
    Strictly informational FAQ fallback; returns None if unconfigured or on any network/API error.
    """
    gemini_key = os.environ.get('GEMINI_API_KEY', '').strip()
    openai_key = os.environ.get('OPENAI_API_KEY', '').strip()

    system_instruction = (
        "You are HPM Assistant for Hyderabad Property Match (HPM), a real-estate platform in Hyderabad, Telangana. "
        "Policies: Property listing is free (no upfront fee). Commission is 2% below Rs 1 Crore and 1% at or above Rs 1 Crore per side "
        "(paid by both buyer and seller upon closing; free listing does not mean a free transaction). "
        "Escorted property visits are available. Phone support: 9849992427. "
        "Never invent property listings, customer counts, or legal title guarantees. Be concise (2-4 sentences)."
    )

    if gemini_key:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}"
            payload = {
                "contents": [{
                    "parts": [{"text": f"{system_instruction}\nContext: {context_summary}\nUser: {user_message}"}]
                }]
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode('utf-8'),
                headers={'Content-Type': 'application/json'}
            )
            with urllib.request.urlopen(req, timeout=4) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                candidates = data.get('candidates') or []
                if candidates:
                    parts = candidates[0].get('content', {}).get('parts', [])
                    if parts and parts[0].get('text'):
                        return parts[0]['text'].strip()
        except Exception:
            return None

    if openai_key:
        try:
            url = "https://api.openai.com/v1/chat/completions"
            payload = {
                "model": os.environ.get('OPENAI_MODEL', 'gpt-4o-mini'),
                "messages": [
                    {"role": "system", "content": system_instruction},
                    {"role": "user", "content": user_message}
                ],
                "max_tokens": 220
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode('utf-8'),
                headers={
                    'Content-Type': 'application/json',
                    'Authorization': f"Bearer {openai_key}"
                }
            )
            with urllib.request.urlopen(req, timeout=4) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                choices = data.get('choices') or []
                if choices:
                    return choices[0]['message']['content'].strip()
        except Exception:
            return None

    return None


def get_welcome_payload(is_admin=False):
    quick = list(DEFAULT_QUICK_REPLIES)
    if is_admin:
        quick.extend(ADMIN_QUICK_REPLIES)
    return {
        'reply': (
            "Welcome to **Hyderabad Property Match (HPM)**! I can help you search Apartments, Villas & Open Plots, "
            "capture your Buyer Requirement, list your property (Free Listing), book an escorted Site Visit, or calculate HPM's 1% / 2% commission."
        ),
        'intent': 'welcome',
        'properties': [],
        'quick_replies': quick,
        'links': []
    }


def _handle_admin_command(intent):
    """Execute read-only admin queries safely when admin_logged_in is verified."""
    conn = get_db_connection()
    cursor = conn.cursor()

    if intent == 'admin_visits':
        cursor.execute("""
            SELECT v.id, v.visit_date, v.visit_time, v.status, p.title as prop_title, p.location,
                   b.buyer_name, b.buyer_phone
            FROM visits v
            JOIN properties p ON v.property_id = p.id
            JOIN buyer_requirements b ON v.buyer_id = b.id
            ORDER BY CASE WHEN v.status IN ('pending', 'confirmed') THEN 0 ELSE 1 END, v.visit_date ASC
            LIMIT 10
        """)
        rows = cursor.fetchall()
        conn.close()
        if not rows:
            return {
                'reply': "There are currently 0 scheduled or pending site visits.",
                'intent': intent,
                'quick_replies': ADMIN_QUICK_REPLIES + DEFAULT_QUICK_REPLIES[:2]
            }
        lines = ["**Site Visits Queue (Pending & Confirmed):**"]
        for r in rows:
            lines.append(
                f"• Visit #{r['id']} [{r['status'].upper()}]: {r['prop_title']} ({r['location']}) — "
                f"Buyer: {r['buyer_name']} ({r['buyer_phone']}) on {r['visit_date']} at {r['visit_time']}"
            )
        return {
            'reply': "\n".join(lines),
            'intent': intent,
            'links': [{'label': 'Open Visits Tab in Admin', 'url': '/admin#visits-tab'}],
            'quick_replies': ADMIN_QUICK_REPLIES
        }

    if intent == 'admin_leads':
        cursor.execute("""
            SELECT id, buyer_name, buyer_phone, property_category, bhk_preference,
                   preferred_locations, min_budget, max_budget, created_at
            FROM buyer_requirements
            WHERE date(created_at) = date('now', 'localtime')
               OR date(created_at) = date('now')
            ORDER BY id DESC LIMIT 10
        """)
        today_rows = cursor.fetchall()
        if not today_rows:
            cursor.execute("""
                SELECT id, buyer_name, buyer_phone, property_category, bhk_preference,
                       preferred_locations, min_budget, max_budget, created_at
                FROM buyer_requirements
                ORDER BY id DESC LIMIT 5
            """)
            recent_rows = cursor.fetchall()
            conn.close()
            if not recent_rows:
                return {
                    'reply': "No buyer leads recorded today or in the database yet.",
                    'intent': intent,
                    'quick_replies': ADMIN_QUICK_REPLIES
                }
            lines = ["No buyer leads captured today yet. Here are the **most recent buyer leads**:"]
            for r in recent_rows:
                lines.append(
                    f"• Lead #{r['id']}: {r['buyer_name']} ({r['buyer_phone']}) — {r['property_category']} "
                    f"in {r['preferred_locations']} ({currency_inr(r['min_budget'])} – {currency_inr(r['max_budget'])})"
                )
        else:
            conn.close()
            lines = [f"**Today's Buyer Leads ({len(today_rows)}):**"]
            for r in today_rows:
                lines.append(
                    f"• Lead #{r['id']}: {r['buyer_name']} ({r['buyer_phone']}) — {r['property_category']} "
                    f"in {r['preferred_locations']} ({currency_inr(r['min_budget'])} – {currency_inr(r['max_budget'])})"
                )
        return {
            'reply': "\n".join(lines),
            'intent': intent,
            'links': [{'label': 'View All Leads in Admin', 'url': '/admin#buyers-tab'}],
            'quick_replies': ADMIN_QUICK_REPLIES
        }

    if intent == 'admin_deals':
        cursor.execute("SELECT COUNT(*), COALESCE(SUM(deal_amount), 0), COALESCE(SUM(commission_amount), 0) FROM deals WHERE status != 'cancelled'")
        total_cnt, total_val, total_comm = cursor.fetchone()
        cursor.execute("SELECT status, COUNT(*) as cnt FROM deals GROUP BY status")
        stage_rows = cursor.fetchall()
        conn.close()
        stages = ", ".join(f"{r['status'].replace('_', ' ').title()}: {r['cnt']}" for r in stage_rows) or "No active stages"
        return {
            'reply': (
                f"**HPM Deal Pipeline Summary:**\n"
                f"• Total Active/Closed Deals: {total_cnt}\n"
                f"• Total Deal Volume: {currency_inr(total_val)}\n"
                f"• Total Estimated/Realized Commission: {currency_inr(total_comm)}\n"
                f"• Breakdown: {stages}"
            ),
            'intent': intent,
            'links': [{'label': 'Open Deal Pipeline', 'url': '/admin#deals-tab'}],
            'quick_replies': ADMIN_QUICK_REPLIES
        }

    # admin_summary
    cursor.execute("SELECT COUNT(*) FROM properties WHERE status = 'active'")
    active_props = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM buyer_requirements")
    buyers = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM visits WHERE status IN ('confirmed', 'pending')")
    visits = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(DISTINCT session_id) FROM chat_logs")
    chat_sessions = cursor.fetchone()[0]
    conn.close()
    return {
        'reply': (
            f"**HPM Live Operations Summary:**\n"
            f"• Active Properties: {active_props}\n"
            f"• Buyer Requirements: {buyers}\n"
            f"• Pending/Confirmed Visits: {visits}\n"
            f"• Total Chat Sessions Logged: {chat_sessions}"
        ),
        'intent': intent,
        'links': [{'label': 'Open Admin Dashboard', 'url': '/admin'}],
        'quick_replies': ADMIN_QUICK_REPLIES
    }


def _handle_commission_response(price_val):
    rate, amount = calculate_commission(price_val)
    total_both = amount * 2.0
    return {
        'reply': (
            f"**HPM Commission Breakdown for {currency_inr(price_val)}:**\n"
            f"• Applicable Tier: **{rate:.0f}% per side** ({'₹1 Crore & Above' if price_val >= 10000000 else 'Below ₹1 Crore'})\n"
            f"• Seller Commission: **{currency_inr(amount)}**\n"
            f"• Buyer Commission: **{currency_inr(amount)}**\n"
            f"• Combined Both Sides: **{currency_inr(total_both)}**\n\n"
            "Note: Property listing is free with zero upfront fee for owners, while standard commission applies per side upon deal closing. "
            "Enter another property value to recalculate, or choose an option below."
        ),
        'intent': 'commission_calc',
        'quick_replies': [
            {"label": "₹60 Lakhs", "value": "60L"},
            {"label": "₹1.2 Crores", "value": "1.2 Cr"},
            {"label": "₹2.5 Crores", "value": "2.5 Cr"},
            {"label": "Back to Menu", "value": "reset"},
        ]
    }


def _step_buyer_requirement(state, user_text, entities):
    """Multi-turn guided flow for Buyer Requirement capture."""
    data = state.setdefault('data', {})
    step = state.get('step', 'category')

    if step == 'category':
        cat = entities.get('category')
        if not cat:
            low = user_text.lower()
            if 'any' in low or 'all' in low:
                cat = 'All'
        if not cat:
            return {
                'reply': "Let's capture your **Buyer Requirement**. What type of property are you looking for?",
                'intent': 'buyer_requirement',
                'quick_replies': [
                    {"label": "Apartment", "value": "Apartment"},
                    {"label": "Villa", "value": "Villa"},
                    {"label": "Plot", "value": "Plot"},
                    {"label": "Commercial", "value": "Commercial"},
                    {"label": "Any Type", "value": "All"},
                ]
            }
        data['property_category'] = cat
        if cat in ('Plot', 'Commercial'):
            data['bhk_preference'] = 'Any'
            state['step'] = 'locations'
            return {
                'reply': f"Got it — **{cat}**. Which Hyderabad locality or corridor(s) do you prefer? (e.g., Kokapet, Gachibowli, Patancheru, Tellapur)",
                'intent': 'buyer_requirement',
                'quick_replies': [
                    {"label": "Kokapet", "value": "Kokapet"},
                    {"label": "Patancheru", "value": "Patancheru"},
                    {"label": "Tellapur", "value": "Tellapur"},
                    {"label": "Shamshabad", "value": "Shamshabad"},
                ]
            }
        state['step'] = 'bhk'
        return {
            'reply': f"Got it — **{cat}**. Which BHK configuration do you prefer?",
            'intent': 'buyer_requirement',
            'quick_replies': [
                {"label": "2 BHK", "value": "2 BHK"},
                {"label": "3 BHK", "value": "3 BHK"},
                {"label": "4+ BHK", "value": "4+ BHK"},
                {"label": "Any BHK", "value": "Any"},
            ]
        }

    if step == 'bhk':
        low = user_text.lower()
        bhk = entities.get('bhk')
        if not bhk:
            if '4+' in low or '4 or' in low or 'larger' in low:
                bhk = '4+ BHK'
            elif 'any' in low:
                bhk = 'Any'
            elif low.strip() in ('2', '3', '4', '5'):
                bhk = f"{low.strip()} BHK"
        if not bhk:
            return {
                'reply': "Please select your preferred BHK configuration (e.g., 2 BHK, 3 BHK, 4+ BHK, or Any).",
                'intent': 'buyer_requirement',
                'quick_replies': [
                    {"label": "2 BHK", "value": "2 BHK"},
                    {"label": "3 BHK", "value": "3 BHK"},
                    {"label": "4+ BHK", "value": "4+ BHK"},
                    {"label": "Any BHK", "value": "Any"},
                ]
            }
        data['bhk_preference'] = bhk
        state['step'] = 'locations'
        return {
            'reply': "Which Hyderabad localities or corridors are you interested in? (You can type multiple, e.g., `Kokapet, Gachibowli`)",
            'intent': 'buyer_requirement',
            'quick_replies': [
                {"label": "Kokapet, Gachibowli", "value": "Kokapet, Gachibowli"},
                {"label": "Tellapur, Kondapur", "value": "Tellapur, Kondapur"},
                {"label": "Kompally, Miyapur", "value": "Kompally, Miyapur"},
                {"label": "Patancheru, Mokila", "value": "Patancheru, Mokila"},
            ]
        }

    if step == 'locations':
        locs = entities.get('locations')
        cleaned = user_text.strip()
        if not cleaned or len(cleaned) < 2:
            return {
                'reply': "Please enter at least one preferred Hyderabad area (e.g., Kokapet, Tellapur, or Patancheru).",
                'intent': 'buyer_requirement'
            }
        data['preferred_locations'] = ", ".join(locs) if locs else cleaned
        state['step'] = 'budget'
        return {
            'reply': "What is your **budget range**? Select a preset or type a range like `80L to 1.5 Cr`:",
            'intent': 'buyer_requirement',
            'quick_replies': [
                {"label": "Below ₹50 Lakhs", "value": "0 to 50L"},
                {"label": "₹50–80 Lakhs", "value": "50L to 80L"},
                {"label": "₹80L–₹1 Crore", "value": "80L to 1 Cr"},
                {"label": "₹1–3 Crores", "value": "1 Cr to 3 Cr"},
                {"label": "₹3–5 Crores", "value": "3 Cr to 5 Cr"},
            ]
        }

    if step == 'budget':
        amounts = parse_inr_amounts(user_text)
        if not amounts:
            return {
                'reply': "Please enter a valid numeric budget (e.g., `80L to 1.5 Cr`, `1.2 Cr`, or `5000000 to 12000000`).",
                'intent': 'buyer_requirement'
            }
        if len(amounts) >= 2:
            data['min_budget'] = min(amounts[0], amounts[1])
            data['max_budget'] = max(amounts[0], amounts[1])
        else:
            amt = amounts[0]
            low = user_text.lower()
            if 'below' in low or 'under' in low or 'less' in low:
                data['min_budget'] = 0.0
                data['max_budget'] = amt
            elif 'above' in low or 'over' in low:
                data['min_budget'] = amt
                data['max_budget'] = amt * 2.0
            else:
                data['min_budget'] = round(amt * 0.8)
                data['max_budget'] = round(amt * 1.2)
        state['step'] = 'size'
        unit = "Sq. Yards" if data.get('property_category') == 'Plot' else "Sq. Feet"
        return {
            'reply': f"What is your preferred size range in **{unit}**? (e.g., `1500 to 2500` or `300`, or type **Skip** for standard range)",
            'intent': 'buyer_requirement',
            'quick_replies': [
                {"label": "1200–2000 Sft", "value": "1200 to 2000"},
                {"label": "200–400 Sq.Yds", "value": "200 to 400"},
                {"label": "Skip", "value": "skip"},
            ]
        }

    if step == 'size':
        if is_skip(user_text):
            if data.get('property_category') == 'Plot':
                data['min_size'], data['max_size'] = 150, 600
            else:
                data['min_size'], data['max_size'] = 1200, 3500
        else:
            nums = [int(n) for n in re.findall(r'\d+', user_text)]
            if not nums:
                return {
                    'reply': "Please enter numeric sizes (e.g., `1400 to 2400`) or type **Skip**.",
                    'intent': 'buyer_requirement',
                    'quick_replies': [{"label": "Skip", "value": "skip"}]
                }
            if len(nums) >= 2:
                data['min_size'] = min(nums[0], nums[1])
                data['max_size'] = max(nums[0], nums[1])
            else:
                data['min_size'] = max(100, int(nums[0] * 0.8))
                data['max_size'] = int(nums[0] * 1.2)
        state['step'] = 'purpose'
        return {
            'reply': "What is your **purchase purpose** and **timeline**? First, is this for Residential self-use or Investment?",
            'intent': 'buyer_requirement',
            'quick_replies': [
                {"label": "Residential", "value": "Residential"},
                {"label": "Investment", "value": "Investment"},
            ]
        }

    if step == 'purpose':
        low = user_text.lower()
        data['purpose'] = 'Investment' if 'invest' in low else 'Residential'
        state['step'] = 'timeline'
        return {
            'reply': "When are you planning to finalize the property?",
            'intent': 'buyer_requirement',
            'quick_replies': [
                {"label": "Immediate (15 days)", "value": "Immediate (Within 15 days)"},
                {"label": "1–3 Months", "value": "1-3 Months"},
                {"label": "3–6 Months", "value": "3-6 Months"},
                {"label": "Exploring Options", "value": "Exploring Options"},
            ]
        }

    if step == 'timeline':
        data['timeline'] = user_text.strip() or '1-3 Months'
        state['step'] = 'name'
        return {
            'reply': "What is your **full name**?",
            'intent': 'buyer_requirement'
        }

    if step == 'name':
        name = user_text.strip()
        if len(name) < 2:
            return {'reply': "Please enter your full name.", 'intent': 'buyer_requirement'}
        data['buyer_name'] = name
        state['step'] = 'phone'
        return {
            'reply': f"Thanks {name}. Please share your **10-digit phone / WhatsApp number** so our team can reach out with matching properties:",
            'intent': 'buyer_requirement'
        }

    if step == 'phone':
        if not is_valid_phone(user_text):
            return {
                'reply': "Please enter a valid 10-digit phone number (e.g., `9849992427`).",
                'intent': 'buyer_requirement'
            }
        data['buyer_phone'] = user_text.strip()
        state['step'] = 'email'
        return {
            'reply': "Would you like to share an **email address**? (Or click **Skip**)",
            'intent': 'buyer_requirement',
            'quick_replies': [{"label": "Skip", "value": "skip"}]
        }

    if step == 'email':
        if is_skip(user_text):
            data['buyer_email'] = ''
        else:
            em = user_text.strip()
            if '@' not in em or '.' not in em:
                return {
                    'reply': "Please enter a valid email address or type **Skip**.",
                    'intent': 'buyer_requirement',
                    'quick_replies': [{"label": "Skip", "value": "skip"}]
                }
            data['buyer_email'] = em
        state['step'] = 'notes'
        return {
            'reply': "Any specific preferences (facing, floor, amenities, gated community)? Type your notes or click **Skip** to save your requirement:",
            'intent': 'buyer_requirement',
            'quick_replies': [{"label": "Skip & Save", "value": "skip"}]
        }

    if step == 'notes':
        data['notes'] = '' if is_skip(user_text) else user_text.strip()

        # Persist to buyer_requirements & auto-match active properties
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO buyer_requirements (
                buyer_name, buyer_phone, buyer_email, property_category, bhk_preference,
                preferred_locations, min_budget, max_budget, min_size, max_size,
                purpose, timeline, notes, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')
        """, (
            data['buyer_name'],
            data['buyer_phone'],
            data.get('buyer_email', ''),
            data.get('property_category', 'All'),
            data.get('bhk_preference', 'Any'),
            data['preferred_locations'],
            float(data['min_budget']),
            float(data['max_budget']),
            int(data['min_size']),
            int(data['max_size']),
            data.get('purpose', 'Residential'),
            data.get('timeline', 'Immediate'),
            data['notes']
        ))
        buyer_id = cursor.lastrowid

        # Find matching active properties
        locs = [x.strip() for x in data['preferred_locations'].split(',') if x.strip()]
        loc_clause = " OR ".join(["location LIKE ?" for _ in locs]) if locs else "location LIKE ?"
        loc_params = [f"%{l}%" for l in locs] if locs else [f"%{data['preferred_locations']}%"]
        cat = data.get('property_category', 'All')
        cat_clause = "AND property_category = ?" if cat != 'All' else ""
        cat_params = [cat] if cat != 'All' else []

        match_sql = f"""
            SELECT * FROM properties
            WHERE status = 'active'
              AND ({loc_clause})
              {cat_clause}
              AND price BETWEEN ? AND ?
            ORDER BY id DESC LIMIT 4
        """
        cursor.execute(match_sql, loc_params + cat_params + [float(data['min_budget']) * 0.8, float(data['max_budget']) * 1.2])
        matched_rows = cursor.fetchall()

        if not matched_rows:
            cursor.execute("""
                SELECT * FROM properties
                WHERE status = 'active' AND price BETWEEN ? AND ?
                ORDER BY id DESC LIMIT 3
            """, (float(data['min_budget']) * 0.8, float(data['max_budget']) * 1.2))
            matched_rows = cursor.fetchall()

        for mp in matched_rows:
            cursor.execute("""
                INSERT INTO matches (buyer_id, property_id, match_score, status, notes)
                VALUES (?, ?, 95, 'suggested', ?)
            """, (buyer_id, mp['id'], f"Matched via HPM Chatbot ({mp['property_category']} in {mp['location']})"))

        conn.commit()
        conn.close()

        cards = [serialize_property(r) for r in matched_rows]
        state.clear()

        if cards:
            msg = (
                f"Requirement **#REQ-{buyer_id}** saved for **{data['buyer_name']}**! "
                f"We found **{len(cards)}** matching active property listing(s) below. You can click any listing to view details or book a site visit."
            )
        else:
            msg = (
                f"Requirement **#REQ-{buyer_id}** saved for **{data['buyer_name']}** "
                f"({data['property_category']} in {data['preferred_locations']}, {currency_inr(data['min_budget'])} – {currency_inr(data['max_budget'])}).\n\n"
                "We currently have no exact active matches in inventory, and our HPM team will notify you as soon as matching owner listings arrive."
            )

        return {
            'reply': msg,
            'intent': 'buyer_requirement_saved',
            'properties': cards,
            'linked_buyer_id': buyer_id,
            'links': [{'label': 'Browse All Properties', 'url': '/properties'}],
            'quick_replies': [
                {"label": "Book a Site Visit", "value": "Book a Site Visit"},
                {"label": "Commission Calculator", "value": "Commission Calculator"},
                {"label": "Start Over", "value": "reset"},
            ]
        }

    state.clear()
    return {'reply': "Let's restart. How can I help you?", 'intent': 'general', 'quick_replies': DEFAULT_QUICK_REPLIES}


def _step_seller_listing(state, user_text, entities):
    """Multi-turn guided flow for Seller Property Listing intake."""
    data = state.setdefault('data', {})
    step = state.get('step', 'category')

    if step == 'category':
        cat = entities.get('category')
        if not cat:
            return {
                'reply': (
                    "Great! **Property listing on HPM is 100% Free** (zero upfront fee; standard 2% < ₹1 Cr / 1% ≥ ₹1 Cr commission applies only upon closing).\n\n"
                    "Which type of property would you like to list?"
                ),
                'intent': 'seller_listing',
                'quick_replies': [
                    {"label": "Apartment", "value": "Apartment"},
                    {"label": "Villa", "value": "Villa"},
                    {"label": "Plot", "value": "Plot"},
                    {"label": "Commercial", "value": "Commercial"},
                ]
            }
        data['property_category'] = cat
        if cat in ('Apartment', 'Villa'):
            state['step'] = 'bhk'
            return {
                'reply': f"Got it — **{cat}**. What is the **BHK configuration**?",
                'intent': 'seller_listing',
                'quick_replies': [
                    {"label": "2 BHK", "value": "2 BHK"},
                    {"label": "3 BHK", "value": "3 BHK"},
                    {"label": "4 BHK", "value": "4 BHK"},
                    {"label": "5 BHK", "value": "5 BHK"},
                ]
            }
        data['bhk'] = 'Plot' if cat == 'Plot' else 'N/A'
        state['step'] = 'size'
        unit = "Sq. Yards" if cat == 'Plot' else "Sq. Feet"
        return {
            'reply': f"Got it — **{cat}**. What is the **size / extent** in {unit}? (e.g., `300`)",
            'intent': 'seller_listing'
        }

    if step == 'bhk':
        bhk = entities.get('bhk')
        if not bhk and user_text.strip() in ('2', '3', '4', '5'):
            bhk = f"{user_text.strip()} BHK"
        if not bhk:
            return {
                'reply': "Please select the BHK configuration (2 BHK, 3 BHK, 4 BHK, or 5 BHK).",
                'intent': 'seller_listing',
                'quick_replies': [
                    {"label": "2 BHK", "value": "2 BHK"},
                    {"label": "3 BHK", "value": "3 BHK"},
                    {"label": "4 BHK", "value": "4 BHK"},
                ]
            }
        data['bhk'] = bhk
        state['step'] = 'size'
        return {
            'reply': "What is the **built-up area in Sq. Feet**? (e.g., `1850`)",
            'intent': 'seller_listing'
        }

    if step == 'size':
        nums = [int(n) for n in re.findall(r'\d+', user_text)]
        if not nums or nums[0] <= 0:
            return {'reply': "Please enter a valid positive number for property size.", 'intent': 'seller_listing'}
        cat = data['property_category']
        if cat == 'Plot':
            data['plot_size'] = nums[0]
            data['builtup_area'] = 0
        else:
            data['builtup_area'] = nums[0]
            data['plot_size'] = nums[1] if len(nums) > 1 else 0
        state['step'] = 'location'
        return {
            'reply': "Which **Hyderabad locality** is this property located in?",
            'intent': 'seller_listing',
            'quick_replies': [
                {"label": "Kokapet", "value": "Kokapet"},
                {"label": "Gachibowli", "value": "Gachibowli"},
                {"label": "Tellapur", "value": "Tellapur"},
                {"label": "Patancheru", "value": "Patancheru"},
                {"label": "Kompally", "value": "Kompally"},
            ]
        }

    if step == 'location':
        loc = entities.get('location') or user_text.strip()
        if len(loc) < 2:
            return {'reply': "Please enter a valid Hyderabad locality name.", 'intent': 'seller_listing'}
        data['location'] = loc
        state['step'] = 'landmark'
        return {
            'reply': "What is the nearby **landmark or society name**? (Or click **Skip**)",
            'intent': 'seller_listing',
            'quick_replies': [{"label": "Skip", "value": "skip"}]
        }

    if step == 'landmark':
        data['landmark'] = '' if is_skip(user_text) else user_text.strip()
        state['step'] = 'facing'
        return {
            'reply': "Which **facing direction** is the property?",
            'intent': 'seller_listing',
            'quick_replies': [
                {"label": "East", "value": "East"},
                {"label": "North", "value": "North"},
                {"label": "West", "value": "West"},
                {"label": "North-East", "value": "North-East"},
            ]
        }

    if step == 'facing':
        facing = entities.get('facing') or user_text.strip().title()
        if facing not in ('East', 'North', 'West', 'South', 'North-East'):
            facing = 'East'
        data['facing'] = facing
        state['step'] = 'price'
        return {
            'reply': "What is your **expected selling price** in INR? (e.g., `90L`, `1.85 Cr`, or `9000000`)",
            'intent': 'seller_listing'
        }

    if step == 'price':
        amounts = parse_inr_amounts(user_text)
        if not amounts or amounts[0] <= 0:
            return {
                'reply': "Please enter a valid positive expected price (e.g., `85L`, `1.5 Cr`, or `8500000`).",
                'intent': 'seller_listing'
            }
        data['price'] = amounts[0]
        state['step'] = 'approval'
        return {
            'reply': "What is the **layout / project approval status**?",
            'intent': 'seller_listing',
            'quick_replies': [
                {"label": "HMDA & RERA Approved", "value": "HMDA & RERA Approved"},
                {"label": "GHMC & RERA Approved", "value": "GHMC & RERA Approved"},
                {"label": "HMDA Approved", "value": "HMDA Approved"},
                {"label": "DTCP Approved", "value": "DTCP Approved"},
            ]
        }

    if step == 'approval':
        data['approval'] = 'Clear Title / Owner Submitted' if is_skip(user_text) else user_text.strip()
        state['step'] = 'title'
        cat = data['property_category']
        loc = data['location']
        if cat == 'Plot':
            suggested = f"{data['plot_size']} Sq Yards Open Plot in {loc}"
        else:
            suggested = f"{data.get('bhk', '')} {cat} in {loc}".strip()
        data['suggested_title'] = suggested
        return {
            'reply': f"Enter a **listing title** (or click **Use Suggested**: `{suggested}`):",
            'intent': 'seller_listing',
            'quick_replies': [{"label": f"Use: {suggested}", "value": suggested}]
        }

    if step == 'title':
        title = user_text.strip()
        if len(title) < 4:
            title = data.get('suggested_title', f"{data['property_category']} in {data['location']}")
        data['title'] = title
        state['step'] = 'description'
        return {
            'reply': "Add a brief **description** or highlights (amenities, parking, proximity), or click **Skip**:",
            'intent': 'seller_listing',
            'quick_replies': [{"label": "Skip", "value": "skip"}]
        }

    if step == 'description':
        data['description'] = '' if is_skip(user_text) else user_text.strip()
        state['step'] = 'seller_name'
        return {
            'reply': "Please enter the **Owner / Representative Name**:",
            'intent': 'seller_listing'
        }

    if step == 'seller_name':
        name = user_text.strip()
        if len(name) < 2:
            return {'reply': "Please enter a valid owner name.", 'intent': 'seller_listing'}
        data['seller_name'] = name
        state['step'] = 'seller_phone'
        return {
            'reply': "Please enter your **10-digit contact phone number**:",
            'intent': 'seller_listing'
        }

    if step == 'seller_phone':
        if not is_valid_phone(user_text):
            return {'reply': "Please enter a valid 10-digit contact phone number.", 'intent': 'seller_listing'}
        data['seller_phone'] = user_text.strip()
        state['step'] = 'seller_email'
        return {
            'reply': "Optional: enter your **email address**, or click **Submit Listing** to publish:",
            'intent': 'seller_listing',
            'quick_replies': [{"label": "Skip & Submit Listing", "value": "skip"}]
        }

    if step == 'seller_email':
        if is_skip(user_text):
            data['seller_email'] = ''
        else:
            em = user_text.strip()
            if '@' not in em or '.' not in em:
                return {
                    'reply': "Please enter a valid email address or click **Skip & Submit Listing**.",
                    'intent': 'seller_listing',
                    'quick_replies': [{"label": "Skip & Submit Listing", "value": "skip"}]
                }
            data['seller_email'] = em

        cat = data['property_category']
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO properties (
                title, property_category, bhk, builtup_area, plot_size, bathrooms,
                furnishing, possession_status, floor_info, seller_name, seller_phone, seller_email,
                location, landmark, facing, price, price_negotiable, property_type, approval,
                description, features, image_url, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, NULL, 'active')
        """, (
            data['title'],
            cat,
            data.get('bhk', 'Plot'),
            int(data.get('builtup_area', 0)),
            int(data.get('plot_size', 0)),
            2 if cat in ('Apartment', 'Villa') else 0,
            'Semi-Furnished' if cat in ('Apartment', 'Villa') else 'N/A',
            'Ready to Move',
            '',
            data['seller_name'],
            data['seller_phone'],
            data.get('seller_email', ''),
            data['location'],
            data.get('landmark', ''),
            data.get('facing', 'East'),
            float(data['price']),
            cat,
            data.get('approval', 'HMDA Approved'),
            data.get('description', ''),
            'Direct Owner Listing, Clear Title'
        ))
        prop_id = cursor.lastrowid
        cursor.execute("SELECT * FROM properties WHERE id = ?", (prop_id,))
        saved_row = cursor.fetchone()
        conn.commit()
        conn.close()

        rate, comm_amt = calculate_commission(data['price'])
        card = serialize_property(saved_row)
        state.clear()

        return {
            'reply': (
                f"Property Listed Successfully! Your listing **#HPM-{prop_id}** (*{data['title']}*) is now saved.\n\n"
                f"• Price: **{currency_inr(data['price'])}** | Free Listing (₹0 upfront)\n"
                f"• Applicable Seller Commission upon closing: **{rate:.0f}% ({currency_inr(comm_amt)})**\n\n"
                "Want to upload genuine property photos? Visit the Seller Upload page anytime."
            ),
            'intent': 'seller_listing_saved',
            'properties': [card],
            'linked_property_id': prop_id,
            'links': [
                {'label': 'View Listing', 'url': f'/property/{prop_id}'},
                {'label': 'Upload Real Photos (/sell)', 'url': '/sell'}
            ],
            'quick_replies': [
                {"label": "Find a Property", "value": "Find a Property"},
                {"label": "Start Over", "value": "reset"},
            ]
        }

    state.clear()
    return {'reply': "Let's restart. How can I help you?", 'intent': 'general', 'quick_replies': DEFAULT_QUICK_REPLIES}


def _step_book_visit(state, user_text, entities):
    """Multi-turn guided flow for Site Visit Booking (`visits` table)."""
    data = state.setdefault('data', {})
    step = state.get('step', 'property_id')

    if step == 'property_id':
        pid = entities.get('property_id')
        if not pid:
            num_match = re.match(r'^\s*#?(\d+)\s*$', user_text.strip())
            if num_match:
                pid = int(num_match.group(1))

        conn = get_db_connection()
        cursor = conn.cursor()

        if pid:
            cursor.execute("SELECT * FROM properties WHERE id = ? AND status = 'active'", (pid,))
            prop = cursor.fetchone()
            conn.close()
            if not prop:
                return {
                    'reply': f"I couldn't find an active property with ID **#{pid}**. Please choose a valid property ID or search available properties first.",
                    'intent': 'book_visit',
                    'quick_replies': [
                        {"label": "Find a Property", "value": "Find a Property"},
                        {"label": "Cancel", "value": "reset"},
                    ]
                }
            data['property_id'] = prop['id']
            data['prop_title'] = prop['title']
            data['prop_category'] = prop['property_category']
            data['prop_location'] = prop['location']
            data['prop_price'] = prop['price']
            state['step'] = 'buyer_name'
            return {
                'reply': f"Booking an escorted site visit for **{prop['title']}** ({prop['location']} — {currency_inr(prop['price'])}).\n\nWhat is your **full name**?",
                'intent': 'book_visit'
            }

        cursor.execute("SELECT * FROM properties WHERE status = 'active' ORDER BY id DESC LIMIT 5")
        active_props = cursor.fetchall()
        conn.close()

        if not active_props:
            state.clear()
            return {
                'reply': "There are currently **0 active properties** in inventory to book a visit for. You can post a Buyer Requirement so we arrange visits as soon as matching units arrive!",
                'intent': 'book_visit',
                'quick_replies': [
                    {"label": "Post Buyer Requirement", "value": "Post Buyer Requirement"},
                    {"label": "List My Property", "value": "List My Property"},
                ]
            }

        chips = [{"label": f"Visit #{p['id']} ({p['location']})", "value": f"property #{p['id']}"} for p in active_props]
        return {
            'reply': "Which property would you like to schedule an escorted site visit for? Select one below or reply with its Property ID:",
            'intent': 'book_visit',
            'properties': [serialize_property(p) for p in active_props],
            'quick_replies': chips
        }

    if step == 'buyer_name':
        name = user_text.strip()
        if len(name) < 2:
            return {'reply': "Please enter your full name for the site visit booking.", 'intent': 'book_visit'}
        data['buyer_name'] = name
        state['step'] = 'buyer_phone'
        return {
            'reply': f"Thanks {name}. Please share your **10-digit phone number** so our field lead can coordinate the walkthrough:",
            'intent': 'book_visit'
        }

    if step == 'buyer_phone':
        if not is_valid_phone(user_text):
            return {'reply': "Please enter a valid 10-digit phone number (e.g., `9849992427`).", 'intent': 'book_visit'}
        data['buyer_phone'] = user_text.strip()
        state['step'] = 'visit_date'
        return {
            'reply': "Which **date** would you like to visit? (e.g., `This Saturday`, `Tomorrow`, or `2026-12-20`)",
            'intent': 'book_visit',
            'quick_replies': [
                {"label": "This Saturday", "value": "This Saturday"},
                {"label": "This Sunday", "value": "This Sunday"},
                {"label": "Tomorrow", "value": "Tomorrow"},
            ]
        }

    if step == 'visit_date':
        vdate = normalize_visit_date(user_text)
        if not vdate:
            return {'reply': "Please provide a valid visit date.", 'intent': 'book_visit'}
        data['visit_date'] = vdate
        state['step'] = 'visit_time'
        return {
            'reply': f"Preferred **time slot** on **{vdate}**?",
            'intent': 'book_visit',
            'quick_replies': [
                {"label": "10:00 AM", "value": "10:00 AM"},
                {"label": "11:30 AM", "value": "11:30 AM"},
                {"label": "03:00 PM", "value": "03:00 PM"},
                {"label": "04:30 PM", "value": "04:30 PM"},
            ]
        }

    if step == 'visit_time':
        data['visit_time'] = user_text.strip() or '10:00 AM'
        state['step'] = 'notes'
        return {
            'reply': "Any notes for our field executive (pickup point, family members joining)? Or click **Confirm Visit**:",
            'intent': 'book_visit',
            'quick_replies': [{"label": "Skip & Confirm Visit", "value": "skip"}]
        }

    if step == 'notes':
        notes = 'Escorted site visit booked via HPM Chatbot.' if is_skip(user_text) else user_text.strip()

        conn = get_db_connection()
        cursor = conn.cursor()

        # Find or create buyer record so foreign key + /admin JOIN queries remain 100% consistent
        cursor.execute("SELECT id FROM buyer_requirements WHERE buyer_phone = ? ORDER BY id DESC LIMIT 1", (data['buyer_phone'],))
        existing_buyer = cursor.fetchone()
        if existing_buyer:
            buyer_id = existing_buyer['id']
        else:
            pprice = float(data.get('prop_price', 10000000))
            cursor.execute("""
                INSERT INTO buyer_requirements (
                    buyer_name, buyer_phone, buyer_email, property_category, bhk_preference,
                    preferred_locations, min_budget, max_budget, min_size, max_size,
                    purpose, timeline, notes, status
                ) VALUES (?, ?, '', ?, 'Any', ?, ?, ?, 100, 5000, 'Residential', 'Immediate', ?, 'active')
            """, (
                data['buyer_name'],
                data['buyer_phone'],
                data.get('prop_category', 'All'),
                data.get('prop_location', 'Hyderabad'),
                round(pprice * 0.8),
                round(pprice * 1.2),
                f"Auto-created from site visit request for Property #{data['property_id']}"
            ))
            buyer_id = cursor.lastrowid

        cursor.execute("""
            INSERT INTO visits (property_id, buyer_id, visit_date, visit_time, executive_name, status, notes)
            VALUES (?, ?, ?, ?, 'HPM Field Lead', 'confirmed', ?)
        """, (data['property_id'], buyer_id, data['visit_date'], data['visit_time'], notes))
        visit_id = cursor.lastrowid

        conn.commit()
        conn.close()

        pid = data['property_id']
        ptitle = data['prop_title']
        vdate = data['visit_date']
        vtime = data['visit_time']
        bname = data['buyer_name']
        state.clear()

        return {
            'reply': (
                f"Site Visit **#VISIT-{visit_id}** Confirmed!\n\n"
                f"• Property: **{ptitle}** (#HPM-{pid})\n"
                f"• Visitor: **{bname}**\n"
                f"• Schedule: **{vdate}** at **{vtime}**\n"
                "• Assistance: Escorted walkthrough by HPM Field Lead.\n\n"
                "For urgent rescheduling, call **9849992427**."
            ),
            'intent': 'visit_booked',
            'linked_visit_id': visit_id,
            'linked_buyer_id': buyer_id,
            'linked_property_id': pid,
            'links': [{'label': 'View Property Details', 'url': f'/property/{pid}'}],
            'quick_replies': [
                {"label": "Find More Properties", "value": "Find a Property"},
                {"label": "Commission Calculator", "value": "Commission Calculator"},
            ]
        }

    state.clear()
    return {'reply': "Let's restart. How can I help?", 'intent': 'general', 'quick_replies': DEFAULT_QUICK_REPLIES}


def process_chat_message(session_obj, user_message, action=None, page_context=None):
    """
    Main entry point for processing a chat turn.
    Manages Flask session state, runs intent/flow logic, and logs both turns to `chat_logs`.
    """
    is_admin = bool(session_obj.get('admin_logged_in'))
    if not session_obj.get('chat_session_id'):
        session_obj['chat_session_id'] = f"chat_{int(datetime.now().timestamp())}_{os.urandom(3).hex()}"

    chat_session_id = session_obj['chat_session_id']
    chat_state = session_obj.setdefault('chat_state', {})
    chat_history = session_obj.setdefault('chat_history', [])

    text = (user_message or '').strip()
    if not text and action:
        text = action.strip()

    if not text:
        return get_welcome_payload(is_admin=is_admin)

    entities = extract_entities(text)
    if page_context and isinstance(page_context, dict) and page_context.get('property_id') and not entities.get('property_id'):
        try:
            entities['ctx_property_id'] = int(page_context['property_id'])
        except (ValueError, TypeError):
            pass

    detected = detect_intent(text, is_admin=is_admin)

    # Allow explicit global interrupts (reset, admin commands, or switching via quick chips)
    quick_chip_switches = {
        'find a property': 'search_property',
        'post buyer requirement': 'buyer_requirement',
        'list my property': 'seller_listing',
        'book a site visit': 'book_visit',
        'commission calculator': 'commission_calc',
        'talk to support / faq': 'faq_support',
    }
    low = text.lower()
    if detected == 'reset':
        chat_state.clear()
        response = get_welcome_payload(is_admin=is_admin)
        intent_for_log = 'reset'
    elif detected in ('admin_visits', 'admin_leads', 'admin_deals', 'admin_summary'):
        if not is_admin:
            response = {
                'reply': "Admin operational insights (pending visits, buyer leads, and deal summaries) require Admin Portal authentication. Please log in at `/login`.",
                'intent': 'unauthorized_admin',
                'links': [{'label': 'Admin Login', 'url': '/login'}],
                'quick_replies': DEFAULT_QUICK_REPLIES[:4]
            }
            intent_for_log = 'unauthorized_admin'
        else:
            response = _handle_admin_command(detected)
            intent_for_log = detected
    elif low in quick_chip_switches or action in ('book_visit', 'start_buyer_req', 'start_seller_list'):
        chat_state.clear()
        if action == 'book_visit':
            detected = 'book_visit'
        elif action == 'start_buyer_req':
            detected = 'buyer_requirement'
        elif action == 'start_seller_list':
            detected = 'seller_listing'
        else:
            detected = quick_chip_switches[low]
        response, intent_for_log = _dispatch_new_intent(detected, text, entities, chat_state, is_admin)
    elif chat_state.get('flow'):
        flow = chat_state['flow']
        intent_for_log = flow
        if flow == 'buyer_req':
            response = _step_buyer_requirement(chat_state, text, entities)
        elif flow == 'seller_list':
            response = _step_seller_listing(chat_state, text, entities)
        elif flow == 'book_visit':
            response = _step_book_visit(chat_state, text, entities)
        elif flow == 'commission_calc':
            amounts = parse_inr_amounts(text)
            if amounts and amounts[0] > 0:
                response = _handle_commission_response(amounts[0])
            else:
                chat_state.clear()
                response, intent_for_log = _dispatch_new_intent(detected, text, entities, chat_state, is_admin)
        elif flow == 'search_property':
            # User responded with filters to search prompt
            prev_filters = chat_state.get('filters', {})
            merged = {**prev_filters, **entities}
            response = _execute_property_search(merged, chat_state)
            intent_for_log = 'search_property'
        else:
            chat_state.clear()
            response, intent_for_log = _dispatch_new_intent(detected, text, entities, chat_state, is_admin)
    else:
        response, intent_for_log = _dispatch_new_intent(detected, text, entities, chat_state, is_admin)

    # Save session state cleanly
    session_obj['chat_state'] = chat_state
    session_obj.modified = True

    # Log user and bot turns into chat_logs
    log_chat_message(chat_session_id, 'user', text, intent=intent_for_log, is_admin=is_admin)
    log_chat_message(
        chat_session_id,
        'bot',
        response.get('reply', ''),
        intent=response.get('intent', intent_for_log),
        is_admin=is_admin,
        linked_buyer_id=response.get('linked_buyer_id'),
        linked_property_id=response.get('linked_property_id'),
        linked_visit_id=response.get('linked_visit_id')
    )

    # Append to Flask session chat_history (capped at last 40 messages to keep session cookie small)
    timestamp = datetime.now().strftime('%I:%M %p')
    chat_history.append({'sender': 'user', 'text': text, 'time': timestamp})
    chat_history.append({
        'sender': 'bot',
        'text': response.get('reply', ''),
        'properties': response.get('properties', []),
        'quick_replies': response.get('quick_replies', []),
        'links': response.get('links', []),
        'time': timestamp
    })
    session_obj['chat_history'] = chat_history[-40:]

    response['session_id'] = chat_session_id
    response['is_admin'] = is_admin
    return response


def _execute_property_search(entities, chat_state):
    """Run active property search and return rich cards or Requirement fallback."""
    cards = query_active_properties(entities)
    if cards:
        chat_state.clear()
        return {
            'reply': f"I found **{len(cards)}** active property listing(s) matching your criteria:",
            'intent': 'search_property',
            'properties': cards,
            'links': [{'label': 'Open Full Search Page', 'url': '/properties'}],
            'quick_replies': [
                {"label": "Book a Site Visit", "value": "Book a Site Visit"},
                {"label": "Post Buyer Requirement", "value": "Post Buyer Requirement"},
                {"label": "New Search", "value": "Find a Property"},
            ]
        }

    # No exact match found -> offer to save Buyer Requirement (prefilling what we know if they click)
    chat_state.clear()
    return {
        'reply': (
            "There are currently **no active listings** matching those exact criteria in our inventory.\n\n"
            "Would you like to **Post a Buyer Requirement** so our Hyderabad team matches you directly with upcoming owners, or browse all listings?"
        ),
        'intent': 'search_no_match',
        'properties': [],
        'links': [
            {'label': 'View All Properties', 'url': '/properties'},
            {'label': 'Buyer Requirement Form', 'url': '/buyer-requirement'}
        ],
        'quick_replies': [
            {"label": "Post Buyer Requirement", "value": "Post Buyer Requirement"},
            {"label": "Find a Property", "value": "Find a Property"},
            {"label": "Commission Calculator", "value": "Commission Calculator"},
        ]
    }


def _dispatch_new_intent(detected, text, entities, chat_state, is_admin):
    if detected == 'search_property':
        has_filters = any(k in entities for k in ('category', 'bhk', 'locations', 'facing', 'min_price', 'max_price', 'price', 'size', 'min_size'))
        if has_filters or text.lower() in ('all active properties', 'show all active', 'all properties'):
            return _execute_property_search(entities, chat_state), 'search_property'

        # Prompt user for filters cleanly
        chat_state['flow'] = 'search_property'
        chat_state['filters'] = {}
        return {
            'reply': (
                "What kind of property are you looking for in Hyderabad?\n\n"
                "You can type naturally (e.g., *\"3 BHK flat in Kokapet under 2 Cr\"* or *\"plots in Patancheru\"*), or pick a quick category:"
            ),
            'intent': 'search_property',
            'quick_replies': [
                {"label": "Apartments", "value": "Apartment"},
                {"label": "Luxury Villas", "value": "Villa"},
                {"label": "Open Plots", "value": "Plot"},
                {"label": "Show All Active", "value": "all active properties"},
            ]
        }, 'search_property'

    if detected == 'buyer_requirement':
        chat_state['flow'] = 'buyer_req'
        chat_state['step'] = 'category'
        chat_state['data'] = {}
        # If initial message already gave category or locations, let _step_buyer_requirement advance cleanly if relevant
        if text.lower() in ('post buyer requirement', 'submit buyer requirement', 'buyer requirement'):
            return _step_buyer_requirement(chat_state, '', {}), 'buyer_requirement'
        return _step_buyer_requirement(chat_state, text, entities), 'buyer_requirement'

    if detected == 'seller_listing':
        chat_state['flow'] = 'seller_list'
        chat_state['step'] = 'category'
        chat_state['data'] = {}
        if text.lower() in ('list my property', 'list property', 'sell property', 'sell my property', 'post property'):
            return _step_seller_listing(chat_state, '', {}), 'seller_listing'
        return _step_seller_listing(chat_state, text, entities), 'seller_listing'

    if detected == 'book_visit':
        chat_state['flow'] = 'book_visit'
        chat_state['step'] = 'property_id'
        chat_state['data'] = {}
        # Auto-pick page context property ID only if explicit command didn't name one and user wants to book for current page
        if not entities.get('property_id') and entities.get('ctx_property_id') and text.lower() in ('book a site visit', 'book site visit', 'book visit'):
            entities['property_id'] = entities['ctx_property_id']
        return _step_book_visit(chat_state, text, entities), 'book_visit'

    if detected == 'commission_calc':
        amounts = parse_inr_amounts(text)
        chat_state['flow'] = 'commission_calc'
        if amounts and amounts[0] > 0:
            return _handle_commission_response(amounts[0]), 'commission_calc'
        return {
            'reply': (
                "**HPM Transparent Commission Structure:**\n"
                "• Below ₹1 Crore: **2% per side**\n"
                "• ₹1 Crore & Above: **1% per side**\n\n"
                "Both buyers and sellers pay the applicable rate upon deal closing (property listing is free with ₹0 upfront fee).\n\n"
                "Enter any property price (e.g., `75L` or `1.8 Cr`) or choose a preset to calculate exact amounts:"
            ),
            'intent': 'commission_calc',
            'quick_replies': [
                {"label": "₹60 Lakhs", "value": "60L"},
                {"label": "₹1.2 Crores", "value": "1.2 Cr"},
                {"label": "₹2.5 Crores", "value": "2.5 Cr"},
                {"label": "₹5 Crores", "value": "5 Cr"},
            ]
        }, 'commission_calc'

    if detected == 'faq_how_it_works':
        return {
            'reply': (
                "**How HPM Works (5-Step Process):**\n"
                "1. Owners list for free (zero upfront fee) & Buyers share requirements.\n"
                "2. Initial Property Review for completeness.\n"
                "3. Document & Approval Review (HMDA, GHMC, DTCP, RERA where applicable).\n"
                "4. Escorted Property Visits coordinated by HPM.\n"
                "5. Direct Negotiation & Registration (1% or 2% commission per side upon closing)."
            ),
            'intent': 'faq_how_it_works',
            'links': [{'label': 'Read Full How It Works Guide', 'url': '/how-it-works'}],
            'quick_replies': DEFAULT_QUICK_REPLIES[:4]
        }, 'faq_how_it_works'

    if detected == 'faq_approvals':
        return {
            'reply': (
                "**Property Approvals & Document Review:**\n"
                "We review available documentation including HMDA, GHMC, DTCP, and Telangana RERA approvals depending on property type.\n\n"
                "*Disclaimer:* Document review by HPM is not a legal title guarantee or government certification; buyers should independently verify title deeds and approvals with qualified legal professionals."
            ),
            'intent': 'faq_approvals',
            'links': [{'label': 'How HPM Reviews Properties', 'url': '/how-it-works'}],
            'quick_replies': DEFAULT_QUICK_REPLIES[:4]
        }, 'faq_approvals'

    if detected in ('faq_contact', 'faq_support'):
        return {
            'reply': (
                "**HPM Support & Contact:**\n"
                "• Direct Phone / WhatsApp: **9849992427**\n"
                "• Service Area: **Hyderabad, Telangana**\n"
                "• Escorted Property Visits: Available on request.\n\n"
                "How would you like to proceed?"
            ),
            'intent': detected,
            'links': [{'label': 'Open Contact Page', 'url': '/contact'}],
            'quick_replies': DEFAULT_QUICK_REPLIES[:5]
        }, detected

    if detected == 'greeting':
        return get_welcome_payload(is_admin=is_admin), 'greeting'

    # General fallback: check optional LLM if configured, else provide helpful guided prompt
    llm_ans = optional_llm_reply(text)
    if llm_ans:
        return {
            'reply': llm_ans,
            'intent': 'llm_faq',
            'quick_replies': DEFAULT_QUICK_REPLIES
        }, 'llm_faq'

    return {
        'reply': (
            "I'm your HPM Real Estate Assistant! You can type queries like *\"3 BHK apartment in Kokapet under 2 Cr\"* or *\"commission on 1.5 Cr\"*, "
            "or select one of the quick workflows below:"
        ),
        'intent': 'general',
        'quick_replies': DEFAULT_QUICK_REPLIES + (ADMIN_QUICK_REPLIES if is_admin else [])
    }, 'general'
