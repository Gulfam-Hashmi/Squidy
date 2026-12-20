import streamlit as st
import db
import game1
import game2
import game3
import game4

st.set_page_config(page_title="Mini Olympics Elimination Games", layout="centered")

GAME_LABELS = {
    0: "0 - Lobby / Registration",
    1: "1 - Team Fusion",
    2: "2 - Red Light, Green Light",
    3: "3 - Rock Paper Scissors",
    4: "4 - Musical Chairs",
}


def render_player_view(state: dict) -> None:
    st.subheader("Player")

    if "player_number" in st.session_state:
        player = db.get_player_by_number(st.session_state["player_number"])
        if not player:
            del st.session_state["player_number"]
            st.rerun()

        st.success(f"Player #{player['number']} — {player['name']} | Status: **{player['status']}**")
        if state.get("is_paused"):
            st.warning("The GM has paused the event. Stay where you are.")
        else:
            st.info(state.get("current_message", ""))

        current_game = int(state.get("current_game", 0))
        if current_game == 1:
            game1.render_player_game1(player, state)
        elif current_game == 2:
            game2.render_player_game2(player, state)
        elif current_game == 3:
            game3.render_player_game3(player, state)
        elif current_game == 4:
            game4.render_player_game4(player, state)

        with st.expander("Rules"):
            st.write(state.get("current_rules", ""))

        col1, col2 = st.columns(2)
        if col1.button("Refresh"):
            st.rerun()
        if col2.button("Log out"):
            del st.session_state["player_number"]
            st.rerun()
        return

    tab_login, tab_reg = st.tabs(["Login", "Register"])

    with tab_login:
        with st.form("player_login_form"):
            num = st.number_input("Player #", min_value=1, max_value=999, step=1)
            pin = st.text_input("4-digit PIN", type="password", max_chars=4)
            submitted = st.form_submit_button("Login")
            if submitted:
                player = db.verify_player_login(int(num), pin)
                if player:
                    st.session_state["player_number"] = player["number"]
                    st.rerun()
                else:
                    st.error("Invalid Player # or PIN.")

    with tab_reg:
        if not state.get("registration_open"):
            st.error("Registration is closed. Late arrivals are not accepted.")
        else:
            with st.form("player_reg_form"):
                join_code = st.text_input("Join Code")
                name = st.text_input("Full Name")
                phone = st.text_input("Phone Number")
                submitted = st.form_submit_button("Register")
                if submitted:
                    if join_code.strip().upper() != state.get("join_code", "").upper():
                        st.error("Invalid join code.")
                    elif not name.strip():
                        st.error("Enter your name.")
                    else:
                        player, err = db.register_player(name, phone)
                        if err:
                            st.error(err)
                        else:
                            st.success(
                                f"Welcome to the games. You are Player **{player['number']}**. "
                                f"Your PIN is **{player['pin']}**. Keep this phone charged and with you."
                            )
                            st.session_state["player_number"] = player["number"]


def render_coordinator_view(state: dict) -> None:
    if not st.session_state.get("coord_auth"):
        st.subheader("Coordinator")
        with st.form("coord_login_form"):
            pin = st.text_input("Coordinator PIN", type="password")
            if st.form_submit_button("Login"):
                if pin == str(st.secrets["COORD_PIN"]):
                    st.session_state["coord_auth"] = True
                    st.rerun()
                else:
                    st.error("Wrong PIN.")
        return

    top_col1, top_col2 = st.columns([3, 1])
    with top_col1:
        st.subheader("Coordinator")
    with top_col2:
        if st.button("🔄 Refresh", key="coord_refresh_top", use_container_width=True):
            st.rerun()

    st.info(state.get("current_message", ""))

    current_game = int(state.get("current_game", 0))
    if current_game == 2:
        game2.render_coordinator_game2(state)
        st.divider()
    elif current_game == 3:
        game3.render_coordinator_game3(state)
        st.divider()
    elif current_game == 4:
        game4.render_coordinator_game4(state)
        st.divider()

    lookup_num = st.number_input("Lookup Player #", min_value=1, max_value=999, step=1)
    if st.button("Lookup"):
        p = db.get_player_by_number(int(lookup_num))
        if p:
            st.write(
                f"**#{p['number']}** — {p['name']} | "
                f"Status: **{p['status']}** | Group ID: {p['group_id'] or 'None'}"
            )
        else:
            st.warning("Player not found.")

    col1, col2 = st.columns(2)
    if col1.button("Refresh", key="coord_refresh_bottom"):
        st.rerun()
    if col2.button("Log out"):
        st.session_state["coord_auth"] = False
        st.rerun()


def render_gm_view(state: dict) -> None:
    st.subheader("Game Master (GM)")

    if not st.session_state.get("gm_auth"):
        with st.form("gm_login_form"):
            pin = st.text_input("GM PIN", type="password")
            if st.form_submit_button("Login"):
                if pin == str(st.secrets["GM_PIN"]):
                    st.session_state["gm_auth"] = True
                    st.rerun()
                else:
                    st.error("Wrong PIN.")
        return

    current_game = int(state.get("current_game", 0))
    selected_game = st.selectbox(
        "Active Game (GM chooses order)",
        options=list(GAME_LABELS.keys()),
        index=list(GAME_LABELS.keys()).index(current_game) if current_game in GAME_LABELS else 0,
        format_func=lambda k: GAME_LABELS[k],
    )
    if selected_game != current_game:
        if st.button(f"Switch to {GAME_LABELS[selected_game]}"):
            db.update_event_state({"current_game": selected_game})
            st.rerun()

    st.divider()

    if current_game == 1:
        game1.render_gm_game1(state)
        st.divider()
    elif current_game == 2:
        game2.render_gm_game2(state)
        st.divider()
    elif current_game == 3:
        game3.render_gm_game3(state)
        st.divider()
    elif current_game == 4:
        game4.render_gm_game4(state)
        st.divider()

    reg_open = state.get("registration_open", True)
    st.write(f"Registration: **{'OPEN' if reg_open else 'CLOSED'}** | Join Code: `{state.get('join_code')}`")

    col1, col2 = st.columns(2)
    if reg_open:
        if col1.button("Close Registration"):
            db.update_event_state({"registration_open": False})
            st.rerun()
    else:
        if col1.button("Open Registration"):
            db.update_event_state({"registration_open": True})
            st.rerun()

    if col2.button("Log out"):
        st.session_state["gm_auth"] = False
        st.rerun()

    with st.form("gm_broadcast_form"):
        new_code = st.text_input("Join Code", value=state.get("join_code", "OLYMPICS"))
        new_msg = st.text_area("Current Live Message", value=state.get("current_message", ""))
        new_rules = st.text_area("Rules Text", value=state.get("current_rules", ""))
        if st.form_submit_button("Update Message & Rules"):
            db.update_event_state(
                {
                    "join_code": new_code.strip().upper(),
                    "current_message": new_msg.strip(),
                    "current_rules": new_rules.strip(),
                }
            )
            st.success("Updated.")
            st.rerun()

    players = db.get_registered_players()
    st.write(f"**Registered Players: {len(players)}**")
    if players:
        st.dataframe(players, use_container_width=True, hide_index=True)


def main() -> None:
    st.title("Mini Olympics")
    try:
        state = db.get_event_state()
    except Exception as e:
        st.error(f"Database error: {e}")
        return

    role = st.sidebar.radio("View", ["Player", "Coordinator", "GM"])
    if role == "Player":
        render_player_view(state)
    elif role == "Coordinator":
        render_coordinator_view(state)
    else:
        render_gm_view(state)


if __name__ == "__main__":
    main()
