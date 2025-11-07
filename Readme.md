# File Sharing P2P Application

Ứng dụng chia sẻ file peer-to-peer với central registry server.

## Cài đặt

1. Cài đặt các dependencies:
```bash
pip install -r requirements.txt
```

## Chạy ứng dụng

### 1. Khởi động Central Server

Mở terminal 1 và chạy:
```bash
python Server/server.py
```

Server sẽ chạy tại `localhost:9000`. Bạn sẽ thấy:
```
[SERVER] Registry Server running at localhost:9000
[SERVER] Command shell active. Type help for commands.
```

**Lưu ý:** Server có shell command để quản lý. Bạn có thể dùng các lệnh:
- `list` - Liệt kê tất cả users đang online
- `ping <username>` - Kiểm tra user có online không
- `discover <username|filename>` - Tìm file theo username hoặc tên file
- `help` - Xem danh sách lệnh
- `exit` - Thoát server shell (nhưng server vẫn chạy)

### 2. Chạy Client (CLI - Command Line Interface)

Mở terminal 2 và chạy:
```bash
python Client/client.py
```

Nhập username của bạn (ví dụ: Alice, Bob).

Sau khi kết nối, bạn có thể dùng các lệnh:
- `publish <local_path> <alias_name>` - Publish file lên server
- `fetch <filename>` - Tải file từ peer khác
- `delete <local_path> <alias_name>` - Xóa file
- `exit` - Thoát và xóa local repo

**Ví dụ:**
```
CMD > publish /path/to/file.txt myfile.txt
CMD > fetch myfile.txt
CMD > exit
```

### 3. Chạy Client (Streamlit Web Interface)

Mở terminal 3 và chạy:
```bash
streamlit run App/appClient.py
```

Trình duyệt sẽ tự động mở. Nếu không, truy cập: `http://localhost:8501`

**Tính năng:**
- **Publish**: Upload và publish file
- **Discover & Fetch**: Tìm và tải file từ peers
- **Repo**: Xem và quản lý files trong local repository
- **Logs**: Xem event logs

### 4. Chạy Server Dashboard (Streamlit)

Mở terminal 4 và chạy:
```bash
streamlit run App/appServer.py
```

Trình duyệt sẽ tự động mở. Nếu không, truy cập: `http://localhost:8502`

**Tính năng:**
- Xem danh sách users đang online
- Ping user để kiểm tra trạng thái
- Discover files theo username hoặc filename

## Cấu trúc Project

```
File-Sharing-P2P/
├── Server/
│   └── server.py          # Central registry server
├── Client/
│   └── client.py          # Client core logic (CLI)
├── App/
│   ├── appServer.py       # Server dashboard (Streamlit)
│   └── appClient.py       # Client web interface (Streamlit)
├── requirements.txt       # Python dependencies
└── Readme.md             # File này
```

## Quy trình hoạt động

1. **Server** chạy và lắng nghe kết nối từ clients tại port 9000
2. **Client** kết nối đến server và đăng ký với username và peer port
3. Client có thể:
   - **Publish** file: Copy file vào local repo và đăng ký với server
   - **Discover** file: Tìm file theo username hoặc tên file
   - **Fetch** file: Tải file từ peer khác qua P2P connection
   - **Delete** file: Xóa file khỏi repo và server


