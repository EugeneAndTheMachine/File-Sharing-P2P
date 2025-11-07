import socket
import threading

HOST = 'localhost'
PORT = 9000

# {username: {'files': set((orig_path, display_name, size)), 'port':..., 'conn':..., 'address':...}}
registry = {}
lock = threading.Lock()

def handle_client(conn, addr):
    username = None
    peer_port = None
    try:
        # Expect register first
        data = conn.recv(1024)
        if not data:
            conn.close()
            return
        tokens = data.decode().strip().split()
        if tokens[0] == 'register' and len(tokens) == 3:
            username = tokens[1]
            peer_port = int(tokens[2])
            with lock:
                registry[username] = {'files': set(), 'port': peer_port, 'conn': conn, 'address': addr[0]}
            conn.sendall(f'WELCOME {username}\n'.encode())
        else:
            conn.sendall(b'ERR Must register first with: register username port\n')
            conn.close()
            return
        should_close = False
        while True:
            data = conn.recv(1024)
            if not data:
                break
            command = data.decode().strip()
            tokens = command.split()
            response = ""
            if not tokens:
                continue
            cmd = tokens[0].lower()
            # publish: username lname fname size
            if cmd == 'publish' and len(tokens) == 5:
                cu, lname, fname, size = tokens[1:5]
                try:
                    size = int(size)
                except ValueError:
                    response = "ERR Invalid file size"
                else:
                    with lock:
                        if cu not in registry:
                            response = f"ERR no such registered user: {cu}"
                        else:
                            # Remove any file with same fname/size from this user, replace
                            registry[cu]['files'] = {t for t in registry[cu]['files'] if (t[1]!=fname or t[2]!=size)}
                            registry[cu]['files'].add((lname, fname, size))
                            response = f"File '{fname}', {size} bytes registered for {cu}"
            # record: username lname fname size (alias for publish; used to record fetched files too)
            elif cmd == 'record' and len(tokens) == 5:
                cu, lname, fname, size = tokens[1:5]
                try:
                    size = int(size)
                except ValueError:
                    response = "ERR Invalid file size"
                else:
                    with lock:
                        if cu not in registry:
                            response = f"ERR no such registered user: {cu}"
                        else:
                            registry[cu]['files'] = {t for t in registry[cu]['files'] if (t[1]!=fname or t[2]!=size)}
                            registry[cu]['files'].add((lname, fname, size))
                            response = f"File '{fname}', {size} bytes recorded for {cu}"
            # delete: username lname fname size
            elif cmd == 'delete' and len(tokens) == 5:
                cu, lname, fname, size = tokens[1:5]
                try:
                    size = int(size)
                except ValueError:
                    response = "ERR Invalid file size"
                else:
                    found = False
                    with lock:
                        if cu in registry:
                            before = len(registry[cu]['files'])
                            registry[cu]['files'] = {t for t in registry[cu]['files'] if not (t[0]==lname and t[1]==fname and t[2]==size)}
                            found = len(registry[cu]['files']) < before
                        response = f"File '{fname}' removed for {cu}" if found else f"File '{fname}' not found for {cu}"
            # discover <username> or <fname>
            elif cmd == 'discover' and len(tokens) == 2:
                q = tokens[1]
                with lock:
                    if q in registry:
                        filelist = registry[q]['files']
                        if filelist:
                            response = '\n'.join([f"FileName: {t[1]}, Size: {t[2]} bytes, OriginalPath: {t[0]}" for t in filelist])
                        else:
                            response = f"No files published by {q}"
                    else:
                        # filename search mode
                        owners = [(un, info, t) for un, info in registry.items() for t in info['files'] if t[1]==q]
                        if owners:
                            response = '\n'.join([
                                f"Owner: {un}, Host: {info['address']}:{info['port']}, FileName: {t[1]}, Size: {t[2]} bytes, OriginalPath: {t[0]}"
                                for un, info, t in owners
                            ])
                        else:
                            response = f"No client has file '{q}'"
            elif cmd == 'ping' and len(tokens) == 2:
                pname = tokens[1]
                with lock:
                    exists = pname in registry
                response = f"{pname} is {'ALIVE' if exists else 'OFFLINE'}"
            # list: get all online users
            elif cmd == 'list':
                with lock:
                    users = list(registry.keys())
                    if users:
                        user_info = []
                        for un in users:
                            info = registry[un]
                            user_info.append(f"User: {un}, Host: {info['address']}:{info['port']}, Files: {len(info['files'])}")
                        response = '\n'.join(user_info) if user_info else "No users online"
                    else:
                        response = "No users online"
            # exit: client requests to disconnect and delete its repo locally
            elif cmd == 'exit':
                response = 'DELETE_REPO'
                should_close = True
            else:
                response = f"ERR Invalid command or wrong args: {command}"
            conn.sendall((response+'\n').encode())
            if should_close:
                break
    except Exception as e:
        print(f'[SERVER ERR] {e}')
    finally:
        if username:
            with lock:
                registry.pop(username, None)
            print(f"[SERVER] {username} disconnected.")
        conn.close()

def server_shell():
    print('[SERVER] Command shell active. Type help for commands.')
    while True:
        try:
            cmd = input('SERVER CMD > ').strip()
        except EOFError:
            print('[SERVER] Admin shell disabled (no stdin).')
            break
        except Exception as e:
            print(f'[SERVER SHELL ERR] {e}')
            continue
        tokens = cmd.split()
        response = ''
        if not tokens:
            continue
        if tokens[0] == 'ping' and len(tokens)==2:
            pname = tokens[1]
            with lock:
                response = f"{pname} is {'ALIVE' if pname in registry else 'OFFLINE'}"
        elif tokens[0] == 'list':
            with lock:
                users = list(registry.keys())
            response = ', '.join(users) if users else '(none)'
        elif tokens[0] == 'discover' and len(tokens)==2:
            q = tokens[1]
            with lock:
                if q in registry:
                    info = registry[q]
                    filelist = info['files']
                    if filelist:
                        header = f"User: {q}, Host: {info['address']}:{info['port']}"
                        details = '\n'.join([f"FileName: {t[1]}, Size: {t[2]} bytes, OriginalPath: {t[0]}" for t in filelist])
                        response = header + '\n' + details
                    else:
                        response = f"No files in repo for {q}"
                else:
                    owners = [(un, info, t) for un, info in registry.items() for t in info['files'] if t[1]==q]
                    if owners:
                        response = '\n'.join([
                            f"Owner: {un}, Host: {info['address']}:{info['port']}, FileName: {t[1]}, Size: {t[2]} bytes, OriginalPath: {t[0]}" for un, info, t in owners])
                    else:
                        response = f"No client has file '{q}'"
        elif tokens[0] == 'help':
            response = 'Commands: ping <username>, list, discover <username|fname>, help, exit'
        elif tokens[0] == 'exit':
            print("[SERVER] Shutting down shell.")
            break
        else:
            response = 'Unknown command. Type help.'
        print(response)

def start_server():
    threading.Thread(target=server_shell, daemon=True).start()
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen()
    print(f"[SERVER] Registry Server running at {HOST}:{PORT}")
    try:
        while True:
            client, addr = server.accept()
            threading.Thread(target=handle_client,args=(client, addr),daemon=True).start()
    except KeyboardInterrupt:
        print("\n[SERVER] Shutting down due to KeyboardInterrupt.")
    finally:
        server.close()

if __name__=="__main__":
    start_server()
