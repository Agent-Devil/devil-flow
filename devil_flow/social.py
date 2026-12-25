"""The routes behind the social app's tabs: rooms and chat (rooms.py), learning (lessons.py), the days (days.py),
news from outside (stories.py), the designs (designs.py) and how it all looks (looks.py).

They need the same sign-in as every other page. Who may do what is decided in those files, not here.
"""
from __future__ import annotations

import re

from . import designs


def _number(q: dict, name: str) -> int | None:
    if name not in q:
        return None
    if not re.fullmatch(r"[0-9]{1,10}", q[name]):
        raise ValueError(f"{name} must be a whole number")
    return int(q[name])


def person_route(s, method: str, path: str, q: dict, body: dict) -> tuple | None:
    """None when the path is not one of these."""
    if path in ("/look", "/look/company", "/look/logo"):
        if method == "GET":
            return {"/look": lambda: (200, s.looks.show()), "/look/logo": lambda: (200, *s.looks.logo())}.get(path, lambda: None)()
        save = {"/look": s.looks.save, "/look/company": s.looks.save_company}.get(path)
        if save is None:
            return None
        save(body.get("look"))
        return 200, s.looks.show()
    m = re.fullmatch(r"/(rooms|messages|servers|chat-roles|learning|days|stories|designs)(?:/([a-z]+_[0-9a-f]+))?(?:/([a-z]+))?", path)
    if not m:
        return None
    what, id_, act = m.groups()
    if what == "designs":
        return designs.route(s.designs, method, id_, act, body)
    route = (method, what, bool(id_), act)
    if method == "GET":
        if route == ("GET", "rooms", False, None):
            return 200, {"servers": s.rooms.list()}
        if route == ("GET", "rooms", True, "messages"):
            return 200, s.rooms.messages(id_, _number(q, "after"), _number(q, "before"))
        if route == ("GET", "rooms", True, "people"):
            return 200, {"people": s.rooms.people(id_)}
        if route == ("GET", "servers", False, None):
            return 200, {"servers": s.servers.show()}
        if route == ("GET", "learning", False, None):
            return 200, s.lessons.list()
        if route == ("GET", "learning", True, "file"):
            return 200, *s.lessons.file(id_)
        if route == ("GET", "learning", True, "people"):
            return 200, s.lessons.people(id_)
        if route == ("GET", "days", False, None):
            return 200, s.days.show()
        if route == ("GET", "stories", False, None):
            return 200, s.stories.show(q.get("topic"))
        return None
    if what == "servers" and not id_ and not act:
        return 201, s.servers.add_server(body.get("name"))
    if what == "servers" and id_ and act == "roles":
        return 201, s.servers.add_role(id_, body.get("name"))
    if what == "servers" and id_ and act == "rooms":
        return 201, s.servers.add_room(id_, body.get("name"), body.get("roles"))
    if what == "learning" and not id_ and not act:
        return 201, s.lessons.add(body.get("title"), body.get("kind"), body.get("link"), body.get("words"), body.get("file"))
    if what == "rooms" and id_ and act == "messages":
        return 201, s.rooms.send(id_, body.get("words"), body.get("send_id"), body.get("case_id"))
    if what == "stories" and not id_ and act == "topics":
        s.stories.choose(body.get("topics"))
        return 200, {"ok": True}
    if not id_:
        return None
    kind = {"servers": "server", "chat-roles": "role", "rooms": "room"}.get(what)
    if kind and act == "name":
        s.servers.rename(kind, id_, body.get("name"))
    elif kind and act == "remove":
        s.servers.remove(kind, id_)
    elif (what, act) == ("chat-roles", "people"):
        s.servers.set_person(id_, body.get("user_id"), body.get("in"))
    elif (what, act) == ("rooms", "roles"):
        s.servers.set_roles(id_, body.get("roles"))
    elif (what, act) == ("rooms", "read"):
        s.rooms.read(id_, body.get("n"))
    elif (what, act) == ("messages", "edit"):
        s.rooms.edit(id_, body.get("words"))
    elif (what, act) == ("messages", "delete"):
        s.rooms.delete(id_)
    elif (what, act) == ("learning", "give"):
        s.lessons.give(id_, body.get("role"), body.get("user_id"), body.get("given", True))
    elif (what, act) == ("learning", "done"):
        s.lessons.done(id_, body.get("done"))
    elif (what, act) == ("learning", "remove"):
        s.lessons.remove(id_)
    else:
        return None
    return 200, {"ok": True}
