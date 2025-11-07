import socket
import streamlit as st
from typing import List, Dict, Optional

SERVER_HOST = 'localhost'
SERVER_PORT = 9000


# ---------------------------- SERVER QUERY HELPERS ----------------------------
def query_server(cmd: str) -> str:
    """Send command to server and return response. Registers as admin first."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(3)
        sock.connect((SERVER_HOST, SERVER_PORT))
        
        sock.sendall(b'register admin_dashboard 0\n')
        welcome = sock.recv(1024).decode().strip()
        
        # Now send the actual command
        sock.sendall((cmd + '\n').encode())
        data = sock.recv(4096).decode().strip()
        
        sock.close()
        return data
    except Exception as e:
        return f"ERR: {e}"


def ping_user(username: str) -> str:
    """Ping a user to check if online"""
    return query_server(f"ping {username}")


def discover_query(query: str) -> str:
    """Discover by username or filename"""
    return query_server(f"discover {query}")


def list_all_users() -> str:
    """Get list of all online users"""
    return query_server("list")


def parse_discover_result(raw: str) -> List[Dict[str, str]]:
    """Parse discover result into structured data"""
    items = []
    if not raw or raw.startswith("ERR") or raw.startswith("No"):
        return items
    
    for line in raw.split('\n'):
        line = line.strip()
        if not line:
            continue
        
        item = {}
        for part in line.split(', '):
            if ': ' in part:
                k, v = part.split(': ', 1)
                item[k] = v
        
        if item:
            items.append(item)
    
    return items


# ------------------------------- UI -----------------------------------
st.set_page_config(page_title="P2P Server Dashboard", page_icon="🖥️", layout="wide")
st.title("🖥️ P2P Server Dashboard")
st.caption(f"Server: {SERVER_HOST}:{SERVER_PORT}")

# Check server connection
if st.button("🔌 Check Server Connection"):
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(1)
        result = sock.connect_ex((SERVER_HOST, SERVER_PORT))
        sock.close()
        if result == 0:
            st.success("✅ Server is running")
        else:
            st.error("❌ Server is not reachable")
    except Exception as e:
        st.error(f"❌ Connection error: {e}")

st.markdown("---")

# Tabs
tab_list, tab_ping, tab_discover = st.tabs(["👥 List Users", "📡 Ping User", "🔍 Discover"])

# Tab 1: List Users
with tab_list:
    st.subheader("Online Users")
    
    if st.button("🔄 Refresh List", type="primary"):
        result = list_all_users()
        if result.startswith("ERR"):
            st.error(f"❌ {result}")
        elif "No users" in result:
            st.warning("⚠️ No users currently online")
        else:
            st.success("✅ Online Users:")
            st.markdown("---")
            for line in result.split('\n'):
                if line.startswith("User:"):
                    parts = line.split(", ")
                    user_info = {}
                    for part in parts:
                        if ': ' in part:
                            k, v = part.split(': ', 1)
                            user_info[k] = v
                    if user_info:
                        username = user_info.get("User", "Unknown")
                        host = user_info.get("Host", "Unknown")
                        files_count = user_info.get("Files", "0")
                        st.write(f"👤 **{username}** | 🌐 {host} | 📦 {files_count} file(s)")
    
    st.markdown("---")
    st.markdown("### Check Specific User")
    col1, col2 = st.columns([3, 1])
    with col1:
        username_to_check = st.text_input("Enter username to check", placeholder="e.g. Alice", key="check_user")
    with col2:
        if st.button("Check", key="check_btn"):
            if username_to_check.strip():
                result = ping_user(username_to_check.strip())
                if "ALIVE" in result:
                    st.success(f"✅ {result}")
                elif "OFFLINE" in result:
                    st.warning(f"⚠️ {result}")
                else:
                    st.error(f"❌ {result}")
            else:
                st.error("Please enter a username")

# Tab 2: Ping User
with tab_ping:
    st.subheader("Ping User")
    st.info("Check if a user is currently online and connected to the server.")
    
    ping_username = st.text_input("Username", placeholder="e.g. Alice", key="ping_input")
    if st.button("Ping", type="primary", key="ping_btn"):
        if ping_username.strip():
            result = ping_user(ping_username.strip())
            if "ALIVE" in result:
                st.success(f"✅ {result}")
                st.balloons()
            elif "OFFLINE" in result:
                st.warning(f"⚠️ {result}")
            else:
                st.error(f"❌ {result}")
        else:
            st.error("Please enter a username")

# Tab 3: Discover
with tab_discover:
    st.subheader("Discover")
    st.info("Search for files by username or filename.")
    
    mode = st.radio("Search by", ["Username", "Filename"], horizontal=True, key="discover_mode")
    query = st.text_input("Query", placeholder="e.g. Alice or test1.txt", key="discover_query")
    
    if st.button("Search", type="primary", key="discover_btn"):
        if not query.strip():
            st.error("Please enter a query")
        else:
            result = discover_query(query.strip())
            
            if result.startswith("ERR"):
                st.error(f"❌ {result}")
            elif "No" in result and ("files" in result or "client" in result):
                st.warning(f"⚠️ {result}")
            else:
                st.success("✅ Results found:")
                st.markdown("---")
                
                # Parse and display results
                parsed = parse_discover_result(result)
                if parsed:
                    for i, item in enumerate(parsed):
                        with st.expander(f"📄 {item.get('FileName', 'Unknown')}", expanded=True):
                            if item.get("Owner"):
                                st.write(f"👤 **Owner:** {item['Owner']}")
                            if item.get("Host"):
                                st.write(f"🌐 **Host:** {item['Host']}")
                            if item.get("Size"):
                                st.write(f"📦 **Size:** {item['Size']}")
                            if item.get("OriginalPath"):
                                st.write(f"📁 **Path:** {item['OriginalPath']}")
                else:
                    # Show raw result if parsing fails
                    st.code(result)


