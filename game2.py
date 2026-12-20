from datetime import datetime, timedelta, timezone
import streamlit as st
import db


def _get_active_players() -> list[dict]:
    sb = db.get_supabase()
    res = (
        sb.table("players")
        .select("id, number, name, status")
        .eq("status", "Active")
        .order("number")
        .execute()
    )
    return res.data or []


def _get_g2_eliminations() -> list[dict]:
    sb = db.get_supabase()
    res = (
        sb.table("eliminations")
        .select("id, player_id, round, recorded_by, created_at, is_undone, players(number, name, status)")
        .eq("game", 2)
        .eq("is_undone", False)
        .order("created_at", desc=True)
        .execute()
    )
    return res.data or []


def _remove_player(player_number: int, actor: str, round_num: int) -> tuple[bool, str]:
    sb = db.get_supabase()
    player = db.get_player_by_number(player_number)
    if not player:
        return False, f"Player #{player_number} not found."
    if player["status"] != "Active":
        return False, f"Player #{player_number} — Already removed."

    active = _get_active_players()
    if len(active) <= 1:
        return False, "Blocked (Never Zero rule): cannot remove the last Active player."

    sb.table("players").update({"status": "Eliminated"}).eq("id", player["id"]).execute()
    sb.table("eliminations").insert(
        {
            "player_id": player["id"],
            "game": 2,
            "round": round_num,
            "reason": "Moved after STOP (Game 2)",
            "recorded_by": actor,
            "is_undone": False,
        }
    ).execute()
    db.log_action(actor, "g2_remove", {"number": player_number, "round": round_num})
    return True, f"Player #{player_number} removed."


def _undo_elimination(elim_id: int, player_id: int, player_number: int, actor: str) -> None:
    sb = db.get_supabase()
    sb.table("eliminations").update({"is_undone": True}).eq("id", elim_id).execute()
    sb.table("players").update({"status": "Active"}).eq("id", player_id).execute()
    db.log_action(actor, "g2_undo", {"number": player_number, "elim_id": elim_id})


def _sync_auto_stop(state: dict) -> dict:
    """If playing and music timer has passed, auto-flip phase to 'stopped'."""
    if state.get("g2_phase") == "playing" and state.get("g2_stop_at"):
        try:
            stop_dt = datetime.fromisoformat(state["g2_stop_at"].replace("Z", "+00:00"))
            if datetime.now(timezone.utc) >= stop_dt:
                db.update_event_state(
                    {
                        "g2_phase": "stopped",
                        "current_message": "STOP! Freeze now.",
                    },
                    actor="SYSTEM",
                )
                return db.get_event_state()
        except Exception:
            pass
    return state


def render_player_game2(player: dict, state: dict) -> None:
    state = _sync_auto_stop(state)
    st.markdown("### Game 2: Red Light, Green Light")

    if player["status"] == "Eliminated":
        st.error(
            f"You moved after the music stopped. You are out of this game, Player #{player['number']}. "
            "Please hand your tape to a coordinator and join the spectators."
        )
        return

    phase = state.get("g2_phase", "idle")
    round_num = int(state.get("g2_round", 1))
    if phase == "playing":
        st.success(f"ROUND {round_num}: Music is playing. Move and dance!")
    elif phase == "stopped":
        st.error(f"ROUND {round_num}: STOP! Freeze now.")
    elif phase == "over":
        st.success("Game 2 is over. You are safe!")
    else:
        st.info("Waiting for the GM to start the next round.")


def render_coordinator_game2(state: dict) -> None:
    state = _sync_auto_stop(state)
    st.markdown("### Game 2: Red Light, Green Light (Coordinator)")

    round_num = int(state.get("g2_round", 1))
    phase = state.get("g2_phase", "idle")
    st.caption(f"Round: **{round_num}** | Phase: **{phase.upper()}**")

    active = _get_active_players()
    st.write(f"**Active players: {len(active)}** — Tap anyone who moved to remove:")

    if active:
        cols = st.columns(5)
        for idx, p in enumerate(active):
            if cols[idx % 5].button(f"#{p['number']}", key=f"g2_rem_{p['number']}"):
                ok, msg = _remove_player(p["number"], "Coordinator", round_num)
                if ok:
                    st.success(msg)
                else:
                    st.warning(msg)
                st.rerun()

    st.divider()
    st.markdown("**Undo a Removal (anytime)**")
    elims = _get_g2_eliminations()
    if not elims:
        st.caption("No eliminations recorded in Game 2 yet.")
    else:
        for e in elims:
            p_info = e.get("players") or {}
            p_num = p_info.get("number", "?")
            p_name = p_info.get("name", "")
            c1, c2 = st.columns([3, 1])
            c1.write(f"#{p_num} {p_name} (R{e['round']}, by {e['recorded_by']})")
            if c2.button("Undo", key=f"g2_coord_undo_{e['id']}"):
                _undo_elimination(e["id"], e["player_id"], p_num, "Coordinator")
                st.rerun()


def render_gm_game2(state: dict) -> None:
    state = _sync_auto_stop(state)
    st.markdown("### Game 2: Red Light, Green Light (GM)")

    # Promote Registered -> Active if GM jumped straight to Game 2
    sb = db.get_supabase()
    if st.button("Activate All Registered Players for Game 2"):
        sb.table("players").update({"status": "Active"}).eq("status", "Registered").execute()
        st.success("Registered players set to Active.")
        st.rerun()

    round_num = int(state.get("g2_round", 1))
    phase = state.get("g2_phase", "idle")
    music_sec = st.number_input("Music duration (seconds)", min_value=5, max_value=180, value=int(state.get("g2_music_sec", 15)))

    active = _get_active_players()
    elims = _get_g2_eliminations()
    c1, c2, c3 = st.columns(3)
    c1.metric("Round", round_num)
    c2.metric("Active Left", len(active))
    c3.metric("Removed (G2)", len(elims))

    b1, b2, b3 = st.columns(3)
    if b1.button("Start Round", type="primary"):
        stop_at = (datetime.now(timezone.utc) + timedelta(seconds=int(music_sec))).isoformat()
        next_round = round_num + 1 if phase == "stopped" else round_num
        db.update_event_state(
            {
                "g2_round": next_round,
                "g2_phase": "playing",
                "g2_music_sec": int(music_sec),
                "g2_stop_at": stop_at,
                "current_message": f"ROUND {next_round}. Music is playing. Move and dance! Players left: {len(active)}.",
            }
        )
        st.rerun()

    if b2.button("STOP Now"):
        db.update_event_state(
            {
                "g2_phase": "stopped",
                "current_message": "STOP! Freeze now.",
            }
        )
        st.rerun()

    if b3.button("End Game 2"):
        db.update_event_state(
            {
                "g2_phase": "over",
                "current_message": f"Game 2 is over. Survivors: {len(active)}.",
            }
        )
        st.rerun()

    st.divider()
    st.markdown("**GM Undo / Reinstate (anytime)**")
    if not elims:
        st.caption("No eliminations recorded in Game 2 yet.")
    else:
        for e in elims:
            p_info = e.get("players") or {}
            p_num = p_info.get("number", "?")
            p_name = p_info.get("name", "")
            col_a, col_b = st.columns([3, 1])
            col_a.write(f"#{p_num} {p_name} (R{e['round']}, by {e['recorded_by']})")
            if col_b.button("Undo", key=f"g2_gm_undo_{e['id']}"):
                _undo_elimination(e["id"], e["player_id"], p_num, "GM")
                st.rerun()
