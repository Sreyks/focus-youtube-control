import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import db

db.PATH = os.path.join(os.path.dirname(__file__), "test_focus.db")
if os.path.exists(db.PATH):
    os.remove(db.PATH)
db.init()

code = db.new_invite("Тестовый друг")
print("invite code:", code)

invite = db.take_invite(code)
assert invite is not None, "invite should be found"
print("invite found:", dict(invite))

token = db.register_user(999111, "Тестовый друг", "testfriend", code)
print("device token:", token)

assert db.take_invite(code) is None, "invite should be consumed"

row = db.user_by_token(token)
assert row is not None
print("status after register:", db.status_dict(row))

row2 = db.add_tick(token, "shorts", 15)
print("after 15s tick:", db.status_dict(row2)["shorts"])
assert db.status_dict(row2)["shorts"]["remaining_seconds"] == 30 * 60 - 15

db.set_budget(999111, "shorts", 1)  # 1 minute
row3 = db.user_by_tg(999111)
print("after set_budget 1 min:", db.status_dict(row3)["shorts"])

row4 = db.add_tick(token, "shorts", 45)
print("after ticking 45s more (total 60s used of 60s budget):", db.status_dict(row4)["shorts"])
assert db.status_dict(row4)["shorts"]["blocked"] is True

db.set_unlimited(999111, "shorts", True)
row5 = db.user_by_tg(999111)
s = db.status_dict(row5)["shorts"]
print("after unlimited:", s)
assert s["blocked"] is False
assert s["remaining_seconds"] is None

db.set_force_blocked(999111, "video", True)
row6 = db.user_by_tg(999111)
v = db.status_dict(row6)["video"]
print("video force blocked:", v)
assert v["blocked"] is True

db.add_bonus(999111, "video", 10)
row7 = db.user_by_tg(999111)
v2 = db.status_dict(row7)["video"]
print("video after +10 bonus:", v2)
assert v2["blocked"] is False

print("\nALL DB TESTS PASSED")
