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


def _get_g4_eliminations() -> list[dict]:
    sb = db.get_supabase()
    res = (
        sb.table("eliminations")
        .select("id, player_id, round, recorded_by, created_at, is_undone, players(number, name, status)")
        .eq("game", 4)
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
            "game": 4,
            "round": round_num,
            "reason": "No chair (Game 4)",
            "recorded_by": actor,
            "is_undone": False,
        }
    ).execute()
    db.log_action(actor, "g4_remove", {"number": player_number, "round": round_num})
    return True, f"Player #{player_number} removed."


def _undo_elimination(elim_id: int, player_id: int, player_number: int, actor: str) -> None:
    sb = db.get_supabase()
    sb.table("eliminations").update({"is_undone": True}).eq("id", elim_id).execute()
    sb.table("players").update({"status": "Active"}).eq("id", player_id).execute()
    db.log_action(actor, "g4_undo", {"number": player_number, "elim_id": elim_id})


def _sync_auto_stop(state: dict) -> dict:
    if state.get("g4_phase") == "playing" and state.get("g4_stop_at"):
        try:
            stop_dt = datetime.fromisoformat(state["g4_stop_at"].replace("Z", "+00:00"))
            if datetime.now(timezone.utc) >= stop_dt:
                db.update_event_state(
                    {
                        "g4_phase": "stopped",
                        "current_message": "STOP! Sit down now!",
                    },
                    actor="SYSTEM",
                )
                return db.get_event_state()
        except Exception:
            pass
    return state


def render_player_game4(player: dict, state: dict) -> None:
    state = _sync_auto_stop(state)
    st.markdown("### Game 4: Musical Chairs")

    if player["status"] == "Champion":
        st.balloons()
        st.success(f"CHAMPION! You are the Mini Olympics champion, Player #{player['number']}! Please see the Game Master.")
        return

    if player["status"] == "Eliminated":
        st.error(f"You did not get a chair. You are out of the game, Player #{player['number']}. Thank you for playing!")
        return

    phase = state.get("g4_phase", "idle")
    round_num = int(state.get("g4_round", 1))
    elims_target = int(state.get("g4_eliminations_per_round", 1))
    active_count = len(_get_active_players())
    chairs = max(1, active_count - elims_target)

    if phase == "playing":
        st.success(f"ROUND {round_num}: {active_count} players, {chairs} chairs. Walk around the chairs!")
    elif phase == "stopped":
        st.error(f"ROUND {round_num}: STOP! Sit down!")
    elif phase == "champion":
        st.info(f"We have a champion: Player #{state.get('champion_number')}!")
    else:
        st.info("Waiting for the GM to start the next round.")


def render_coordinator_game4(state: dict) -> None:
    state = _sync_auto_stop(state)
    st.markdown("### Game 4: Musical Chairs (Coordinator)")

    round_num = int(state.get("g4_round", 1))
    phase = state.get("g4_phase", "idle")
    elims_target = int(state.get("g4_eliminations_per_round", 1))
    active = _get_active_players()
    chairs = max(1, len(active) - elims_target)

    st.caption(f"Round: **{round_num}** | Phase: **{phase.upper()}** | Players: **{len(active)}** | Chairs: **{chairs}** | Eliminations: **{elims_target}**")

    st.write("**Tap anyone who did NOT get a chair:**")
    if active:
        cols = st.columns(5)
        for idx, p in enumerate(active):
            if cols[idx % 5].button(f"#{p['number']}", key=f"g4_rem_{p['number']}"):
                ok, msg = _remove_player(p["number"], "Coordinator", round_num)
                st.success(msg) if ok else st.warning(msg)
                st.rerun()

    st.divider()
    st.markdown("**Undo a Removal (anytime)**")
    elims = _get_g4_eliminations()
    if not elims:
        st.caption("No eliminations recorded in Game 4 yet.")
    else:
        for e in elims:
            p_info = e.get("players") or {}
            p_num = p_info.get("number", "?")
            p_name = p_info.get("name", "")
            c1, c2 = st.columns([3, 1])
            c1.write(f"#{p_num} {p_name} (R{e['round']}, by {e['recorded_by']})")
            if c2.button("Undo", key=f"g4_coord_undo_{e['id']}"):
                _undo_elimination(e["id"], e["player_id"], p_num, "Coordinator")
                st.rerun()


def render_gm_game4(state: dict) -> None:
    state = _sync_auto_stop(state)
    st.markdown("### Game 4: Musical Chairs (GM)")

    sb = db.get_supabase()
    if st.button("Activate All Registered Players for Game 4"):
        sb.table("players").update({"status": "Active"}).eq("status", "Registered").execute()
        st.success("Registered players set to Active.")
        st.rerun()

    active = _get_active_players()
    active_count = len(active)
    round_num = int(state.get("g4_round", 1))
    phase = state.get("g4_phase", "idle")

    max_elim = max(1, active_count - 1) if active_count > 1 else 1
    current_elim = min(int(state.get("g4_eliminations_per_round", 1)), max_elim)

    if active_count > 1:
        elims_per_round = st.number_input("Eliminations this round", min_value=1, max_value=max_elim, value=current_elim, step=1)
        music_sec = st.number_input("Music duration (seconds)", min_value=5, max_value=180, value=int(state.get("g4_music_sec", 15)))
        chairs = active_count - int(elims_per_round)
        remaining = chairs
        c1, c2, c3 = st.columns(3)
        c1.metric("Players", active_count)
        c2.metric("Chairs", chairs)
        c3.metric("Remaining After Round", remaining)

        b1, b2 = st.columns(2)
        if b1.button("Start Round", type="primary"):
            stop_at = (datetime.now(timezone.utc) + timedelta(seconds=int(music_sec))).isoformat()
            next_round = round_num + 1 if phase == "stopped" else round_num
            db.update_event_state(
                {
                    "g4_round": next_round,
                    "g4_phase": "playing",
                    "g4_eliminations_per_round": int(elims_per_round),
                    "g4_music_sec": int(music_sec),
                    "g4_stop_at": stop_at,
                    "current_message": f"ROUND {next_round}. {active_count} players, {chairs} chairs. Walk around the chairs!",
                }
            )
            st.rerun()

        if b2.button("STOP Now"):
            db.update_event_state(
                {
                    "g4_phase": "stopped",
                    "current_message": "STOP! Sit down!",
                }
            )
            st.rerun()
    elif active_count == 1:
        last_player = active[0]
        st.success(f"Only 1 player remains: **Player #{last_player['number']} ({last_player['name']})**!")
        if st.button("Declare Champion", type="primary"):
            sb.table("players").update({"status": "Champion"}).eq("id", last_player["id"]).execute()
            db.update_event_state(
                {
                    "g4_phase": "champion",
                    "champion_number": last_player["number"],
                    "current_message": f"We have a champion: Player #{last_player['number']} ({last_player['name']})!",
                }
            )
            db.log_action("GM", "declare_champion", {"number": last_player["number"]})
            st.balloons()
            st.rerun()
    else:
        st.info("No Active players found (or champion already declared).")

    st.divider()
    st.markdown("**GM Undo / Reinstate (anytime)**")
    elims = _get_g4_eliminations()
    if not elims:
        st.caption("No eliminations recorded in Game 4 yet.")
    else:
        for e in elims:
            p_info = e.get("players") or {}
            p_num = p_info.get("number", "?")
            p_name = p_info.get("name", "")
            col_a, col_b = st.columns([3, 1])
            col_a.write(f"#{p_num} {p_name} (R{e['round']}, by {e['recorded_by']})")
            if col_b.button("Undo", key=f"g4_gm_undo_{e['id']}"):
                _undo_elimination(e["id"], e["player_id"], p_num, "GM")
                st.rerun()
