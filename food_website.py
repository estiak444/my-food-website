"""
Self-Contained Food Business Website (Python + HTML + CSS + JS in ONE file)
==========================================================================
How to use:
1. Put this single file (`food_website.py`) inside any empty folder.
2. Run:  python food_website.py
3. Open:
   - Customer Menu:  http://localhost:3000
   - Owner Admin:    http://localhost:3000/admin  (Default PIN: 1234)
"""

import base64
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

PORT = int(os.environ.get("PORT", 3000))
HOST = os.environ.get("HOST", "0.0.0.0")
DEFAULT_ADMIN_PIN = os.environ.get("ADMIN_PIN", "1234")

ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR") or (ROOT_DIR / "data"))
UPLOADS_DIR = DATA_DIR / "uploads"
STORE_FILE = DATA_DIR / "store.json"

MAX_BODY_BYTES = 10 * 1024 * 1024  # 10 MB
SESSION_TTL_SECONDS = 7 * 24 * 60 * 60  # 7 days
MAX_LOGIN_ATTEMPTS = 5
LOGIN_WINDOW_SECONDS = 300

STORE_LOCK = threading.Lock()
LOGIN_ATTEMPTS: dict[str, tuple[int, float]] = {}

EXTRA_MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
}


def make_starter_svg(bg1: str, bg2: str, accent: str, label: str, subtitle: str) -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 480">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{bg1}"/>
      <stop offset="100%" stop-color="{bg2}"/>
    </linearGradient>
  </defs>
  <rect width="640" height="480" fill="url(#g)"/>
  <circle cx="320" cy="215" r="118" fill="#ffffff" fill-opacity="0.92"/>
  <circle cx="320" cy="215" r="94" fill="none" stroke="{accent}" stroke-width="6" stroke-dasharray="12 8"/>
  <circle cx="320" cy="215" r="56" fill="{accent}" fill-opacity="0.18"/>
  <text x="320" y="224" text-anchor="middle" font-family="Georgia, serif" font-size="28" font-weight="700" fill="#1f1a17">{label}</text>
  <text x="320" y="388" text-anchor="middle" font-family="sans-serif" font-size="20" font-weight="600" fill="#ffffff" fill-opacity="0.92">{subtitle}</text>
</svg>"""


STARTER_SVGS = {
    "chicken-bowl.svg": make_starter_svg("#8C3B2B", "#C84B31", "#D97706", "Chicken Bowl", "Saffron Rice & Herbs"),
    "smash-burger.svg": make_starter_svg("#3B271E", "#7C3F23", "#C84B31", "Smash Burger", "Double Cheddar & Brioche"),
    "chili-wings.svg": make_starter_svg("#5A2318", "#9E2A1C", "#F59E0B", "Chili Wings", "Crispy Garlic Glaze"),
    "mango-cooler.svg": make_starter_svg("#B45309", "#F59E0B", "#1D7A4C", "Mango Cooler", "Chilled Citrus & Mint"),
}

INDEX_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Menu — Food Business</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet" />
  <link rel="stylesheet" href="/styles.css" />
</head>
<body>
  <header class="site-header">
    <div class="container header-inner">
      <a href="/" class="brand">
        <div class="brand-mark" id="brandMark">S</div>
        <div class="brand-text">
          <div class="brand-name" id="brandName">Loading...</div>
          <div class="status-pill" id="storeStatus">
            <span class="status-dot"></span>
            <span id="storeStatusText">Open for orders</span>
          </div>
        </div>
      </a>

      <div class="header-actions">
        <div class="currency-switch" role="group" aria-label="Currency display">
          <button type="button" class="currency-btn active" data-currency-view="both">TK &amp; RMB</button>
          <button type="button" class="currency-btn" data-currency-view="tk">TK &#2547;</button>
          <button type="button" class="currency-btn" data-currency-view="rmb">RMB &yen;</button>
        </div>
        <a href="/admin" class="btn btn-secondary btn-sm">Owner Admin</a>
        <button class="btn btn-primary btn-sm" id="openBagBtn" type="button">
          Bag (<span id="bagCount">0</span>)
        </button>
      </div>
    </div>
  </header>

  <main class="container">
    <section class="hero">
      <div class="hero-card">
        <div class="hero-badge" id="heroNotice">Same-day local delivery &amp; pickup</div>
        <h1 id="heroTitle">Freshly prepared meals, made to order.</h1>
        <p class="hero-tagline" id="heroTagline"></p>
      </div>
    </section>

    <section class="menu-controls" aria-label="Filter menu">
      <div class="category-pills" id="categoryPills"></div>
      <div class="search-box">
        <span class="search-icon" aria-hidden="true">&#128269;</span>
        <input type="search" id="searchInput" placeholder="Search dishes..." aria-label="Search dishes" />
      </div>
    </section>

    <section id="dishGrid" class="dish-grid" aria-live="polite"></section>
  </main>

  <div class="drawer-backdrop" id="bagDrawerBackdrop" aria-hidden="true">
    <aside class="drawer" aria-label="Your Order Bag">
      <div class="drawer-header">
        <h2 style="font-size: 1.35rem;">Your Order</h2>
        <button class="btn btn-ghost btn-sm" id="closeBagBtn" type="button">Close</button>
      </div>
      <div class="drawer-content" id="bagContent"></div>
      <div class="drawer-footer" id="bagFooter"></div>
    </aside>
  </div>

  <div class="toast" id="toast"></div>
  <script src="/app.js"></script>
</body>
</html>
"""

ADMIN_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Owner Admin — Menu &amp; Cost Manager</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet" />
  <link rel="stylesheet" href="/styles.css" />
</head>
<body>
  <header class="site-header">
    <div class="container header-inner">
      <a href="/" class="brand">
        <div class="brand-mark" id="adminBrandMark">A</div>
        <div class="brand-text">
          <div class="brand-name" id="adminBrandName">Owner Dashboard</div>
          <div style="font-size: 0.78rem; color: var(--muted);">Add, edit, or remove dishes &amp; costs</div>
        </div>
      </a>

      <div class="header-actions">
        <button class="btn btn-secondary btn-sm" id="copyLinkBtn" type="button">Copy Store Link</button>
        <a href="/" class="btn btn-primary btn-sm">View Live Menu</a>
        <button class="btn btn-ghost btn-sm" id="logoutBtn" type="button" style="display: none;">Log Out</button>
      </div>
    </div>
  </header>

  <main class="container admin-shell">
    <section id="loginView" class="card" style="max-width: 420px; margin: 40px auto; display: none;">
      <h1 style="font-size: 1.6rem; margin-bottom: 8px;">Owner Login</h1>
      <p style="color: var(--muted); margin-top: 0; font-size: 0.92rem;">
        Enter your owner PIN to add or remove dishes, update prices, and manage orders.
      </p>
      <div id="loginError" class="alert alert-error" style="display: none;"></div>
      <form id="loginForm">
        <div class="field">
          <label for="pinInput">Owner PIN</label>
          <input class="input" id="pinInput" type="password" inputmode="numeric" required placeholder="Enter PIN (default: 1234)" />
        </div>
        <button class="btn btn-primary" type="submit" style="width: 100%;">Unlock Admin Panel</button>
      </form>
    </section>

    <section id="dashboardView" style="display: none;">
      <div id="defaultPinBanner" class="alert alert-warn" style="display: none;">
        <strong>Security tip:</strong> You are currently using the default PIN (<code>1234</code>).
        Go to the <strong>Business Settings</strong> tab to set your own private PIN before sharing your website link.
      </div>

      <div class="admin-tabs">
        <button class="pill active" type="button" data-tab="dishes">Menu &amp; Dishes</button>
        <button class="pill" type="button" data-tab="orders">Customer Orders (<span id="orderBadgeCount">0</span>)</button>
        <button class="pill" type="button" data-tab="settings">Business Settings</button>
      </div>

      <div id="tab-dishes" class="tab-panel">
        <div class="admin-layout">
          <form class="card" id="addDishForm">
            <h2 style="font-size: 1.35rem; margin-bottom: 14px;">Add a New Dish</h2>

            <div class="field">
              <label for="dishName">Dish Name *</label>
              <input class="input" id="dishName" required placeholder="e.g. Grilled Salmon Plate" />
            </div>

            <div class="form-grid-2">
              <div class="field">
                <label for="dishPriceTk">Cost in TK (&#2547;) *</label>
                <input class="input" id="dishPriceTk" type="number" step="0.01" min="0" required placeholder="420" />
              </div>
              <div class="field">
                <label for="dishPriceRmb">Cost in RMB (&yen;) *</label>
                <input class="input" id="dishPriceRmb" type="number" step="0.01" min="0" required placeholder="25" />
              </div>
            </div>

            <div class="field">
              <label for="dishCategory">Category *</label>
              <input class="input" id="dishCategory" list="categorySuggestions" required placeholder="e.g. Mains" value="Mains" />
              <datalist id="categorySuggestions">
                <option value="Starters"></option>
                <option value="Mains"></option>
                <option value="Sides"></option>
                <option value="Desserts"></option>
                <option value="Drinks"></option>
              </datalist>
            </div>

            <div class="field">
              <label for="dishBadge">Tag / Highlight (optional)</label>
              <input class="input" id="dishBadge" placeholder="e.g. Bestseller, Spicy, Veg" />
            </div>

            <div class="field">
              <label for="dishDescription">Description</label>
              <textarea class="textarea" id="dishDescription" placeholder="Short appetizing description of ingredients..."></textarea>
            </div>

            <div class="field">
              <label>Dish Photo (upload or paste URL)</label>
              <div class="image-preview-box" id="addImagePreview">
                <span style="color: var(--muted); font-size: 0.84rem;">No photo selected</span>
              </div>
              <input type="file" id="dishImageFile" accept="image/*" style="margin-bottom: 8px; font-size: 0.85rem;" />
              <input class="input" id="dishImageUrl" placeholder="Or paste image URL (https://...)" />
            </div>

            <label style="display: flex; align-items: center; gap: 8px; margin-bottom: 16px; cursor: pointer;">
              <input type="checkbox" id="dishAvailable" checked />
              <span style="font-size: 0.9rem; font-weight: 600;">Available on menu right away</span>
            </label>

            <button class="btn btn-primary" type="submit" id="addDishBtn" style="width: 100%;">+ Add Dish to Menu</button>
          </form>

          <div>
            <div style="display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 14px; flex-wrap: wrap;">
              <h2 style="font-size: 1.35rem;">Current Menu (<span id="dishCount">0</span>)</h2>
              <input class="input" id="adminDishSearch" placeholder="Search dishes..." style="max-width: 240px;" />
            </div>
            <div id="adminDishList" class="dish-admin-list"></div>
          </div>
        </div>
      </div>

      <div id="tab-orders" class="tab-panel" style="display: none;">
        <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 16px;">
          <h2 style="font-size: 1.35rem;">Incoming Customer Orders</h2>
          <button class="btn btn-secondary btn-sm" type="button" id="refreshOrdersBtn">Refresh Orders</button>
        </div>
        <div id="ordersList" class="dish-admin-list"></div>
      </div>

      <div id="tab-settings" class="tab-panel" style="display: none;">
        <form class="card" id="settingsForm" style="max-width: 680px;">
          <h2 style="font-size: 1.35rem; margin-bottom: 16px;">Business &amp; Website Settings</h2>

          <div class="form-grid-2">
            <div class="field">
              <label for="setBusinessName">Business Name *</label>
              <input class="input" id="setBusinessName" required />
            </div>
            <div class="field">
              <label for="setDefaultCurrencyView">Default Menu Price Display</label>
              <select class="select" id="setDefaultCurrencyView">
                <option value="both">Both TK (&#2547;) &amp; RMB (&yen;)</option>
                <option value="tk">TK (&#2547;) only</option>
                <option value="rmb">RMB (&yen;) only</option>
              </select>
            </div>
          </div>

          <div class="field">
            <label for="setRmbToTkRate">Exchange Rate (1 RMB = ? TK)</label>
            <input class="input" id="setRmbToTkRate" type="number" step="0.01" min="0.01" required />
          </div>

          <div class="field">
            <label for="setTagline">Hero Tagline</label>
            <input class="input" id="setTagline" />
          </div>

          <div class="field">
            <label for="setHeroNotice">Top Banner Notice</label>
            <input class="input" id="setHeroNotice" placeholder="e.g. Same-day delivery across the city" />
          </div>

          <div class="form-grid-2">
            <div class="field">
              <label for="setDeliveryFeeTk">Delivery Fee (TK &#2547;)</label>
              <input class="input" id="setDeliveryFeeTk" type="number" step="0.01" min="0" />
            </div>
            <div class="field">
              <label for="setDeliveryFeeRmb">Delivery Fee (RMB &yen;)</label>
              <input class="input" id="setDeliveryFeeRmb" type="number" step="0.01" min="0" />
            </div>
          </div>

          <div class="field">
            <label for="setWhatsapp">WhatsApp Number (optional, with country code)</label>
            <input class="input" id="setWhatsapp" placeholder="e.g. +8801712345678" />
          </div>

          <label style="display: flex; align-items: center; gap: 8px; margin-bottom: 18px; cursor: pointer;">
            <input type="checkbox" id="setIsOpen" />
            <span style="font-weight: 600;">Store is open for online orders</span>
          </label>

          <hr style="border: none; border-top: 1px solid var(--border); margin: 18px 0;" />

          <div class="field">
            <label for="setNewPin">Change Owner PIN (leave blank to keep current PIN)</label>
            <input class="input" id="setNewPin" type="password" inputmode="numeric" minlength="4" placeholder="Enter new 4+ digit PIN" />
          </div>

          <button class="btn btn-primary" type="submit">Save Settings</button>
        </form>
      </div>
    </section>
  </main>

  <div class="modal-backdrop" id="editModalBackdrop" aria-hidden="true">
    <div class="modal">
      <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 14px;">
        <h2 style="font-size: 1.35rem;">Edit Dish</h2>
        <button class="btn btn-ghost btn-sm" type="button" id="closeEditModal">Close</button>
      </div>
      <form id="editDishForm">
        <input type="hidden" id="editDishId" />
        <div class="field">
          <label for="editDishName">Dish Name *</label>
          <input class="input" id="editDishName" required />
        </div>
        <div class="form-grid-2">
          <div class="field">
            <label for="editDishPriceTk">Cost in TK (&#2547;) *</label>
            <input class="input" id="editDishPriceTk" type="number" step="0.01" min="0" required />
          </div>
          <div class="field">
            <label for="editDishPriceRmb">Cost in RMB (&yen;) *</label>
            <input class="input" id="editDishPriceRmb" type="number" step="0.01" min="0" required />
          </div>
        </div>
        <div class="field">
          <label for="editDishCategory">Category *</label>
          <input class="input" id="editDishCategory" list="categorySuggestions" required />
        </div>
        <div class="field">
          <label for="editDishBadge">Tag / Highlight</label>
          <input class="input" id="editDishBadge" />
        </div>
        <div class="field">
          <label for="editDishDescription">Description</label>
          <textarea class="textarea" id="editDishDescription"></textarea>
        </div>
        <div class="field">
          <label>Photo</label>
          <div class="image-preview-box" id="editImagePreview"></div>
          <input type="file" id="editDishImageFile" accept="image/*" style="margin-bottom: 8px; font-size: 0.85rem;" />
          <input class="input" id="editDishImageUrl" placeholder="Image URL or path" />
        </div>
        <label style="display: flex; align-items: center; gap: 8px; margin-bottom: 16px; cursor: pointer;">
          <input type="checkbox" id="editDishAvailable" />
          <span style="font-weight: 600;">Available on menu</span>
        </label>
        <div style="display: flex; justify-content: flex-end; gap: 10px;">
          <button class="btn btn-secondary" type="button" id="cancelEditBtn">Cancel</button>
          <button class="btn btn-primary" type="submit">Save Changes</button>
        </div>
      </form>
    </div>
  </div>

  <div class="toast" id="toast"></div>
  <script src="/admin.js"></script>
</body>
</html>
"""

STYLES_CSS = r""":root {
  --bg: #faf7f2;
  --surface: #ffffff;
  --surface-alt: #f3ede3;
  --ink: #1f1a17;
  --muted: #6e6259;
  --accent: #c84b31;
  --accent-hover: #ae3d26;
  --accent-soft: #fbeae6;
  --gold: #d97706;
  --success: #1d7a4c;
  --success-soft: #e7f6ee;
  --danger: #b91c1c;
  --danger-soft: #fee2e2;
  --border: #e6ddd0;
  --shadow-sm: 0 2px 8px rgba(31, 26, 23, 0.05);
  --shadow-md: 0 10px 28px rgba(31, 26, 23, 0.08);
  --radius: 16px;
  --radius-sm: 10px;
}
* { box-sizing: border-box; }
html, body {
  margin: 0; padding: 0; background: var(--bg); color: var(--ink);
  font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  line-height: 1.5; -webkit-font-smoothing: antialiased;
}
h1, h2, h3, .serif { font-family: 'Fraunces', Georgia, serif; letter-spacing: -0.02em; margin: 0; }
a { color: inherit; text-decoration: none; }
button, input, select, textarea { font: inherit; color: inherit; }
.container { width: 100%; max-width: 1160px; margin: 0 auto; padding: 0 20px; }
.site-header {
  position: sticky; top: 0; z-index: 40;
  background: rgba(250, 247, 242, 0.92); backdrop-filter: blur(12px);
  border-bottom: 1px solid var(--border);
}
.header-inner { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 14px 0; }
.brand { display: flex; align-items: center; gap: 12px; min-width: 0; }
.brand-mark {
  width: 40px; height: 40px; border-radius: 12px; background: var(--accent); color: #fff;
  display: grid; place-items: center; font-family: 'Fraunces', Georgia, serif; font-weight: 700; font-size: 1.2rem; flex-shrink: 0;
}
.brand-text { min-width: 0; }
.brand-name { font-family: 'Fraunces', Georgia, serif; font-weight: 700; font-size: 1.15rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.status-pill { display: inline-flex; align-items: center; gap: 6px; font-size: 0.75rem; font-weight: 600; color: var(--success); }
.status-pill.closed { color: var(--danger); }
.status-dot { width: 7px; height: 7px; border-radius: 999px; background: currentColor; }
.header-actions { display: flex; align-items: center; gap: 10px; }
.btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 8px;
  padding: 10px 16px; border-radius: 999px; border: 1px solid transparent;
  font-weight: 600; font-size: 0.92rem; cursor: pointer;
  transition: transform 0.12s ease, background 0.15s ease, border-color 0.15s ease;
}
.btn:active { transform: scale(0.98); }
.btn-primary { background: var(--accent); color: #fff; }
.btn-primary:hover { background: var(--accent-hover); }
.btn-secondary { background: var(--surface); border-color: var(--border); color: var(--ink); }
.btn-secondary:hover { background: var(--surface-alt); }
.btn-ghost { background: transparent; color: var(--muted); }
.btn-ghost:hover { background: var(--surface-alt); color: var(--ink); }
.btn-danger { background: var(--danger-soft); color: var(--danger); }
.btn-danger:hover { background: #fecaca; }
.btn-sm { padding: 7px 12px; font-size: 0.84rem; }
.btn:disabled { opacity: 0.55; cursor: not-allowed; }
.hero { padding: 36px 0 24px; }
.hero-card {
  background: linear-gradient(135deg, #27201c 0%, #3b271e 65%, #5c2e1f 100%);
  color: #fffaf4; border-radius: 24px; padding: 36px; box-shadow: var(--shadow-md);
  display: flex; flex-direction: column; gap: 16px; position: relative; overflow: hidden;
}
.hero-badge {
  display: inline-flex; align-items: center; gap: 8px; width: fit-content;
  background: rgba(255, 255, 255, 0.12); border: 1px solid rgba(255, 255, 255, 0.18);
  padding: 6px 14px; border-radius: 999px; font-size: 0.82rem; font-weight: 600; color: #fde6c4;
}
.hero-card h1 { font-size: clamp(1.9rem, 3.6vw, 2.9rem); line-height: 1.12; max-width: 700px; }
.hero-tagline { color: rgba(255, 250, 244, 0.84); max-width: 600px; font-size: 1.03rem; margin: 0; }
.menu-controls { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 14px; margin: 12px 0 24px; }
.category-pills { display: flex; flex-wrap: wrap; gap: 8px; }
.pill {
  padding: 8px 16px; border-radius: 999px; border: 1px solid var(--border);
  background: var(--surface); color: var(--muted); font-weight: 600; font-size: 0.88rem; cursor: pointer; transition: all 0.15s ease;
}
.pill:hover { border-color: var(--ink); color: var(--ink); }
.pill.active { background: var(--ink); border-color: var(--ink); color: #fff; }
.search-box { position: relative; flex: 1 1 240px; max-width: 320px; }
.search-box input { width: 100%; padding: 10px 14px 10px 38px; border-radius: 999px; border: 1px solid var(--border); background: var(--surface); outline: none; }
.search-box input:focus { border-color: var(--accent); }
.search-icon { position: absolute; left: 14px; top: 50%; transform: translateY(-50%); color: var(--muted); pointer-events: none; }
.dish-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(265px, 1fr)); gap: 22px; padding-bottom: 64px; }
.dish-card {
  background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
  overflow: hidden; display: flex; flex-direction: column; box-shadow: var(--shadow-sm);
  transition: transform 0.16s ease, box-shadow 0.16s ease;
}
.dish-card:hover { transform: translateY(-2px); box-shadow: var(--shadow-md); }
.dish-card.sold-out { opacity: 0.72; }
.dish-media { position: relative; aspect-ratio: 4 / 3; background: var(--surface-alt); overflow: hidden; }
.dish-media img { width: 100%; height: 100%; object-fit: cover; display: block; }
.dish-placeholder { width: 100%; height: 100%; display: grid; place-items: center; color: var(--muted); background: linear-gradient(135deg, #f5ede2, #eadccf); }
.dish-badge {
  position: absolute; top: 12px; left: 12px; background: rgba(31, 26, 23, 0.85); color: #fff;
  padding: 4px 10px; border-radius: 999px; font-size: 0.75rem; font-weight: 600;
}
.dish-badge.sold-out-badge { background: var(--danger); }
.dish-body { padding: 16px 18px 18px; display: flex; flex-direction: column; flex: 1; gap: 8px; }
.dish-meta { font-size: 0.76rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; color: var(--accent); }
.dish-title { font-family: 'Fraunces', Georgia, serif; font-size: 1.2rem; font-weight: 700; line-height: 1.25; }
.dish-desc { margin: 0; color: var(--muted); font-size: 0.9rem; flex: 1; }
.dish-footer { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 8px; padding-top: 12px; border-top: 1px solid var(--surface-alt); }
.dish-price { font-size: 1.15rem; font-weight: 700; color: var(--ink); }
.qty-stepper { display: inline-flex; align-items: center; gap: 8px; background: var(--surface-alt); border-radius: 999px; padding: 4px; }
.qty-btn { width: 28px; height: 28px; border-radius: 999px; border: none; background: var(--surface); color: var(--ink); font-weight: 700; cursor: pointer; display: grid; place-items: center; }
.qty-btn:hover { background: var(--accent); color: #fff; }
.drawer-backdrop { position: fixed; inset: 0; background: rgba(20, 16, 13, 0.45); z-index: 60; display: none; justify-content: flex-end; }
.drawer-backdrop.open { display: flex; }
.drawer { width: 100%; max-width: 430px; height: 100%; background: var(--surface); display: flex; flex-direction: column; box-shadow: -8px 0 32px rgba(0, 0, 0, 0.16); }
.drawer-header { padding: 18px 20px; border-bottom: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between; }
.drawer-content { flex: 1; overflow-y: auto; padding: 18px 20px; display: flex; flex-direction: column; gap: 16px; }
.drawer-footer { padding: 16px 20px; border-top: 1px solid var(--border); background: var(--bg); }
.cart-item { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding-bottom: 12px; border-bottom: 1px solid var(--surface-alt); }
.summary-row { display: flex; justify-content: space-between; font-size: 0.92rem; color: var(--muted); margin-bottom: 6px; }
.summary-row.total { color: var(--ink); font-weight: 700; font-size: 1.08rem; margin-top: 8px; padding-top: 8px; border-top: 1px dashed var(--border); }
.card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 22px; box-shadow: var(--shadow-sm); }
.field { display: flex; flex-direction: column; gap: 6px; margin-bottom: 14px; }
.field label { font-size: 0.85rem; font-weight: 600; color: var(--ink); }
.input, .textarea, .select { width: 100%; padding: 10px 12px; border-radius: var(--radius-sm); border: 1px solid var(--border); background: var(--surface); outline: none; transition: border-color 0.15s ease; }
.input:focus, .textarea:focus, .select:focus { border-color: var(--accent); }
.textarea { resize: vertical; min-height: 76px; }
.form-grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.admin-shell { padding: 28px 0 64px; }
.admin-tabs { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 22px; }
.admin-layout { display: grid; grid-template-columns: 360px minmax(0, 1fr); gap: 22px; align-items: start; }
.dish-admin-list { display: flex; flex-direction: column; gap: 12px; }
.dish-admin-row { display: flex; align-items: center; gap: 14px; padding: 14px; background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-sm); }
.dish-thumb { width: 72px; height: 58px; border-radius: 8px; object-fit: cover; background: var(--surface-alt); flex-shrink: 0; }
.dish-admin-info { flex: 1; min-width: 0; }
.dish-admin-title { font-weight: 700; font-size: 0.98rem; }
.dish-admin-sub { font-size: 0.83rem; color: var(--muted); }
.dish-admin-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.alert { padding: 12px 16px; border-radius: var(--radius-sm); font-size: 0.9rem; margin-bottom: 16px; }
.alert-warn { background: #fef3c7; border: 1px solid #f59e0b; color: #78350f; }
.alert-success { background: var(--success-soft); border: 1px solid #86efac; color: var(--success); }
.alert-error { background: var(--danger-soft); border: 1px solid #fca5a5; color: var(--danger); }
.modal-backdrop { position: fixed; inset: 0; background: rgba(20, 16, 13, 0.5); z-index: 80; display: none; place-items: center; padding: 20px; }
.modal-backdrop.open { display: grid; }
.modal { width: 100%; max-width: 520px; max-height: 90vh; overflow-y: auto; background: var(--surface); border-radius: var(--radius); padding: 24px; box-shadow: var(--shadow-md); }
.empty-state { text-align: center; padding: 48px 20px; color: var(--muted); background: var(--surface); border: 1px dashed var(--border); border-radius: var(--radius); }
.toast {
  position: fixed; bottom: 22px; left: 50%; transform: translateX(-50%) translateY(16px);
  background: var(--ink); color: #fff; padding: 10px 18px; border-radius: 999px;
  font-size: 0.9rem; font-weight: 600; opacity: 0; pointer-events: none; transition: all 0.2s ease; z-index: 100;
}
.toast.show { opacity: 1; transform: translateX(-50%) translateY(0); }
.image-preview-box { width: 100%; height: 150px; border-radius: var(--radius-sm); border: 1px dashed var(--border); background: var(--surface-alt); display: grid; place-items: center; overflow: hidden; margin-bottom: 10px; }
.image-preview-box img { width: 100%; height: 100%; object-fit: cover; }
.currency-switch { display: inline-flex; align-items: center; background: var(--surface); border: 1px solid var(--border); border-radius: 999px; padding: 3px; gap: 2px; }
.currency-btn { border: none; background: transparent; color: var(--muted); font-size: 0.78rem; font-weight: 700; padding: 5px 10px; border-radius: 999px; cursor: pointer; transition: all 0.15s ease; }
.currency-btn.active { background: var(--ink); color: #fff; }
.dish-price-stack { display: flex; flex-direction: column; line-height: 1.25; }
.dish-price-sub { font-size: 0.82rem; font-weight: 600; color: var(--muted); }
@media (max-width: 900px) { .admin-layout { grid-template-columns: 1fr; } }
@media (max-width: 640px) {
  .header-inner { flex-wrap: wrap; }
  .header-actions { width: 100%; justify-content: space-between; }
}
@media (max-width: 600px) {
  .hero-card { padding: 24px; }
  .form-grid-2 { grid-template-columns: 1fr; }
  .dish-admin-row { flex-wrap: wrap; }
}
"""

APP_JS = r"""const state = {
  settings: {
    businessName: 'Food Kitchen',
    tagline: '',
    rmbToTkRate: 17,
    defaultCurrencyView: 'both',
    deliveryFeeTk: 0,
    deliveryFeeRmb: 0,
    whatsappNumber: '',
    isOpen: true,
    heroNotice: '',
  },
  currencyView: localStorage.getItem('food_currency_view') || '',
  dishes: [],
  activeCategory: 'All',
  search: '',
  cart: loadCart(),
  fulfillment: 'delivery',
  lastOrderReceipt: null,
};

function loadCart() {
  try { return JSON.parse(localStorage.getItem('food_cart') || '{}'); } catch { return {}; }
}
function saveCart() {
  localStorage.setItem('food_cart', JSON.stringify(state.cart));
}
function formatNum(value) {
  const num = Math.round(Number(value || 0) * 100) / 100;
  return Number.isInteger(num) ? String(num) : num.toFixed(2);
}
function formatTk(amount) { return `৳${formatNum(amount)} TK`; }
function formatRmb(amount) { return `¥${formatNum(amount)} RMB`; }
function getActiveView() {
  if (['both', 'tk', 'rmb'].includes(state.currencyView)) return state.currencyView;
  return state.settings.defaultCurrencyView || 'both';
}
function formatPriceHtml(tk, rmb) {
  const view = getActiveView();
  if (view === 'tk') return `<span class="dish-price">${formatTk(tk)}</span>`;
  if (view === 'rmb') return `<span class="dish-price">${formatRmb(rmb)}</span>`;
  return `<div class="dish-price-stack"><span class="dish-price">${formatTk(tk)}</span><span class="dish-price-sub">${formatRmb(rmb)}</span></div>`;
}
function formatPriceText(tk, rmb) {
  const view = getActiveView();
  if (view === 'tk') return formatTk(tk);
  if (view === 'rmb') return formatRmb(rmb);
  return `${formatTk(tk)} / ${formatRmb(rmb)}`;
}
function escapeHtml(str) {
  return String(str || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
function showToast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.remove('show'), 2500);
}
async function fetchStore() {
  const res = await fetch('/api/store');
  if (!res.ok) throw new Error('Failed to load menu');
  const data = await res.json();
  state.settings = data.settings;
  state.dishes = data.dishes;
  const validMap = new Map(state.dishes.map((d) => [d.id, d]));
  let changed = false;
  for (const id of Object.keys(state.cart)) {
    const dish = validMap.get(id);
    if (!dish || !dish.available) { delete state.cart[id]; changed = true; }
  }
  if (changed) saveCart();
  renderCurrencySwitch();
  renderHeaderAndHero();
  renderCategories();
  renderDishes();
  renderBag();
}
function renderCurrencySwitch() {
  const view = getActiveView();
  document.querySelectorAll('[data-currency-view]').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.currencyView === view);
  });
}
function renderHeaderAndHero() {
  const { businessName, tagline, isOpen, heroNotice } = state.settings;
  document.title = `${businessName} — Menu`;
  document.getElementById('brandName').textContent = businessName;
  document.getElementById('brandMark').textContent = (businessName || 'F').charAt(0).toUpperCase();
  document.getElementById('heroTitle').textContent = businessName;
  document.getElementById('heroTagline').textContent = tagline || '';
  document.getElementById('heroNotice').textContent = heroNotice || 'Prices in TK & RMB';
  const statusEl = document.getElementById('storeStatus');
  const statusTextEl = document.getElementById('storeStatusText');
  if (isOpen) {
    statusEl.classList.remove('closed');
    statusTextEl.textContent = 'Open for orders';
  } else {
    statusEl.classList.add('closed');
    statusTextEl.textContent = 'Currently closed';
  }
}
function renderCategories() {
  const categories = ['All', ...new Set(state.dishes.map((d) => d.category).filter(Boolean))];
  if (!categories.includes(state.activeCategory)) state.activeCategory = 'All';
  const container = document.getElementById('categoryPills');
  container.innerHTML = categories.map((cat) => `<button type="button" class="pill ${cat === state.activeCategory ? 'active' : ''}" data-category="${escapeHtml(cat)}">${escapeHtml(cat)}</button>`).join('');
  container.querySelectorAll('.pill').forEach((btn) => {
    btn.addEventListener('click', () => { state.activeCategory = btn.dataset.category; renderCategories(); renderDishes(); });
  });
}
function renderDishes() {
  const grid = document.getElementById('dishGrid');
  const query = state.search.trim().toLowerCase();
  const filtered = state.dishes.filter((dish) => {
    const matchCat = state.activeCategory === 'All' || dish.category === state.activeCategory;
    const matchSearch = !query || dish.name.toLowerCase().includes(query) || (dish.description || '').toLowerCase().includes(query) || (dish.category || '').toLowerCase().includes(query);
    return matchCat && matchSearch;
  });
  if (filtered.length === 0) {
    grid.innerHTML = `<div class="empty-state" style="grid-column: 1 / -1;"><h3 style="margin-bottom: 6px;">No dishes match your filter</h3><p style="margin: 0;">Try choosing another category or clearing your search.</p></div>`;
    return;
  }
  grid.innerHTML = filtered.map((dish) => {
    const qty = state.cart[dish.id] || 0;
    const badgeHtml = !dish.available ? `<span class="dish-badge sold-out-badge">Sold Out</span>` : dish.badge ? `<span class="dish-badge">${escapeHtml(dish.badge)}</span>` : '';
    const mediaHtml = dish.image
      ? `<img src="${escapeHtml(dish.image)}" alt="${escapeHtml(dish.name)}" loading="lazy" />`
      : `<div class="dish-placeholder"><svg width="44" height="44" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="12" cy="12" r="9"></circle><circle cx="12" cy="12" r="5"></circle></svg></div>`;
    let actionHtml = '';
    if (!dish.available) actionHtml = `<button class="btn btn-secondary btn-sm" disabled type="button">Unavailable</button>`;
    else if (!state.settings.isOpen) actionHtml = `<button class="btn btn-secondary btn-sm" disabled type="button">Closed</button>`;
    else if (qty > 0) actionHtml = `<div class="qty-stepper"><button class="qty-btn" type="button" data-action="dec" data-id="${escapeHtml(dish.id)}">-</button><span style="min-width: 18px; text-align: center; font-weight: 700;">${qty}</span><button class="qty-btn" type="button" data-action="inc" data-id="${escapeHtml(dish.id)}">+</button></div>`;
    else actionHtml = `<button class="btn btn-primary btn-sm" type="button" data-action="add" data-id="${escapeHtml(dish.id)}">+ Add</button>`;
    return `<article class="dish-card ${dish.available ? '' : 'sold-out'}"><div class="dish-media">${mediaHtml}${badgeHtml}</div><div class="dish-body"><div class="dish-meta">${escapeHtml(dish.category)}</div><h3 class="dish-title">${escapeHtml(dish.name)}</h3><p class="dish-desc">${escapeHtml(dish.description || 'Freshly prepared to order.')}</p><div class="dish-footer">${formatPriceHtml(dish.priceTk, dish.priceRmb)}${actionHtml}</div></div></article>`;
  }).join('');
  grid.querySelectorAll('[data-action]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const id = btn.dataset.id, action = btn.dataset.action;
      if (action === 'add' || action === 'inc') { state.cart[id] = (state.cart[id] || 0) + 1; if (action === 'add') showToast('Added to bag'); }
      else if (action === 'dec') { if ((state.cart[id] || 0) <= 1) delete state.cart[id]; else state.cart[id] -= 1; }
      saveCart(); renderDishes(); renderBag();
    });
  });
}
function getCartItems() {
  const dishMap = new Map(state.dishes.map((d) => [d.id, d]));
  const items = [];
  for (const [id, qty] of Object.entries(state.cart)) {
    const dish = dishMap.get(id);
    if (dish && qty > 0) items.push({ dish, quantity: qty, lineTotalTk: dish.priceTk * qty, lineTotalRmb: dish.priceRmb * qty });
  }
  return items;
}
function renderBag() {
  const items = getCartItems();
  document.getElementById('bagCount').textContent = String(items.reduce((sum, item) => sum + item.quantity, 0));
  const content = document.getElementById('bagContent'), footer = document.getElementById('bagFooter');
  if (state.lastOrderReceipt && items.length === 0) {
    const r = state.lastOrderReceipt;
    content.innerHTML = `<div class="alert alert-success"><strong>Order Received! (${escapeHtml(r.id)})</strong><br />Thank you, ${escapeHtml(r.customerName)}.<br />Total: <strong>${formatTk(r.totalTk)} / ${formatRmb(r.totalRmb)}</strong>.</div><button class="btn btn-secondary" type="button" id="newOrderBtn">Start Another Order</button>`;
    footer.innerHTML = '';
    document.getElementById('newOrderBtn').addEventListener('click', () => { state.lastOrderReceipt = null; renderBag(); });
    return;
  }
  if (items.length === 0) {
    content.innerHTML = `<div class="empty-state"><p style="margin: 0;">Your bag is empty. Add delicious dishes from the menu!</p></div>`;
    footer.innerHTML = '';
    return;
  }
  const subtotalTk = items.reduce((s, i) => s + i.lineTotalTk, 0);
  const subtotalRmb = items.reduce((s, i) => s + i.lineTotalRmb, 0);
  const deliveryTk = state.fulfillment === 'delivery' ? Number(state.settings.deliveryFeeTk || 0) : 0;
  const deliveryRmb = state.fulfillment === 'delivery' ? Number(state.settings.deliveryFeeRmb || 0) : 0;
  const totalTk = subtotalTk + deliveryTk, totalRmb = subtotalRmb + deliveryRmb;
  content.innerHTML = `<div>${items.map(({ dish, quantity, lineTotalTk, lineTotalRmb }) => `<div class="cart-item"><div><div style="font-weight: 700;">${escapeHtml(dish.name)}</div><div style="font-size: 0.82rem; color: var(--muted);">${formatPriceText(dish.priceTk, dish.priceRmb)} each</div></div><div style="display: flex; align-items: center; gap: 10px;"><div class="qty-stepper"><button class="qty-btn" type="button" data-bag-dec="${escapeHtml(dish.id)}">-</button><span style="min-width: 16px; text-align: center; font-weight: 700;">${quantity}</span><button class="qty-btn" type="button" data-bag-inc="${escapeHtml(dish.id)}">+</button></div><strong style="text-align: right; font-size: 0.88rem;">${formatPriceText(lineTotalTk, lineTotalRmb)}</strong></div></div>`).join('')}</div><form id="checkoutForm"><div class="field"><label>Fulfillment</label><div style="display: flex; gap: 8px;"><button type="button" class="pill ${state.fulfillment === 'delivery' ? 'active' : ''}" data-fulfill="delivery">Delivery</button><button type="button" class="pill ${state.fulfillment === 'pickup' ? 'active' : ''}" data-fulfill="pickup">Pickup</button></div></div><div class="field"><label for="customerName">Your Name *</label><input class="input" id="customerName" required placeholder="e.g. Alex Rahman" /></div><div class="field"><label for="customerPhone">Phone Number *</label><input class="input" id="customerPhone" required placeholder="e.g. +880 1XXX-XXXXXX" /></div>${state.fulfillment === 'delivery' ? `<div class="field"><label for="customerAddress">Delivery Address *</label><textarea class="textarea" id="customerAddress" required placeholder="Street, apartment, area..."></textarea></div>` : ''}<div class="field"><label for="orderNotes">Special Instructions</label><input class="input" id="orderNotes" placeholder="Extra spicy, ring bell, etc." /></div></form>`;
  footer.innerHTML = `<div class="summary-row"><span>Subtotal</span><span>${formatPriceText(subtotalTk, subtotalRmb)}</span></div><div class="summary-row"><span>${state.fulfillment === 'delivery' ? 'Delivery Fee' : 'Pickup'}</span><span>${formatPriceText(deliveryTk, deliveryRmb)}</span></div><div class="summary-row total"><span>Total</span><span>${formatPriceText(totalTk, totalRmb)}</span></div><div style="display: flex; flex-direction: column; gap: 8px; margin-top: 12px;"><button class="btn btn-primary" type="button" id="placeOrderBtn">Place Order (${formatPriceText(totalTk, totalRmb)})</button>${state.settings.whatsappNumber ? `<button class="btn btn-secondary" type="button" id="whatsappOrderBtn">Send via WhatsApp</button>` : ''}</div>`;
  content.querySelectorAll('[data-bag-inc]').forEach((b) => b.addEventListener('click', () => { const id = b.dataset.bagInc; state.cart[id] = (state.cart[id] || 0) + 1; saveCart(); renderDishes(); renderBag(); }));
  content.querySelectorAll('[data-bag-dec]').forEach((b) => b.addEventListener('click', () => { const id = b.dataset.bagDec; if ((state.cart[id] || 0) <= 1) delete state.cart[id]; else state.cart[id] -= 1; saveCart(); renderDishes(); renderBag(); }));
  content.querySelectorAll('[data-fulfill]').forEach((b) => b.addEventListener('click', () => { state.fulfillment = b.dataset.fulfill; renderBag(); }));
  document.getElementById('placeOrderBtn').addEventListener('click', submitOrder);
  const waBtn = document.getElementById('whatsappOrderBtn');
  if (waBtn) waBtn.addEventListener('click', openWhatsAppOrder);
}
async function submitOrder() {
  const form = document.getElementById('checkoutForm');
  if (!form.reportValidity()) return;
  const items = getCartItems().map((i) => ({ id: i.dish.id, quantity: i.quantity }));
  const payload = {
    customerName: document.getElementById('customerName').value.trim(),
    customerPhone: document.getElementById('customerPhone').value.trim(),
    customerAddress: document.getElementById('customerAddress')?.value.trim() || '',
    fulfillment: state.fulfillment,
    notes: document.getElementById('orderNotes').value.trim(),
    items,
  };
  const btn = document.getElementById('placeOrderBtn');
  btn.disabled = true; btn.textContent = 'Submitting...';
  try {
    const res = await fetch('/api/orders', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Could not submit order.');
    state.lastOrderReceipt = data.order;
    state.cart = {};
    saveCart(); renderDishes(); renderBag(); showToast('Order placed successfully!');
  } catch (err) {
    alert(err.message); btn.disabled = false; renderBag();
  }
}
function openWhatsAppOrder() {
  const items = getCartItems();
  const subtotalTk = items.reduce((s, i) => s + i.lineTotalTk, 0);
  const subtotalRmb = items.reduce((s, i) => s + i.lineTotalRmb, 0);
  const deliveryTk = state.fulfillment === 'delivery' ? Number(state.settings.deliveryFeeTk || 0) : 0;
  const deliveryRmb = state.fulfillment === 'delivery' ? Number(state.settings.deliveryFeeRmb || 0) : 0;
  const name = document.getElementById('customerName').value.trim() || 'Customer';
  const phone = document.getElementById('customerPhone').value.trim() || '-';
  const addr = document.getElementById('customerAddress')?.value.trim() || '';
  const notes = document.getElementById('orderNotes').value.trim() || '';
  const lines = [
    `Hello ${state.settings.businessName}! I'd like to place an order:`,
    ...items.map((i) => `• ${i.quantity}x ${i.dish.name} (${formatTk(i.lineTotalTk)} / ${formatRmb(i.lineTotalRmb)})`),
    `Fulfillment: ${state.fulfillment.toUpperCase()}`,
    `Total: ${formatTk(subtotalTk + deliveryTk)} / ${formatRmb(subtotalRmb + deliveryRmb)}`,
    `Name: ${name}`, `Phone: ${phone}`,
  ];
  if (addr) lines.push(`Address: ${addr}`);
  if (notes) lines.push(`Notes: ${notes}`);
  const cleanNumber = state.settings.whatsappNumber.replace(/[^\d]/g, '');
  window.open(`https://wa.me/${cleanNumber}?text=${encodeURIComponent(lines.join('\n'))}`, '_blank', 'noopener');
}
function toggleBag(open) {
  const backdrop = document.getElementById('bagDrawerBackdrop');
  backdrop.classList.toggle('open', open);
  backdrop.setAttribute('aria-hidden', open ? 'false' : 'true');
}
document.querySelectorAll('[data-currency-view]').forEach((btn) => {
  btn.addEventListener('click', () => {
    state.currencyView = btn.dataset.currencyView;
    localStorage.setItem('food_currency_view', state.currencyView);
    renderCurrencySwitch(); renderDishes(); renderBag();
  });
});
document.getElementById('openBagBtn').addEventListener('click', () => toggleBag(true));
document.getElementById('closeBagBtn').addEventListener('click', () => toggleBag(false));
document.getElementById('bagDrawerBackdrop').addEventListener('click', (e) => { if (e.target.id === 'bagDrawerBackdrop') toggleBag(false); });
document.getElementById('searchInput').addEventListener('input', (e) => { state.search = e.target.value; renderDishes(); });
fetchStore().catch(() => {
  document.getElementById('dishGrid').innerHTML = `<div class="empty-state" style="grid-column: 1 / -1;">Unable to load the menu right now. Please refresh the page.</div>`;
});
"""

ADMIN_JS = r"""const adminState = {
  token: localStorage.getItem('food_admin_token') || '',
  settings: null,
  dishes: [],
  orders: [],
  addImageDataUrl: '',
  editImageDataUrl: '',
  search: '',
};
function escapeHtml(str) {
  return String(str || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
function showToast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.remove('show'), 2500);
}
function formatNum(value) {
  const num = Math.round(Number(value || 0) * 100) / 100;
  return Number.isInteger(num) ? String(num) : num.toFixed(2);
}
function formatDualMoney(tk, rmb) { return `৳${formatNum(tk)} TK / ¥${formatNum(rmb)} RMB`; }
function getRate() {
  const r = Number(adminState.settings?.rmbToTkRate || 17);
  return r > 0 ? r : 17;
}
function bindCurrencyPair(tkInputId, rmbInputId) {
  const tkEl = document.getElementById(tkInputId), rmbEl = document.getElementById(rmbInputId);
  tkEl.addEventListener('input', () => {
    if (tkEl.value === '') { rmbEl.value = ''; return; }
    const val = Number(tkEl.value);
    if (Number.isFinite(val) && val >= 0) rmbEl.value = (val / getRate()).toFixed(2);
  });
  rmbEl.addEventListener('input', () => {
    if (rmbEl.value === '') { tkEl.value = ''; return; }
    const val = Number(rmbEl.value);
    if (Number.isFinite(val) && val >= 0) tkEl.value = (val * getRate()).toFixed(2);
  });
}
async function apiFetch(url, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (adminState.token) headers.Authorization = `Bearer ${adminState.token}`;
  if (options.body && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
  const res = await fetch(url, { ...options, headers });
  const data = await res.json().catch(() => ({}));
  if (res.status === 401) {
    adminState.token = '';
    localStorage.removeItem('food_admin_token');
    showLogin();
    throw new Error(data.error || 'Session expired. Please log in again.');
  }
  if (!res.ok) throw new Error(data.error || 'Request failed');
  return data;
}
function resizeImageToDataUrl(file, maxDim = 960) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const img = new Image();
      img.onload = () => {
        const scale = Math.min(1, maxDim / Math.max(img.width, img.height));
        const canvas = document.createElement('canvas');
        canvas.width = Math.round(img.width * scale);
        canvas.height = Math.round(img.height * scale);
        canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
        resolve(canvas.toDataURL('image/jpeg', 0.84));
      };
      img.onerror = () => reject(new Error('Could not read image file.'));
      img.src = reader.result;
    };
    reader.onerror = () => reject(new Error('Could not load file.'));
    reader.readAsDataURL(file);
  });
}
function renderPreview(boxId, src) {
  const box = document.getElementById(boxId);
  box.innerHTML = src ? `<img src="${escapeHtml(src)}" alt="Preview" />` : `<span style="color: var(--muted); font-size: 0.84rem;">No photo selected</span>`;
}
function showLogin() {
  document.getElementById('loginView').style.display = 'block';
  document.getElementById('dashboardView').style.display = 'none';
  document.getElementById('logoutBtn').style.display = 'none';
}
function showDashboard(usingDefaultPin) {
  document.getElementById('loginView').style.display = 'none';
  document.getElementById('dashboardView').style.display = 'block';
  document.getElementById('logoutBtn').style.display = 'inline-flex';
  document.getElementById('defaultPinBanner').style.display = usingDefaultPin ? 'block' : 'none';
}
async function initAdmin() {
  try {
    const session = await apiFetch('/api/admin/session');
    if (session.authenticated) { showDashboard(session.usingDefaultPin); await loadAllData(); }
    else showLogin();
  } catch { showLogin(); }
}
async function loadAllData() {
  const [storeData, ordersData] = await Promise.all([apiFetch('/api/store'), apiFetch('/api/admin/orders')]);
  adminState.settings = storeData.settings;
  adminState.dishes = storeData.dishes;
  adminState.orders = ordersData.orders;
  applySettingsUI(); renderAdminDishes(); renderOrders();
}
function applySettingsUI() {
  const s = adminState.settings;
  document.getElementById('adminBrandName').textContent = `${s.businessName} — Admin`;
  document.getElementById('adminBrandMark').textContent = (s.businessName || 'A').charAt(0).toUpperCase();
  document.getElementById('setBusinessName').value = s.businessName || '';
  document.getElementById('setDefaultCurrencyView').value = s.defaultCurrencyView || 'both';
  document.getElementById('setRmbToTkRate').value = s.rmbToTkRate ?? 17;
  document.getElementById('setTagline').value = s.tagline || '';
  document.getElementById('setHeroNotice').value = s.heroNotice || '';
  document.getElementById('setDeliveryFeeTk').value = s.deliveryFeeTk ?? 0;
  document.getElementById('setDeliveryFeeRmb').value = s.deliveryFeeRmb ?? 0;
  document.getElementById('setWhatsapp').value = s.whatsappNumber || '';
  document.getElementById('setIsOpen').checked = Boolean(s.isOpen);
}
function renderAdminDishes() {
  const listEl = document.getElementById('adminDishList');
  const query = adminState.search.trim().toLowerCase();
  const filtered = adminState.dishes.filter((d) => !query || d.name.toLowerCase().includes(query) || (d.category || '').toLowerCase().includes(query));
  document.getElementById('dishCount').textContent = String(adminState.dishes.length);
  if (filtered.length === 0) {
    listEl.innerHTML = `<div class="empty-state">No dishes found. Add your first dish using the form!</div>`;
    return;
  }
  listEl.innerHTML = filtered.map((dish) => `
    <div class="dish-admin-row">
      ${dish.image ? `<img class="dish-thumb" src="${escapeHtml(dish.image)}" alt="${escapeHtml(dish.name)}" />` : `<div class="dish-thumb" style="display: grid; place-items: center; color: var(--muted); font-size: 0.72rem;">No photo</div>`}
      <div class="dish-admin-info">
        <div class="dish-admin-title">${escapeHtml(dish.name)}${!dish.available ? `<span style="color: var(--danger); font-size: 0.78rem; margin-left: 6px;">(Sold Out)</span>` : ''}</div>
        <div class="dish-admin-sub"><strong>${formatDualMoney(dish.priceTk, dish.priceRmb)}</strong> &middot; ${escapeHtml(dish.category)}${dish.badge ? ` &middot; ${escapeHtml(dish.badge)}` : ''}</div>
      </div>
      <div class="dish-admin-actions">
        <button class="btn btn-secondary btn-sm" type="button" data-toggle-id="${escapeHtml(dish.id)}">${dish.available ? 'Mark Sold Out' : 'Mark Available'}</button>
        <button class="btn btn-secondary btn-sm" type="button" data-edit-id="${escapeHtml(dish.id)}">Edit</button>
        <button class="btn btn-danger btn-sm" type="button" data-delete-id="${escapeHtml(dish.id)}">Remove</button>
      </div>
    </div>
  `).join('');
  listEl.querySelectorAll('[data-toggle-id]').forEach((btn) => btn.addEventListener('click', () => toggleDishAvailability(btn.dataset.toggleId)));
  listEl.querySelectorAll('[data-edit-id]').forEach((btn) => btn.addEventListener('click', () => openEditModal(btn.dataset.editId)));
  listEl.querySelectorAll('[data-delete-id]').forEach((btn) => btn.addEventListener('click', () => deleteDish(btn.dataset.deleteId)));
}
async function toggleDishAvailability(id) {
  const dish = adminState.dishes.find((d) => d.id === id);
  if (!dish) return;
  try {
    const res = await apiFetch(`/api/admin/dishes/${encodeURIComponent(id)}`, { method: 'PUT', body: JSON.stringify({ available: !dish.available }) });
    adminState.dishes[adminState.dishes.findIndex((d) => d.id === id)] = res.dish;
    renderAdminDishes();
    showToast(res.dish.available ? 'Marked available' : 'Marked sold out');
  } catch (err) { alert(err.message); }
}
async function deleteDish(id) {
  const dish = adminState.dishes.find((d) => d.id === id);
  if (!dish || !confirm(`Remove "${dish.name}" from your menu?`)) return;
  try {
    await apiFetch(`/api/admin/dishes/${encodeURIComponent(id)}`, { method: 'DELETE' });
    adminState.dishes = adminState.dishes.filter((d) => d.id !== id);
    renderAdminDishes();
    showToast('Dish removed');
  } catch (err) { alert(err.message); }
}
function openEditModal(id) {
  const dish = adminState.dishes.find((d) => d.id === id);
  if (!dish) return;
  adminState.editImageDataUrl = '';
  document.getElementById('editDishId').value = dish.id;
  document.getElementById('editDishName').value = dish.name;
  document.getElementById('editDishPriceTk').value = dish.priceTk;
  document.getElementById('editDishPriceRmb').value = dish.priceRmb;
  document.getElementById('editDishCategory').value = dish.category;
  document.getElementById('editDishBadge').value = dish.badge || '';
  document.getElementById('editDishDescription').value = dish.description || '';
  document.getElementById('editDishImageUrl').value = dish.image || '';
  document.getElementById('editDishImageFile').value = '';
  document.getElementById('editDishAvailable').checked = Boolean(dish.available);
  renderPreview('editImagePreview', dish.image || '');
  document.getElementById('editModalBackdrop').classList.add('open');
  document.getElementById('editModalBackdrop').setAttribute('aria-hidden', 'false');
}
function closeEditModal() {
  document.getElementById('editModalBackdrop').classList.remove('open');
  document.getElementById('editModalBackdrop').setAttribute('aria-hidden', 'true');
}
function renderOrders() {
  const listEl = document.getElementById('ordersList');
  document.getElementById('orderBadgeCount').textContent = String(adminState.orders.filter((o) => o.status === 'new' || o.status === 'preparing').length);
  if (adminState.orders.length === 0) {
    listEl.innerHTML = `<div class="empty-state">No customer orders yet. Share your store link to start receiving orders!</div>`;
    return;
  }
  listEl.innerHTML = adminState.orders.map((order) => `
    <div class="card" style="padding: 16px;">
      <div style="display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 10px;">
        <div>
          <strong>${escapeHtml(order.id)}</strong> &middot; ${escapeHtml(order.customerName)} (${escapeHtml(order.customerPhone)})
          <div style="font-size: 0.82rem; color: var(--muted);">${new Date(order.createdAt).toLocaleString()} &middot; ${escapeHtml(order.fulfillment.toUpperCase())}${order.customerAddress ? ` &middot; ${escapeHtml(order.customerAddress)}` : ''}</div>
        </div>
        <div style="display: flex; align-items: center; gap: 10px;">
          <strong style="font-size: 1rem;">${formatDualMoney(order.totalTk, order.totalRmb)}</strong>
          <select class="select" data-order-status="${escapeHtml(order.id)}" style="width: auto; padding: 6px 10px;">
            ${['new', 'preparing', 'completed', 'cancelled'].map((st) => `<option value="${st}" ${order.status === st ? 'selected' : ''}>${st}</option>`).join('')}
          </select>
        </div>
      </div>
      <div style="font-size: 0.9rem; color: var(--ink);">${order.items.map((i) => `${i.quantity}x ${escapeHtml(i.name)} (${formatDualMoney(i.lineTotalTk, i.lineTotalRmb)})`).join(', ')}</div>
      ${order.notes ? `<div style="font-size: 0.84rem; color: var(--muted); margin-top: 6px;">Note: ${escapeHtml(order.notes)}</div>` : ''}
    </div>
  `).join('');
  listEl.querySelectorAll('[data-order-status]').forEach((sel) => {
    sel.addEventListener('change', async () => {
      const id = sel.dataset.orderStatus;
      try {
        const res = await apiFetch(`/api/admin/orders/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify({ status: sel.value }) });
        adminState.orders[adminState.orders.findIndex((o) => o.id === id)] = res.order;
        renderOrders();
        showToast('Order status updated');
      } catch (err) { alert(err.message); }
    });
  });
}
bindCurrencyPair('dishPriceTk', 'dishPriceRmb');
bindCurrencyPair('editDishPriceTk', 'editDishPriceRmb');
bindCurrencyPair('setDeliveryFeeTk', 'setDeliveryFeeRmb');
document.getElementById('loginForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const errEl = document.getElementById('loginError');
  errEl.style.display = 'none';
  try {
    const data = await apiFetch('/api/admin/login', { method: 'POST', body: JSON.stringify({ pin: document.getElementById('pinInput').value }) });
    adminState.token = data.token;
    localStorage.setItem('food_admin_token', data.token);
    document.getElementById('pinInput').value = '';
    showDashboard(data.usingDefaultPin);
    await loadAllData();
  } catch (err) { errEl.textContent = err.message; errEl.style.display = 'block'; }
});
document.getElementById('logoutBtn').addEventListener('click', async () => {
  await fetch('/api/admin/logout', { method: 'POST' });
  adminState.token = '';
  localStorage.removeItem('food_admin_token');
  showLogin();
});
document.getElementById('copyLinkBtn').addEventListener('click', async () => {
  const storeUrl = `${window.location.origin}/`;
  try { await navigator.clipboard.writeText(storeUrl); showToast(`Copied: ${storeUrl}`); }
  catch { prompt('Copy your website link:', storeUrl); }
});
document.querySelectorAll('[data-tab]').forEach((btn) => {
  btn.addEventListener('click', () => {
    const tab = btn.dataset.tab;
    document.querySelectorAll('[data-tab]').forEach((b) => b.classList.toggle('active', b === btn));
    document.querySelectorAll('.tab-panel').forEach((p) => { p.style.display = p.id === `tab-${tab}` ? 'block' : 'none'; });
  });
});
document.getElementById('dishImageFile').addEventListener('change', async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  try {
    adminState.addImageDataUrl = await resizeImageToDataUrl(file);
    document.getElementById('dishImageUrl').value = '';
    renderPreview('addImagePreview', adminState.addImageDataUrl);
  } catch (err) { alert(err.message); }
});
document.getElementById('dishImageUrl').addEventListener('input', (e) => { adminState.addImageDataUrl = ''; renderPreview('addImagePreview', e.target.value.trim()); });
document.getElementById('addDishForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const btn = document.getElementById('addDishBtn');
  btn.disabled = true;
  try {
    const payload = {
      name: document.getElementById('dishName').value.trim(),
      priceTk: Number(document.getElementById('dishPriceTk').value),
      priceRmb: Number(document.getElementById('dishPriceRmb').value),
      category: document.getElementById('dishCategory').value.trim(),
      badge: document.getElementById('dishBadge').value.trim(),
      description: document.getElementById('dishDescription').value.trim(),
      image: adminState.addImageDataUrl || document.getElementById('dishImageUrl').value.trim(),
      available: document.getElementById('dishAvailable').checked,
    };
    const res = await apiFetch('/api/admin/dishes', { method: 'POST', body: JSON.stringify(payload) });
    adminState.dishes.unshift(res.dish);
    adminState.addImageDataUrl = '';
    e.target.reset();
    document.getElementById('dishCategory').value = 'Mains';
    document.getElementById('dishAvailable').checked = true;
    renderPreview('addImagePreview', '');
    renderAdminDishes();
    showToast(`Added "${res.dish.name}"`);
  } catch (err) { alert(err.message); }
  finally { btn.disabled = false; }
});
document.getElementById('editDishImageFile').addEventListener('change', async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  try { adminState.editImageDataUrl = await resizeImageToDataUrl(file); renderPreview('editImagePreview', adminState.editImageDataUrl); }
  catch (err) { alert(err.message); }
});
document.getElementById('editDishImageUrl').addEventListener('input', (e) => { adminState.editImageDataUrl = ''; renderPreview('editImagePreview', e.target.value.trim()); });
document.getElementById('editDishForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const id = document.getElementById('editDishId').value;
  try {
    const payload = {
      name: document.getElementById('editDishName').value.trim(),
      priceTk: Number(document.getElementById('editDishPriceTk').value),
      priceRmb: Number(document.getElementById('editDishPriceRmb').value),
      category: document.getElementById('editDishCategory').value.trim(),
      badge: document.getElementById('editDishBadge').value.trim(),
      description: document.getElementById('editDishDescription').value.trim(),
      image: adminState.editImageDataUrl || document.getElementById('editDishImageUrl').value.trim(),
      available: document.getElementById('editDishAvailable').checked,
    };
    const res = await apiFetch(`/api/admin/dishes/${encodeURIComponent(id)}`, { method: 'PUT', body: JSON.stringify(payload) });
    adminState.dishes[adminState.dishes.findIndex((d) => d.id === id)] = res.dish;
    renderAdminDishes(); closeEditModal(); showToast('Dish updated');
  } catch (err) { alert(err.message); }
});
document.getElementById('closeEditModal').addEventListener('click', closeEditModal);
document.getElementById('cancelEditBtn').addEventListener('click', closeEditModal);
document.getElementById('editModalBackdrop').addEventListener('click', (e) => { if (e.target.id === 'editModalBackdrop') closeEditModal(); });
document.getElementById('adminDishSearch').addEventListener('input', (e) => { adminState.search = e.target.value; renderAdminDishes(); });
document.getElementById('refreshOrdersBtn').addEventListener('click', async () => {
  try { const res = await apiFetch('/api/admin/orders'); adminState.orders = res.orders; renderOrders(); showToast('Orders refreshed'); }
  catch (err) { alert(err.message); }
});
document.getElementById('settingsForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  try {
    const payload = {
      businessName: document.getElementById('setBusinessName').value.trim(),
      defaultCurrencyView: document.getElementById('setDefaultCurrencyView').value,
      rmbToTkRate: Number(document.getElementById('setRmbToTkRate').value || 17),
      tagline: document.getElementById('setTagline').value.trim(),
      heroNotice: document.getElementById('setHeroNotice').value.trim(),
      deliveryFeeTk: Number(document.getElementById('setDeliveryFeeTk').value || 0),
      deliveryFeeRmb: Number(document.getElementById('setDeliveryFeeRmb').value || 0),
      whatsappNumber: document.getElementById('setWhatsapp').value.trim(),
      isOpen: document.getElementById('setIsOpen').checked,
    };
    const newPin = document.getElementById('setNewPin').value.trim();
    if (newPin) payload.newPin = newPin;
    const res = await apiFetch('/api/admin/settings', { method: 'PUT', body: JSON.stringify(payload) });
    adminState.settings = res.settings;
    document.getElementById('setNewPin').value = '';
    document.getElementById('defaultPinBanner').style.display = res.usingDefaultPin ? 'block' : 'none';
    applySettingsUI(); renderAdminDishes(); renderOrders(); showToast('Settings saved');
  } catch (err) { alert(err.message); }
});
initAdmin();
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_directories() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)


def hash_pin(pin: str, salt: str) -> str:
    return hashlib.scrypt(
        str(pin).encode("utf-8"),
        salt=salt.encode("utf-8"),
        n=16384,
        r=8,
        p=1,
        dklen=32,
    ).hex()


def create_initial_store() -> dict:
    salt = secrets.token_hex(16)
    session_secret = secrets.token_hex(32)
    created = now_iso()
    return {
        "auth": {
            "salt": salt,
            "pinHash": hash_pin(DEFAULT_ADMIN_PIN, salt),
            "sessionSecret": session_secret,
            "usingDefaultPin": DEFAULT_ADMIN_PIN == "1234",
        },
        "settings": {
            "businessName": "Saffron & Hearth Kitchen",
            "tagline": "Freshly prepared meals made daily with bold flavors and honest ingredients.",
            "rmbToTkRate": 17.0,
            "defaultCurrencyView": "both",
            "deliveryFeeTk": 60.0,
            "deliveryFeeRmb": 3.5,
            "whatsappNumber": "",
            "isOpen": True,
            "heroNotice": "Same-day local delivery & pickup available — Prices in TK & RMB",
        },
        "dishes": [
            {
                "id": "dish-1",
                "name": "Chargrilled Herb Chicken Bowl",
                "category": "Mains",
                "priceTk": 420.0,
                "priceRmb": 25.0,
                "description": "Tender marinated chicken over fragrant saffron rice with roasted seasonal vegetables and garlic herb sauce.",
                "badge": "Bestseller",
                "image": "/starter-art/chicken-bowl.svg",
                "available": True,
                "createdAt": created,
            },
            {
                "id": "dish-2",
                "name": "Double Smashed House Burger",
                "category": "Mains",
                "priceTk": 380.0,
                "priceRmb": 22.0,
                "description": "Crispy-edged beef patties, aged cheddar, caramelized onions, pickles, and signature smoky sauce on brioche.",
                "badge": "Popular",
                "image": "/starter-art/smash-burger.svg",
                "available": True,
                "createdAt": created,
            },
            {
                "id": "dish-3",
                "name": "Crispy Garlic Chili Wings",
                "category": "Starters",
                "priceTk": 260.0,
                "priceRmb": 15.0,
                "description": "Golden double-fried wings tossed in toasted garlic, mild chili glaze, and fresh scallions.",
                "badge": "Spicy",
                "image": "/starter-art/chili-wings.svg",
                "available": True,
                "createdAt": created,
            },
            {
                "id": "dish-4",
                "name": "Mango Passion Iced Cooler",
                "category": "Drinks",
                "priceTk": 150.0,
                "priceRmb": 9.0,
                "description": "Chilled tropical mango puree layered with sparkling citrus and fresh mint leaves.",
                "badge": "Refreshing",
                "image": "/starter-art/mango-cooler.svg",
                "available": True,
                "createdAt": created,
            },
        ],
        "orders": [],
    }


def save_store(store: dict) -> None:
    ensure_directories()
    tmp_file = DATA_DIR / f"store.{os.getpid()}.{threading.get_ident()}.tmp"
    tmp_file.write_text(json.dumps(store, indent=2), encoding="utf-8")
    os.replace(tmp_file, STORE_FILE)


def load_store() -> dict:
    ensure_directories()
    if not STORE_FILE.exists():
        initial = create_initial_store()
        save_store(initial)
        return initial
    return json.loads(STORE_FILE.read_text(encoding="utf-8"))


def verify_pin(pin: str, auth: dict) -> bool:
    return hmac.compare_digest(hash_pin(pin, auth["salt"]), auth["pinHash"])


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign_session_token(secret: str) -> str:
    payload = {"role": "admin", "exp": int(time.time()) + SESSION_TTL_SECONDS, "nonce": secrets.token_hex(8)}
    encoded = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = _b64url_encode(hmac.new(secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256).digest())
    return f"{encoded}.{sig}"


def verify_session_token(token: str, secret: str) -> bool:
    if not token or "." not in token:
        return False
    encoded, sig = token.split(".", 1)
    expected = _b64url_encode(hmac.new(secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        return False
    try:
        payload = json.loads(_b64url_decode(encoded).decode("utf-8"))
        return payload.get("role") == "admin" and float(payload.get("exp", 0)) > time.time()
    except Exception:
        return False


def save_base64_image(data_url: str) -> str:
    match = re.match(r"^data:image/(png|jpeg|jpg|webp|gif);base64,([A-Za-z0-9+/=]+)$", data_url, re.IGNORECASE)
    if not match:
        raise ValueError("Unsupported image format. Please use PNG, JPG, WEBP, or GIF.")
    ext = "jpg" if match.group(1).lower() == "jpeg" else match.group(1).lower()
    raw = base64.b64decode(match.group(2))
    if len(raw) > 5 * 1024 * 1024:
        raise ValueError("Image must be smaller than 5 MB.")
    filename = f"dish-{int(time.time() * 1000)}-{secrets.token_hex(4)}.{ext}"
    (UPLOADS_DIR / filename).write_bytes(raw)
    return f"/uploads/{filename}"


def remove_uploaded_file_if_unused(image_path: str, dishes: list) -> None:
    if not image_path or not image_path.startswith("/uploads/"):
        return
    if any(d.get("image") == image_path for d in dishes):
        return
    target = (UPLOADS_DIR / os.path.basename(image_path)).resolve()
    if target.parent == UPLOADS_DIR.resolve() and target.exists():
        target.unlink()


def _parse_non_negative_float(val, label: str) -> float | None:
    if val is None or val == "":
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        raise ValueError(f"Please enter a valid non-negative {label}.")
    if num < 0 or num != num:
        raise ValueError(f"Please enter a valid non-negative {label}.")
    return round(num, 2)


def sanitize_dish_input(body: dict, rate: float) -> dict:
    name = str(body.get("name") or "").strip()
    category = str(body.get("category") or "Mains").strip() or "Mains"
    description = str(body.get("description") or "").strip()
    badge = str(body.get("badge") or "").strip()[:24]
    available = bool(body.get("available", True))

    if not name:
        raise ValueError("Dish name is required.")
    if len(name) > 80:
        raise ValueError("Dish name must be 80 characters or less.")

    price_tk = _parse_non_negative_float(body.get("priceTk"), "TK cost")
    price_rmb = _parse_non_negative_float(body.get("priceRmb"), "RMB cost")
    if price_tk is None and price_rmb is None:
        raise ValueError("Please enter a cost in TK and/or RMB.")
    if price_tk is None:
        price_tk = round(price_rmb * rate, 2)
    if price_rmb is None:
        price_rmb = round(price_tk / rate, 2)

    image = str(body.get("image") or "").strip()
    if image.startswith("data:image/"):
        image = save_base64_image(image)
    elif image and not image.startswith("/") and not re.match(r"^https?://", image, re.IGNORECASE):
        raise ValueError("Image must be an uploaded photo or valid http(s) URL.")

    return {
        "name": name,
        "category": category[:40],
        "priceTk": price_tk,
        "priceRmb": price_rmb,
        "description": description[:300],
        "badge": badge,
        "image": image,
        "available": available,
    }


class SingleFileFoodHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:
        pass

    def _send_bytes(self, status: int, content_type: str, body: bytes, extra_headers: dict | None = None, head_only: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        if not head_only:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _client_ip(self) -> str:
        forwarded = self.headers.get("X-Forwarded-For", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return self.client_address[0]

    def _is_https(self) -> bool:
        return self.headers.get("X-Forwarded-Proto", "").strip().lower() == "https"

    def do_HEAD(self) -> None:
        pathname = urlparse(self.path).path
        if pathname in ("/", "/index.html"):
            return self._send_bytes(200, "text/html; charset=utf-8", INDEX_HTML.encode("utf-8"), head_only=True)
        if pathname == "/api/health":
            return self._send_bytes(200, "application/json; charset=utf-8", b'{"ok":true}', head_only=True)
        self.send_response(200)
        self.end_headers()

    def _send_json(self, status: int, data: dict, extra_headers: dict | None = None) -> None:
        headers = {"Cache-Control": "no-store", **(extra_headers or {})}
        self._send_bytes(status, "application/json; charset=utf-8", json.dumps(data).encode("utf-8"), headers)

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json(status, {"error": message})

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY_BYTES:
            raise OverflowError("Request payload is too large.")
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def _is_authenticated(self, store: dict) -> bool:
        secret = store["auth"]["sessionSecret"]
        cookie_header = self.headers.get("Cookie", "")
        if cookie_header:
            cookie = SimpleCookie()
            cookie.load(cookie_header)
            if "admin_token" in cookie and verify_session_token(unquote(cookie["admin_token"].value), secret):
                return True
        auth_header = self.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            return verify_session_token(auth_header[7:].strip(), secret)
        return False

    def _serve_upload(self, rel_path: str) -> None:
        base_resolved = UPLOADS_DIR.resolve()
        target = (base_resolved / rel_path).resolve()
        if not str(target).startswith(str(base_resolved)) or not target.exists() or target.is_dir():
            self.send_error(404, "Not found")
            return
        mime = EXTRA_MIME_TYPES.get(target.suffix.lower()) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        self._send_bytes(200, mime, target.read_bytes())

    def do_GET(self) -> None:
        pathname = urlparse(self.path).path

        if pathname in ("/", "/index.html"):
            return self._send_bytes(200, "text/html; charset=utf-8", INDEX_HTML.encode("utf-8"))
        if pathname in ("/admin", "/admin.html"):
            return self._send_bytes(200, "text/html; charset=utf-8", ADMIN_HTML.encode("utf-8"))
        if pathname == "/styles.css":
            return self._send_bytes(200, "text/css; charset=utf-8", STYLES_CSS.encode("utf-8"))
        if pathname == "/app.js":
            return self._send_bytes(200, "application/javascript; charset=utf-8", APP_JS.encode("utf-8"))
        if pathname == "/admin.js":
            return self._send_bytes(200, "application/javascript; charset=utf-8", ADMIN_JS.encode("utf-8"))

        if pathname.startswith("/starter-art/"):
            art_name = pathname[len("/starter-art/"):]
            if art_name in STARTER_SVGS:
                return self._send_bytes(200, "image/svg+xml; charset=utf-8", STARTER_SVGS[art_name].encode("utf-8"))
            self.send_error(404, "Not found")
            return

        if pathname.startswith("/uploads/"):
            return self._serve_upload(pathname[len("/uploads/"):])

        if pathname == "/api/health":
            return self._send_json(200, {"ok": True})

        if pathname == "/api/store":
            with STORE_LOCK:
                store = load_store()
                return self._send_json(200, {"settings": store["settings"], "dishes": store["dishes"]})

        if pathname == "/api/admin/session":
            with STORE_LOCK:
                store = load_store()
                authed = self._is_authenticated(store)
                payload = {"authenticated": authed}
                if authed:
                    payload["usingDefaultPin"] = bool(store["auth"].get("usingDefaultPin"))
                return self._send_json(200, payload)

        if pathname == "/api/admin/orders":
            with STORE_LOCK:
                store = load_store()
                if not self._is_authenticated(store):
                    return self._send_error_json(401, "Admin login required.")
                return self._send_json(200, {"orders": store["orders"]})

        self.send_error(404, "Not found")

    def do_POST(self) -> None:
        pathname = urlparse(self.path).path
        try:
            body = self._read_json_body()
        except OverflowError as exc:
            return self._send_error_json(413, str(exc))
        except Exception:
            return self._send_error_json(400, "Invalid JSON payload.")

        if pathname == "/api/orders":
            with STORE_LOCK:
                store = load_store()
                if not store["settings"].get("isOpen", True):
                    return self._send_error_json(400, "The kitchen is currently closed for orders.")
                customer_name = str(body.get("customerName") or "").strip()
                customer_phone = str(body.get("customerPhone") or "").strip()
                customer_address = str(body.get("customerAddress") or "").strip()
                fulfillment = "pickup" if body.get("fulfillment") == "pickup" else "delivery"
                notes = str(body.get("notes") or "").strip()[:300]
                raw_items = body.get("items") if isinstance(body.get("items"), list) else []

                if not customer_name or not customer_phone:
                    return self._send_error_json(400, "Customer name and phone number are required.")
                if fulfillment == "delivery" and not customer_address:
                    return self._send_error_json(400, "Delivery address is required for delivery orders.")
                if not raw_items:
                    return self._send_error_json(400, "Your order bag is empty.")

                dish_map = {d["id"]: d for d in store["dishes"]}
                verified_items = []
                subtotal_tk = 0.0
                subtotal_rmb = 0.0
                for entry in raw_items:
                    dish = dish_map.get(entry.get("id")) if isinstance(entry, dict) else None
                    try:
                        qty = int(entry.get("quantity", 0))
                    except (TypeError, ValueError):
                        qty = 0
                    if not dish or not dish.get("available") or qty <= 0 or qty > 99:
                        return self._send_error_json(400, "One or more selected dishes are unavailable.")
                    line_tk = round(float(dish["priceTk"]) * qty, 2)
                    line_rmb = round(float(dish["priceRmb"]) * qty, 2)
                    subtotal_tk += line_tk
                    subtotal_rmb += line_rmb
                    verified_items.append({
                        "id": dish["id"],
                        "name": dish["name"],
                        "unitPriceTk": dish["priceTk"],
                        "unitPriceRmb": dish["priceRmb"],
                        "quantity": qty,
                        "lineTotalTk": line_tk,
                        "lineTotalRmb": line_rmb,
                    })

                subtotal_tk = round(subtotal_tk, 2)
                subtotal_rmb = round(subtotal_rmb, 2)
                delivery_tk = float(store["settings"].get("deliveryFeeTk") or 0) if fulfillment == "delivery" else 0.0
                delivery_rmb = float(store["settings"].get("deliveryFeeRmb") or 0) if fulfillment == "delivery" else 0.0
                order = {
                    "id": f"ORD-{str(int(time.time() * 1000))[-6:]}",
                    "customerName": customer_name[:80],
                    "customerPhone": customer_phone[:40],
                    "customerAddress": customer_address[:200],
                    "fulfillment": fulfillment,
                    "notes": notes,
                    "items": verified_items,
                    "subtotalTk": subtotal_tk,
                    "subtotalRmb": subtotal_rmb,
                    "deliveryFeeTk": delivery_tk,
                    "deliveryFeeRmb": delivery_rmb,
                    "totalTk": round(subtotal_tk + delivery_tk, 2),
                    "totalRmb": round(subtotal_rmb + delivery_rmb, 2),
                    "status": "new",
                    "createdAt": now_iso(),
                }
                store["orders"].insert(0, order)
                store["orders"] = store["orders"][:200]
                save_store(store)
                return self._send_json(201, {"order": order})

        if pathname == "/api/admin/login":
            client_ip = self._client_ip()
            now = time.time()
            with STORE_LOCK:
                attempts, window_start = LOGIN_ATTEMPTS.get(client_ip, (0, now))
                if now - window_start > LOGIN_WINDOW_SECONDS:
                    attempts, window_start = 0, now
                if attempts >= MAX_LOGIN_ATTEMPTS:
                    return self._send_error_json(429, "Too many incorrect PIN attempts. Please wait 5 minutes.")

                store = load_store()
                if not verify_pin(str(body.get("pin") or ""), store["auth"]):
                    LOGIN_ATTEMPTS[client_ip] = (attempts + 1, window_start)
                    return self._send_error_json(401, "Incorrect admin PIN.")

                LOGIN_ATTEMPTS.pop(client_ip, None)
                token = sign_session_token(store["auth"]["sessionSecret"])
                secure_flag = "; Secure" if self._is_https() else ""
                return self._send_json(
                    200,
                    {"authenticated": True, "token": token, "usingDefaultPin": bool(store["auth"].get("usingDefaultPin"))},
                    {"Set-Cookie": f"admin_token={token}; HttpOnly; Path=/; SameSite=Lax; Max-Age={SESSION_TTL_SECONDS}{secure_flag}"},
                )

        if pathname == "/api/admin/logout":
            secure_flag = "; Secure" if self._is_https() else ""
            return self._send_json(200, {"ok": True}, {"Set-Cookie": f"admin_token=; HttpOnly; Path=/; SameSite=Lax; Max-Age=0{secure_flag}"})

        if pathname == "/api/admin/dishes":
            with STORE_LOCK:
                store = load_store()
                if not self._is_authenticated(store):
                    return self._send_error_json(401, "Admin login required.")
                try:
                    clean = sanitize_dish_input(body, float(store["settings"]["rmbToTkRate"]))
                except ValueError as exc:
                    return self._send_error_json(400, str(exc))
                dish = {"id": f"dish-{int(time.time() * 1000)}-{secrets.token_hex(3)}", **clean, "createdAt": now_iso()}
                store["dishes"].insert(0, dish)
                save_store(store)
                return self._send_json(201, {"dish": dish})

        return self._send_error_json(404, "API endpoint not found.")

    def do_PUT(self) -> None:
        pathname = urlparse(self.path).path
        try:
            body = self._read_json_body()
        except OverflowError as exc:
            return self._send_error_json(413, str(exc))
        except Exception:
            return self._send_error_json(400, "Invalid JSON payload.")

        with STORE_LOCK:
            store = load_store()
            if not self._is_authenticated(store):
                return self._send_error_json(401, "Admin login required.")

            if pathname.startswith("/api/admin/dishes/"):
                dish_id = unquote(pathname[len("/api/admin/dishes/"):])
                idx = next((i for i, d in enumerate(store["dishes"]) if d["id"] == dish_id), -1)
                if idx == -1:
                    return self._send_error_json(404, "Dish not found.")
                existing = store["dishes"][idx]
                merged = {**existing, **body, "image": body["image"] if "image" in body else existing.get("image", "")}
                try:
                    clean = sanitize_dish_input(merged, float(store["settings"]["rmbToTkRate"]))
                except ValueError as exc:
                    return self._send_error_json(400, str(exc))
                updated = {**existing, **clean, "updatedAt": now_iso()}
                store["dishes"][idx] = updated
                save_store(store)
                if existing.get("image") != updated.get("image"):
                    remove_uploaded_file_if_unused(existing.get("image", ""), store["dishes"])
                return self._send_json(200, {"dish": updated})

            if pathname == "/api/admin/settings":
                next_settings = dict(store["settings"])
                if "businessName" in body:
                    bname = str(body.get("businessName") or "").strip()[:80]
                    if not bname:
                        return self._send_error_json(400, "Business name cannot be empty.")
                    next_settings["businessName"] = bname
                if "tagline" in body:
                    next_settings["tagline"] = str(body.get("tagline") or "").strip()[:180]
                if "rmbToTkRate" in body:
                    try:
                        rate = float(body.get("rmbToTkRate"))
                    except (TypeError, ValueError):
                        return self._send_error_json(400, "Exchange rate must be greater than 0.")
                    if rate <= 0 or rate != rate:
                        return self._send_error_json(400, "Exchange rate must be greater than 0.")
                    next_settings["rmbToTkRate"] = round(rate, 4)
                if "defaultCurrencyView" in body and body["defaultCurrencyView"] in {"both", "tk", "rmb"}:
                    next_settings["defaultCurrencyView"] = body["defaultCurrencyView"]
                if "deliveryFeeTk" in body:
                    try:
                        fee_tk = _parse_non_negative_float(body.get("deliveryFeeTk"), "TK delivery fee")
                    except ValueError as exc:
                        return self._send_error_json(400, str(exc))
                    if fee_tk is not None:
                        next_settings["deliveryFeeTk"] = fee_tk
                if "deliveryFeeRmb" in body:
                    try:
                        fee_rmb = _parse_non_negative_float(body.get("deliveryFeeRmb"), "RMB delivery fee")
                    except ValueError as exc:
                        return self._send_error_json(400, str(exc))
                    if fee_rmb is not None:
                        next_settings["deliveryFeeRmb"] = fee_rmb
                if "whatsappNumber" in body:
                    next_settings["whatsappNumber"] = re.sub(r"[^\d+]", "", str(body.get("whatsappNumber") or ""))[:20]
                if "heroNotice" in body:
                    next_settings["heroNotice"] = str(body.get("heroNotice") or "").strip()[:120]
                if "isOpen" in body:
                    next_settings["isOpen"] = bool(body.get("isOpen"))
                if body.get("newPin"):
                    new_pin = str(body.get("newPin")).strip()
                    if len(new_pin) < 4 or len(new_pin) > 20:
                        return self._send_error_json(400, "New PIN must be between 4 and 20 characters.")
                    salt = secrets.token_hex(16)
                    store["auth"]["salt"] = salt
                    store["auth"]["pinHash"] = hash_pin(new_pin, salt)
                    store["auth"]["usingDefaultPin"] = False
                store["settings"] = next_settings
                save_store(store)
                return self._send_json(200, {"settings": store["settings"], "usingDefaultPin": bool(store["auth"].get("usingDefaultPin"))})

        return self._send_error_json(404, "API endpoint not found.")

    def do_PATCH(self) -> None:
        pathname = urlparse(self.path).path
        try:
            body = self._read_json_body()
        except Exception:
            return self._send_error_json(400, "Invalid JSON payload.")

        with STORE_LOCK:
            store = load_store()
            if not self._is_authenticated(store):
                return self._send_error_json(401, "Admin login required.")
            if pathname.startswith("/api/admin/orders/"):
                order_id = unquote(pathname[len("/api/admin/orders/"):])
                order = next((o for o in store["orders"] if o["id"] == order_id), None)
                if not order:
                    return self._send_error_json(404, "Order not found.")
                if body.get("status") not in {"new", "preparing", "completed", "cancelled"}:
                    return self._send_error_json(400, "Invalid order status.")
                order["status"] = body["status"]
                save_store(store)
                return self._send_json(200, {"order": order})

        return self._send_error_json(404, "API endpoint not found.")

    def do_DELETE(self) -> None:
        pathname = urlparse(self.path).path
        with STORE_LOCK:
            store = load_store()
            if not self._is_authenticated(store):
                return self._send_error_json(401, "Admin login required.")
            if pathname.startswith("/api/admin/dishes/"):
                dish_id = unquote(pathname[len("/api/admin/dishes/"):])
                idx = next((i for i, d in enumerate(store["dishes"]) if d["id"] == dish_id), -1)
                if idx == -1:
                    return self._send_error_json(404, "Dish not found.")
                removed = store["dishes"].pop(idx)
                save_store(store)
                remove_uploaded_file_if_unused(removed.get("image", ""), store["dishes"])
                return self._send_json(200, {"ok": True, "removedId": dish_id})

        return self._send_error_json(404, "API endpoint not found.")


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True


def main() -> None:
    ensure_directories()
    load_store()
    server = ReusableThreadingHTTPServer((HOST, PORT), SingleFileFoodHandler)
    print(f"Food business website running at http://localhost:{PORT}", flush=True)
    print(f"Owner admin panel: http://localhost:{PORT}/admin (Default PIN: 1234)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
