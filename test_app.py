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

if __name__ == '__main__':
    unittest.main()
