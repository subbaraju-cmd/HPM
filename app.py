import os
import sqlite3
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
from database import get_db_connection, init_db
from chatbot import process_chat_message, get_welcome_payload

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'hpm-hyderabad-property-match-secret-2026')

# Initialize database schema and admin account automatically on load
init_db()

UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'static', 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16 MB max

# Helper: Format Indian Rupee currency (Lakhs & Crores)
@app.template_filter('currency_inr')
def currency_inr(value):
    try:
        val = float(value)
        if val >= 10000000:
            cr = val / 10000000
            return f"₹ {cr:.2f} Cr".rstrip('0').rstrip('.') + " Cr" if not f"{cr:.2f}".endswith('.00') else f"₹ {int(cr)} Cr"
        elif val >= 100000:
            lakh = val / 100000
            return f"₹ {lakh:.2f} Lakhs".rstrip('0').rstrip('.') + " Lakhs" if not f"{lakh:.2f}".endswith('.00') else f"₹ {int(lakh)} Lakhs"
        else:
            return f"₹ {val:,.0f}"
    except (ValueError, TypeError):
        return str(value)

# Helper: Calculate Commission based on Slide 14:
# Below 1 Crore = 2%
# 1 Crore and Above = 1%
def calculate_commission(price):
    try:
        val = float(price)
        if val >= 10000000:
            rate = 1.0
        else:
            rate = 2.0
        amount = (val * rate) / 100.0
        return rate, amount
    except:
        return 2.0, 0.0

# Authentication decorator
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'admin_logged_in' not in session:
            flash('Please log in with admin username and password to access the operations dashboard.', 'warning')
            return redirect(url_for('login', next=request.url))
        return f(*args, **kwargs)
    return decorated_function

# ----------------- PUBLIC ROUTES ----------------- #

@app.route('/')
def index():
    conn = get_db_connection()
    cursor = conn.cursor()

    # Get featured properties (Apartments, Villas, and Plots)
    cursor.execute("""
        SELECT * FROM properties 
        WHERE status = 'active' 
        ORDER BY id DESC LIMIT 8
    """)
    featured_properties = cursor.fetchall()

    # Total counts
    cursor.execute("SELECT COUNT(*) FROM properties WHERE status = 'active'")
    active_count = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM buyer_requirements")
    buyer_count = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM deals WHERE status IN ('agreement', 'registration', 'closed')")
    deal_count = cursor.fetchone()[0]

    # Category breakdown
    cursor.execute("SELECT COUNT(*) FROM properties WHERE property_category = 'Apartment' AND status = 'active'")
    apartment_count = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM properties WHERE property_category = 'Villa' AND status = 'active'")
    villa_count = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM properties WHERE property_category = 'Plot' AND status = 'active'")
    plot_count = cursor.fetchone()[0]

    conn.close()
    return render_template('index.html',
                           featured_properties=featured_properties,
                           verified_count=active_count,
                           active_count=active_count,
                           buyer_count=buyer_count,
                           deal_count=deal_count,
                           apartment_count=apartment_count,
                           villa_count=villa_count,
                           plot_count=plot_count)

@app.route('/properties')
def properties():
    conn = get_db_connection()
    cursor = conn.cursor()

    # Filter parameters
    category = request.args.get('category', '').strip()
    bhk = request.args.get('bhk', '').strip()
    location = request.args.get('location', '').strip()
    facing = request.args.get('facing', '').strip()
    raw_min_price = request.args.get('min_price', '').strip()
    raw_max_price = request.args.get('max_price', '').strip()
    raw_budget = request.args.get('budget', '').strip()

    min_price = None
    max_price = None

    selected_budget = raw_budget or raw_max_price
    if selected_budget in ['less_50l', 'below_50l', 'below_5000000', 'under_50l']:
        max_price = 5000000.0
    elif selected_budget in ['50l_80l', '50l_to_80l', '5000000_8000000']:
        min_price = 5000000.0
        max_price = 8000000.0
    elif selected_budget in ['80l_1cr', '80l_to_1cr', '8000000_10000000']:
        min_price = 8000000.0
        max_price = 10000000.0
    elif selected_budget in ['1cr_3cr', '1cr_to_3cr', '10000000_30000000']:
        min_price = 10000000.0
        max_price = 30000000.0
    elif selected_budget in ['3cr_5cr', '3cr_to_5cr', '30000000_50000000']:
        min_price = 30000000.0
        max_price = 50000000.0
    elif selected_budget in ['5cr_10cr', '5cr_to_10cr', '50000000_100000000']:
        min_price = 50000000.0
        max_price = 100000000.0
    elif selected_budget in ['above_10cr', 'above_100000000', '10cr_above', 'more_10cr']:
        min_price = 100000000.0
    elif selected_budget in ['above_50l', 'above_5000000']:
        min_price = 5000000.0
    elif selected_budget in ['above_80l', 'above_8000000', '80l_above', '8000000_above']:
        min_price = 8000000.0
    else:
        if raw_max_price:
            try:
                max_price = float(raw_max_price)
            except ValueError:
                pass
        if raw_min_price:
            try:
                min_price = float(raw_min_price)
            except ValueError:
                pass
    min_size = request.args.get('min_size', type=int)
    max_size = request.args.get('max_size', type=int)
    sort_by = request.args.get('sort_by', 'newest')

    query = "SELECT * FROM properties WHERE status = 'active'"
    params = []

    if category and category not in ['All', 'All Categories']:
        query += " AND property_category = ?"
        params.append(category)

    if bhk and bhk not in ['All', 'All BHK']:
        query += " AND bhk LIKE ?"
        params.append(f"%{bhk}%")

    if location and location not in ['All', 'All Areas']:
        query += " AND location LIKE ?"
        params.append(f"%{location}%")

    if facing and facing != 'All':
        query += " AND facing LIKE ?"
        params.append(f"%{facing}%")

    if min_price:
        query += " AND price >= ?"
        params.append(min_price)
    if max_price:
        query += " AND price <= ?"
        params.append(max_price)

    if min_size:
        query += " AND (builtup_area >= ? OR plot_size >= ?)"
        params.extend([min_size, min_size])
    if max_size:
        query += " AND (builtup_area <= ? OR plot_size <= ?)"
        params.extend([max_size, max_size])

    if sort_by == 'price_asc':
        query += " ORDER BY price ASC"
    elif sort_by == 'price_desc':
        query += " ORDER BY price DESC"
    elif sort_by == 'size_desc':
        query += " ORDER BY builtup_area DESC, plot_size DESC"
    else:
        query += " ORDER BY id DESC"

    cursor.execute(query, params)
    property_listings = cursor.fetchall()

    # Unique locations
    cursor.execute("SELECT DISTINCT location FROM properties WHERE status = 'active'")
    locations = [row['location'] for row in cursor.fetchall()]

    conn.close()
    return render_template('properties.html',
                           properties=property_listings,
                           locations=locations,
                           current_filters=request.args)

@app.route('/property/<int:prop_id>')
def property_detail(prop_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM properties WHERE id = ?", (prop_id,))
    prop = cursor.fetchone()

    if not prop:
        conn.close()
        flash('Property not found or no longer available.', 'danger')
        return redirect(url_for('properties'))

    # Similar properties in the same category or location
    cursor.execute("""
        SELECT * FROM properties 
        WHERE id != ? AND (location = ? OR property_category = ?) AND status = 'active' 
        LIMIT 3
    """, (prop_id, prop['location'], prop['property_category']))
    similar = cursor.fetchall()
    if not similar:
        cursor.execute("SELECT * FROM properties WHERE id != ? AND status = 'active' LIMIT 3", (prop_id,))
        similar = cursor.fetchall()

    conn.close()
    return render_template('property_detail.html', property=prop, similar=similar)

@app.route('/buyer-requirement', methods=['GET', 'POST'])
def buyer_requirement():
    if request.method == 'POST':
        name = request.form.get('buyer_name', '').strip()
        phone = request.form.get('buyer_phone', '').strip()
        email = request.form.get('buyer_email', '').strip()
        category = request.form.get('property_category', 'All')
        bhk_pref = request.form.get('bhk_preference', 'Any')
        locations = request.form.getlist('preferred_locations')
        locations_str = ", ".join(locations) if locations else request.form.get('preferred_locations_text', 'Gachibowli, Kokapet')
        
        min_budget = float(request.form.get('min_budget', 5000000))
        max_budget = float(request.form.get('max_budget', 25000000))
        min_size = int(request.form.get('min_size', 1200))
        max_size = int(request.form.get('max_size', 3500))
        purpose = request.form.get('purpose', 'Residential')
        timeline = request.form.get('timeline', 'Immediate')
        notes = request.form.get('notes', '').strip()

        if not name or not phone:
            flash('Please enter your name and phone number.', 'danger')
            return render_template('buyer_form.html')

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO buyer_requirements (
                buyer_name, buyer_phone, buyer_email, property_category, bhk_preference,
                preferred_locations, min_budget, max_budget, min_size, max_size,
                purpose, timeline, notes, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')
        """, (name, phone, email, category, bhk_pref, locations_str, min_budget, max_budget, min_size, max_size, purpose, timeline, notes))
        buyer_id = cursor.lastrowid

        # Calculate instant matching properties
        matched_props = []
        loc_clause = " OR ".join(["location LIKE ?" for _ in locations]) if locations else "location LIKE ?"
        loc_params = [f"%{loc}%" for loc in locations] if locations else [f"%{locations_str}%"]

        cat_clause = "AND property_category = ?" if category != 'All' else ""
        cat_params = [category] if category != 'All' else []

        match_query = f"""
            SELECT id, title, property_category, bhk, builtup_area, plot_size, location, price, image_url
            FROM properties
            WHERE status = 'active'
              AND ({loc_clause})
              {cat_clause}
              AND price BETWEEN ? AND ?
            LIMIT 4
        """
        all_params = loc_params + cat_params + [min_budget * 0.8, max_budget * 1.2]
        cursor.execute(match_query, all_params)
        matched_props = cursor.fetchall()

        # If empty, fallback to budget matches
        if not matched_props:
            cursor.execute("""
                SELECT id, title, property_category, bhk, builtup_area, plot_size, location, price, image_url
                FROM properties
                WHERE status = 'active' AND price BETWEEN ? AND ?
                LIMIT 3
            """, (min_budget * 0.8, max_budget * 1.2))
            matched_props = cursor.fetchall()

        # Save matches in table
        for mp in matched_props:
            cursor.execute("""
                INSERT INTO matches (buyer_id, property_id, match_score, status, notes)
                VALUES (?, ?, 95, 'suggested', ?)
            """, (buyer_id, mp['id'], f"Matched {mp['property_category']} in {mp['location']} within budget"))

        conn.commit()
        conn.close()

        return render_template('buyer_success.html',
                               name=name,
                               phone=phone,
                               category=category,
                               locations=locations_str,
                               matched_count=len(matched_props),
                               matched_props=matched_props)

    return render_template('buyer_form.html')

@app.route('/sell', methods=['GET', 'POST'])
def seller_upload():
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        category = request.form.get('property_category', 'Apartment')
        bhk = request.form.get('bhk', '3 BHK') if category in ['Apartment', 'Villa'] else 'Plot'
        builtup_area = int(request.form.get('builtup_area', 0)) if category in ['Apartment', 'Villa'] else 0
        plot_size = int(request.form.get('plot_size', 0)) if category in ['Villa', 'Plot'] else 0
        bathrooms = int(request.form.get('bathrooms', 0)) if category in ['Apartment', 'Villa'] else 0
        furnishing = request.form.get('furnishing', 'Unfurnished')
        possession_status = request.form.get('possession_status', 'Ready to Move')
        floor_info = request.form.get('floor_info', '')

        seller_name = request.form.get('seller_name', '').strip()
        seller_phone = request.form.get('seller_phone', '').strip()
        seller_email = request.form.get('seller_email', '').strip()
        location = request.form.get('location', '').strip()
        landmark = request.form.get('landmark', '').strip()
        facing = request.form.get('facing', 'East')
        price = float(request.form.get('price', 10000000))
        price_negotiable = 1 if request.form.get('price_negotiable') else 0
        property_type = request.form.get('property_type', f"{category}")
        approval = request.form.get('approval', 'HMDA & RERA Approved')
        description = request.form.get('description', '').strip()
        features = request.form.get('features', 'Gated Community, 24/7 Security, 100% Power Backup, Covered Parking')

        # Only set image_url if an actual file was uploaded
        image_url = None
        if 'image_file' in request.files:
            file = request.files['image_file']
            if file and file.filename != '':
                filename = secure_filename(f"{int(datetime.now().timestamp())}_{file.filename}")
                file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                file.save(file_path)
                image_url = url_for('static', filename=f'uploads/{filename}')

        if not title or not seller_name or not seller_phone or not location:
            flash('Please fill in all required property specifications and contact details.', 'danger')
            return render_template('seller_form.html')

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO properties (
                title, property_category, bhk, builtup_area, plot_size, bathrooms,
                furnishing, possession_status, floor_info, seller_name, seller_phone, seller_email,
                location, landmark, facing, price, price_negotiable, property_type, approval,
                description, features, image_url, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')
        """, (title, category, bhk, builtup_area, plot_size, bathrooms,
              furnishing, possession_status, floor_info, seller_name, seller_phone, seller_email,
              location, landmark, facing, price, price_negotiable, property_type, approval,
              description, features, image_url))
        prop_id = cursor.lastrowid
        conn.commit()
        conn.close()

        rate, comm_est = calculate_commission(price)

        return render_template('seller_success.html',
                               prop_id=prop_id,
                               title=title,
                               category=category,
                               location=location,
                               price=price,
                               commission_rate=rate,
                               commission_amount=comm_est)

    return render_template('seller_form.html')

@app.route('/how-it-works')
def how_it_works():
    return render_template('how_it_works.html')

@app.route('/contact')
def contact():
    return render_template('contact.html')

# ----------------- ADMIN AUTHENTICATION ----------------- #

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE username = ?", (username,))
        user = cursor.fetchone()
        conn.close()

        if user and check_password_hash(user['password_hash'], password):
            session['admin_logged_in'] = True
            session['admin_id'] = user['id']
            session['admin_username'] = user['username']
            session['admin_name'] = user['name']
            flash(f"Welcome back, {user['name']}! Logged into HPM Admin Portal.", 'success')
            next_page = request.args.get('next')
            return redirect(next_page or url_for('admin_dashboard'))
        else:
            flash("Invalid admin username or password. Please try again.", 'danger')

    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out securely.', 'info')
    return redirect(url_for('login'))

# ----------------- ADMIN DASHBOARD & CONTROLS ----------------- #

@app.route('/admin')
@admin_required
def admin_dashboard():
    conn = get_db_connection()
    cursor = conn.cursor()

    # Statistics
    cursor.execute("SELECT COUNT(*) FROM properties")
    total_properties = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM properties WHERE status = 'active'")
    active_properties = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM properties WHERE status = 'sold'")
    sold_properties = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM buyer_requirements")
    buyer_requirements_count = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM visits WHERE status = 'confirmed'")
    visits_scheduled_count = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM deals WHERE status NOT IN ('closed', 'cancelled')")
    deals_in_progress_count = cursor.fetchone()[0]

    # Total closed/projected commission
    cursor.execute("SELECT SUM(deal_amount), SUM(commission_amount) FROM deals WHERE status != 'cancelled'")
    deal_sums = cursor.fetchone()
    total_deal_val = deal_sums[0] or 0.0
    total_comm_val = deal_sums[1] or 0.0

    # Recent properties
    cursor.execute("SELECT * FROM properties ORDER BY id DESC LIMIT 20")
    recent_properties = cursor.fetchall()

    # Recent buyers
    cursor.execute("SELECT * FROM buyer_requirements ORDER BY id DESC LIMIT 20")
    recent_buyers = cursor.fetchall()

    # Weekend Site Visits
    cursor.execute("""
        SELECT v.*, p.title as prop_title, p.location as prop_location, p.property_category,
               b.buyer_name, b.buyer_phone, p.seller_name, p.seller_phone
        FROM visits v
        JOIN properties p ON v.property_id = p.id
        JOIN buyer_requirements b ON v.buyer_id = b.id
        ORDER BY v.visit_date ASC, v.visit_time ASC
    """)
    all_visits = cursor.fetchall()

    # Deal Tracking
    cursor.execute("""
        SELECT d.*, p.title as prop_title, p.location as prop_location, p.property_category,
               b.buyer_name, b.buyer_phone, p.seller_name
        FROM deals d
        JOIN properties p ON d.property_id = p.id
        JOIN buyer_requirements b ON d.buyer_id = b.id
        ORDER BY d.id DESC
    """)
    all_deals = cursor.fetchall()

    # Smart Matches
    cursor.execute("""
        SELECT m.*, b.buyer_name, b.property_category as buyer_cat, b.bhk_preference, b.preferred_locations,
               b.min_budget, b.max_budget,
               p.title as prop_title, p.property_category as prop_cat, p.bhk as prop_bhk, p.location as prop_location,
               p.price as prop_price, p.builtup_area, p.plot_size, p.image_url
        FROM matches m
        JOIN buyer_requirements b ON m.buyer_id = b.id
        JOIN properties p ON m.property_id = p.id
        ORDER BY m.match_score DESC, m.id DESC
    """)
    all_matches = cursor.fetchall()

    # Chatbot Activity & Leads
    cursor.execute("SELECT COUNT(*) FROM chat_logs")
    chat_total_messages = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(DISTINCT session_id) FROM chat_logs")
    chat_total_sessions = cursor.fetchone()[0]

    cursor.execute("""
        SELECT
            COUNT(DISTINCT CASE WHEN linked_buyer_id IS NOT NULL THEN linked_buyer_id END) +
            COUNT(DISTINCT CASE WHEN linked_property_id IS NOT NULL THEN linked_property_id END) +
            COUNT(DISTINCT CASE WHEN linked_visit_id IS NOT NULL THEN linked_visit_id END)
        FROM chat_logs
    """)
    chat_leads_count = cursor.fetchone()[0] or 0

    cursor.execute("""
        SELECT cl.session_id,
               COUNT(*) as msg_count,
               MAX(cl.created_at) as last_active,
               MAX(cl.is_admin_chat) as is_admin_chat,
               MAX(cl.linked_buyer_id) as linked_buyer_id,
               MAX(cl.linked_property_id) as linked_property_id,
               MAX(cl.linked_visit_id) as linked_visit_id,
               GROUP_CONCAT(DISTINCT cl.intent) as intents,
               (SELECT message FROM chat_logs c2 WHERE c2.session_id = cl.session_id AND c2.sender = 'user' ORDER BY c2.id ASC LIMIT 1) as first_user_msg
        FROM chat_logs cl
        GROUP BY cl.session_id
        ORDER BY MAX(cl.id) DESC
        LIMIT 20
    """)
    chat_sessions = cursor.fetchall()

    cursor.execute("""
        SELECT cl.*,
               b.buyer_name, b.buyer_phone, b.property_category as buyer_cat, b.preferred_locations as buyer_locs,
               p.title as prop_title, p.location as prop_location, p.price as prop_price,
               v.visit_date, v.visit_time
        FROM chat_logs cl
        LEFT JOIN buyer_requirements b ON cl.linked_buyer_id = b.id
        LEFT JOIN properties p ON cl.linked_property_id = p.id
        LEFT JOIN visits v ON cl.linked_visit_id = v.id
        ORDER BY cl.id DESC
        LIMIT 80
    """)
    recent_chat_logs = cursor.fetchall()

    conn.close()

    return render_template('admin.html',
                           total_properties=total_properties,
                           active_properties=active_properties,
                           sold_properties=sold_properties,
                           verified_properties=active_properties,
                           pending_properties=0,
                           buyer_requirements_count=buyer_requirements_count,
                           visits_scheduled_count=visits_scheduled_count,
                           deals_in_progress_count=deals_in_progress_count,
                           total_deal_val=total_deal_val,
                           total_comm_val=total_comm_val,
                           recent_properties=recent_properties,
                           recent_buyers=recent_buyers,
                           visits=all_visits,
                           deals=all_deals,
                           matches=all_matches,
                           chat_total_messages=chat_total_messages,
                           chat_total_sessions=chat_total_sessions,
                           chat_leads_count=chat_leads_count,
                           chat_sessions=chat_sessions,
                           recent_chat_logs=recent_chat_logs)

# ----------------- ADMIN API & ACTIONS ----------------- #

@app.route('/admin/property/status', methods=['POST'])
@admin_required
def update_property_status():
    prop_id = request.form.get('property_id')
    new_status = request.form.get('status')
    if prop_id and new_status in ['active', 'sold', 'archived']:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE properties SET status = ? WHERE id = ?", (new_status, prop_id))
        conn.commit()
        conn.close()
        flash(f"Property #{prop_id} status updated to '{new_status.title()}'.", 'success')
    return redirect(url_for('admin_dashboard') + "#properties-tab")

@app.route('/admin/property/add', methods=['POST'])
@admin_required
def admin_add_property():
    title = request.form.get('title')
    category = request.form.get('property_category', 'Apartment')
    bhk = request.form.get('bhk', '3 BHK')
    builtup_area = int(request.form.get('builtup_area', 0))
    plot_size = int(request.form.get('plot_size', 0))
    bathrooms = int(request.form.get('bathrooms', 0))
    furnishing = request.form.get('furnishing', 'Semi-Furnished')
    possession_status = request.form.get('possession_status', 'Ready to Move')
    floor_info = request.form.get('floor_info', '')

    seller_name = request.form.get('seller_name')
    seller_phone = request.form.get('seller_phone')
    seller_email = request.form.get('seller_email', '')
    location = request.form.get('location')
    landmark = request.form.get('landmark', '')
    facing = request.form.get('facing', 'East')
    price = float(request.form.get('price', 10000000))
    property_type = request.form.get('property_type', category)
    approval = request.form.get('approval', 'HMDA & RERA Approved')
    description = request.form.get('description', '')
    features = request.form.get('features', 'HMDA Approved, 24/7 Security, Gated Community')
    # Check if admin uploaded an actual image file
    image_url = None
    if 'image_file' in request.files:
        file = request.files['image_file']
        if file and file.filename != '':
            filename = secure_filename(f"admin_{int(datetime.now().timestamp())}_{file.filename}")
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(file_path)
            image_url = url_for('static', filename=f'uploads/{filename}')
    elif request.form.get('image_url'):
        image_url = request.form.get('image_url').strip() or None

    status = request.form.get('status', 'active')

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO properties (
            title, property_category, bhk, builtup_area, plot_size, bathrooms,
            furnishing, possession_status, floor_info, seller_name, seller_phone, seller_email,
            location, landmark, facing, price, price_negotiable, property_type, approval,
            description, features, image_url, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?)
    """, (title, category, bhk, builtup_area, plot_size, bathrooms,
          furnishing, possession_status, floor_info, seller_name, seller_phone, seller_email,
          location, landmark, facing, price, property_type, approval,
          description, features, image_url, status))
    conn.commit()
    conn.close()
    flash(f"New property '{title}' added directly to inventory.", 'success')
    return redirect(url_for('admin_dashboard') + "#properties-tab")

@app.route('/admin/visit/schedule', methods=['POST'])
@admin_required
def admin_schedule_visit():
    property_id = request.form.get('property_id')
    buyer_id = request.form.get('buyer_id')
    visit_date = request.form.get('visit_date')
    visit_time = request.form.get('visit_time', '10:00 AM')
    executive_name = request.form.get('executive_name', 'HPM Field Lead')
    notes = request.form.get('notes', 'Weekend site visit arranged by HPM operations.')

    if property_id and buyer_id and visit_date:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO visits (property_id, buyer_id, visit_date, visit_time, executive_name, status, notes)
            VALUES (?, ?, ?, ?, ?, 'confirmed', ?)
        """, (property_id, buyer_id, visit_date, visit_time, executive_name, notes))
        conn.commit()
        conn.close()
        flash("Weekend site visit scheduled successfully!", 'success')
    return redirect(url_for('admin_dashboard') + "#visits-tab")

@app.route('/admin/visit/status', methods=['POST'])
@admin_required
def admin_update_visit_status():
    visit_id = request.form.get('visit_id')
    new_status = request.form.get('status')
    if visit_id and new_status:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE visits SET status = ? WHERE id = ?", (new_status, visit_id))
        conn.commit()
        conn.close()
        flash(f"Visit #{visit_id} marked as '{new_status.title()}'.", 'success')
    return redirect(url_for('admin_dashboard') + "#visits-tab")

@app.route('/admin/deal/add', methods=['POST'])
@admin_required
def admin_add_deal():
    property_id = request.form.get('property_id')
    buyer_id = request.form.get('buyer_id')
    deal_amount = float(request.form.get('deal_amount', 0))
    status = request.form.get('status', 'negotiation')
    notes = request.form.get('notes', '')

    rate, commission = calculate_commission(deal_amount)

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO deals (property_id, buyer_id, deal_amount, commission_rate, commission_amount, status, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (property_id, buyer_id, deal_amount, rate, commission, status, notes))
    conn.commit()
    conn.close()
    flash(f"New deal recorded! Deal value: ₹{deal_amount:,.0f}, Commission: ₹{commission:,.0f} ({rate}%).", 'success')
    return redirect(url_for('admin_dashboard') + "#deals-tab")

@app.route('/admin/deal/status', methods=['POST'])
@admin_required
def admin_update_deal_status():
    deal_id = request.form.get('deal_id')
    new_status = request.form.get('status')
    deal_amount = request.form.get('deal_amount')

    if deal_id and new_status:
        conn = get_db_connection()
        cursor = conn.cursor()
        if deal_amount:
            val = float(deal_amount)
            rate, comm = calculate_commission(val)
            cursor.execute("""
                UPDATE deals 
                SET status = ?, deal_amount = ?, commission_rate = ?, commission_amount = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (new_status, val, rate, comm, deal_id))
        else:
            cursor.execute("UPDATE deals SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (new_status, deal_id))
        conn.commit()
        conn.close()
        flash(f"Deal #{deal_id} status updated to '{new_status.title()}'.", 'success')
    return redirect(url_for('admin_dashboard') + "#deals-tab")


def _safe_int(val, default=0):
    try:
        return int(float(val))
    except (ValueError, TypeError):
        return default


def _safe_float(val, default=0.0):
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


@app.route('/admin/property/edit/<int:prop_id>', methods=['POST'])
@admin_required
def admin_edit_property(prop_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM properties WHERE id = ?", (prop_id,))
    existing = cursor.fetchone()
    if not existing:
        conn.close()
        flash(f"Property #{prop_id} not found.", 'danger')
        return redirect(url_for('admin_dashboard') + "#properties-tab")

    title = request.form.get('title', '').strip()
    category = request.form.get('property_category', existing['property_category']).strip()
    bhk = request.form.get('bhk', existing['bhk']).strip()
    builtup_area = _safe_int(request.form.get('builtup_area'), existing['builtup_area'])
    plot_size = _safe_int(request.form.get('plot_size'), existing['plot_size'])
    bathrooms = _safe_int(request.form.get('bathrooms'), existing['bathrooms'])
    furnishing = request.form.get('furnishing', existing['furnishing']).strip()
    possession_status = request.form.get('possession_status', existing['possession_status']).strip()
    floor_info = request.form.get('floor_info', existing['floor_info'] or '').strip()

    seller_name = request.form.get('seller_name', '').strip()
    seller_phone = request.form.get('seller_phone', '').strip()
    seller_email = request.form.get('seller_email', '').strip()
    location = request.form.get('location', '').strip()
    landmark = request.form.get('landmark', '').strip()
    facing = request.form.get('facing', existing['facing']).strip()
    price = _safe_float(request.form.get('price'), existing['price'])
    price_negotiable = 1 if request.form.get('price_negotiable') else 0
    approval = request.form.get('approval', existing['approval']).strip()
    description = request.form.get('description', '').strip()
    features = request.form.get('features', existing['features'] or '').strip()
    status = request.form.get('status', existing['status']).strip()
    if status not in ('active', 'sold', 'archived'):
        status = existing['status']

    if not title or not seller_name or not seller_phone or not location or price <= 0:
        conn.close()
        flash("Please provide valid title, owner name, phone, location, and positive price.", 'danger')
        return redirect(url_for('admin_dashboard') + "#properties-tab")

    image_url = existing['image_url']
    if request.form.get('remove_image'):
        image_url = None
    if 'image_file' in request.files:
        file = request.files['image_file']
        if file and file.filename != '':
            filename = secure_filename(f"admin_{int(datetime.now().timestamp())}_{file.filename}")
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(file_path)
            image_url = url_for('static', filename=f'uploads/{filename}')

    cursor.execute("""
        UPDATE properties SET
            title = ?, property_category = ?, bhk = ?, builtup_area = ?, plot_size = ?, bathrooms = ?,
            furnishing = ?, possession_status = ?, floor_info = ?,
            seller_name = ?, seller_phone = ?, seller_email = ?,
            location = ?, landmark = ?, facing = ?, price = ?, price_negotiable = ?,
            property_type = ?, approval = ?, description = ?, features = ?, image_url = ?, status = ?
        WHERE id = ?
    """, (
        title, category, bhk, builtup_area, plot_size, bathrooms,
        furnishing, possession_status, floor_info,
        seller_name, seller_phone, seller_email,
        location, landmark, facing, price, price_negotiable,
        category, approval, description, features, image_url, status, prop_id
    ))
    conn.commit()
    conn.close()
    flash(f"Property #{prop_id} ('{title}') details updated successfully.", 'success')
    return redirect(url_for('admin_dashboard') + "#properties-tab")


@app.route('/admin/buyer/edit/<int:buyer_id>', methods=['POST'])
@admin_required
def admin_edit_buyer(buyer_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM buyer_requirements WHERE id = ?", (buyer_id,))
    existing = cursor.fetchone()
    if not existing:
        conn.close()
        flash(f"Buyer inquiry #{buyer_id} not found.", 'danger')
        return redirect(url_for('admin_dashboard') + "#buyers-tab")

    buyer_name = request.form.get('buyer_name', '').strip()
    buyer_phone = request.form.get('buyer_phone', '').strip()
    buyer_email = request.form.get('buyer_email', '').strip()
    category = request.form.get('property_category', existing['property_category']).strip()
    bhk_pref = request.form.get('bhk_preference', existing['bhk_preference']).strip()
    preferred_locations = request.form.get('preferred_locations', '').strip()
    min_budget = _safe_float(request.form.get('min_budget'), existing['min_budget'])
    max_budget = _safe_float(request.form.get('max_budget'), existing['max_budget'])
    min_size = _safe_int(request.form.get('min_size'), existing['min_size'])
    max_size = _safe_int(request.form.get('max_size'), existing['max_size'])
    purpose = request.form.get('purpose', existing['purpose']).strip()
    timeline = request.form.get('timeline', existing['timeline']).strip()
    notes = request.form.get('notes', '').strip()
    status = request.form.get('status', existing['status']).strip()
    if status not in ('active', 'matched', 'closed'):
        status = existing['status']

    if not buyer_name or not buyer_phone or not preferred_locations:
        conn.close()
        flash("Please provide buyer name, phone number, and preferred locations.", 'danger')
        return redirect(url_for('admin_dashboard') + "#buyers-tab")

    if max_budget < min_budget:
        min_budget, max_budget = max_budget, min_budget
    if max_size < min_size:
        min_size, max_size = max_size, min_size

    cursor.execute("""
        UPDATE buyer_requirements SET
            buyer_name = ?, buyer_phone = ?, buyer_email = ?,
            property_category = ?, bhk_preference = ?, preferred_locations = ?,
            min_budget = ?, max_budget = ?, min_size = ?, max_size = ?,
            purpose = ?, timeline = ?, notes = ?, status = ?
        WHERE id = ?
    """, (
        buyer_name, buyer_phone, buyer_email,
        category, bhk_pref, preferred_locations,
        min_budget, max_budget, min_size, max_size,
        purpose, timeline, notes, status, buyer_id
    ))
    conn.commit()
    conn.close()
    flash(f"Buyer inquiry #{buyer_id} ({buyer_name}) updated successfully.", 'success')
    return redirect(url_for('admin_dashboard') + "#buyers-tab")


@app.route('/admin/visit/edit/<int:visit_id>', methods=['POST'])
@admin_required
def admin_edit_visit(visit_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM visits WHERE id = ?", (visit_id,))
    existing = cursor.fetchone()
    if not existing:
        conn.close()
        flash(f"Visit #{visit_id} not found.", 'danger')
        return redirect(url_for('admin_dashboard') + "#visits-tab")

    visit_date = request.form.get('visit_date', existing['visit_date']).strip()
    visit_time = request.form.get('visit_time', existing['visit_time']).strip()
    executive_name = request.form.get('executive_name', existing['executive_name']).strip() or 'HPM Field Lead'
    status = request.form.get('status', existing['status']).strip()
    notes = request.form.get('notes', '').strip()
    if status not in ('pending', 'confirmed', 'completed', 'cancelled'):
        status = existing['status']

    cursor.execute("""
        UPDATE visits SET
            visit_date = ?, visit_time = ?, executive_name = ?, status = ?, notes = ?
        WHERE id = ?
    """, (visit_date, visit_time, executive_name, status, notes, visit_id))
    conn.commit()
    conn.close()
    flash(f"Visit #{visit_id} updated successfully.", 'success')
    return redirect(url_for('admin_dashboard') + "#visits-tab")


@app.route('/admin/deal/edit/<int:deal_id>', methods=['POST'])
@admin_required
def admin_edit_deal(deal_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM deals WHERE id = ?", (deal_id,))
    existing = cursor.fetchone()
    if not existing:
        conn.close()
        flash(f"Deal #{deal_id} not found.", 'danger')
        return redirect(url_for('admin_dashboard') + "#deals-tab")

    deal_amount = _safe_float(request.form.get('deal_amount'), existing['deal_amount'])
    if deal_amount <= 0:
        conn.close()
        flash("Please enter a valid positive deal amount.", 'danger')
        return redirect(url_for('admin_dashboard') + "#deals-tab")

    status = request.form.get('status', existing['status']).strip()
    notes = request.form.get('notes', '').strip()
    rate, commission = calculate_commission(deal_amount)

    cursor.execute("""
        UPDATE deals SET
            deal_amount = ?, commission_rate = ?, commission_amount = ?,
            status = ?, notes = ?, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (deal_amount, rate, commission, status, notes, deal_id))
    conn.commit()
    conn.close()
    flash(f"Deal #{deal_id} updated! Deal value: ₹{deal_amount:,.0f}, Commission: ₹{commission:,.0f} ({rate}%).", 'success')
    return redirect(url_for('admin_dashboard') + "#deals-tab")

@app.route('/admin/match/generate', methods=['POST'])
@admin_required
def admin_generate_matches():
    """Generates matches between buyers and properties considering category, BHK, location and budget"""
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM buyer_requirements WHERE status != 'closed'")
    buyers = cursor.fetchall()

    cursor.execute("SELECT * FROM properties WHERE status = 'active'")
    properties = cursor.fetchall()

    new_matches = 0
    for b in buyers:
        b_locs = [x.strip().lower() for x in b['preferred_locations'].split(',')]
        b_cat = b['property_category']
        b_bhk = b['bhk_preference']

        for p in properties:
            p_loc = p['location'].lower()
            p_cat = p['property_category']
            p_bhk = p['bhk']

            loc_match = any(loc in p_loc or p_loc in loc for loc in b_locs)
            cat_match = (b_cat == 'All' or b_cat == p_cat)
            bhk_match = (b_bhk == 'Any' or b_bhk in p_bhk or p_bhk in b_bhk)
            budget_match = (b['min_budget'] * 0.8) <= p['price'] <= (b['max_budget'] * 1.2)

            score = 50
            if loc_match:
                score += 25
            if cat_match:
                score += 15
            if bhk_match:
                score += 10
            if budget_match:
                score += 15

            if score >= 75:
                # Check if already matched
                cursor.execute("SELECT id FROM matches WHERE buyer_id = ? AND property_id = ?", (b['id'], p['id']))
                if not cursor.fetchone():
                    cursor.execute("""
                        INSERT INTO matches (buyer_id, property_id, match_score, status, notes)
                        VALUES (?, ?, ?, 'suggested', ?)
                    """, (b['id'], p['id'], min(score, 99), f"Matched {p_cat} ({p_bhk}) in {p['location']} within target budget."))
                    new_matches += 1

    conn.commit()
    conn.close()
    flash(f"Smart Matchmaking completed: {new_matches} new high-confidence matches found!", 'success')
    return redirect(url_for('admin_dashboard') + "#matches-tab")

@app.route('/admin/match/status', methods=['POST'])
@admin_required
def admin_update_match_status():
    match_id = request.form.get('match_id')
    new_status = request.form.get('status')
    if match_id and new_status:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE matches SET status = ? WHERE id = ?", (new_status, match_id))
        conn.commit()
        conn.close()
        flash(f"Match #{match_id} status updated to '{new_status.title()}'.", 'success')
    return redirect(url_for('admin_dashboard') + "#matches-tab")

# ----------------- JSON API ENDPOINTS ----------------- #

@app.route('/api/commission/calculate')
def api_commission_calculate():
    price = request.args.get('price', 0, type=float)
    rate, amount = calculate_commission(price)
    return jsonify({
        'price': price,
        'rate_percent': rate,
        'commission_amount': amount,
        'formatted_commission': currency_inr(amount),
        'seller_commission': amount,
        'buyer_commission': amount,
        'total_commission': amount * 2.0,
        'formatted_seller_commission': currency_inr(amount),
        'formatted_buyer_commission': currency_inr(amount),
        'formatted_total_commission': currency_inr(amount * 2.0)
    })


@app.route('/api/chatbot', methods=['POST'])
def api_chatbot():
    payload = request.get_json(silent=True) or {}
    user_message = str(payload.get('message', '') or '')
    action = payload.get('action')
    page_context = payload.get('page_context')
    result = process_chat_message(session, user_message, action=action, page_context=page_context)
    return jsonify(result)


@app.route('/api/chatbot/history', methods=['GET'])
def api_chatbot_history():
    is_admin = bool(session.get('admin_logged_in'))
    welcome = get_welcome_payload(is_admin=is_admin)
    return jsonify({
        'history': session.get('chat_history', []),
        'welcome': welcome,
        'is_admin': is_admin,
        'session_id': session.get('chat_session_id')
    })


@app.route('/api/chatbot/reset', methods=['POST'])
def api_chatbot_reset():
    session.pop('chat_state', None)
    session.pop('chat_history', None)
    session.pop('chat_session_id', None)
    session.modified = True
    is_admin = bool(session.get('admin_logged_in'))
    return jsonify(get_welcome_payload(is_admin=is_admin))


@app.route('/healthz', methods=['GET', 'HEAD'])
def healthz():
    return jsonify({'status': 'ok'}), 200

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
