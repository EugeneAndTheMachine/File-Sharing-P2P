import socket
import threading
import os
import shutil

SERVER_HOST = 'localhost'
SERVER_PORT = 9000
LOCAL_REPO = None  # will be set to repo_<username>

repo_lock = threading.Lock()

# -------------------------- PEER MINI SERVER ---------------------------
def peer_file_server(username, peer_port):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('0.0.0.0', peer_port))
    srv.listen()
    actual_port = srv.getsockname()[1]
    print(f"[PEER SERVER] {username} serving files at port {actual_port}")
    while True:
        conn, addr = srv.accept()
        threading.Thread(target=handle_peer_request, args=(conn, addr, username), daemon=True).start()

def handle_peer_request(conn, addr, username):
    try:
        header = conn.recv(4096).decode().strip()
        tokens = header.split()
        if len(tokens) != 2 or tokens[0] != 'send':
            conn.sendall(b'ERR Invalid request\n')
            conn.close()
            return
        fname = tokens[1]
        with repo_lock:
            matches = [os.path.join(LOCAL_REPO, f) for f in os.listdir(LOCAL_REPO) if os.path.basename(f) == fname]
        if matches:
            with open(matches[0], 'rb') as fh:
                while True:
                    chunk = fh.read(4096)
                    if not chunk:
                        break
                    conn.sendall(chunk)
            print(f"[PEER SERVER] Sent file '{fname}' to {addr}")
        else:
            conn.sendall(b'ERR file not found\n')
        conn.close()
    except Exception as e:
        print(f"[PEER SERVER] Error sending file: {e}")
        conn.close()

# ------------------- CLIENT COMMAND SHELL & LOGIC ---------------------
def user_shell(server_sock, peer_port, username):
    global LOCAL_REPO
    while True:
        try:
            cmd = input('CMD > ').strip()
            if not cmd:
                continue
            tokens = cmd.split()
            if tokens[0] == 'publish' and len(tokens)==3:
                lname, fname = tokens[1], tokens[2]
                with repo_lock:
                    repo_path = os.path.join(LOCAL_REPO, fname)
                    if os.path.exists(lname):
                        with open(lname, 'rb') as infile, open(repo_path, 'wb') as outfile:
                            outfile.write(infile.read())
                        filesize = os.path.getsize(repo_path)
                        print(f"[INFO] '{lname}' published as '{fname}' ({filesize} bytes) in {LOCAL_REPO}.")
                    else:
                        print(f"[ERR] Local file '{lname}' not found.")
                        continue
                msg = f"publish {username} {lname} {fname} {filesize}\n"
                server_sock.sendall(msg.encode())
                print('[SERVER]', server_sock.recv(4096).decode().strip())
            elif tokens[0] == 'fetch' and len(tokens)==2:
                fname = tokens[1]
                msg = f"discover {fname}\n"
                server_sock.sendall(msg.encode())
                data = server_sock.recv(4096).decode().strip()
                print("[SERVER]", data)
                lines = data.split('\n')
                found_peer = False
                for line in lines:
                    if line.startswith('Owner:'):
                        fields = {k.split(': ')[0]: v for k,v in (kv.split(': ',1) for kv in line.split(', '))}
                        owner = fields['Owner']
                        if owner == username:
                            continue
                        host, port = fields['Host'].rsplit(':',1)
                        port = int(port)
                        print(f"[FETCH] Attempting from {owner} at {host}:{port}...")
                        fetch_from_peer(host, port, fname, username, server_sock)
                        found_peer = True
                        break
                if not found_peer:
                    print(f"[INFO] No peer with file '{fname}' found.")
            elif tokens[0] == 'delete' and len(tokens)==3:
                lname, fname = tokens[1], tokens[2]
                repo_path = os.path.join(LOCAL_REPO, fname)
                with repo_lock:
                    if os.path.exists(repo_path):
                        filesize = os.path.getsize(repo_path)
                        os.remove(repo_path)
                        print(f"[INFO] File '{fname}' deleted from {LOCAL_REPO}.")
                    else:
                        print(f"[ERR] File '{fname}' not found in repo.")
                        filesize = 0
                msg = f"delete {username} {lname} {fname} {filesize}\n"
                server_sock.sendall(msg.encode())
                print('[SERVER]', server_sock.recv(4096).decode().strip())
            elif tokens[0] == 'exit':
                try:
                    server_sock.sendall(b'exit\n')
                    resp = server_sock.recv(4096).decode().strip()
                    print(f"[SERVER] {resp}")
                    if resp == 'DELETE_REPO':
                        with repo_lock:
                            if os.path.exists(LOCAL_REPO):
                                shutil.rmtree(LOCAL_REPO)
                                print(f"[INFO] Local repo '{LOCAL_REPO}' deleted.")
                except Exception as e:
                    print(f"[WARN] Error during exit handshake: {e}")
                print("[INFO] Exiting client shell.")
                break
            else:
                print('[ERR] Unknown or bad command.')
        except Exception as e:
            print(f"[ERR] Exception: {e}")

def fetch_from_peer(host, port, fname, username, server_sock):
    global LOCAL_REPO
    try:
        cli = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        cli.connect((host, port))
        cli.sendall(f'send {fname}\n'.encode())
        repo_path = os.path.join(LOCAL_REPO, fname)
        with open(repo_path, 'wb') as out:
            while True:
                chunk = cli.recv(4096)
                if not chunk or chunk.startswith(b'ERR'):
                    break
                out.write(chunk)
        cli.close()
        # Record fetched file with server so discover shows it
        if os.path.exists(repo_path):
            filesize = os.path.getsize(repo_path)
            try:
                msg = f"record {username} {repo_path} {fname} {filesize}\n"
                server_sock.sendall(msg.encode())
                resp = server_sock.recv(4096).decode().strip()
                print(f"[SERVER] {resp}")
            except Exception as e:
                print(f"[WARN] Could not record fetched file to server: {e}")
        print(f"[FETCH] Fetched '{fname}' to {LOCAL_REPO}.")
    except Exception as e:
        print(f"[ERR] Unable to fetch file: {e}")

def main():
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
    threading.Thread(target=peer_file_server, args=(username, peer_port), daemon=True).start()
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.connect((SERVER_HOST, SERVER_PORT))
    print(f"Connected to server at {SERVER_HOST}:{SERVER_PORT}")
    server.sendall(f'register {username} {peer_port}\n'.encode())
    regresp = server.recv(4096).decode().strip()
    print(f'[SERVER] {regresp}')
    user_shell(server, peer_port, username)
    server.close()

if __name__=="__main__":
    main()
