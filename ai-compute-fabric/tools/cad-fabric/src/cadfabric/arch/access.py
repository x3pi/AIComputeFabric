"""Guest links: a customer gets a link that opens ONLY the furnishing editor (look, try changes, put them in the basket). They cannot create a revision, go back to an
older one, or reach anything else of the app. The architect (staff) decides what becomes a revision.

Only a hash of each token is stored (`<project>/inputs/guest_links.json`); the token itself is shown once, when the link is made. A link has a name (who it is for: it is
written on every basket item the guest adds, the guest cannot change it), an expiry and can be revoked at once.
"""
import hashlib
import hmac
import json
import os
import secrets
import time

from . import chat_edit
from .. import tunables

REL = os.path.join("inputs", "guest_links.json")
GUEST_GET = ("/choose", "/api/arch/furnish", "/api/arch/furnish/fit", "/api/arch/furnish/snap", "/api/arch/furnish/thumb", "/api/arch/furnish/model_glb", "/api/arch/basket", "/api/arch/glb")
GUEST_POST = ("/api/arch/furnish/propose", "/api/arch/basket/add", "/api/arch/basket/remove")


def _path(pd):
    return os.path.join(pd, REL)


def _load(pd):
    try:
        with open(_path(pd), encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d.get("links"), list):
            return d
    except (OSError, ValueError, AttributeError):
        pass
    return {"links": []}


def _save(pd, d):
    os.makedirs(os.path.dirname(_path(pd)), exist_ok=True)
    tmp = _path(pd) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, _path(pd))


def _h(token):
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


def create(pd: str, name: str, days: int = 0, by: str = "") -> dict:
    name = " ".join(str(name or "").split())[:80]
    if not name:
        raise ValueError("cần tên người nhận link (ví dụ: Anh Tuấn - chủ nhà)")
    days = int(days or tunables.get("access.guest_link_days", pd))
    if not 1 <= days <= int(tunables.get("access.guest_link_max_days", pd)):
        raise ValueError("số ngày hiệu lực phải từ 1 đến %d" % int(tunables.get("access.guest_link_max_days", pd)))
    token = secrets.token_urlsafe(24)
    d = _load(pd)
    link = {"id": "g%d" % (max([int(x["id"][1:]) for x in d["links"]] or [0]) + 1), "name": name, "hash": _h(token), "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "created_by": str(by or "")[:120], "expires": time.time() + days * 86400, "revoked": False}
    d["links"].append(link)
    _save(pd, d)
    return {"id": link["id"], "name": name, "token": token, "days": days}


def listing(pd: str) -> list:
    now = time.time()
    return [{"id": x["id"], "name": x["name"], "created": x["created"], "created_by": x.get("created_by", ""), "expires": x["expires"], "revoked": bool(x.get("revoked")),
             "active": not x.get("revoked") and x["expires"] > now} for x in _load(pd)["links"]]


def revoke(pd: str, link_id: str) -> None:
    d = _load(pd)
    for x in d["links"]:
        if x["id"] == link_id:
            x["revoked"] = True
            _save(pd, d)
            return
    raise ValueError("không có link '%s'" % link_id)


def verify(pd: str, token: str):
    """The link entry for a valid, unexpired, unrevoked token, else None. Compares hashes in constant time against every link."""
    if not pd or not token:
        return None
    h, hit, now = _h(token), None, time.time()
    for x in _load(pd)["links"]:
        if hmac.compare_digest(h, str(x.get("hash") or "")) and not x.get("revoked") and x.get("expires", 0) > now:
            hit = x
    return hit


def allowed(method: str, path: str) -> bool:
    if path.startswith("/static/"):
        return method == "GET"
    return path in (GUEST_GET if method == "GET" else GUEST_POST)
