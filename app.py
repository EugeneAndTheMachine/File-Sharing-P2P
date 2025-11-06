import os
import socket
import threading
import time
import sys
from typing import Optional, Tuple, List

import streamlit as st

# Import client logic from clientA
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'clientA'))
from client import (
    peer_file_server,
    connect_to_server,
    disconnect_from_server,
    publish_file_from_bytes,
    delete_file,
    discover,
    fetch_file_by_name,
    server_command,
)

# ------------------------------ STATE ----------------------------------
class ConnectionState:
    def __init__(self) -> None:
        self.username: Optional[str] = None
        self.repo_dir: Optional[str] = None
        self.peer_port: Optional[int] = None
        self.server_sock: Optional[socket.socket] = None
        self.peer_thread: Optional[threading.Thread] = None
        self.log_lines: List[str] = []
        self.lock = threading.Lock()

    def log(self, line: str) -> None:
        with self.lock:
            ts = time.strftime("%H:%M:%S")
            self.log_lines.append(f"[{ts}] {line}")


if "conn" not in st.session_state:
    st.session_state.conn = ConnectionState()

state: ConnectionState = st.session_state.conn


# ---------------------------- CONNECTION -------------------------------
def ensure_connected(username: str) -> None:
    """Connect to server and start peer server"""
    if state.server_sock is not None:
        return

    # Prepare repo
    repo_dir = os.path.join(os.path.dirname(__file__), f"repo_{username}")
    os.makedirs(repo_dir, exist_ok=True)

    # Find available port for peer server
    peer_srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    peer_srv.bind(('0.0.0.0', 0))
    peer_port = peer_srv.getsockname()[1]
    peer_srv.close()

    # Start peer server
    peer_thread = threading.Thread(
        target=peer_file_server,
        args=(username, peer_port, repo_dir, state.log),
        daemon=True
    )
    peer_thread.start()

    # Connect to registry server
    server_sock = connect_to_server(username, repo_dir, peer_port, state.log)

    # Save state
    state.username = username
    state.repo_dir = repo_dir
    state.peer_port = peer_port
    state.peer_thread = peer_thread
    state.server_sock = server_sock


def disconnect() -> None:
    """Disconnect from server"""
    if state.server_sock is None:
        return
    disconnect_from_server(state.server_sock, state.repo_dir, delete_repo=False, log_callback=state.log)
    state.server_sock = None
    state.username = None
    state.peer_port = None
    # Note: we intentionally keep repo contents for inspection


# ----------------------------- OPERATIONS ------------------------------
def op_publish(local_bytes: bytes, local_name: str, alias_name: str) -> None:
    """Publish a file using client logic"""
    assert state.username and state.repo_dir and state.server_sock
    publish_file_from_bytes(
        state.server_sock,
        state.username,
        state.repo_dir,
        local_bytes,
        local_name,
        alias_name,
        log_callback=state.log
    )


def op_delete(original_name: str, alias_name: str) -> None:
    """Delete a file using client logic"""
    assert state.username and state.repo_dir and state.server_sock
    delete_file(
        state.server_sock,
        state.username,
        state.repo_dir,
        original_name,
        alias_name,
        log_callback=state.log
    )


def op_announce_all() -> int:
    """Record all files currently in the local repo to the registry server.
    Returns number of files announced.
    """
    assert state.username and state.repo_dir and state.server_sock
    if not os.path.isdir(state.repo_dir):
        return 0
    count = 0
    for fname in os.listdir(state.repo_dir):
        fpath = os.path.join(state.repo_dir, fname)
        if not os.path.isfile(fpath):
            continue
        try:
            size = os.path.getsize(fpath)
            server_command(
                state.server_sock,
                f"record {state.username} {fpath} {fname} {size}",
                log_callback=state.log
            )
            count += 1
        except Exception as e:
            state.log(f"[WARN] Announce failed for {fname}: {e}")
    state.log(f"[INFO] Announced {count} file(s) to server")
    return count


def op_discover_by_user(user: str) -> str:
    """Discover by username using client logic"""
    assert state.server_sock is not None
    return discover(state.server_sock, user, log_callback=state.log)


def op_discover_by_file(fname: str) -> str:
    """Discover by filename using client logic"""
    assert state.server_sock is not None
    return discover(state.server_sock, fname, log_callback=state.log)


def op_fetch_by_name(fname: str) -> None:
    """Fetch file by name using client logic"""
    assert state.username and state.repo_dir and state.server_sock
    fetch_file_by_name(
        state.server_sock,
        state.username,
        state.repo_dir,
        fname,
        log_callback=state.log
    )


# ------------------------------ UI LAYER -------------------------------
st.set_page_config(page_title="P2P Sharing Visualizer", page_icon="📡", layout="wide")

# Add CSS to fix form hint positioning
st.markdown("""
<style>
div[data-testid="stForm"] > div:first-child > div:first-child {
    margin-bottom: 0.5rem !important;
}
div[data-testid="stForm"] .stMarkdown {
    margin-top: 0.5rem !important;
    margin-bottom: 0 !important;
    font-size: 0.75rem !important;
    color: rgba(250, 250, 250, 0.5) !important;
    line-height: 1.2 !important;
}
div[data-testid="stForm"] input[type="text"] {
    margin-bottom: 0 !important;
}
</style>
""", unsafe_allow_html=True)

with st.sidebar:
    st.title("📡 P2P Visualizer")
    if state.username:
        st.success(f"Connected as {state.username}\nPeer port: {state.peer_port}")
        st.caption(f"Repo: {state.repo_dir}")
        if st.button("Disconnect"):
            disconnect()
            st.rerun()
    else:
        with st.form("conn_form", clear_on_submit=False):
            username = st.text_input("Username", placeholder="e.g. Alice")
            submitted = st.form_submit_button("Connect")
            if submitted:
                if not username.strip():
                    st.error("Username cannot be empty")
                else:
                    try:
                        ensure_connected(username.strip())
                        st.rerun()
                    except Exception as e:
                        st.error(f"Connect failed: {e}")


tab_publish, tab_discover, tab_fetch, tab_repo, tab_logs = st.tabs([
    "Publish",
    "Discover",
    "Fetch",
    "Repo",
    "Logs",
])

with tab_publish:
    st.subheader("Publish a file")
    if not state.username:
        st.info("Connect first")
    else:
        up = st.file_uploader("Choose a file", type=None)
        alias = st.text_input("Alias name (file name visible to peers)")
        col_a, col_b = st.columns([1, 3])
        with col_a:
            do_pub = st.button("Publish")
        with col_b:
            st.caption("The file is saved to your local repo and announced to the registry.")
        if do_pub:
            if not up or not alias.strip():
                st.error("Select a file and enter alias")
            else:
                try:
                    op_publish(up.getvalue(), up.name, alias.strip())
                    st.success(f"Published as '{alias.strip()}'")
                except Exception as e:
                    st.error(f"Publish failed: {e}")

with tab_discover:
    st.subheader("Discover")
    if not state.username:
        st.info("Connect first")
    else:
        mode = st.radio("Search by", ["Username", "Filename"], horizontal=True)
        query = st.text_input("Query", placeholder="e.g. Alice or test1.txt")
        if st.button("Search"):
            if not query.strip():
                st.error("Enter a query")
            else:
                try:
                    if mode == "Username":
                        res = op_discover_by_user(query.strip())
                    else:
                        res = op_discover_by_file(query.strip())
                    st.code(res or "(no results)")
                except Exception as e:
                    st.error(f"Discover failed: {e}")

with tab_fetch:
    st.subheader("Fetch a file by name")
    if not state.username:
        st.info("Connect first")
    else:
        fname = st.text_input("Filename to fetch", placeholder="test1.txt")
        if st.button("Fetch"):
            if not fname.strip():
                st.error("Enter filename")
            else:
                try:
                    op_fetch_by_name(fname.strip())
                    st.success("Fetch attempted. Check repo/logs for details.")
                except Exception as e:
                    st.error(f"Fetch failed: {e}")

with tab_repo:
    st.subheader("Local Repo")
    if not state.repo_dir:
        st.info("Connect first")
    else:
        # Announce any manually added files so the server can discover them
        if st.button("Announce all files to server"):
            try:
                n = op_announce_all()
                st.success(f"Announced {n} file(s) to server")
            except Exception as e:
                st.error(f"Announce failed: {e}")
        files = sorted(os.listdir(state.repo_dir)) if os.path.isdir(state.repo_dir) else []
        if files:
            for f in files:
                fpath = os.path.join(state.repo_dir, f)
                size = os.path.getsize(fpath)
                cols = st.columns([3, 1, 1.2, 1])
                cols[0].write(f)
                cols[1].write(f"{size} B")
                orig_name = f  # we don't track original path; reuse alias for delete protocol
                if cols[2].button("Delete", key=f"del_{f}"):
                    try:
                        op_delete(orig_name, f)
                        st.rerun()
                    except Exception as e:
                        st.error(f"Delete failed: {e}")
                with open(fpath, "rb") as rf:
                    cols[3].download_button("Download", rf, file_name=f, key=f"dl_{f}")
        else:
            st.caption("(empty)")

with tab_logs:
    st.subheader("Event Log")
    for line in state.log_lines[-400:]:
        st.text(line)

