import random
import streamlit as st
from supabase import create_client, Client


@st.cache_resource
def get_supabase() -> Client:
    url = st.secrets["SUPABASE_URL"]
    key = st.secrets["SUPABASE_KEY"]
    return create_client(url, key)


def log_action(actor: str, action: str, details: dict | None = None) -> None:
    sb = get_supabase()
    sb.table("audit_log").insert(
        {
            "actor": actor,
            "action": action,
            "details": details or {},
        }
    ).execute()


def get_event_state() -> dict:
    sb = get_supabase()
    res = sb.table("event_state").select("*").eq("id", 1).single().execute()
    return res.data


def update_event_state(updates: dict, actor: str = "GM") -> dict:
    sb = get_supabase()
    res = sb.table("event_state").update(updates).eq("id", 1).execute()
    log_action(actor, "update_event_state", updates)
    return res.data[0] if res.data else {}


def get_player_by_number(number: int) -> dict | None:
    sb = get_supabase()
    res = (
        sb.table("players")
        .select("id, number, name, phone, pin, status, group_id, bye_game")
        .eq("number", number)
        .limit(1)
        .execute()
    )
    return res.data[0] if res.data else None


def get_player_by_phone(phone: str) -> dict | None:
    sb = get_supabase()
    res = sb.table("players").select("id, number").eq("phone", phone).limit(1).execute()
    return res.data[0] if res.data else None


def get_registered_players() -> list[dict]:
    sb = get_supabase()
    res = (
        sb.table("players")
        .select("number, name, phone, status")
        .order("number")
        .execute()
    )
    return res.data or []


def register_player(name: str, phone: str) -> tuple[dict | None, str | None]:
    sb = get_supabase()
    state = get_event_state()
    if not state.get("registration_open"):
        return None, "Registration is closed. Late arrivals are not accepted."

    clean_phone = "".join(ch for ch in phone if ch.isdigit())
    if len(clean_phone) < 7:
        return None, "Enter a valid phone number."

    if get_player_by_phone(clean_phone):
        return None, "This phone number is already registered."

    existing_nums_res = sb.table("players").select("number").execute()
    used_numbers = {row["number"] for row in (existing_nums_res.data or [])}

    # 2-digit numbers (10-99); expands to 3-digit (100-999) if >90 players
    pool_range = range(10, 100) if len(used_numbers) < 90 else range(100, 1000)
    available = [n for n in pool_range if n not in used_numbers]
    if not available:
        return None, "No player numbers available."

    player_number = random.choice(available)
    player_pin = f"{random.randint(1000, 9999)}"

    res = (
        sb.table("players")
        .insert(
            {
                "number": player_number,
                "name": name.strip(),
                "phone": clean_phone,
                "pin": player_pin,
                "status": "Registered",
            }
        )
        .execute()
    )
    player = res.data[0]
    log_action("SYSTEM", "player_registered", {"number": player_number, "name": name.strip()})
    return player, None


def verify_player_login(number: int, pin: str) -> dict | None:
    player = get_player_by_number(number)
    if player and player["pin"] == pin.strip():
        return player
    return None