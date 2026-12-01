import json, urllib.request

B = "http://127.0.0.1:8002"


def post(a, b):
    r = urllib.request.Request(B + "/api/" + a, json.dumps(b).encode(), {"Content-Type": "application/json"})
    try:
        return json.load(urllib.request.urlopen(r))
    except urllib.error.HTTPError as e:
        return {"HTTP": e.code, **json.load(e)}


def state(t=""):
    return json.load(urllib.request.urlopen(B + "/state?t=" + t))


# 이름, 등번호, 포지션, 소개, 특성
P = [
    ("김하늘", "7", "QB", "패스는 정확하게, 잠은 조용하게", dict(snore=0, hardWake=False, light=True, bed="mid", wake="early", shower="fast", tidy=3)),
    ("이서윤", "10", "C", "아침엔 내가 알람", dict(snore=0, hardWake=False, light=False, bed="early", wake="early", shower="fast", tidy=3)),
    ("박지우", "11", "WR", "코는 골아도 정은 많음", dict(snore=1, hardWake=True, light=False, bed="late", wake="late", shower="long", tidy=2)),
    ("최은서", "14", "DB", "야식은 사랑", dict(snore=0, hardWake=False, light=True, bed="late", wake="mid", shower="mid", tidy=2, snack=True)),
    ("정다은", "19", "QB", "조용한 게 최고", dict(snore=0, hardWake=False, light=True, bed="early", wake="early", shower="mid", tidy=3)),
    ("한소희", "21", "WR", "샤워는 번개처럼", dict(snore=0, hardWake=True, light=False, bed="mid", wake="mid", shower="fast", tidy=2)),
    ("오세아", "23", "C", "정리정돈 장인", dict(snore=0, hardWake=False, light=False, bed="mid", wake="mid", shower="mid", tidy=3)),
    ("윤채원", "27", "DB", "", dict(snore=0, hardWake=False, light=False, bed="mid", wake="mid", shower="mid", tidy=3)),
    ("강유진", "3", "WR", "", dict(snore=2, hardWake=False, light=False, bed="late", wake="late", shower="long", tidy=1)),
    ("신아라", "5", "DB", "", dict(snore=0, hardWake=False, light=False, bed="early", wake="mid", shower="mid", tidy=2)),
    ("조예린", "8", "C", "", dict(snore=1, hardWake=False, light=True, bed="mid", wake="mid", shower="mid", tidy=2)),
    ("임나연", "12", "QB", "", dict(snore=0, hardWake=True, light=False, bed="late", wake="late", shower="mid", tidy=1)),
]
tok = {}
for name, num, pos, bio, tr in P:
    r = post("join", dict(name=name, num=num, pos=pos, bio=bio, **tr))
    tok[name] = r["token"]
st = state()
ID = {p["name"]: p["id"] for p in st["players"]}


def pair(a, b, room):
    post("propose", dict(token=tok[a], to=ID[b], room=room))
    s = state(tok[b])
    pid = [p["id"] for p in s["props"] if p["frm"] == ID[a] and p["to"] == ID[b]][0]
    return post("respond", dict(token=tok[b], pid=pid, accept=True))


print(pair("박지우", "한소희", 2))   # 3호실 확정
print(pair("오세아", "윤채원", 0))   # 1호실 확정

# 팀원 제보 (이서윤: 안 곤다고 했지만… 등 재미 요소 / 박지우: 코골이·물건 놓고 다님)
others = [n for n in tok if n not in ("이서윤",)]
for n in ["박지우", "정다은", "최은서"]:
    post("report", dict(token=tok[n], target=ID["이서윤"], trait="forgetful"))
for n in ["김하늘", "정다은"]:
    post("report", dict(token=tok[n], target=ID["박지우"], trait="snore"))
post("report", dict(token=tok["오세아"], target=ID["박지우"], trait="snore"))
post("report", dict(token=tok["김하늘"], target=ID["강유진"], trait="light"))
post("report", dict(token=tok["신아라"], target=ID["이서윤"], trait="messy"))
# 김하늘이 신청 중인 건 하나 (로비 상단 배너가 보이도록)
print(post("propose", dict(token=tok["김하늘"], to=ID["이서윤"], room=3)))
s = state(tok["김하늘"])
print("players", len(s["players"]), "rooms", [(r["name"], len(r["occ"])) for r in s["rooms"]], "props", len(s["props"]))
