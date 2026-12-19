"""
Comprehensive Test Suite for HPM (Hyderabad Property Match) Web Application
Testing Clean Setup, Subbu Admin Authentication, Dynamic Land/Property Uploads, and Commission Engine
"""
import unittest
from app import app
from database import init_db, get_db_connection
from werkzeug.security import generate_password_hash

class HPMTestCase(unittest.TestCase):
    def setUp(self):
        init_db(force_reset=True)
        # Seed a test admin for automated testing
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("INSERT OR REPLACE INTO users (username, password_hash, name, role) VALUES (?, ?, ?, ?)",
                  ('test_admin', generate_password_hash('TestPass123!'), 'Test Admin', 'admin'))
        conn.commit()
        conn.close()
        self.app = app.test_client()
        self.app.testing = True

    def tearDown(self):
        init_db(force_reset=True)

    def test_homepage_clean_state(self):
        response = self.app.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Hyderabad Property Match', response.data)
        self.assertIn(b'Be Among Our First Property Listings', response.data)
        self.assertIn(b'Find Your Perfect Property', response.data)
        self.assertIn(b'in Hyderabad.', response.data)

    def test_properties_clean_state(self):
        response = self.app.get('/properties')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Properties for Sale in Hyderabad', response.data)
        self.assertIn(b'Showing <span class="text-brand-700">0</span> Available Properties', response.data)

    def test_seller_land_upload_and_public_visibility(self):
        # 0. Check seller form page headline
        sell_page = self.app.get('/sell')
        self.assertEqual(sell_page.status_code, 200)
        self.assertIn(b'List Your Property with', sell_page.data)
        self.assertIn(b'Hyderabad Property Match.', sell_page.data)

        # 1. Post new land/plot
        post_data = {
            'title': '300 Sq Yards Open Plot in Patancheru',
            'property_category': 'Plot',
            'bhk': 'Plot',
            'builtup_area': '0',
            'plot_size': '300',
            'bathrooms': '0',
            'furnishing': 'N/A',
            'possession_status': 'Immediate Registration',
            'floor_info': 'Ground',
            'seller_name': 'Subba Raju Landowner',
            'seller_phone': '+91 98888 12345',
            'seller_email': 'subbaraju@landowner.in',
            'location': 'Patancheru',
            'facing': 'East',
            'price': '9000000',
            'property_type': 'Residential Plot',
            'approval': 'HMDA Approved',
            'description': 'Direct clear title open plot ready for construction'
        }
        res = self.app.post('/sell', data=post_data, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Property Listed Successfully!', res.data)

        # 2. Confirm it immediately appears in the public plot inventory
        res_plots = self.app.get('/properties?category=Plot')
        self.assertEqual(res_plots.status_code, 200)
        self.assertIn(b'300 Sq Yards Open Plot in Patancheru', res_plots.data)
        self.assertIn(b'Patancheru', res_plots.data)

        # 3. View detail page
        res_detail = self.app.get('/property/1')
        self.assertEqual(res_detail.status_code, 200)
        self.assertIn(b'300 Sq Yards Open Plot in Patancheru', res_detail.data)

    def test_buyer_requirement_form(self):
        response = self.app.get('/buyer-requirement')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Find a Property That Matches', response.data)
        self.assertIn(b'Your Needs.', response.data)

        post_data = {
            'buyer_name': 'Siddharth Rao',
            'buyer_phone': '+91 99999 88888',
            'buyer_email': 'siddharth@buyer.in',
            'property_category': 'Plot',
            'bhk_preference': 'Any',
            'preferred_locations': ['Patancheru', 'Tellapur'],
            'min_budget': '5000000',
            'max_budget': '12000000',
            'min_size': '200',
            'max_size': '400',
            'purpose': 'Residential',
            'timeline': 'Immediate',
            'notes': 'Looking for HMDA layout land'
        }
        res = self.app.post('/buyer-requirement', data=post_data, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Requirement Submitted Successfully', res.data)

    def test_admin_auth_with_new_credentials(self):
        # 1. Access without login -> redirects to /login
        response = self.app.get('/admin')
        self.assertEqual(response.status_code, 302)

        # 2. Login page does NOT show credentials
        login_page = self.app.get('/login')
        self.assertEqual(login_page.status_code, 200)
        self.assertNotIn(b'admin123', login_page.data)
        self.assertNotIn(b'Default Demo Credentials', login_page.data)

        # 3. Failed login does NOT leak credentials
        bad_res = self.app.post('/login', data={'username': 'admin', 'password': 'wrongpassword'}, follow_redirects=True)
        self.assertIn(b'Invalid admin username or password', bad_res.data)
        self.assertNotIn(b'admin123', bad_res.data)

        # 4. Successful login with test admin
        login_res = self.app.post('/login', data={'username': 'test_admin', 'password': 'TestPass123!'}, follow_redirects=True)
        self.assertEqual(login_res.status_code, 200)
        self.assertIn(b'HPM Operations Admin Console', login_res.data)
        self.assertIn(b'Test Admin', login_res.data)
        self.assertIn(b'Inventory Management', login_res.data)

    def test_commission_calculator_api(self):
        # Below 1 Crore -> 2%
        res = self.app.get('/api/commission/calculate?price=7500000')
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data['rate_percent'], 2.0)
        self.assertEqual(data['commission_amount'], 150000.0)

        # Above 1 Crore -> 1%
        res = self.app.get('/api/commission/calculate?price=35000000')
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data['rate_percent'], 1.0)
        self.assertEqual(data['commission_amount'], 350000.0)

    def _chat(self, message, action=None):
        res = self.app.post('/api/chatbot', json={'message': message, 'action': action})
        self.assertEqual(res.status_code, 200)
        return res.get_json()

    def test_chatbot_ui_and_history_endpoints(self):
        for route in ['/', '/properties', '/buyer-requirement', '/sell', '/how-it-works', '/contact']:
            page = self.app.get(route)
            self.assertEqual(page.status_code, 200)
            self.assertIn(b'id="hpm-chat-launcher"', page.data)
            self.assertIn(b'id="hpm-chat-drawer"', page.data)
            self.assertIn(b'chatbot.js', page.data)

        hist = self.app.get('/api/chatbot/history')
        self.assertEqual(hist.status_code, 200)
        hdata = hist.get_json()
        chips = [c['label'] for c in hdata['welcome']['quick_replies']]
        for expected in ['Find a Property', 'Post Buyer Requirement', 'List My Property', 'Book a Site Visit', 'Commission Calculator', 'Talk to Support / FAQ']:
            self.assertIn(expected, chips)

        rst = self.app.post('/api/chatbot/reset')
        self.assertEqual(rst.status_code, 200)
        self.assertEqual(rst.get_json()['intent'], 'welcome')

    def test_chatbot_property_search_and_no_match(self):
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("""
            INSERT INTO properties (title, property_category, bhk, builtup_area, seller_name, seller_phone, location, facing, price, status)
            VALUES ('Skyline 3 BHK in Kokapet', 'Apartment', '3 BHK', 1950, 'Owner A', '9849992427', 'Kokapet', 'East', 15000000, 'active')
        """)
        c.execute("""
            INSERT INTO properties (title, property_category, bhk, plot_size, seller_name, seller_phone, location, facing, price, status)
            VALUES ('HMDA Plot in Patancheru', 'Plot', 'Plot', 250, 'Owner B', '9849992428', 'Patancheru', 'North', 7000000, 'active')
        """)
        conn.commit()
        conn.close()

        # Match natural language query
        res1 = self._chat('3 BHK apartment in Kokapet under 2 Cr')
        self.assertEqual(res1['intent'], 'search_property')
        self.assertEqual(len(res1['properties']), 1)
        self.assertEqual(res1['properties'][0]['title'], 'Skyline 3 BHK in Kokapet')
        self.assertEqual(res1['properties'][0]['url'], '/property/1')

        # No-match query
        res2 = self._chat('5 BHK villa in Jubilee Hills under 40L')
        self.assertEqual(res2['intent'], 'search_no_match')
        self.assertEqual(len(res2['properties']), 0)

    def test_chatbot_buyer_requirement_capture_and_auto_match(self):
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("""
            INSERT INTO properties (title, property_category, bhk, builtup_area, seller_name, seller_phone, location, facing, price, status)
            VALUES ('Matched 3 BHK in Gachibowli', 'Apartment', '3 BHK', 1800, 'Owner M', '9849991111', 'Gachibowli', 'East', 14000000, 'active')
        """)
        conn.commit()
        conn.close()

        self._chat('Post Buyer Requirement')
        self._chat('Apartment')
        self._chat('3 BHK')
        self._chat('Gachibowli, Kokapet')
        self._chat('1 Cr to 2 Cr')
        self._chat('1500 to 2200')
        self._chat('Residential')
        self._chat('1-3 Months')
        self._chat('Kiran Kumar')
        # Invalid phone first
        bad_phone = self._chat('12345')
        self.assertIn('valid 10-digit', bad_phone['reply'])
        # Valid phone
        self._chat('9849992427')
        self._chat('kiran@example.com')
        final_res = self._chat('East facing preferred')

        self.assertEqual(final_res['intent'], 'buyer_requirement_saved')
        self.assertEqual(len(final_res['properties']), 1)
        self.assertEqual(final_res['properties'][0]['title'], 'Matched 3 BHK in Gachibowli')

        conn = get_db_connection()
        c = conn.cursor()
        c.execute("SELECT * FROM buyer_requirements WHERE buyer_name = 'Kiran Kumar'")
        buyer = c.fetchone()
        self.assertIsNotNone(buyer)
        self.assertEqual(buyer['min_budget'], 10000000.0)
        self.assertEqual(buyer['max_budget'], 20000000.0)
        c.execute("SELECT * FROM matches WHERE buyer_id = ?", (buyer['id'],))
        self.assertIsNotNone(c.fetchone())
        conn.close()

    def test_chatbot_seller_listing_intake(self):
        self._chat('List My Property')
        self._chat('Plot')
        self._chat('300')
        self._chat('Patancheru')
        self._chat('Near ORR Exit 3')
        self._chat('East')
        self._chat('85L')
        self._chat('HMDA Approved')
        self._chat('300 Sq Yards Chat Plot in Patancheru')
        self._chat('Clear title ready to build')
        self._chat('Venkat Reddy')
        self._chat('9849992427')
        final_res = self._chat('skip')

        self.assertEqual(final_res['intent'], 'seller_listing_saved')
        self.assertEqual(len(final_res['properties']), 1)

        conn = get_db_connection()
        c = conn.cursor()
        c.execute("SELECT * FROM properties WHERE seller_name = 'Venkat Reddy'")
        prop = c.fetchone()
        conn.close()
        self.assertIsNotNone(prop)
        self.assertEqual(prop['price'], 8500000.0)
        self.assertEqual(prop['plot_size'], 300)
        self.assertEqual(prop['status'], 'active')

    def test_chatbot_site_visit_booking(self):
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("""
            INSERT INTO properties (title, property_category, bhk, builtup_area, seller_name, seller_phone, location, facing, price, status)
            VALUES ('Visit Ready Villa', 'Villa', '4 BHK', 3200, 'Owner V', '9849992222', 'Tellapur', 'East', 28000000, 'active')
        """)
        conn.commit()
        conn.close()

        self._chat('Book visit for property #1')
        self._chat('Ananya Sharma')
        self._chat('9885544332')
        self._chat('2026-12-20')
        self._chat('11:30 AM')
        final_res = self._chat('skip')

        self.assertEqual(final_res['intent'], 'visit_booked')
        self.assertIn('Confirmed', final_res['reply'])

        conn = get_db_connection()
        c = conn.cursor()
        c.execute("""
            SELECT v.*, b.buyer_name FROM visits v
            JOIN buyer_requirements b ON v.buyer_id = b.id
            WHERE v.property_id = 1
        """)
        visit = c.fetchone()
        conn.close()
        self.assertIsNotNone(visit)
        self.assertEqual(visit['buyer_name'], 'Ananya Sharma')
        self.assertEqual(visit['visit_date'], '2026-12-20')
        self.assertEqual(visit['status'], 'confirmed')

    def test_chatbot_commission_and_faq(self):
        r1 = self._chat('commission on 80L')
        self.assertEqual(r1['intent'], 'commission_calc')
        self.assertIn('2% per side', r1['reply'])
        self.assertIn('1.6 Lakhs', r1['reply'])

        r2 = self._chat('1.5 Cr')
        self.assertIn('1% per side', r2['reply'])
        self.assertIn('1.5 Lakhs', r2['reply'])

        r3 = self._chat('how hpm works')
        self.assertEqual(r3['intent'], 'faq_how_it_works')
        self.assertIn('5-Step Process', r3['reply'])

    def test_chatbot_admin_commands_and_dashboard_logs(self):
        # Unauthenticated request must NOT return visits
        unauth = self._chat('show pending visits')
        self.assertEqual(unauth['intent'], 'unauthorized_admin')

        # Log in as admin
        self.app.post('/login', data={'username': 'test_admin', 'password': 'TestPass123!'}, follow_redirects=True)

        # Create a property, buyer, visit, and deal to query
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("INSERT INTO properties (title, property_category, seller_name, seller_phone, location, price, status) VALUES ('Admin Check Unit', 'Plot', 'S1', '9000011111', 'Mokila', 9500000, 'active')")
        c.execute("INSERT INTO buyer_requirements (buyer_name, buyer_phone, preferred_locations, min_budget, max_budget, min_size, max_size) VALUES ('Lead One', '9000022222', 'Mokila', 8000000, 12000000, 200, 400)")
        c.execute("INSERT INTO visits (property_id, buyer_id, visit_date, visit_time, status) VALUES (1, 1, '2026-12-21', '10:00 AM', 'pending')")
        c.execute("INSERT INTO deals (property_id, buyer_id, deal_amount, commission_rate, commission_amount, status) VALUES (1, 1, 9500000, 2.0, 190000, 'negotiation')")
        conn.commit()
        conn.close()

        v_res = self._chat('show pending visits')
        self.assertEqual(v_res['intent'], 'admin_visits')
        self.assertIn('Admin Check Unit', v_res['reply'])

        l_res = self._chat("today's buyer leads")
        self.assertEqual(l_res['intent'], 'admin_leads')
        self.assertIn('Lead One', l_res['reply'])

        d_res = self._chat('deal summary')
        self.assertEqual(d_res['intent'], 'admin_deals')
        self.assertIn('Deal Pipeline Summary', d_res['reply'])

        # Check /admin renders Chatbot Activity & Leads section with logged session
        admin_page = self.app.get('/admin')
        self.assertEqual(admin_page.status_code, 200)
        self.assertIn(b'Chatbot Activity & Leads', admin_page.data)
        self.assertIn(b'show pending visits', admin_page.data)

    def test_terms_and_conditions_modal_and_form_links(self):
        # Seed one active property so we can also check /property/1
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("INSERT INTO properties (title, property_category, seller_name, seller_phone, location, price, status) VALUES ('Terms Check Plot', 'Plot', 'Owner', '9849992427', 'Kokapet', 10000000, 'active')")
        conn.commit()
        conn.close()

        for route in ['/', '/properties', '/sell', '/buyer-requirement', '/property/1']:
            res = self.app.get(route)
            self.assertEqual(res.status_code, 200)
            html = res.data.decode('utf-8')
            self.assertIn('id="hpm-terms-launcher"', html)
            self.assertIn('id="hpm-terms-modal"', html)
            self.assertIn('openHpmTermsModal(event)', html)
            self.assertIn('I Understand', html)
            for term_heading in [
                'Free Listing:', 'Commission Rate:', 'Genuine Details:',
                'Legal Verification:', 'No Direct Bypass:', 'Govt. Charges:',
                'Privacy:', 'Jurisdiction:'
            ]:
                self.assertIn(term_heading, html)

        for form_route in ['/sell', '/buyer-requirement', '/property/1']:
            form_html = self.app.get(form_route).data.decode('utf-8')
            self.assertIn('By submitting, you agree to our', form_html)
            self.assertIn('openHpmTermsModal(event)', form_html)

    def test_admin_edit_details_for_property_buyer_visit_deal(self):
        # Seed records
        conn = get_db_connection()
        c = conn.cursor()
        c.execute("""
            INSERT INTO properties (title, property_category, bhk, builtup_area, seller_name, seller_phone, location, facing, price, approval, status)
            VALUES ('Old Flat Title', 'Apartment', '2 BHK', 1200, 'Old Owner', '9000011111', 'Miyapur', 'East', 8000000, 'HMDA Approved', 'active')
        """)
        c.execute("""
            INSERT INTO buyer_requirements (buyer_name, buyer_phone, preferred_locations, min_budget, max_budget, min_size, max_size, status)
            VALUES ('Old Buyer', '9000022222', 'Miyapur', 7000000, 9000000, 1100, 1400, 'active')
        """)
        c.execute("INSERT INTO visits (property_id, buyer_id, visit_date, visit_time, executive_name, status) VALUES (1, 1, '2026-12-20', '10:00 AM', 'Lead A', 'confirmed')")
        c.execute("INSERT INTO deals (property_id, buyer_id, deal_amount, commission_rate, commission_amount, status) VALUES (1, 1, 8000000, 2.0, 160000, 'negotiation')")
        conn.commit()
        conn.close()

        # Unauthenticated edit attempt must redirect to login
        unauth = self.app.post('/admin/property/edit/1', data={'title': 'Hack'})
        self.assertEqual(unauth.status_code, 302)

        # Log in as admin
        self.app.post('/login', data={'username': 'test_admin', 'password': 'TestPass123!'}, follow_redirects=True)

        # Verify edit modals and Edit buttons exist on /admin
        admin_html = self.app.get('/admin').data.decode('utf-8')
        for modal_id in ['editPropertyModal', 'editBuyerModal', 'editVisitModal', 'editDealModal', 'openEditPropertyModal', 'openEditBuyerModal', 'openEditVisitModal', 'openEditDealModal']:
            self.assertIn(modal_id, admin_html)

        # 1. Edit Property
        res_p = self.app.post('/admin/property/edit/1', data={
            'title': 'Updated 3 BHK Luxury Flat',
            'property_category': 'Apartment',
            'bhk': '3 BHK',
            'builtup_area': '1850',
            'plot_size': '0',
            'bathrooms': '3',
            'furnishing': 'Semi-Furnished',
            'possession_status': 'Ready to Move',
            'floor_info': '10th Floor',
            'seller_name': 'Updated Owner',
            'seller_phone': '9849992427',
            'seller_email': 'owner@hpm.in',
            'location': 'Kokapet',
            'landmark': 'Near ORR',
            'facing': 'North-East',
            'price': '16500000',
            'price_negotiable': 'on',
            'approval': 'HMDA & RERA Approved',
            'description': 'Spacious corner flat',
            'features': 'Clubhouse, Gym',
            'status': 'active'
        }, follow_redirects=True)
        self.assertEqual(res_p.status_code, 200)
        self.assertIn(b'Updated 3 BHK Luxury Flat', res_p.data)

        # 2. Edit Buyer Requirement
        res_b = self.app.post('/admin/buyer/edit/1', data={
            'buyer_name': 'Updated Buyer',
            'buyer_phone': '9885544332',
            'buyer_email': 'buyer@hpm.in',
            'property_category': 'Villa',
            'bhk_preference': '4 BHK',
            'preferred_locations': 'Kokapet, Tellapur',
            'min_budget': '15000000',
            'max_budget': '25000000',
            'min_size': '2500',
            'max_size': '3500',
            'purpose': 'Residential',
            'timeline': 'Immediate',
            'notes': 'East facing only',
            'status': 'matched'
        }, follow_redirects=True)
        self.assertEqual(res_b.status_code, 200)
        self.assertIn(b'Updated Buyer', res_b.data)

        # 3. Edit Visit
        res_v = self.app.post('/admin/visit/edit/1', data={
            'visit_date': '2026-12-27',
            'visit_time': '03:00 PM',
            'executive_name': 'Senior Lead B',
            'status': 'completed',
            'notes': 'Client liked layout'
        }, follow_redirects=True)
        self.assertEqual(res_v.status_code, 200)
        self.assertIn(b'Senior Lead B', res_v.data)

        # 4. Edit Deal (verify commission recalculates from 2% -> 1% at >= 1 Cr)
        res_d = self.app.post('/admin/deal/edit/1', data={
            'deal_amount': '15000000',
            'status': 'agreement',
            'notes': 'Token paid'
        }, follow_redirects=True)
        self.assertEqual(res_d.status_code, 200)

        conn = get_db_connection()
        c = conn.cursor()
        c.execute("SELECT * FROM properties WHERE id = 1")
        p = c.fetchone()
        self.assertEqual(p['title'], 'Updated 3 BHK Luxury Flat')
        self.assertEqual(p['price'], 16500000.0)
        self.assertEqual(p['location'], 'Kokapet')

        c.execute("SELECT * FROM buyer_requirements WHERE id = 1")
        b = c.fetchone()
        self.assertEqual(b['buyer_name'], 'Updated Buyer')
        self.assertEqual(b['status'], 'matched')

        c.execute("SELECT * FROM visits WHERE id = 1")
        v = c.fetchone()
        self.assertEqual(v['visit_date'], '2026-12-27')
        self.assertEqual(v['executive_name'], 'Senior Lead B')
        self.assertEqual(v['status'], 'completed')

        c.execute("SELECT * FROM deals WHERE id = 1")
        d = c.fetchone()
        self.assertEqual(d['deal_amount'], 15000000.0)
        self.assertEqual(d['commission_rate'], 1.0)
        self.assertEqual(d['commission_amount'], 150000.0)
        self.assertEqual(d['status'], 'agreement')
        conn.close()

    def test_healthz_endpoint(self):
        res = self.app.get('/healthz')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json(), {'status': 'ok'})

if __name__ == '__main__':
    unittest.main()
