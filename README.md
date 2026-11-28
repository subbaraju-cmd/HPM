# HPM - Hyderabad Property Match

A modern, production-grade real estate web platform connecting genuine buyers and sellers for **Apartments, Luxury Villas, and Open Plots** across Hyderabad.

- **Flats & High-Rise Apartments**: 2 BHK, 3 BHK, 4 BHK & Penthouses (Kokapet, Gachibowli, Kondapur, Miyapur, etc.)
- **Luxury & Gated Villas**: Triplex & Independent Villas with private amenities (Tellapur, Kompally, Mokila, Manikonda)
- **Open Plots & Land Parcels**: HMDA & RERA approved residential & commercial land plots
- **Zero Buyer Fees**: 100% free for buyers with escorted weekend site visits on Saturdays & Sundays
- **Success-Based Seller Fee**: Transparent commission (**2%** below ₹1 Crore, **1%** at or above ₹1 Crore), payable only after official SRO registration
- **Protected Admin Console**: Multi-tier operations dashboard for inventory, matchmaking, visits, and deals
- **Contact Hotline**: `9849992427`

---

## 🔑 Operations Admin Portal

- **URL:** `/login`
- **Username:** `Subbu`
- **Password:** `Subbaraju@27`

*(Credentials are strictly authenticated via Werkzeug password hashing)*

---

## 🌟 Architecture & Features

### 1. Public Portals
- **Homepage (`/`)**: Hero search with instant category filters (Apartments, Villas, Plots), corridor price guides, and transparent commission breakdown.
- **Browse Properties (`/properties`)**: Filter by category, location, and price. Shows authentic user-uploaded photos or clean architectural badges.
- **Property Details (`/property/<id>`)**: Built-up area in Sft, BHK, bathrooms, floor info, plot extent in Sq.Yds, and weekend visit booking.
- **Buyer Requirement (`/buyer-requirement`)**: Post criteria (Category, BHK, Budget, Corridors) for automatic matching.
- **List Property (`/sell`)**: Direct property upload for sellers with zero upfront charges.

### 2. Admin Operations Console (`/admin`)
- **Inventory Management**: View, update, or archive all apartments, villas, and plots.
- **Automated Matchmaking**: Match buyers with compatible properties using custom scoring algorithms.
- **Site Visit Scheduling**: Manage Saturday & Sunday property walkthroughs.
- **Deal Tracking**: Track deal pipelines from initial proposal to registration with automated commission calculation.

---

## 🚀 Local Development

```bash
# 1. Clone repository
git clone https://github.com/subbaraju-cmd/HPM.git
cd HPM

# 2. Install dependencies
pip install -r requirements.txt

# 3. Start local development server
python app.py
```
Visit `http://localhost:5000` in your browser.

---

## 🌐 Deployment on Render

This repository is pre-configured with `render.yaml` and `Procfile` for seamless deployment on [Render](https://render.com):

1. Log in to [Render](https://dashboard.render.com/) with your email (`subbukarlapalem@gmail.com`).
2. Click **New +** -> **Web Service**.
3. Connect your GitHub account (`subbaraju-cmd`) and select the **`HPM`** repository.
4. Render will auto-detect the configuration:
   - **Environment:** `Python 3`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn app:app --workers 2 --bind 0.0.0.0:$PORT`
5. Click **Create Web Service**. Your live HTTPS link will be generated in 2–3 minutes!
