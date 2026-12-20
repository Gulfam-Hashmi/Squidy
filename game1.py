from datetime import datetime, timedelta, timezone
import streamlit as st
import db


def _get_active_players() -> list[dict]:
    sb = db.get_supabase()
    res = (
        sb.table("players")
        .select("id, number, name, status, group_id")
        .in_("status", ["Registered", "Active"])
        .order("number")
        .execute()
    )
    return res.data or []


def _get_groups_map() -> dict[int, dict]:
    sb = db.get_supabase()
    res = sb.table("groups").select("*").eq("game", 1).execute()
    return {g["id"]: g for g in (res.data or [])}


def _group_members(group_id: int) -> list[dict]:
    sb = db.get_supabase()
    res = (
        sb.table("players")
        .select("id, number, name, status")
        .eq("group_id", group_id)
        .order("number")
        .execute()
    )
    return res.data or []


def _activate_all_for_game1(target_size: int, duration_min: int) -> None:
    sb = db.get_supabase()
    # Promote Registered -> Active; Eliminated players are untouched and cannot play
    sb.table("players").update({"status": "Active", "group_id": None}).eq("status", "Registered").execute()
    sb.table("players").update({"group_id": None}).eq("status", "Active").execute()

    # Clear previous Game 1 groups
    sb.table("groups").delete().eq("game", 1).execute()

    ends_at = (datetime.now(timezone.utc) + timedelta(minutes=duration_min)).isoformat()
    db.update_event_state(
        {
            "current_game": 1,
            "g1_target_size": target_size,
            "g1_duration_min": duration_min,
            "g1_ends_at": ends_at,
            "g1_published": False,
            "current_message": (
                f"GAME 1: Team Fusion. Merge with other players at the same group size "
                f"until you reach a group of {target_size} to be safe. Time: {duration_min} minutes."
            ),
        }
    )
    db.log_action("GM", "game1_started", {"target_size": target_size, "duration_min": duration_min})


def _instant_merge(sender: dict, partner_number: int, target_size: int) -> tuple[bool, str]:
    sb = db.get_supabase()

    if sender["status"] not in ("Active", "Registered"):
        return False, "Eliminated players cannot play or merge."

    partner = db.get_player_by_number(partner_number)
    if not partner:
        return False, f"Player #{partner_number} not found."
    if partner["status"] not in ("Active", "Registered"):
        return False, f"Player #{partner_number} is eliminated and cannot merge."
    if partner["number"] == sender["number"]:
        return False, "You cannot merge with yourself."

    groups_map = _get_groups_map()
    g_sender = groups_map.get(sender["group_id"]) if sender.get("group_id") else None
    g_partner = groups_map.get(partner["group_id"]) if partner.get("group_id") else None

    if g_sender and g_partner and g_sender["id"] == g_partner["id"]:
        return False, "Already in the same group."

    size_sender = g_sender["level"] if g_sender else 1
    size_partner = g_partner["level"] if g_partner else 1

    if size_sender != size_partner:
        return False, f"Must be the same size to merge (you: {size_sender}, partner: {size_partner})."
    if size_sender >= target_size:
        return False, f"Your group of {target_size} is already complete and safe."

    new_size = size_sender * 2
    is_complete = new_size >= target_size

    if g_sender:
        target_group_id = g_sender["id"]
        sb.table("groups").update({"level": new_size, "is_complete": is_complete}).eq("id", target_group_id).execute()
        if g_partner:
            sb.table("players").update({"group_id": target_group_id}).eq("group_id", g_partner["id"]).execute()
            sb.table("groups").delete().eq("id", g_partner["id"]).execute()
        else:
            sb.table("players").update({"group_id": target_group_id}).eq("id", partner["id"]).execute()
    elif g_partner:
        target_group_id = g_partner["id"]
        sb.table("groups").update({"level": new_size, "is_complete": is_complete}).eq("id", target_group_id).execute()
        sb.table("players").update({"group_id": target_group_id}).eq("id", sender["id"]).execute()
    else:
        new_g = (
            sb.table("groups")
            .insert({"game": 1, "level": new_size, "is_complete": is_complete})
            .execute()
            .data[0]
        )
        target_group_id = new_g["id"]
        sb.table("players").update({"group_id": target_group_id}).in_("id", [sender["id"], partner["id"]]).execute()

    db.log_action(
        f"Player#{sender['number']}",
        "game1_merge",
        {"partner": partner_number, "new_size": new_size, "complete": is_complete},
    )
    if is_complete:
        return True, f"Merged! Your group of {new_size} is COMPLETE and SAFE."
    return True, f"Merged! Your group is now size {new_size}. Find another group of {new_size}."


def _time_left_str(state: dict) -> str:
    ends_at = state.get("g1_ends_at")
    if not ends_at:
        return "Not started"
    try:
        end_dt = datetime.fromisoformat(ends_at.replace("Z", "+00:00"))
        remaining = int((end_dt - datetime.now(timezone.utc)).total_seconds())
        if remaining <= 0:
            return "TIME UP"
        mins, secs = divmod(remaining, 60)
        return f"{mins}:{secs:02d}"
    except Exception:
        return "—"


def render_player_game1(player: dict, state: dict) -> None:
    st.markdown("### Game 1: Team Fusion")
    st.caption(f"Time left: **{_time_left_str(state)}** | Target group size: **{state.get('g1_target_size', 4)}**")

    if player["status"] == "Eliminated":
        st.error("You are eliminated and cannot participate in further games.")
        return

    target_size = int(state.get("g1_target_size", 4))
    groups_map = _get_groups_map()
    my_group = groups_map.get(player["group_id"]) if player.get("group_id") else None
    my_size = my_group["level"] if my_group else 1

    if my_group and my_group.get("is_complete"):
        members = _group_members(my_group["id"])
        nums = ", ".join(f"#{m['number']}" for m in members)
        st.success(f"Your group of {my_size} is COMPLETE. You are SAFE. Members: {nums}")
        return

    if my_group:
        members = _group_members(my_group["id"])
        nums = ", ".join(f"#{m['number']}" for m in members)
        st.info(f"Current group size: **{my_size}** / {target_size} | Members: {nums}")
    else:
        st.info(f"You are alone (size **1** / {target_size}). Find another player at size **1**.")

    if state.get("g1_published"):
        st.warning("Game 1 results have been published.")
        return

    with st.form("g1_merge_form"):
        partner_num = st.number_input("Enter partner's Player # to merge instantly", min_value=1, max_value=999, step=1)
        if st.form_submit_button("Merge Now"):
            ok, msg = _instant_merge(player, int(partner_num), target_size)
            if ok:
                st.success(msg)
                st.rerun()
            else:
                st.error(msg)


def render_gm_game1(state: dict) -> None:
    st.markdown("### Game 1: Team Fusion (GM)")
    players = _get_active_players()
    total = len(players)

    level_options = {
        "Level 1 (1 → 2, final size 2)": 2,
        "Level 2 (1 → 2 → 4, final size 4)": 4,
        "Level 3 (1 → 2 → 4 → 8, final size 8)": 8,
        "Level 4 (1 → 2 → 4 → 8 → 16, final size 16)": 16,
    }
    choice = st.selectbox("Select Level / Group Size", list(level_options.keys()), index=1)
    target_size = level_options[choice]
    duration_min = st.number_input("Time limit (minutes)", min_value=1, max_value=60, value=int(state.get("g1_duration_min", 10)))

    best_survivors = (total // target_size) * target_size if target_size else 0
    min_out = total - best_survivors
    st.info(
        f"**{total} active/registered players.** Best case for size {target_size}: "
        f"**{best_survivors} survive, {min_out} eliminated.**"
    )

    if st.button("Start / Reset Game 1", type="primary"):
        _activate_all_for_game1(target_size, int(duration_min))
        st.rerun()

    st.divider()
    current_target = int(state.get("g1_target_size", 4))
    groups_map = _get_groups_map()
    complete_groups = [g for g in groups_map.values() if g.get("is_complete")]
    st.write(f"Time left: **{_time_left_str(state)}** | Complete groups: **{len(complete_groups)}** (target size {current_target})")

    safe_players = []
    out_players = []
    for p in players:
        g = groups_map.get(p["group_id"]) if p.get("group_id") else None
        if g and g.get("is_complete"):
            safe_players.append(p)
        else:
            out_players.append(p)

    col1, col2 = st.columns(2)
    col1.metric("Safe (Complete)", len(safe_players))
    col2.metric("Out (Incomplete)", len(out_players))

    if out_players:
        st.caption("Currently incomplete: " + ", ".join(f"#{p['number']}" for p in out_players))

    if not state.get("g1_published"):
        if st.button("Publish Results (Eliminate Incomplete Players)"):
            sb = db.get_supabase()
            if len(safe_players) < 1:
                st.error("Blocked (Never Zero rule): at least 1 player must survive.")
            else:
                for p in out_players:
                    sb.table("players").update({"status": "Eliminated"}).eq("id", p["id"]).execute()
                    sb.table("eliminations").insert(
                        {
                            "player_id": p["id"],
                            "game": 1,
                            "round": 1,
                            "reason": "Not in a complete group (Game 1)",
                            "recorded_by": "GM",
                        }
                    ).execute()
                db.update_event_state(
                    {
                        "g1_published": True,
                        "current_message": f"Game 1 is over. Players left: {len(safe_players)}.",
                    }
                )
                db.log_action("GM", "game1_published", {"safe": len(safe_players), "out": len(out_players)})
                st.success(f"Published! {len(safe_players)} safe, {len(out_players)} eliminated.")
                st.rerun()
    else:
        st.success("Results already published.")
