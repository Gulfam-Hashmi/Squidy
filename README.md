# SQUIDY

A lightweight, mobile-data-first web app for managing live **Mini Olympics Elimination Games** (20–70+ players) with three shared views: **Player**, **Coordinator**, and **Game Master (GM)**.

Built with **Python + Streamlit + Supabase (PostgreSQL)** and deployed on **Streamlit Community Cloud**.

---

## Features & Games

The GM can switch between any game in any order at any time:

1. **Lobby / Registration (`current_game = 0`)**
   - Join-code registration with unique phone number enforcement.
   - Sequential player numbering (`#1`, `#2`, `#3`, ...) + random 4-digit PIN for login/reconnection.
   - Late arrivals are blocked once the GM closes registration.
2. **Game 1: Team Fusion (`game1.py`)**
   - GM selects Level (`1→2`, `1→2→4`, `1→2→4→8`, or `1→2→4→8→16`) and time limit.
   - Instant partner merge by entering another player's number (no confirmation popup so dead phones/Wi-Fi drops do not stall the game).
   - Players in completed groups stay safe even if their phone dies or drops data.
   - GM confirms with **Publish Results** before incomplete players are eliminated.
3. **Game 2: Red Light, Green Light (`game2.py`)**
   - GM sets music duration, starts rounds, triggers **STOP Now**, or ends the game (no fixed target finalists).
   - Coordinators tap active player numbers to eliminate movers (`Already removed` prevents duplicates).
   - Undo is available at any time for both Coordinators and GM.
4. **Game 3: Rock Paper Scissors (`game3.py`)**
   - GM creates **2 or 4 random groups** (`A–D`) and selects matchups.
   - Odd player count assigns 1 random player a **bye** (`Safe (bye)`).
   - With 4 groups, both winning groups advance (no group final).
   - Coordinators eliminate losing groups; Undo/Reinstate is available at any time.
5. **Game 4: Musical Chairs (`game4.py`)**
   - GM sets eliminations per round (chairs auto-calculated as `players - eliminations`).
   - Coordinators remove players with no chair; Undo is available at any time.
   - GM declares the **Champion** when 1 Active player remains.

### Core Safeguards
- **Never Zero rule:** Blocks eliminations or settings that would leave fewer than 1 Active player.
- **No deleting eliminated players:** Eliminated players remain in the database with `status = 'Eliminated'` to preserve Undo/Reinstate, prevent duplicate phone re-entry, and keep the audit trail intact.
- **Audit logging:** Every major action (registrations, merges, eliminations, undos, state changes) is recorded in `audit_log`.

---

## Project Structure

```text
SQUIDY/
├── app.py             # Main Streamlit router (Player, Coordinator, GM)
├── db.py              # Supabase client & shared database helpers
├── game1.py           # Game 1: Team Fusion
├── game2.py           # Game 2: Red Light, Green Light
├── game3.py           # Game 3: Rock Paper Scissors
├── game4.py           # Game 4: Musical Chairs
├── requirements.txt   # Minimal Python dependencies
├── schema.sql         # Initial Supabase tables & seed row
└── README.md
