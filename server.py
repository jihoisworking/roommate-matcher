"""룸메 드래프트 - 방배정 서버 (파이썬 표준 라이브러리만 사용 / 설치 불필요)
실행:  python server.py        (관리자 비번은 시작 시 출력됨, ADMIN_PW 환경변수로 지정 가능)

흐름: 이름+등번호 로그인 → (처음이면) 카드 작성 → 방을 골라 룸메 신청 → 상대가 수락하면 확정
"""
import html, json, os, random, re, secrets, socket, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote, unquote

BASE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(BASE, "state.json")
PORT = int(os.environ.get("PORT", "8000"))
ADMIN_PW = os.environ.get("ADMIN_PW") or "%04d" % random.randint(0, 9999)
# 참가자 명단과 방 개수는 코드가 아니라 관리자 화면(🛠 관리 > 설정)에서 정해요. (state.json 의 "config")
#  - 명단이 비어 있으면: 누구나 이름 + 번호만 정하면 입장 (열린 모드)
#  - 명단이 있으면: 명단에 있는 이름 + 번호만 입장 (명단 모드)
DEFAULT_ROOMS = 6
MAX_ROOMS = 100
MAX_ROSTER = 500


def room_name(i):
    return "%d호실" % (i + 1)


def make_rooms(n):
    return [{"id": i, "name": room_name(i), "occ": []} for i in range(n)]


def roster_name(name, num):
    """입장 허용이면 정식 이름을, 아니면 None (명단이 비어 있으면 누구나 허용)"""
    roster = S["config"]["roster"]
    if not roster:
        return str(name).strip()
    key = str(name).replace(" ", "")
    for n, u in roster:
        if u == str(num) and n.replace(" ", "") == key:
            return n
    return None


def parse_roster(text):
    """줄마다 '이름 번호' (구분: 공백/쉼표/탭). 번호가 없으면 1, 2, 3… 순서대로 부여."""
    out, seen_num, auto = [], set(), 0
    for line in str(text).splitlines():
        line = line.strip()
        if not line:
            continue
        parts = [x for x in re.split(r"[,	]+|\s{1,}", line) if x]
        if len(parts) >= 2 and parts[-1].isdigit():
            num, name = str(int(parts[-1])), " ".join(parts[:-1])
        else:
            name = line
            auto += 1
            while str(auto) in seen_num:
                auto += 1
            num = str(auto)
        name = name.strip()[:10]
        if not name or len(num) > 4:
            raise Err("명단 형식이 올바르지 않아요: " + line[:20])
        if num in seen_num:
            raise Err("번호가 겹쳐요: " + num)
        seen_num.add(num)
        out.append([name, num])
        if len(out) > MAX_ROSTER:
            raise Err("명단은 최대 %d명까지예요" % MAX_ROSTER)
    return out
MAX_OUT = 3  # 한 사람이 동시에 보낼 수 있는 신청 수
# 링크 미리보기(카카오톡 등)에 보이는 문구. 이미지는 같은 폴더의 og.png (1200x630) 를 바꾸면 돼요.
OG_SITE = "룸메 드래프트"
OG_TITLE = "🏈 룸메 드래프트"
OG_DESC = "환영합니다! 명단의 이름 + 번호로 입장해서 나와 케미가 맞는 룸메를 찾아보세요."
REPORT_TRAITS = ["snore", "hardWake", "light", "longShower", "grind", "messy", "forgetful", "sleepmove"]
REPORT_TH = 3  # 이 수 이상 제보되면 케미 점수에 반영

cond = threading.Condition(threading.RLock())


def fresh():
    return {
        "players": {},
        "config": {"roster": [], "rooms": DEFAULT_ROOMS},
        "rooms": make_rooms(DEFAULT_ROOMS),
        "props": {},
        "comments": [],
        "reports": {},  # {대상id: {특성: [제보자id,...]}}  (익명 제보)
        "phase": "open",  # open | locked | reveal
        "revealAt": 0,
        "ver": 1,
    }


S = fresh()
if os.path.exists(STATE_FILE):
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            S = json.load(f)
    except Exception:
        S = fresh()
    for k, v in fresh().items():  # 새로 생긴 키 채우기
        S.setdefault(k, v)
    S.pop("pairs", None)  # 매칭(라이크) 구조의 흔적 제거
    S.pop("maxLikes", None)
    S["props"] = {}
    for p in S["players"].values():
        p.pop("likes", None)
        p.setdefault("wish", [])
        p.setdefault("avoid", [])
    S["config"]["rooms"] = len(S["rooms"])  # 방 개수는 저장된 방 목록 기준


def changed():
    S["ver"] += 1
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(S, f, ensure_ascii=False)
    except Exception:
        pass
    cond.notify_all()


class Err(Exception):
    pass


def clamp(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(v)))
    except Exception:
        return default


def pick(v, options, default):
    return v if v in options else default


def clean_name_num(d):
    name = str(d.get("name", "")).strip()[:10]
    num = str(d.get("num", "")).strip()
    if not name:
        raise Err("이름을 입력해 주세요")
    if not num.isdigit() or len(num) > 4:
        raise Err("번호는 숫자(최대 4자리)로 입력해 주세요")
    return name, str(int(num))


def clean_profile(d):
    name, num = clean_name_num(d)
    pos = pick(d.get("pos"), ["QB", "C", "WR", "DB"], None)
    if not pos:
        raise Err("포지션을 선택해 주세요")
    return {
        "name": name,
        "num": num,
        "pos": pos,
        "bio": str(d.get("bio", "")).strip()[:40],
        "snore": clamp(d.get("snore"), 0, 2, 0),
        "hardWake": bool(d.get("hardWake")),
        "light": bool(d.get("light")),
        "bed": pick(d.get("bed"), ["early", "mid", "late"], "mid"),
        "wake": pick(d.get("wake"), ["early", "mid", "late"], "mid"),
        "shower": pick(d.get("shower"), ["fast", "mid", "long"], "mid"),
        "grind": bool(d.get("grind")),
        "lightOn": bool(d.get("lightOn")),
        "temp": pick(d.get("temp"), ["hot", "mid", "cold"], "mid"),
        "tidy": clamp(d.get("tidy"), 1, 3, 2),
        "snack": bool(d.get("snack")),
    }


def by_token(token):
    for p in S["players"].values():
        if token and p["token"] == token:
            return p
    return None


def room_of(pid):
    for r in S["rooms"]:
        if pid in r["occ"]:
            return r
    return None


def drop_props(*pids):
    for k in [k for k, v in S["props"].items() if v["frm"] in pids or v["to"] in pids]:
        del S["props"][k]


def room_free(rid):
    return not S["rooms"][rid]["occ"]


def assign(a, b, rid):
    for pid in (a, b):
        r = room_of(pid)
        if r:
            r["occ"] = []  # 한 명이 빠지면 방 전체 해체
    S["rooms"][rid]["occ"] = [a, b]
    drop_props(a, b)
    for k in [k for k, v in S["props"].items() if v["room"] == rid]:  # 그 방을 노리던 다른 신청은 마감
        del S["props"][k]


def need_admin(d):
    if d.get("pw") != ADMIN_PW:
        raise Err("관리자 비밀번호가 틀렸어요")


def handle(action, d):
    me = by_token(d.get("token"))
    with cond:
        if action == "login":
            name, num = clean_name_num(d)
            canon = roster_name(name, num)
            if not canon:
                raise Err("명단에 없는 참가자예요. 이름과 번호를 다시 확인해 주세요")
            for p in S["players"].values():
                if p["num"] == num:
                    if p["name"].replace(" ", "") != canon.replace(" ", ""):
                        raise Err("이미 다른 사람이 쓰고 있는 번호예요")
                    return {"token": p["token"]}
            return {"token": None, "new": True}

        if action == "join":
            prof = clean_profile(d)
            canon = roster_name(prof["name"], prof["num"])
            if not canon:
                raise Err("명단에 없는 참가자예요. 이름과 번호를 다시 확인해 주세요")
            prof["name"] = canon
            for p in S["players"].values():
                if p["num"] == prof["num"]:
                    if p["name"].replace(" ", "") != canon.replace(" ", ""):
                        raise Err("이미 다른 사람이 쓰고 있는 번호예요")
                    return {"token": p["token"]}  # 재접속
            pid = secrets.token_hex(3)
            token = secrets.token_hex(12)
            S["players"][pid] = {"id": pid, "token": token, "wish": [], "avoid": [], **prof}
            changed()
            return {"token": token}

        if action == "admin_check":
            need_admin(d)
            return {"ok": True}

        if action.startswith("admin_"):
            need_admin(d)
            return admin(action[6:], d)

        if not me:
            raise Err("먼저 입장해 주세요")

        if action == "profile":
            prof = clean_profile({**d, "name": me["name"], "num": me["num"]})  # 이름·등번호는 바꿀 수 없음
            me.update(prof)
            changed()
        elif action == "propose":
            if S["phase"] != "open":
                raise Err("지금은 신청할 수 없어요")
            to = S["players"].get(d.get("to"))
            rid = clamp(d.get("room"), 0, len(S["rooms"]) - 1, -1)
            if not to or to["id"] == me["id"]:
                raise Err("대상이 올바르지 않아요")
            if room_of(me["id"]) or room_of(to["id"]):
                raise Err("이미 방이 있는 사람이 있어요")
            mine = [v for v in S["props"].values() if v["frm"] == me["id"]]
            if len(mine) >= MAX_OUT:
                raise Err("동시에 %d명까지만 신청할 수 있어요. 하나를 취소해 주세요" % MAX_OUT)
            if any(v["to"] == to["id"] for v in mine):
                raise Err("이미 이 사람에게 신청했어요")
            if rid < 0 or not room_free(rid):
                raise Err("그 방은 이미 찼어요")
            S["props"][secrets.token_hex(3)] = {"frm": me["id"], "to": to["id"], "room": rid, "ts": time.time()}
            changed()
        elif action == "respond":
            pr = S["props"].get(d.get("pid"))
            if not pr or pr["to"] != me["id"]:
                raise Err("이미 사라진 신청이에요")
            if d.get("accept"):
                if S["phase"] != "open":
                    raise Err("지금은 확정할 수 없어요")
                if room_of(pr["frm"]) or room_of(pr["to"]) or not room_free(pr["room"]):
                    del S["props"][d["pid"]]
                    changed()
                    raise Err("늦었어요! 방이 이미 찼거나 상대가 다른 방이 정해졌어요")
                assign(pr["frm"], pr["to"], pr["room"])
            else:
                del S["props"][d["pid"]]
            changed()
        elif action == "cancel":
            pr = S["props"].get(d.get("pid"))
            if pr and pr["frm"] == me["id"]:
                del S["props"][d["pid"]]
                changed()
        elif action == "leave":
            if S["phase"] != "open":
                raise Err("지금은 방을 바꿀 수 없어요")
            r = room_of(me["id"])
            if r:
                r["occ"] = []
                changed()
        elif action == "comment":
            text = str(d.get("text", "")).strip()[:120]
            if not text:
                raise Err("내용을 입력해 주세요")
            S["comments"].append({"id": secrets.token_hex(3), "pid": me["id"], "text": text, "ts": time.time()})
            S["comments"] = S["comments"][-200:]
            changed()
        elif action == "comment_del":
            S["comments"] = [c for c in S["comments"] if not (c["id"] == d.get("id") and c["pid"] == me["id"])]
            changed()
        elif action == "report":
            tid, trait = d.get("target"), d.get("trait")
            if tid not in S["players"] or tid == me["id"]:
                raise Err("제보 대상이 올바르지 않아요")
            if trait not in REPORT_TRAITS:
                raise Err("알 수 없는 제보 항목이에요")
            lst = S["reports"].setdefault(tid, {}).setdefault(trait, [])
            if me["id"] in lst:
                lst.remove(me["id"])  # 다시 누르면 제보 취소
            else:
                lst.append(me["id"])
            changed()
        else:
            raise Err("알 수 없는 요청")
        return {"ok": True}


def admin(action, d):
    if action == "phase":
        ph = pick(d.get("phase"), ["open", "locked", "reveal"], "open")
        S["phase"] = ph
        if ph == "reveal":
            S["revealAt"] = time.time()
    elif action == "assign":
        a, b, rid = d.get("a"), d.get("b"), clamp(d.get("room"), 0, len(S["rooms"]) - 1, -1)
        if a == b or a not in S["players"] or b not in S["players"] or rid < 0:
            raise Err("두 명과 방을 올바르게 골라 주세요")
        S["rooms"][rid]["occ"] = []
        assign(a, b, rid)
    elif action == "assign_many":
        free = [r["id"] for r in S["rooms"] if not r["occ"]]
        for (a, b), rid in zip(d.get("pairs", []), free):
            if a in S["players"] and b in S["players"] and not room_of(a) and not room_of(b):
                assign(a, b, rid)
    elif action == "clear_room":
        rid = clamp(d.get("room"), 0, len(S["rooms"]) - 1, -1)
        if rid >= 0:
            S["rooms"][rid]["occ"] = []
    elif action == "kick":
        pid = d.get("id")
        if pid in S["players"]:
            r = room_of(pid)
            if r:
                r["occ"] = []
            drop_props(pid)
            del S["players"][pid]
            S["reports"].pop(pid, None)
            for tr in S["reports"].values():
                for k in tr:
                    tr[k] = [x for x in tr[k] if x != pid]
    elif action == "comment_del":
        S["comments"] = [c for c in S["comments"] if c["id"] != d.get("id")]
    elif action == "config":
        roster = parse_roster(d.get("roster", ""))
        try:
            n = int(d.get("rooms"))
        except (TypeError, ValueError):
            raise Err("방 개수를 숫자로 입력해 주세요")
        if not 1 <= n <= MAX_ROOMS:
            raise Err("방 개수는 1~%d 사이로 정해 주세요" % MAX_ROOMS)
        if n < len(S["rooms"]) and any(r["occ"] for r in S["rooms"][n:]):
            raise Err("줄이려는 뒤쪽 방에 이미 배정된 사람이 있어요. 먼저 그 방을 비워 주세요")
        for k in [k for k, v in S["props"].items() if v["room"] >= n]:  # 사라지는 방에 대한 신청 정리
            del S["props"][k]
        S["rooms"] = S["rooms"][:n] + make_rooms(n)[len(S["rooms"]):]
        S["config"] = {"roster": roster, "rooms": n}
    elif action == "reset":
        keep = d.get("keepPlayers")
        old, old_reports, cfg = S["players"], S["reports"], S["config"]
        S.update(fresh())
        S["config"] = cfg
        S["rooms"] = make_rooms(cfg["rooms"])
        if keep:
            S["players"] = old
            S["reports"] = old_reports  # 배정만 초기화할 땐 제보 기록은 유지
    else:
        raise Err("알 수 없는 관리자 요청")
    changed()
    return {"ok": True}


def view(token, pw):
    me = by_token(token)
    return {
        "now": time.time(),
        "ver": S["ver"],
        "phase": S["phase"],
        "revealAt": S["revealAt"],
        "rooms": S["rooms"],
        "props": [{"id": k, **v} for k, v in S["props"].items()],
        "comments": S["comments"][-60:],
        "reports": {
            tid: {k: len(v) for k, v in tr.items() if v} for tid, tr in S["reports"].items() if tid in S["players"]
        },
        "myReports": {
            tid: [k for k, v in tr.items() if me and me["id"] in v] for tid, tr in S["reports"].items()
        }
        if me
        else {},
        "reportTh": REPORT_TH,
        "players": [{k: v for k, v in p.items() if k not in ("token", "wish", "avoid", "emoji")} for p in S["players"].values()],
        "roster": [
            {"name": n, "num": u, "joined": any(p["num"] == u for p in S["players"].values())}
            for n, u in S["config"]["roster"]
        ]
        if pw == ADMIN_PW
        else [],
        "openEntry": not S["config"]["roster"],
        "me": me["id"] if me else None,
        "admin": pw == ADMIN_PW,
        "max": len(S["rooms"]) * 2,
    }


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def og_tags(self):
        """카카오톡 등 링크 미리보기용 메타 태그. 주소는 접속한 주소(Host)를 그대로 사용해서 링크가 바뀌어도 자동으로 맞아요."""
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or ""
        proto = self.headers.get("X-Forwarded-Proto") or ("http" if host.startswith(("localhost", "127.0.0.1")) else "https")
        base = "%s://%s" % (proto.split(",")[0].strip(), host.split(",")[0].strip())
        try:
            v = int(os.path.getmtime(os.path.join(BASE, "og.png")))
        except Exception:
            v = 0
        e = lambda s: html.escape(s, quote=True)
        # 주소 뒤에 ?v=2 처럼 아무 값이나 붙이면 카카오톡이 '새 링크'로 보고 미리보기를 다시 읽어요
        cur = self.path if self.path.startswith("/") and not self.path.startswith("//") else "/"
        return (
            '<meta property="og:type" content="website">\n'
            '<meta property="og:site_name" content="%s">\n'
            '<meta property="og:title" content="%s">\n'
            '<meta property="og:description" content="%s">\n'
            '<meta property="og:url" content="%s%s">\n'
            '<meta property="og:image" content="%s/og.png?v=%d">\n'
            '<meta property="og:image:width" content="1200">\n'
            '<meta property="og:image:height" content="630">\n'
            '<meta name="twitter:card" content="summary_large_image">\n'
            '<meta name="twitter:title" content="%s">\n'
            '<meta name="twitter:description" content="%s">\n'
            '<meta name="twitter:image" content="%s/og.png?v=%d">\n'
            '<meta name="description" content="%s">'
        ) % (e(OG_SITE), e(OG_TITLE), e(OG_DESC), e(base), e(cur), e(base), v, e(OG_TITLE), e(OG_DESC), e(base), v, e(OG_DESC))

    def serve_static(self, send_body=True):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            with open(os.path.join(BASE, "index.html"), "r", encoding="utf-8") as f:
                text = f.read()
            body = text.replace("<!--OG_TAGS-->", self.og_tags()).encode("utf-8")
            ctype, cache = "text/html; charset=utf-8", "no-store"
        elif u.path == "/og.png":
            try:
                with open(os.path.join(BASE, "og.png"), "rb") as f:
                    body = f.read()
            except Exception:
                return self.send_json(404, {"error": "not found"})
            ctype, cache = "image/png", "public, max-age=3600"
        else:
            return False
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        if send_body:
            self.wfile.write(body)
        return True

    def do_HEAD(self):
        if not self.serve_static(send_body=False):
            self.send_json(404, {"error": "not found"})

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path in ("/", "/index.html", "/og.png"):
            self.serve_static()
        elif u.path == "/state":
            with cond:
                data = view(q.get("t", [""])[0], q.get("pw", [""])[0])
            self.send_json(200, data)
        elif u.path == "/events":
            token, pw = q.get("t", [""])[0], q.get("pw", [""])[0]
            self.close_connection = True  # 길이 없는 스트림이라 연결 종료로 끝을 알림
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store, no-transform")
            self.send_header("Connection", "close")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            last = -1
            try:
                while True:
                    with cond:
                        if S["ver"] == last:
                            cond.wait(15)
                        ver = S["ver"]
                        data = json.dumps(view(token, pw), ensure_ascii=False) if ver != last else None
                    if data is None:
                        self.wfile.write(b": ka\n\n")
                    else:
                        last = ver
                        self.wfile.write(("data: " + data + "\n\n").encode("utf-8"))
                    self.wfile.flush()
            except Exception:
                return
        else:
            self.send_json(404, {"error": "not found"})

    def do_POST(self):
        u = urlparse(self.path)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            d = json.loads(self.rfile.read(n) or b"{}")
            if not u.path.startswith("/api/"):
                raise Err("not found")
            self.send_json(200, handle(u.path[5:], d))
        except Err as e:
            self.send_json(400, {"error": str(e)})
        except Exception as e:
            self.send_json(500, {"error": "서버 오류: %s" % e})


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    srv.daemon_threads = True
    print("=" * 50)
    print("  룸메 드래프트 서버 시작!")
    print("  내 PC      : http://localhost:%d" % PORT)
    print("  같은 와이파이: http://%s:%d" % (lan_ip(), PORT))
    print("  관리자 비번 : %s" % ADMIN_PW)
    print("=" * 50, flush=True)
    srv.serve_forever()
