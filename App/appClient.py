import os
import socket
import threading
import time
import sys
from pathlib import Path
from typing import Optional, List
import pandas as pd

import streamlit as st
from streamlit_option_menu import option_menu


BASE_DIR = Path(__file__).resolve().parent.parent
CLIENT_SRC = BASE_DIR / "Client"
if str(CLIENT_SRC) not in sys.path:
    sys.path.insert(0, str(CLIENT_SRC))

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


# -------------------------------- STATE --------------------------------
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

if "discover_results" not in st.session_state:
    st.session_state.discover_results = []

state: ConnectionState = st.session_state.conn


# --------------------------- PARSE DISCOVER ----------------------------
def parse_discover_lines(raw: str) -> List[dict]:
    items: List[dict] = []
    for line in (raw or "").splitlines():
        line = line.strip()
        if not line:
            continue
        fields = {}
        for kv in line.split(", "):
            if ": " in kv:
                k, v = kv.split(": ", 1)
                fields[k] = v
        if "FileName" in fields:
            items.append(fields)
    return items


# ---------------------------- CONNECTION -------------------------------
def ensure_connected(username: str) -> None:
    if state.server_sock is not None:
        return

    repo_dir = Path(__file__).resolve().parent / f"repo_{username}"
    repo_dir.mkdir(exist_ok=True)

    temp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    temp_sock.bind(("0.0.0.0", 0))
    peer_port = temp_sock.getsockname()[1]
    temp_sock.close()

    peer_thread = threading.Thread(
        target=peer_file_server,
        args=(username, peer_port, str(repo_dir), state.log),
        daemon=True,
    )
    peer_thread.start()

    server_sock = connect_to_server(username, str(repo_dir), peer_port, state.log)

    state.username = username
    state.repo_dir = str(repo_dir)
    state.peer_port = peer_port
    state.peer_thread = peer_thread
    state.server_sock = server_sock


def disconnect() -> None:
    if state.server_sock is None:
        return
    disconnect_from_server(state.server_sock, state.repo_dir, delete_repo=True, log_callback=state.log)
    state.server_sock = None
    state.username = None
    state.peer_port = None


# ------------------------------- OPS -----------------------------------
def op_publish(local_bytes: bytes, local_name: str, alias_name: str) -> None:
    publish_file_from_bytes(
        state.server_sock, state.username, state.repo_dir,
        local_bytes, local_name, alias_name, log_callback=state.log)


def op_delete(original_name: str, alias_name: str) -> None:
    delete_file(
        state.server_sock, state.username, state.repo_dir,
        original_name, alias_name, log_callback=state.log)


def op_announce_all() -> int:
    repo_path = Path(state.repo_dir)
    if not repo_path.is_dir():
        return 0
    count = 0
    for f in repo_path.iterdir():
        if f.is_file():
            size = f.stat().st_size
            server_command(state.server_sock, f"record {state.username} {f} {f.name} {size}", log_callback=state.log)
            count += 1
    return count


def op_discover_by_user(user: str) -> str:
    return discover(state.server_sock, user, log_callback=state.log)


def op_discover_by_file(fname: str) -> str:
    return discover(state.server_sock, fname, log_callback=state.log)


def op_fetch_by_name(fname: str) -> None:
    fetch_file_by_name(
        state.server_sock, state.username, state.repo_dir,
        fname, log_callback=state.log)


# ------------------------------- UI -----------------------------------
st.set_page_config(page_title="P2P Sharing Visualizer", page_icon="📡", layout="wide")
st.title("📡 P2P Sharing Visualizer")

with st.sidebar:
    if state.username:
        st.success(f"Connected as {state.username}")
        st.caption(f"🔌 Peer port: {state.peer_port}")
        st.caption(f"📦 Repo: {state.repo_dir}")
        st.markdown("---")

        menu = option_menu(
            "",
            ["Publish", "Discover & Fetch", "Repo", "Logs"],
            icons=["cloud-upload", "search", "folder", "file-text"],
            orientation="vertical",
        )

        if st.button("Disconnect"):
            disconnect()
            st.rerun()
    else:
        username = st.text_input("Username", placeholder="Input your username")
        if st.button("Connect"):
            if username.strip():
                ensure_connected(username.strip()); st.rerun()
            else:
                st.error("Username cannot be empty")


# ------------------------------- PAGES ---------------------------------
if state.username:

    if menu == "Publish":
        st.subheader("Publish a file")
        file = st.file_uploader("Choose a file")
        alias = st.text_input("Alias")
        if st.button("Publish"):
            if file and alias.strip():
                op_publish(file.getvalue(), file.name, alias.strip())
                st.success(f"✅ Published as {alias.strip()}")

    elif menu == "Discover & Fetch":
        tab_search, tab_fetch = st.tabs(["🔍 Discover", "📥 Fetch"])

        with tab_search:
            st.subheader("Search")
            mode = st.radio("Search by", ["Username", "Filename"], horizontal=True)
            query = st.text_input("Query")

            if st.button("Search"):
                raw = op_discover_by_user(query) if mode == "Username" else op_discover_by_file(query)
                results = parse_discover_lines(raw)
                st.session_state.discover_results = results
                st.code(raw or "(no results)")

        with tab_fetch:
            st.subheader("Fetch Results")
            results = st.session_state.discover_results

            if not results:
                st.warning("No discovered files yet.")
            else:
                for i, item in enumerate(results):
                    fname = item.get("FileName", "")
                    owner = item.get("Owner", "")
                    size = item.get("Size", "")
                    col1, col2 = st.columns([5,1])
                    col1.write(f"📄 **{fname}** — 👤 {owner} — 📦 {size} bytes")
                    if col2.button("Fetch", key=f"fetch_{i}"):
                        op_fetch_by_name(fname)
                        st.success(f"✅ Fetched `{fname}` — check Repo tab.")

    elif menu == "Repo":
        st.subheader("Local Repo")
        if st.button("Announce all files to server"):
            n = op_announce_all()
            st.success(f"Announced {n} file(s)")

        files = sorted(os.listdir(state.repo_dir))
        if not files:
            st.warning("Repo is empty.")
        else:
            for f in files:
                fpath = os.path.join(state.repo_dir, f)
                col1, col2, col3 = st.columns([5,2,2])
                col1.write(f"📄 {f}")
                if col2.button("Delete", key=f"del_{f}"):
                    op_delete(f, f); st.rerun()
                with open(fpath, "rb") as rf:
                    col3.download_button("Download", rf, file_name=f, key=f"dl_{f}")

    elif menu == "Logs":
        st.subheader("Event Log")
        for line in state.log_lines[-400:]:
            st.text(line)
