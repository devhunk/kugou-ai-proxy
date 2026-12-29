import base64
import hashlib
import json
import os
import random
import sys
import threading
import time
import uuid
import requests

WEB_SALT = "NVPh5oo715z5DIWAeQlhMDsWXXQV4hwt"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SESSION_FILE = os.path.join(BASE_DIR, "kugou_session.json")
QR_FILE = os.path.join(BASE_DIR, "login_qr.png")


def print_qr_terminal(image_path: str = QR_FILE, margin: int = 4):
    try:
        from PIL import Image

        with Image.open(image_path) as img:
            rgba = img.convert("RGBA")
            bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            bg.alpha_composite(rgba)
            gray = bg.convert("L")
            w, h = gray.size
            px = gray.load()
            row = [1 if px[x, h // 2] < 128 else 0 for x in range(w)]
            runs = []
            cur, count = row[0], 0
            for v in row:
                if v == cur:
                    count += 1
                else:
                    runs.append((cur, count))
                    cur, count = v, 1
            runs.append((cur, count))
            module_px = min(count for _, count in runs)
            first_black = next(x for x in range(w) if row[x])
            offset = round(first_black / module_px) - 1
            modules = round(w / module_px) - 2 * round(first_black / module_px)
            grid = []
            for my in range(modules):
                line = []
                for mx in range(modules):
                    cx = min(w - 1, int((mx + offset + 0.5) * module_px))
                    cy = min(h - 1, int((my + offset + 0.5) * module_px))
                    line.append(1 if px[cx, cy] < 128 else 0)
                grid.append(line)

        if sys.platform == "win32":
            try:
                import ctypes

                kernel32 = ctypes.windll.kernel32
                handle = kernel32.GetStdHandle(-11)
                mode = ctypes.c_ulong()
                if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                    kernel32.SetConsoleMode(handle, mode.value | 0x0004)
            except Exception:
                pass

        grid = [[0] * margin + row + [0] * margin for row in grid]
        empty = [0] * len(grid[0])
        grid = [empty[:] for _ in range(margin)] + grid + [empty[:] for _ in range(margin)]

        codes = {
            (1, 1): "\x1b[30;40m▀",
            (1, 0): "\x1b[30;47m▀",
            (0, 1): "\x1b[37;40m▀",
            (0, 0): "\x1b[37;47m▀",
        }
        out = ["\n请用手机酷狗App扫描下方二维码：\n"]
        for r in range(0, len(grid) - 1, 2):
            top, bottom = grid[r], grid[r + 1]
            chars = []
            last_code = None
            for c in range(len(top)):
                code = codes[(top[c], bottom[c])]
                if code != last_code:
                    chars.append(code)
                    last_code = code
                chars.append("▀")
            out.append("".join(chars) + "\x1b[0m")
        out.append("")
        print("\n".join(out), flush=True)
        return True
    except Exception:
        return False


def web_sign(params: dict, body_text: str = "") -> str:
    sorted_kv = "".join(f"{k}={params[k]}" for k in sorted(params.keys()))
    raw = f"{WEB_SALT}{sorted_kv}{body_text}{WEB_SALT}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


class KugouAIClient:
    def __init__(self, appid: int = 1014, clientver: int = 20929):
        self.appid = appid
        self.clientver = clientver
        self.session = requests.Session()
        self._request_lock = threading.Lock()
        self.session.headers.update(
            {
                "Origin": "https://m.kugou.com",
                "Referer": "https://m.kugou.com/",
                "User-Agent": (
                    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) "
                    "AppleWebKit/605.1.15 (KHTML, like Gecko) "
                    f"Mobile/15E148 - {clientver} - KGBrowser KGWebKit/1.0"
                ),
            }
        )
        self.userid = ""
        self.token = ""
        self.mid = hashlib.md5(str(uuid.uuid4()).encode()).hexdigest()
        self.dfid = "-"

    def _signed_get(self, url: str, params: dict):
        p = {k: str(v) for k, v in params.items()}
        p.setdefault("appid", str(self.appid))
        p.setdefault("clientver", str(self.clientver))
        p.setdefault("mid", self.mid)
        p.setdefault("uuid", "-")
        p.setdefault("dfid", self.dfid)
        p["clienttime"] = str(int(time.time()))
        p["signature"] = web_sign(p)
        return self.session.get(url, params=p, timeout=15)

    def qr_login(self, save_qr_path: str = QR_FILE):
        qr_params = {
            "appid": self.appid,
            "type": 1,
            "plat": 4,
            "srcappid": 2919,
            "qrcode_txt": (
                f"https://h5.kugou.com/apps/loginQRCode/html/index.html?"
                f"appid={self.appid}&"
            ),
        }
        r = self._signed_get("https://login-user.kugou.com/v2/qrcode", qr_params)
        r.raise_for_status()
        body = r.json()
        data = body.get("data")
        if not isinstance(data, dict) or not data.get("qrcode"):
            raise RuntimeError(
                "获取登录二维码失败："
                f"status={body.get('status')} "
                f"error_code={body.get('error_code')} "
                f"error={body.get('error')}"
            )
        key = data["qrcode"]
        img_b64 = data.get("qrcode_img", "")
        if img_b64:
            if "," in img_b64:
                img_b64 = img_b64.split(",", 1)[1]
            with open(save_qr_path, "wb") as f:
                f.write(base64.b64decode(img_b64))
            print(f"已保存二维码到 {save_qr_path}，请用手机酷狗音乐 App 扫码...")
            print_qr_terminal(save_qr_path)

        while True:
            check_params = {
                "plat": 4,
                "appid": self.appid,
                "srcappid": 2919,
                "qrcode": key,
            }
            cr = self._signed_get(
                "https://login-user.kugou.com/v2/get_userinfo_qrcode",
                check_params,
            )
            cr.raise_for_status()
            res = cr.json()
            if not isinstance(res.get("data"), dict):
                raise RuntimeError(
                    "查询扫码状态失败："
                    f"status={res.get('status')} "
                    f"error_code={res.get('error_code')} "
                    f"error={res.get('error')}"
                )
            d = res["data"]
            status = d.get("status")

            if status == 4:
                self.token = d.get("token", "")
                self.userid = str(d.get("userid", ""))
                self.save_session()
                print(f"登录成功: userid={self.userid}")
                return {
                    "userid": self.userid,
                    "token": self.token,
                    "cookies": self.session.cookies.get_dict(),
                }
            elif status == 0:
                raise RuntimeError("二维码已过期，请重新获取")
            elif status == 2:
                print("已扫码，请在手机上确认登录...")
            time.sleep(2)

    def save_session(self, path: str = SESSION_FILE):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "userid": self.userid,
                    "token": self.token,
                    "mid": self.mid,
                    "cookies": self.session.cookies.get_dict(),
                },
                f,
                ensure_ascii=False,
                indent=2,
            )

    def load_session(self, path: str = SESSION_FILE) -> bool:
        if not os.path.exists(path):
            return False
        try:
            with open(path, "r", encoding="utf-8") as f:
                s = json.load(f)
        except (OSError, ValueError):
            return False
        self.userid = str(s.get("userid", ""))
        self.token = s.get("token", "")
        self.mid = s.get("mid", self.mid)
        self.session.cookies.update(s.get("cookies", {}))
        return bool(self.token and self.userid)

    @staticmethod
    def format_history(history):
        """转换为酷狗助手要求的 history 结构。"""
        now = int(time.time())
        formatted = []
        items = list(history or [])
        for idx, item in enumerate(items):
            role = item.get("role")
            content = item.get("content", "")
            if role not in ("user", "assistant"):
                continue
            formatted.append(
                {
                    "role": role,
                    "content": str(content),
                    "time": int(item.get("time") or (now - (len(items) - idx) * 2)),
                }
            )
        return formatted

    def chat_stream(
        self, query: str, history=None, session_id: str = "", timeout: int = 120
    ):
        """调用 /musicai/v2/assistant/stream 流式对话（默认全新无上下文）"""
        if not self.token or not self.userid:
            if not self.load_session():
                raise RuntimeError(
                    "未找到有效的酷狗登录态，请先执行 python main.py --login 扫码登录"
                )
        sid = session_id or str(random.randint(10**18, 10**19 - 1))

        params = {
            "appid": "1000",
            "business": "pet",
            "userid": self.userid,
            "token": self.token,
            "clientver": str(self.clientver),
            "mid": self.mid,
            "uuid": self.mid,
            "dfid": self.dfid,
            "clienttime": str(int(time.time())),
            "role_type": "-1",
            "areaCode": "1",
            "srcappid": "2919",
        }
        payload = {
            "query": query,
            "history": self.format_history(history),
            "session_id": sid,
            "client_state": {
                "is_vip": 1,
                "support_tools": [],
                "clicked_command_list": [],
                "play_status": 2,
                "current_mixsongid": 0,
                "current_playlist_id": "",
                "current_album_id": "",
                "current_radio_id": "",
                "volume": "",
                "play_mode": "repeatList",
                "song_name": "",
                "search_history": [],
            },
            "hreffrom": "home_guajian",
            "role_type": -1,
        }
        body_text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        params["signature"] = web_sign(params, body_text)

        url = "https://gateway.kugou.com/musicai/v2/assistant/stream"
        headers = {
            "Content-Type": "text/plain;",
            "Accept": "text/event-stream",
        }
        with self._request_lock:
            resp_cm = self.session.post(
                url,
                params=params,
                data=body_text.encode("utf-8"),
                headers=headers,
                stream=True,
                timeout=timeout,
            )
        with resp_cm as resp:
            resp.raise_for_status()
            resp.encoding = "utf-8"

            ctype = resp.headers.get("Content-Type", "")
            if "text/event-stream" not in ctype:
                detail = resp.text[:500]
                raise RuntimeError(
                    f"网关未返回 SSE 流 (Content-Type={ctype}): {detail}"
                )

            buffer = ""
            for chunk_bytes in resp.iter_content(chunk_size=None):
                buffer += chunk_bytes.decode("utf-8", errors="replace")
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    line = line.strip()
                    if not line.startswith("data:"):
                        continue
                    chunk = line[5:].strip()
                    if chunk == "[DONE]":
                        return
                    try:
                        evt = json.loads(chunk)
                    except ValueError:
                        continue
                    tag = evt.get("tag")
                    if tag == "[TEXT]":
                        text = evt.get("content", "")
                        if text:
                            yield text
                    elif tag in ("[ERROR]", "[FAIL]", "[FAILURE]"):
                        raise RuntimeError(
                            f"上游返回错误事件: {evt.get('content') or evt}"
                        )
            if buffer.strip().startswith("data:"):
                chunk = buffer.strip()[5:].strip()
                if chunk and chunk != "[DONE]":
                    try:
                        evt = json.loads(chunk)
                        if evt.get("tag") == "[TEXT]" and evt.get("content"):
                            yield evt["content"]
                    except ValueError:
                        pass

    def chat(self, query: str, history=None, session_id: str = "") -> str:
        return "".join(self.chat_stream(query, history=history, session_id=session_id))


def main():
    import argparse

    parser = argparse.ArgumentParser(description="酷狗客户端")
    parser.add_argument("--login", action="store_true", help="强制扫码登录并保存登录态")
    parser.add_argument("--prompt", type=str, default="", help="发送单条提问并输出结果")
    args = parser.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    client = KugouAIClient()
    if args.login:
        client.qr_login()
        return
    if not client.load_session():
        client.qr_login()

    prompt = args.prompt
    if not prompt:
        prompt = "天空为什么是蓝色的"
    for delta in client.chat_stream(prompt):
        print(delta, end="", flush=True)
    print()


if __name__ == "__main__":
    main()
