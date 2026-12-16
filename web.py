"""Мини-приложение «Тайный Санта»: маленький HTTP-сервер на asyncio (без внешних библиотек) + API.

Работает в том же процессе и с тем же хранилищем, что и бот (bot.py), поэтому всё, что сделано
в мини-приложении, сразу видно в чате бота, и наоборот.
"""
import os
import json
import time
import hmac
import base64
import asyncio
import hashlib
import logging
from types import SimpleNamespace
from urllib.parse import parse_qsl, urlsplit

log = logging.getLogger("santa.web")
HERE = os.path.dirname(os.path.abspath(__file__))
C = None          # ядро бота: S, save, tr, make_cycle, … (передаётся из bot.py)
APP = None


def check_init_data(init_data, token):
    try:
        pairs = dict(parse_qsl(init_data or "", keep_blank_values=True))
        got = pairs.pop("hash", "")
        if not got:
            return None
        check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(hmac.new(secret, check.encode(), hashlib.sha256).hexdigest(), got):
            return None
        if time.time() - int(pairs.get("auth_date", "0") or 0) > 7 * 86400:
            return None
        return json.loads(pairs.get("user", "{}")) or None
    except Exception:
        return None


def _ctx():
    return SimpleNamespace(bot=APP.bot)


def _user(u):
    rec = C.S["users"].setdefault(str(u["id"]), {})
    rec["name"] = " ".join(x for x in [u.get("first_name"), u.get("last_name")] if x)
    rec["un"] = u.get("username") or ""
    if "lang" not in rec:
        rec["lang"] = "uz" if (u.get("language_code") or "").startswith("uz") else "ru"
    return rec


def _link(code):
    return f"https://t.me/{APP.bot.username}?start=g_{code}"


def _game_view(g, uid):
    uid = str(uid)
    n, j, d = C.counts(g)
    me = C.idx_of(g, uid)
    out = {"ok": True, "code": g["code"], "title": g["title"], "budget": g.get("budget", ""), "date": g.get("date", ""),
           "n": n, "j": j, "d": d, "link": _link(g["code"]), "owner": g["owner"] == uid, "me": me}
    if me is None:
        out["free"] = sum(1 for p in g["people"] if not p.get("uid"))      # список имён не показываем — вход по фамилии и имени
    else:
        p = g["people"][me]
        out.update(myName=p["name"], drawn=bool(p.get("drawn")), myWish=p.get("wish", ""))
        if p.get("drawn"):
            r = g["people"][g["gives"][me]]
            out["recipient"] = {"name": r["name"], "wish": r.get("wish", ""), "joined": bool(r.get("uid"))}
        s = g["people"][C.santa_of(g, me)]
        out["santaDrawn"] = bool(s.get("drawn") and s.get("uid"))
    if g["owner"] == uid:
        out["people"] = [{"i": i, "name": p["name"], "joined": bool(p.get("uid")), "drawn": bool(p.get("drawn")),
                          "un": C.S["users"].get(p.get("uid") or "", {}).get("un", "")} for i, p in enumerate(g["people"])]
    return out


async def _notify_all_drawn(g):
    n, _, d = C.counts(g)
    if d == n:
        await C.send(_ctx(), g["owner"], C.tr(g["owner"], "all_drawn", t=C.e(g["title"]), n=n))


async def handle(path, body, user):
    if not user:
        return {"ok": False, "error": "auth"}
    uid = str(user["id"])
    _user(user)
    S = C.S
    code = str(body.get("code") or "").upper()
    g = S["games"].get(code) if code else None

    if path == "/api/me":
        own = sorted([x for x in S["games"].values() if x["owner"] == uid], key=lambda x: -x["created"])
        joined = [x for x in S["games"].values() if C.idx_of(x, uid) is not None]
        rec = S["users"][uid]
        C.save()
        return {"ok": True, "lang": rec.get("lang", "ru"), "langSet": bool(rec.get("lang_set")), "name": rec.get("name", ""), "bot": APP.bot.username,
                "admin": C.is_admin(uid),
                "own": [dict(zip(("code", "title", "n", "j", "d"), (x["code"], x["title"], *C.counts(x)))) for x in own[:50]],
                "joined": [{"code": x["code"], "title": x["title"],
                            "drawn": bool(x["people"][C.idx_of(x, uid)].get("drawn"))} for x in joined[:50]],
                "invites": [{"code": x["code"], "title": x["title"]} for x in C.invites(uid)]}

    if path == "/api/lang":
        S["users"][uid]["lang"] = "uz" if body.get("lang") == "uz" else "ru"
        S["users"][uid]["lang_set"] = True
        C.save()
        return {"ok": True}

    if path == "/api/parse":
        try:
            data = base64.b64decode(body.get("b64") or "")
            names, meta = C.parse_file_meta(body.get("name") or "", data)
        except Exception:
            log.exception("parse")
            names, meta = None, {}
        if names is None:
            return {"ok": False, "error": "format"}
        names, _ = C.dedup(names)
        return {"ok": True, "names": names, "meta": meta}

    if path == "/api/admin":
        if not C.is_admin(uid):
            return {"ok": False, "error": "not_admin"}
        op = body.get("op", "list")
        if op == "list":
            gs = sorted(S["games"].values(), key=lambda x: -x["created"])
            out = []
            for x in gs[:300]:
                n, j, d = C.counts(x)
                ow = S["users"].get(x["owner"], {})
                out.append({"code": x["code"], "title": x["title"], "n": n, "j": j, "d": d, "fair": C.fairness(x)["ok"],
                            "owner": ow.get("un") or ow.get("name") or x["owner"], "created": x["created"]})
            return {"ok": True, "games": out}
        x = S["games"].get(code)
        if not x:
            return {"ok": False, "error": "no_game"}
        if op in ("shuffle", "reset"):
            full = op == "reset"
            affected = C.admin_reset(x, full)
            await C.admin_notify(_ctx(), x, affected - {uid}, full)
            op = "game"
        if op == "delete":
            S["games"].pop(code, None)
            C.save()
            return {"ok": True, "deleted": True}
        if op == "game":
            n, j, d = C.counts(x)
            ow = S["users"].get(x["owner"], {})
            return {"ok": True, "code": x["code"], "title": x["title"], "n": n, "j": j, "d": d, "fair": C.fairness(x),
                    "owner": ow.get("un") or ow.get("name") or x["owner"], "budget": x.get("budget", ""), "date": x.get("date", ""),
                    "link": _link(x["code"]),
                    "people": [{"name": p["name"], "joined": bool(p.get("uid")), "drawn": bool(p.get("drawn")),
                                "un": S["users"].get(p.get("uid") or "", {}).get("un", ""),
                                "to": x["people"][x["gives"][i]]["name"]} for i, p in enumerate(x["people"])]}
        return {"ok": False, "error": "unknown"}

    if path == "/api/create":
        names = body.get("names")
        if not isinstance(names, list):
            names = C.parse_text(str(body.get("list") or ""))
        names, dups = C.dedup([C.clean_name(x)[:60] for x in names if C.clean_name(x)])
        if len(names) < C.MIN_PEOPLE:
            return {"ok": False, "error": "few", "n": len(names)}
        code = C.new_code()
        S["games"][code] = {"code": code, "owner": uid, "title": (str(body.get("title") or "").strip() or "Тайный Санта")[:80],
                            "budget": str(body.get("budget") or "").strip()[:120], "date": str(body.get("date") or "").strip()[:120],
                            "created": int(time.time()),
                            "people": [{"name": n, "uid": None, "wish": "", "drawn": False} for n in names],
                            "gives": C.make_cycle(len(names))}
        C.save()
        return {"ok": True, "code": code, "link": _link(code), "dups": dups, "n": len(names)}

    if not g:
        return {"ok": False, "error": "no_game"}

    if path == "/api/game":
        return _game_view(g, uid)

    # ----- участник -----
    if path == "/api/claim":                                           # {text, confirm}: найти по фамилии и имени, затем подтвердить
        if C.idx_of(g, uid) is None:
            hits = C.match_people(g, str(body.get("text") or ""))
            if hits is None:
                return {"ok": False, "error": "need_two"}
            if not hits:
                return {"ok": False, "error": "none"}
            if len(hits) > 1:
                free = [i for i in hits if not g["people"][i].get("uid")]
                if len(free) != 1:
                    return {"ok": False, "error": "many"}
                hits = free
            i = hits[0]
            if g["people"][i].get("uid"):
                return {"ok": False, "error": "taken", "name": g["people"][i]["name"]}
            if not body.get("confirm"):
                return {"ok": True, "match": g["people"][i]["name"]}
            g["people"][i]["uid"] = uid
            C.save()
        return _game_view(g, uid)

    me = C.idx_of(g, uid)
    if path in ("/api/draw", "/api/wish", "/api/msg", "/api/reply") and me is None:
        return {"ok": False, "error": "not_in_game"}
    if path == "/api/draw":
        p = g["people"][me]
        if not p.get("drawn"):
            p["drawn"], p["drawn_at"] = True, int(time.time())
            C.save()
            await _notify_all_drawn(g)
        return _game_view(g, uid)
    if path == "/api/wish":
        text = str(body.get("text") or "").strip()[:500]
        if text:
            C.log_msg(uid, "wish", text, code)
        g["people"][me]["wish"] = text
        C.save()
        sp = g["people"][C.santa_of(g, me)]
        if text and sp.get("drawn") and sp.get("uid"):
            await C.send(_ctx(), sp["uid"], C.tr(sp["uid"], "wish_new", n=C.e(g["people"][me]["name"]), w=C.e(text)))
        return _game_view(g, uid)
    if path == "/api/msg":
        text = str(body.get("text") or "").strip()[:1500]
        r = g["people"][g["gives"][me]]
        if not text:
            return {"ok": False, "error": "empty"}
        C.log_msg(uid, "msg", text, code, r["name"])
        if not g["people"][me].get("drawn") or not r.get("uid"):
            return {"ok": False, "error": "wait"}
        ok = await C.send(_ctx(), r["uid"], C.tr(r["uid"], "msg_in", m=C.e(text)),
                          C.KB([[C.B(C.tr(r["uid"], "b_reply"), callback_data=f"rp:{code}")]]))
        return {"ok": ok, "error": None if ok else "wait"}
    if path == "/api/reply":
        text = str(body.get("text") or "").strip()[:1500]
        sp = g["people"][C.santa_of(g, me)]
        if not text:
            return {"ok": False, "error": "empty"}
        C.log_msg(uid, "reply", text, code, sp["name"])
        if not sp.get("uid") or not sp.get("drawn"):
            return {"ok": False, "error": "wait"}
        ok = await C.send(_ctx(), sp["uid"], C.tr(sp["uid"], "reply_in", n=C.e(g["people"][me]["name"]), m=C.e(text)),
                          C.KB([[C.B(C.tr(sp["uid"], "b_msg"), callback_data=f"ms:{code}")]]))
        return {"ok": ok, "error": None if ok else "wait"}

    # ----- организатор -----
    if path == "/api/org":
        if g["owner"] != uid:
            return {"ok": False, "error": "not_owner"}
        op = body.get("op")
        n, j, d = C.counts(g)
        if op == "set":
            for k in ("title", "budget", "date"):
                if k in body:
                    v = str(body.get(k) or "").strip()[:120]
                    if k == "title" and not v:
                        continue
                    g[k] = v
            C.save()
            return _game_view(g, uid)
        if op == "unbind":
            i = int(body.get("i", -1))
            if 0 <= i < len(g["people"]):
                g["people"][i]["uid"] = None
                g["people"][i]["drawn"] = False
                C.save()
            return _game_view(g, uid)
        if op == "shuffle":
            drawn_uids = [p["uid"] for p in g["people"] if p.get("drawn") and p.get("uid")]
            g["gives"] = C.make_cycle(len(g["people"]))
            C.apply_fix(g)
            for p in g["people"]:
                p["drawn"] = False
            C.save()
            for pu in drawn_uids:
                if pu != uid:
                    await C.send(_ctx(), pu, C.tr(pu, "shuffled_note", t=C.e(g["title"])),
                                 C.KB([[C.B(C.tr(pu, "b_draw"), callback_data=f"dr:{code}")]]))
            return _game_view(g, uid)
        if op == "edit":
            if d:
                return {"ok": False, "error": "locked", "d": d}
            names = body.get("names")
            if not isinstance(names, list):
                names = C.parse_text(str(body.get("list") or ""))
            names, _ = C.dedup([C.clean_name(x)[:60] for x in names if C.clean_name(x)])
            if len(names) < C.MIN_PEOPLE:
                return {"ok": False, "error": "few", "n": len(names)}
            old = {p["name"].lower(): p for p in g["people"]}
            g["people"] = [{"name": x, "uid": (old.get(x.lower()) or {}).get("uid"), "wish": (old.get(x.lower()) or {}).get("wish", ""),
                            "drawn": False} for x in names]
            g["gives"] = C.make_cycle(len(names))
            C.apply_fix(g)
            C.save()
            return _game_view(g, uid)
        if op == "reveal":
            return {"ok": True, "pairs": [[p["name"], g["people"][g["gives"][k]]["name"]] for k, p in enumerate(g["people"])]}
        if op == "excel":
            pairs = bool(body.get("pairs"))
            try:
                await APP.bot.send_document(int(uid), C.excel(g, pairs), filename=f"santa_{code}{'_pairs' if pairs else ''}.xlsx",
                                            caption=C.tr(uid, "excel_pairs_cap" if pairs else "excel_cap", t=g["title"]))
                return {"ok": True}
            except Exception as ex:
                log.info("excel: %s", ex)
                return {"ok": False, "error": "send"}
        if op == "delete":
            S["games"].pop(code, None)
            C.save()
            return {"ok": True, "deleted": True}
    return {"ok": False, "error": "unknown"}


# ================== HTTP ==================
def _resp(status, body, ctype, cache="no-store"):
    if isinstance(body, str):
        body = body.encode("utf-8")
    head = (f"HTTP/1.1 {status} OK\r\nContent-Type: {ctype}\r\nContent-Length: {len(body)}\r\n"
            f"Cache-Control: {cache}\r\nConnection: close\r\n\r\n")
    return head.encode() + body


async def _serve(reader, writer):
    try:
        line = await asyncio.wait_for(reader.readline(), 15)
        if not line:
            return
        method, target = line.decode("latin-1").split(" ")[:2]
        headers = {}
        while True:
            h = await asyncio.wait_for(reader.readline(), 15)
            if h in (b"\r\n", b"\n", b""):
                break
            k, _, v = h.decode("latin-1").partition(":")
            headers[k.strip().lower()] = v.strip()
        size = min(int(headers.get("content-length") or 0), 8_000_000)
        raw = await asyncio.wait_for(reader.readexactly(size), 30) if size else b""
        url = urlsplit(target)
        if url.path in ("/", "/index.html", "/app"):
            with open(os.path.join(HERE, "santa_app.html"), encoding="utf-8") as f:
                resp = _resp(200, f.read(), "text/html; charset=utf-8")
        elif url.path == "/health":
            resp = _resp(200, "ok", "text/plain")
        elif url.path.startswith("/api/") and method == "POST":
            try:
                body = json.loads(raw.decode("utf-8")) if raw else {}
            except Exception:
                body = {}
            user = check_init_data(headers.get("x-init-data", ""), C.TOKEN)
            try:
                result = await handle(url.path, body if isinstance(body, dict) else {}, user)
            except Exception as ex:
                log.exception("API")
                result = {"ok": False, "error": type(ex).__name__}
            resp = _resp(200, json.dumps(result, ensure_ascii=False), "application/json; charset=utf-8")
        else:
            resp = _resp(404, "Not found", "text/plain")
        writer.write(resp)
        await writer.drain()
    except Exception:
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def start(app, core):
    global C, APP
    C, APP = core, app
    port = int(os.environ.get("PORT", "8080"))
    server = await asyncio.start_server(_serve, "0.0.0.0", port)
    log.info("Мини-приложение на порту %s", port)
    return server
