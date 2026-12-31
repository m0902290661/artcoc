import os
import random
import secrets
import sqlite3
import string
import threading
import webbrowser
from datetime import datetime
from flask import Flask, request, jsonify
from flask_cors import CORS

app = Flask(__name__)

# 不限制網域，允許所有來源呼叫 API
CORS(app, resources={r"/api.*": {"origins": "*"}})

PORT = 8005
REQUIRED_STAMPS = 10
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stamps.db")

# 管理員帳號密碼（寫死於後端）
ADMIN_USERNAME = "hsu"
ADMIN_PASSWORD = "hsuyuanwei"

# 儲存已登入的管理員 token（重啟伺服器後需重新登入）
ACTIVE_ADMIN_TOKENS = set()

# 啟動時是否自動開啟瀏覽器
AUTO_OPEN_BROWSER = False
FRONTEND_URL = "http://127.0.0.1:5500/index.html"

# 需要管理員登入的 action 清單
ADMIN_ACTIONS = {
    "cancelCard",
    "listAllData",
    "updateCardStatus",
    "deleteCard",
    "adminAddStamp",
    "deleteStamp",
}


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS cards (
            card_id TEXT PRIMARY KEY,
            ip_address TEXT NOT NULL,
            device_type TEXT NOT NULL,
            user_agent TEXT,
            status TEXT DEFAULT '有效',
            created_at TEXT NOT NULL
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS stamps (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            card_id TEXT NOT NULL,
            club TEXT NOT NULL,
            ip_address TEXT NOT NULL,
            device_type TEXT NOT NULL,
            status TEXT DEFAULT '有效',
            created_at TEXT NOT NULL,
            UNIQUE(card_id, club)
        )
    """)
    conn.commit()
    conn.close()


def generate_card_id() -> str:
    chars = string.ascii_uppercase + string.digits
    return "CARD-" + "".join(random.choices(chars, k=7))


def get_client_ip() -> str:
    if request.headers.get("CF-Connecting-IP"):
        return request.headers.get("CF-Connecting-IP")
    if request.headers.get("X-Forwarded-For"):
        return request.headers.get("X-Forwarded-For").split(",")[0].strip()
    return request.remote_addr or "Unknown"


def parse_device_type(user_agent: str) -> str:
    ua = user_agent.lower()

    if any(k in ua for k in ["ipad", "tablet", "playbook", "silk"]):
        device = "Tablet"
    elif "android" in ua and "mobile" not in ua:
        device = "Tablet"
    elif any(k in ua for k in ["mobile", "iphone", "android", "ipod", "blackberry", "windows phone"]):
        device = "Mobile"
    else:
        device = "Desktop"

    if "ipad" in ua:
        os_name = "iPadOS"
    elif any(k in ua for k in ["iphone", "ipod"]):
        os_name = "iOS"
    elif "android" in ua:
        os_name = "Android"
    elif "windows phone" in ua:
        os_name = "Windows Phone"
    elif "windows nt" in ua or "win64" in ua or "win32" in ua:
        os_name = "Windows"
    elif "cros" in ua:
        os_name = "ChromeOS"
    elif any(k in ua for k in ["mac os x", "macintosh"]):
        os_name = "macOS"
    elif "linux" in ua:
        os_name = "Linux"
    else:
        os_name = "Unknown OS"

    return f"{device} ({os_name})"


def is_admin_authenticated(data: dict) -> bool:
    token = request.headers.get("X-Admin-Token") or str(data.get("adminToken", "")).strip()
    return bool(token) and token in ACTIVE_ADMIN_TOKENS


@app.route("/api", methods=["POST"])
def api_entry():
    data = request.get_json(silent=True) or {}
    action = data.get("action", "")

    # 管理員登入驗證
    if action == "adminLogin":
        username = str(data.get("username", "")).strip()
        password = str(data.get("password", "")).strip()
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            token = secrets.token_hex(16)
            ACTIVE_ADMIN_TOKENS.add(token)
            return jsonify({"status": "success", "token": token, "message": "登入成功"})
        return jsonify({"status": "error", "message": "帳號或密碼錯誤"}), 401

    # 管理員登出
    if action == "adminLogout":
        token = request.headers.get("X-Admin-Token") or str(data.get("adminToken", "")).strip()
        ACTIVE_ADMIN_TOKENS.discard(token)
        return jsonify({"status": "success", "message": "已登出"})

    # 需要管理員權限的操作
    if action in ADMIN_ACTIONS and not is_admin_authenticated(data):
        return jsonify({"status": "error", "message": "尚未登入或登入已過期，請重新登入"}), 401

    ip_address = get_client_ip()
    user_agent = request.headers.get("User-Agent", "")
    device_type = parse_device_type(user_agent)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = get_db()
    cursor = conn.cursor()

    try:
        # 0. 透過卡號，或以 (IP + 裝置類型與OS) 比對或建立使用者卡片
        if action == "getOrCreateUser":
            req_card_id = str(data.get("cardId", "")).strip()
            row = None
            if req_card_id:
                row = cursor.execute(
                    "SELECT card_id, ip_address, device_type, status FROM cards WHERE card_id = ?",
                    (req_card_id,)
                ).fetchone()

            if not row:
                row = cursor.execute(
                    "SELECT card_id, ip_address, device_type, status FROM cards WHERE ip_address = ? AND device_type = ? ORDER BY created_at DESC LIMIT 1",
                    (ip_address, device_type)
                ).fetchone()

            if row:
                return jsonify({
                    "status": "success",
                    "cardId": row["card_id"],
                    "ipAddress": row["ip_address"],
                    "deviceType": row["device_type"],
                    "cardStatus": row["status"]
                })

            new_card_id = generate_card_id()
            cursor.execute(
                "INSERT INTO cards (card_id, ip_address, device_type, user_agent, status, created_at) VALUES (?, ?, ?, ?, '有效', ?)",
                (new_card_id, ip_address, device_type, user_agent, now)
            )
            conn.commit()
            return jsonify({
                "status": "success",
                "cardId": new_card_id,
                "ipAddress": ip_address,
                "deviceType": device_type,
                "cardStatus": "有效"
            })

        # 1. 寫入集章
        if action == "addStamp":
            card_id = str(data.get("cardId", "")).strip()
            club = str(data.get("club", "")).strip()
            if not club:
                return jsonify({"status": "error", "message": "缺少關卡名稱！"})

            card_row = None
            if card_id:
                card_row = cursor.execute(
                    "SELECT card_id, status FROM cards WHERE card_id = ?", (card_id,)
                ).fetchone()

            if not card_row:
                card_row = cursor.execute(
                    "SELECT card_id, status FROM cards WHERE ip_address = ? AND device_type = ? ORDER BY created_at DESC LIMIT 1",
                    (ip_address, device_type)
                ).fetchone()

            if not card_row:
                card_id = card_id or generate_card_id()
                cursor.execute(
                    "INSERT INTO cards (card_id, ip_address, device_type, user_agent, status, created_at) VALUES (?, ?, ?, ?, '有效', ?)",
                    (card_id, ip_address, device_type, user_agent, now)
                )
            else:
                card_id = card_row["card_id"]
                if card_row["status"] == "已註銷":
                    return jsonify({"status": "error", "message": "此集章卡已被註銷！"})

            cursor.execute(
                "INSERT OR IGNORE INTO stamps (card_id, club, ip_address, device_type, status, created_at) VALUES (?, ?, ?, ?, '有效', ?)",
                (card_id, club, ip_address, device_type, now)
            )
            conn.commit()
            return jsonify({"status": "success", "message": "集章成功！", "cardId": card_id})

        # 2. 查詢單卡集章進度
        if action == "getStamps":
            card_id = str(data.get("cardId", "")).strip()
            card_row = cursor.execute(
                "SELECT status, ip_address, device_type FROM cards WHERE card_id = ?", (card_id,)
            ).fetchone()
            is_canceled = bool(card_row and card_row["status"] == "已註銷")

            stamp_rows = cursor.execute(
                "SELECT club FROM stamps WHERE card_id = ? ORDER BY id ASC", (card_id,)
            ).fetchall()
            clubs = [r["club"] for r in stamp_rows]

            return jsonify({
                "status": "success",
                "clubs": clubs,
                "isCanceled": is_canceled,
                "requiredStamps": REQUIRED_STAMPS,
                "ipAddress": card_row["ip_address"] if card_row else ip_address,
                "deviceType": card_row["device_type"] if card_row else device_type
            })

        # 3. 後台核對與註銷
        if action == "cancelCard":
            card_id = str(data.get("cardId", "")).strip()
            card_row = cursor.execute(
                "SELECT card_id, status FROM cards WHERE card_id = ?", (card_id,)
            ).fetchone()

            if not card_row:
                return jsonify({"status": "error", "message": "查無此集章卡代碼！"})
            if card_row["status"] == "已註銷":
                return jsonify({"status": "error", "message": "此卡號已重複兌換！"})

            count_row = cursor.execute(
                "SELECT COUNT(DISTINCT club) AS cnt FROM stamps WHERE card_id = ?", (card_id,)
            ).fetchone()
            stamp_count = count_row["cnt"]

            if stamp_count < REQUIRED_STAMPS:
                return jsonify({
                    "status": "error",
                    "message": f"未達標！目前已集 {stamp_count}/{REQUIRED_STAMPS} 個。"
                })

            cursor.execute("UPDATE cards SET status = '已註銷' WHERE card_id = ?", (card_id,))
            cursor.execute("UPDATE stamps SET status = '已註銷' WHERE card_id = ?", (card_id,))
            conn.commit()
            return jsonify({"status": "success", "message": "核對成功！集章卡已註銷。"})

        # 4. 管理員：讀取所有卡片與集章紀錄
        if action == "listAllData":
            cards_rows = cursor.execute(
                "SELECT card_id, ip_address, device_type, status, created_at FROM cards ORDER BY created_at DESC"
            ).fetchall()
            stamps_rows = cursor.execute(
                "SELECT id, card_id, club, ip_address, device_type, status, created_at FROM stamps ORDER BY id DESC"
            ).fetchall()
            return jsonify({
                "status": "success",
                "requiredStamps": REQUIRED_STAMPS,
                "cards": [dict(r) for r in cards_rows],
                "stamps": [dict(r) for r in stamps_rows]
            })

        # 5. 管理員：更新卡片狀態（有效 / 已註銷）
        if action == "updateCardStatus":
            card_id = str(data.get("cardId", "")).strip()
            new_status = str(data.get("status", "")).strip()
            if new_status not in ("有效", "已註銷"):
                return jsonify({"status": "error", "message": "狀態僅限「有效」或「已註銷」"})

            cursor.execute("UPDATE cards SET status = ? WHERE card_id = ?", (new_status, card_id))
            cursor.execute("UPDATE stamps SET status = ? WHERE card_id = ?", (new_status, card_id))
            conn.commit()
            return jsonify({"status": "success", "message": f"已將 {card_id} 更新為「{new_status}」"})

        # 6. 管理員：刪除整張卡片及其所有集章紀錄
        if action == "deleteCard":
            card_id = str(data.get("cardId", "")).strip()
            cursor.execute("DELETE FROM stamps WHERE card_id = ?", (card_id,))
            cursor.execute("DELETE FROM cards WHERE card_id = ?", (card_id,))
            conn.commit()
            return jsonify({"status": "success", "message": f"已刪除卡片 {card_id} 及其集章紀錄"})

        # 7. 管理員：手動補登集章
        if action == "adminAddStamp":
            card_id = str(data.get("cardId", "")).strip()
            club = str(data.get("club", "")).strip()
            if not card_id or not club:
                return jsonify({"status": "error", "message": "請輸入卡號並選擇關卡"})

            card_row = cursor.execute(
                "SELECT card_id, status FROM cards WHERE card_id = ?", (card_id,)
            ).fetchone()
            if not card_row:
                return jsonify({"status": "error", "message": f"查無卡號：{card_id}"})

            cursor.execute(
                "INSERT OR IGNORE INTO stamps (card_id, club, ip_address, device_type, status, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (card_id, club, "admin", "Admin", card_row["status"], now)
            )
            conn.commit()
            return jsonify({"status": "success", "message": f"已為 {card_id} 補登【{club}】"})

        # 8. 管理員：刪除單筆集章紀錄
        if action == "deleteStamp":
            stamp_id = data.get("stampId")
            cursor.execute("DELETE FROM stamps WHERE id = ?", (stamp_id,))
            conn.commit()
            return jsonify({"status": "success", "message": "已刪除該筆集章紀錄"})

        return jsonify({"status": "error", "message": "未知的 action 指令"})

    except Exception:
        return jsonify({"status": "error", "message": "伺服器處理失敗"}), 500
    finally:
        conn.close()


def open_browser():
    webbrowser.open_new(FRONTEND_URL)


if __name__ == "__main__":
    init_db()
    if AUTO_OPEN_BROWSER and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        threading.Timer(1.0, open_browser).start()
    app.run(host="0.0.0.0", port=PORT, debug=False)