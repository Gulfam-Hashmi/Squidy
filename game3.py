import random
import streamlit as st
import db


def _get_active_players() -> list[dict]:
    sb = db.get_supabase()
    res = (
        sb.table("players")
        .select("id, number, name, status, group_id, bye_game")
        .eq("status", "Active")
        .order("number")
        .execute()
    )
    return res.data or []


def _get_g3_groups() -> list[dict]:
    sb = db.get_supabase()
    res = (
        sb.table("groups")
        .select("*")
        .eq("game", 3)
        .order("label")
        .execute()
    )
    return res.data or []


def _create_random_groups(num_groups: int) -> tuple[bool, str]:
    sb = db.get_supabase()
    active = _get_active_players()
    if len(active) < num_groups:
        return False, f"Need at least {num_groups} Active players to form {num_groups} groups."

    # Clear previous Game 3 groups & bye flags
    sb.table("players").update({"group_id": None, "bye_game": None}).eq("status", "Active").execute()
    sb.table("groups").delete().eq("game", 3).execute()

    shuffled = active.copy()
    random.shuffle(shuffled)

    # Odd player out gets a random bye (Game 3 only)
    bye_player = None
    if len(shuffled) % 2 == 1:
        bye_player = shuffled.pop()
        sb.table("players").update({"bye_game": 3}).eq("id", bye_player["id"]).execute()

    labels = ["A", "B", "C", "D"][:num_groups]
    created_groups = []
    for lbl in labels:
        g = (
            sb.table("groups")
            .insert({"game": 3, "label": lbl, "level": 1, "is_complete": False, "is_eliminated": False})
            .execute()
            .data[0]
        )
        created_groups.append(g)

    for idx, p in enumerate(shuffled):
        target_g = created_groups[idx % num_groups]
        sb.table("players").update({"group_id": target_g["id"]}).eq("id", p["id"]).execute()

    default_matchups = [["A", "B"]] if num_groups == 2 else [["A", "B"], ["C", "D"]]
    db.update_event_state(
        {
            "g3_phase": "grouped",
            "g3_num_groups": num_groups,
            "g3_matchups": default_matchups,
            "current_message": "GAME 3: Rock Paper Scissors. Groups are formed! Wait for your matchup.",
        }
    )
    msg = f"Created {num_groups} random groups."
    if bye_player:
        msg += f" Lucky bye: Player #{bye_player['number']} ({bye_player['name']})."
    return True, msg


def _eliminate_group(group_id: int, label: str, actor: str) -> tuple[bool, str]:
    sb = db.get_supabase()
    members = (
        sb.table("players")
        .select("id, number, name, status")
        .eq("group_id", group_id)
        .eq("status", "Active")
        .execute()
        .data
        or []
    )
    if not members:
        return False, f"Group {label} has no Active members left."

    all_active = _get_active_players()
    if len(all_active) - len(members) < 1:
        return False, "Blocked (Never Zero rule): cannot eliminate the last Active player(s)."

    for m in members:
        sb.table("players").update({"status": "Eliminated"}).eq("id", m["id"]).execute()
        sb.table("eliminations").insert(
            {
                "player_id": m["id"],
                "game": 3,
                "round": 1,
                "reason": f"Group {label} lost (Game 3)",
                "recorded_by": actor,
                "is_undone": False,
            }
        ).execute()

    sb.table("groups").update({"is_eliminated": True}).eq("id", group_id).execute()
    db.log_action(actor, "g3_eliminate_group", {"label": label, "count": len(members)})
    return True, f"Group {label} eliminated ({len(members)} players)."


def _reinstate_group(group_id: int, label: str, actor: str) -> None:
    sb = db.get_supabase()
    members = (
        sb.table("players")
        .select("id")
        .eq("group_id", group_id)
        .execute()
        .data
        or []
    )
    member_ids = [m["id"] for m in members]
    if member_ids:
        sb.table("players").update({"status": "Active"}).in_("id", member_ids).execute()
        sb.table("eliminations").update({"is_undone": True}).eq("game", 3).in_("player_id", member_ids).execute()
    sb.table("groups").update({"is_eliminated": False}).eq("id", group_id).execute()
    db.log_action(actor, "g3_reinstate_group", {"label": label, "count": len(member_ids)})


def render_player_game3(player: dict, state: dict) -> None:
    st.markdown("### Game 3: Rock Paper Scissors")

    if player["status"] == "Eliminated":
        st.error(
            f"Your group lost. You are out of this game, Player #{player['number']}. "
            "Please hand your tape to a coordinator and join the spectators."
        )
        return

    if player.get("bye_game") == 3:
        st.success("Safe (bye)! You are the lucky player and advance automatically.")
        return

    groups = _get_g3_groups()
    my_group = next((g for g in groups if g["id"] == player.get("group_id")), None)
    if not my_group:
        st.info("Waiting for the GM to form groups.")
        return

    phase = state.get("g3_phase", "idle")
    if phase == "live":
        st.success(f"Match live! You are in **Group {my_group['label']}**. Follow your coordinator.")
    elif phase == "over":
        st.success(f"Game 3 is over. Your group (**Group {my_group['label']}**) is SAFE!")
    else:
        st.info(f"You are in **Group {my_group['label']}**. Stand by for your matchup.")


def render_coordinator_game3(state: dict) -> None:
    st.markdown("### Game 3: Rock Paper Scissors (Coordinator)")

    groups = _get_g3_groups()
    if not groups:
        st.info("No groups created yet. Waiting for GM.")
        return

    group_by_label = {g["label"]: g for g in groups}
    matchups = state.get("g3_matchups") or []

    for idx, pair in enumerate(matchups, start=1):
        if len(pair) != 2:
            continue
        la, lb = pair[0], pair[1]
        ga = group_by_label.get(la)
        gb = group_by_label.get(lb)
        if not ga or not gb:
            continue

        st.markdown(f"**Match {idx}: Group {la} vs Group {lb}**")
        c1, c2 = st.columns(2)

        with c1:
            if ga["is_eliminated"]:
                st.error(f"Group {la}: ELIMINATED")
                if st.button(f"Undo / Reinstate {la}", key=f"g3_c_rein_{ga['id']}"):
                    _reinstate_group(ga["id"], la, "Coordinator")
                    st.rerun()
            else:
                if st.button(f"Eliminate Group {la}", key=f"g3_c_elim_{ga['id']}"):
                    ok, msg = _eliminate_group(ga["id"], la, "Coordinator")
                    st.success(msg) if ok else st.warning(msg)
                    st.rerun()

        with c2:
            if gb["is_eliminated"]:
                st.error(f"Group {lb}: ELIMINATED")
                if st.button(f"Undo / Reinstate {lb}", key=f"g3_c_rein_{gb['id']}"):
                    _reinstate_group(gb["id"], lb, "Coordinator")
                    st.rerun()
            else:
                if st.button(f"Eliminate Group {lb}", key=f"g3_c_elim_{gb['id']}"):
                    ok, msg = _eliminate_group(gb["id"], lb, "Coordinator")
                    st.success(msg) if ok else st.warning(msg)
                    st.rerun()
        st.divider()


def render_gm_game3(state: dict) -> None:
    st.markdown("### Game 3: Rock Paper Scissors (GM)")

    sb = db.get_supabase()
    if st.button("Activate All Registered Players for Game 3"):
        sb.table("players").update({"status": "Active"}).eq("status", "Registered").execute()
        st.success("Registered players set to Active.")
        st.rerun()

    active = _get_active_players()
    st.write(f"**Active players: {len(active)}**")

    num_groups = st.radio("Number of groups", [2, 4], horizontal=True, index=0 if state.get("g3_num_groups", 2) == 2 else 1)
    if st.button("Create / Reshuffle Random Groups", type="primary"):
        ok, msg = _create_random_groups(int(num_groups))
        st.success(msg) if ok else st.error(msg)
        st.rerun()

    groups = _get_g3_groups()
    if not groups:
        return

    st.divider()
    bye_players = [p for p in active if p.get("bye_game") == 3]
    if bye_players:
        st.info("Lucky Bye (advances automatically): " + ", ".join(f"#{p['number']} {p['name']}" for p in bye_players))

    for g in groups:
        members = (
            sb.table("players")
            .select("number, name, status")
            .eq("group_id", g["id"])
            .order("number")
            .execute()
            .data
            or []
        )
        nums = ", ".join(f"#{m['number']}" for m in members) if members else "None"
        status_txt = "ELIMINATED" if g["is_eliminated"] else "ACTIVE"
        c1, c2 = st.columns([3, 1])
        c1.write(f"**Group {g['label']}** ({status_txt}, {len(members)} players): {nums}")
        if g["is_eliminated"]:
            if c2.button(f"Reinstate {g['label']}", key=f"g3_gm_rein_{g['id']}"):
                _reinstate_group(g["id"], g["label"], "GM")
                st.rerun()

    labels = [g["label"] for g in groups]
    if len(labels) == 4:
        st.markdown("**Matchup Selection (4 groups — both winners advance)**")
        m1_a = st.selectbox("Match 1 - Side A", labels, index=0)
        m1_b = st.selectbox("Match 1 - Side B", labels, index=1)
        remaining = [l for l in labels if l not in (m1_a, m1_b)]
        if len(remaining) == 2:
            matchups = [[m1_a, m1_b], [remaining[0], remaining[1]]]
            st.caption(f"Match 1: **{m1_a} vs {m1_b}** | Match 2: **{remaining[0]} vs {remaining[1]}**")
        else:
            matchups = [[m1_a, m1_b]]
    else:
        matchups = [[labels[0], labels[1]]] if len(labels) >= 2 else []

    b1, b2 = st.columns(2)
    if b1.button("Start Matches"):
        db.update_event_state(
            {
                "g3_phase": "live",
                "g3_matchups": matchups,
                "current_message": "GAME 3: Rock Paper Scissors matches are LIVE! Follow your coordinator.",
            }
        )
        st.rerun()

    if b2.button("End Game 3"):
        db.update_event_state(
            {
                "g3_phase": "over",
                "current_message": f"Game 3 is over. Survivors: {len(_get_active_players())}.",
            }
        )
        st.rerun()
