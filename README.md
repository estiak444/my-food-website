# Food Business Website — Public Deployment Guide

## Option 1: Instant Public Link From Your PC (Testing / Live Sharing)

1. Run your website in Terminal 1 (e.g., in VS Code):
   ```powershell
   python food_website.py
   ```
2. Open a second terminal (Terminal 2) and run one of these:
   - **Using built-in Windows `ssh` (no install needed):**
     ```powershell
     ssh -R 80:localhost:3000 nokey@localhost.run
     ```
     It prints a public `https://...` URL you can open on your phone or share immediately.
   - **Or using Cloudflare Tunnel:**
     ```powershell
     winget install Cloudflare.cloudflared
     cloudflared tunnel --url http://localhost:3000
     ```

> **Note:** Your PC must stay on and both terminals open while using Option 1.

---

## Option 2: 24/7 Permanent Public Link (Cloud Hosting — Render / Railway)

This folder already includes `Procfile`, `requirements.txt`, and `render.yaml`.

1. Push this folder to a **GitHub** repository:
   ```powershell
   git init
   git add .
   git commit -m "Food business website"
   ```
2. Create a new **Web Service** on **Render** (or **Railway**) connected to that GitHub repository:
   - **Build Command:** *(leave blank)*
   - **Start Command:** `python food_website.py`
   - **Environment Variable:** set `ADMIN_PIN` to your own private PIN (instead of `1234`).
   - *(Optional for persistent storage across redeploys)*: attach a persistent disk and set `DATA_DIR` to the disk mount path.
3. Open your permanent `https://...` link and go to `/admin` to add/remove dishes and update TK & RMB prices anytime!
