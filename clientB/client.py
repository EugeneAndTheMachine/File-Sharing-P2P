import socket
import threading
import os
import shutil

SERVER_HOST = 'localhost'
SERVER_PORT = 9000
LOCAL_REPO = None  # will be set to repo_<username>

repo_lock = threading.Lock()

# -------------------------- PEER MINI SERVER ---------------------------
def peer_file_server(username, peer_port, repo_path, log_callback=None):
    """Start peer file server. log_callback(msg) is called for logging (default: print)"""
    if log_callback is None:
        log_callback = print
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('0.0.0.0', peer_port))
    srv.listen()
    actual_port = srv.getsockname()[1]
    log_callback(f"[PEER SERVER] {username} serving files at port {actual_port}")
    while True:
        conn, addr = srv.accept()
        threading.Thread(target=handle_peer_request, args=(conn, addr, username, repo_path, log_callback), daemon=True).start()

def handle_peer_request(conn, addr, username, repo_path, log_callback=None):
    """Handle peer file request. log_callback(msg) is called for logging (default: print)"""
    if log_callback is None:
        log_callback = print
    try:
        header = conn.recv(4096).decode().strip()
        tokens = header.split()
        if len(tokens) != 2 or tokens[0] != 'send':
            conn.sendall(b'ERR Invalid request\n')
            conn.close()
            return
        fname = tokens[1]
        with repo_lock:
            matches = [os.path.join(repo_path, f) for f in os.listdir(repo_path) if os.path.basename(f) == fname]
        if matches:
            with open(matches[0], 'rb') as fh:
                while True:
                    chunk = fh.read(4096)
                    if not chunk:
                        break
                    conn.sendall(chunk)
            log_callback(f"[PEER SERVER] Sent file '{fname}' to {addr}")
        else:
            conn.sendall(b'ERR file not found\n')
        conn.close()
    except Exception as e:
        log_callback(f"[PEER SERVER] Error sending file: {e}")
        conn.close()

# ------------------- CORE CLIENT LOGIC (REUSABLE) ---------------------
def publish_file(server_sock, username, repo_path, local_path, alias_name, log_callback=None):
    """Publish a file. Returns (success: bool, message: str)"""
    if log_callback is None:
        log_callback = print
    try:
        if not os.path.exists(local_path):
            msg = f"[ERR] Local file '{local_path}' not found."
            log_callback(msg)
            return False, msg
        with repo_lock:
            repo_file_path = os.path.join(repo_path, alias_name)
            with open(local_path, 'rb') as infile, open(repo_file_path, 'wb') as outfile:
                outfile.write(infile.read())
            filesize = os.path.getsize(repo_file_path)
        log_callback(f"[INFO] '{local_path}' published as '{alias_name}' ({filesize} bytes) in {repo_path}.")
        msg = f"publish {username} {local_path} {alias_name} {filesize}\n"
        server_sock.sendall(msg.encode())
        resp = server_sock.recv(4096).decode().strip()
        log_callback(f'[SERVER] {resp}')
        return True, resp
    except Exception as e:
        msg = f"[ERR] Publish failed: {e}"
        log_callback(msg)
        return False, msg

def publish_file_from_bytes(server_sock, username, repo_path, file_bytes, local_name, alias_name, log_callback=None):
    """Publish a file from bytes (for Streamlit upload). Returns (success: bool, message: str)"""
    if log_callback is None:
        log_callback = print
    try:
        with repo_lock:
            repo_file_path = os.path.join(repo_path, alias_name)
            with open(repo_file_path, 'wb') as outfile:
                outfile.write(file_bytes)
            filesize = os.path.getsize(repo_file_path)
        log_callback(f"[INFO] Published '{local_name}' as '{alias_name}' ({filesize} bytes)")
        msg = f"publish {username} {local_name} {alias_name} {filesize}\n"
        server_sock.sendall(msg.encode())
        resp = server_sock.recv(4096).decode().strip()
        log_callback(f'[SERVER] {resp}')
        return True, resp
    except Exception as e:
        msg = f"[ERR] Publish failed: {e}"
        log_callback(msg)
        return False, msg

def delete_file(server_sock, username, repo_path, local_path, alias_name, log_callback=None):
    """Delete a file. Returns (success: bool, message: str)"""
    if log_callback is None:
        log_callback = print
    try:
        repo_file_path = os.path.join(repo_path, alias_name)
        with repo_lock:
            if os.path.exists(repo_file_path):
                filesize = os.path.getsize(repo_file_path)
                os.remove(repo_file_path)
                log_callback(f"[INFO] File '{alias_name}' deleted from {repo_path}.")
            else:
                log_callback(f"[ERR] File '{alias_name}' not found in repo.")
                filesize = 0
        msg = f"delete {username} {local_path} {alias_name} {filesize}\n"
        server_sock.sendall(msg.encode())
        resp = server_sock.recv(4096).decode().strip()
        log_callback(f'[SERVER] {resp}')
        return True, resp
    except Exception as e:
        msg = f"[ERR] Delete failed: {e}"
        log_callback(msg)
        return False, msg

def discover(server_sock, query, log_callback=None):
    """Discover by username or filename. Returns server response string"""
    if log_callback is None:
        log_callback = print
    try:
        msg = f"discover {query}\n"
        server_sock.sendall(msg.encode())
        data = server_sock.recv(4096).decode().strip()
        log_callback(f"[SERVER] {data}")
        return data
    except Exception as e:
        msg = f"[ERR] Discover failed: {e}"
        log_callback(msg)
        return ""

def fetch_from_peer(host, port, fname, username, repo_path, server_sock, log_callback=None):
    """Fetch file from peer. Returns (success: bool, message: str)"""
    if log_callback is None:
        log_callback = print
    try:
        cli = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        cli.connect((host, port))
        cli.sendall(f'send {fname}\n'.encode())
        repo_file_path = os.path.join(repo_path, fname)
        with open(repo_file_path, 'wb') as out:
            while True:
                chunk = cli.recv(4096)
                if not chunk or chunk.startswith(b'ERR'):
                    break
                out.write(chunk)
        cli.close()
        # Record fetched file with server so discover shows it
        if os.path.exists(repo_file_path):
            filesize = os.path.getsize(repo_file_path)
            try:
                msg = f"record {username} {repo_file_path} {fname} {filesize}\n"
                server_sock.sendall(msg.encode())
                resp = server_sock.recv(4096).decode().strip()
                log_callback(f"[SERVER] {resp}")
            except Exception as e:
                log_callback(f"[WARN] Could not record fetched file to server: {e}")
        log_callback(f"[FETCH] Fetched '{fname}' to {repo_path}.")
        return True, f"Fetched '{fname}' successfully"
    except Exception as e:
        msg = f"[ERR] Unable to fetch file: {e}"
        log_callback(msg)
        return False, msg

def fetch_file_by_name(server_sock, username, repo_path, fname, log_callback=None):
    """Fetch file by name (discovers and fetches from first available peer). Returns (success: bool, message: str)"""
    if log_callback is None:
        log_callback = print
    data = discover(server_sock, fname, log_callback)
    lines = data.split('\n') if data else []
    for line in lines:
        if line.startswith('Owner:'):
            try:
                fields = {k.split(': ')[0]: v for k,v in (kv.split(': ',1) for kv in line.split(', '))}
                owner = fields['Owner']
                if owner == username:
                    continue
                host, port_str = fields['Host'].rsplit(':',1)
                port = int(port_str)
                log_callback(f"[FETCH] Attempting from {owner} at {host}:{port}...")
                return fetch_from_peer(host, port, fname, username, repo_path, server_sock, log_callback)
            except Exception as e:
                log_callback(f"[FETCH] Parse error: {e}")
                return False, f"Parse error: {e}"
    msg = f"[INFO] No peer with file '{fname}' found."
    log_callback(msg)
    return False, msg

def server_command(server_sock, cmd, log_callback=None):
    """Send command to server and return response"""
    if log_callback is None:
        log_callback = print
    try:
        server_sock.sendall((cmd.rstrip("\n") + "\n").encode())
        data = server_sock.recv(4096).decode().strip()
        log_callback(f"[SERVER RESP] {data}")
        return data
    except Exception as e:
        msg = f"[ERR] Server command failed: {e}"
        log_callback(msg)
        return ""

def connect_to_server(username, repo_path, peer_port, log_callback=None):
    """Connect to central server and return server socket"""
    if log_callback is None:
        log_callback = print
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.connect((SERVER_HOST, SERVER_PORT))
    log_callback(f"Connected to server at {SERVER_HOST}:{SERVER_PORT}")
    server.sendall(f'register {username} {peer_port}\n'.encode())
    regresp = server.recv(4096).decode().strip()
    log_callback(f'[SERVER] {regresp}')
    return server

def disconnect_from_server(server_sock, repo_path, delete_repo=False, log_callback=None):
    """Disconnect from server. Returns success bool"""
    if log_callback is None:
        log_callback = print
    if server_sock is None:
        return False
    try:
        server_sock.sendall(b'exit\n')
        resp = server_sock.recv(4096).decode().strip()
        log_callback(f"[SERVER] {resp}")
        if resp == 'DELETE_REPO' and delete_repo:
            with repo_lock:
                if os.path.exists(repo_path):
                    shutil.rmtree(repo_path)
                    log_callback(f"[INFO] Local repo '{repo_path}' deleted.")
    except Exception as e:
        log_callback(f"[WARN] Error during exit handshake: {e}")
    try:
        server_sock.close()
    except:
        pass
    return True

# ------------------- CLIENT COMMAND SHELL (CLI) ---------------------
def user_shell(server_sock, peer_port, username):
    """CLI shell - kept for backward compatibility"""
    global LOCAL_REPO
    while True:
        try:
            cmd = input('CMD > ').strip()
            if not cmd:
                continue
            tokens = cmd.split()
            if tokens[0] == 'publish' and len(tokens)==3:
                lname, fname = tokens[1], tokens[2]
                publish_file(server_sock, username, LOCAL_REPO, lname, fname)
            elif tokens[0] == 'fetch' and len(tokens)==2:
                fname = tokens[1]
                fetch_file_by_name(server_sock, username, LOCAL_REPO, fname)
            elif tokens[0] == 'delete' and len(tokens)==3:
                lname, fname = tokens[1], tokens[2]
                delete_file(server_sock, username, LOCAL_REPO, lname, fname)
            elif tokens[0] == 'exit':
                disconnect_from_server(server_sock, LOCAL_REPO, delete_repo=True)
                print("[INFO] Exiting client shell.")
                break
            else:
                print('[ERR] Unknown or bad command.')
        except Exception as e:
            print(f"[ERR] Exception: {e}")

def main():
    """CLI entry point - kept for backward compatibility"""
    global LOCAL_REPO
    username = input('Enter your client name (e.g. Alice, Bob): ').strip()
    if not username:
        print('Username cannot be empty!')
        return
    LOCAL_REPO = f'repo_{username}'
    if not os.path.exists(LOCAL_REPO):
        os.mkdir(LOCAL_REPO)
    peer_srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    peer_srv.bind(('0.0.0.0', 0))
    peer_port = peer_srv.getsockname()[1]
    peer_srv.close()
    threading.Thread(target=peer_file_server, args=(username, peer_port, LOCAL_REPO), daemon=True).start()
    server = connect_to_server(username, LOCAL_REPO, peer_port)
    user_shell(server, peer_port, username)
    server.close()

if __name__=="__main__":
    main()
