"""What the Architect knows about a company: its people, its connected systems and its settings.

Example (see examples/architect/company.json for a full one)::

    {
      "name": "Kaveri Home",
      "about": "Makes and sells lamps online.",
      "people": {"meera": {"role": "Brand manager", "address": "+91...", "channel": "whatsapp"}},
      "go_live_approvers": ["farhan"],
      "channels": ["whatsapp"],
      "config": {"instagram": {"publish_url": "https://..."}},
      "systems": {
        "instagram": {
          "label": "Instagram business account",
          "actions": {
            "publish_post": {"does": "Publish a post", "step": "http.post",
                             "url": "instagram.publish_url", "secret": "instagram_token",
                             "sends": ["caption", "image_url"], "returns": {"id": "123"}}
          }
        }
      }
    }

``url`` is a path inside ``config``, never the address itself. ``needs_approval`` defaults to true for
anything that changes another system; set it to false only for safe writes such as adding a CRM contact.
``returns`` is a sample answer: practice runs use it, and drafts may only read fields that are in it.
``secret_as`` says how that system wants its key, when it is not as a Bearer key: "X-Shopify-Access-Token: {key}".
A connected step type that is not plain HTTP is listed the same way with its own ``step``.

Two optional parts help the Architect start from facts:

* ``tech``: the tools the company uses, connected here or not, where its data sits and what it pays (see devil_flow/tech.py).
  Without it the Architect asks before it designs anything.
* ``documents``: {name: {"description": ..., "text": ...}}, things it may read when a job calls for them, such as a
  price policy or how returns work.
"""
from __future__ import annotations

from .. import tech
from ..steps import Registry


class CompanyInvalid(ValueError):
    pass


def dig(obj, path: str):
    for part in path.split("."):
        if not isinstance(obj, dict) or part not in obj:
            return None
        obj = obj[part]
    return obj


class Company:
    def __init__(self, doc: dict, registry: Registry):
        self.doc = doc
        self.registry = registry
        self.name = doc.get("name") or ""
        self.about = doc.get("about") or ""
        self.people: dict[str, dict] = doc.get("people") or {}
        self.go_live_approvers: list[str] = doc.get("go_live_approvers") or []
        self.channels: list[str] = doc.get("channels") or ["console"]
        self.config: dict = doc.get("config") or {}
        self.tech: dict | None = doc.get("tech")
        self.documents: dict[str, dict] = doc.get("documents") or {}
        self.actions: dict[str, dict] = {}
        for sys_id, system in (doc.get("systems") or {}).items():
            for act_id, act in (system.get("actions") or {}).items():
                self.actions[f"{sys_id}.{act_id}"] = {**act, "system": system.get("label") or sys_id}
        self._check()
        for act in self.actions.values():
            changes = registry.get(act["step"]).side_effect in ("write", "money")
            # money always needs approval, whatever the profile says
            act["needs_approval"] = changes and (act.get("needs_approval") is not False
                                                 or registry.get(act["step"]).side_effect == "money")

    def _check(self):
        problems = []
        if not self.name:
            problems.append("name is missing")
        if not self.people:
            problems.append("people is empty; at least one person must be able to approve")
        for p in self.go_live_approvers:
            if p not in self.people:
                problems.append(f"go_live_approvers names '{p}', who is not in people")
        if not self.go_live_approvers:
            problems.append("go_live_approvers is empty; nobody could approve a draft")
        for reserved in ("settings", "people"):
            if reserved in self.config:
                problems.append(f"config.{reserved} is reserved")
        for name, act in self.actions.items():
            st = self.registry.get(act.get("step") or "")
            if st is None:
                problems.append(f"{name}: unknown step type '{act.get('step')}'")
            elif st.connector is None:
                problems.append(f"{name}: '{st.name}' does not connect to a system")
            elif st.connector == "http" and not act.get("url"):
                problems.append(f"{name}: url (a path in config) is missing")
        if self.tech is not None:
            problems += tech.problems(self.tech)
        for name, d in self.documents.items():
            if not (isinstance(d, dict) and d.get("description") and d.get("text")):
                problems.append(f"documents.{name} needs a description and a text")
        if problems:
            raise CompanyInvalid("company profile: " + "; ".join(problems))

    def step_available(self, step_type: str) -> bool:
        """Steps that reach another system are offered only when the company has connected that system."""
        st = self.registry.get(step_type)
        if st is None:
            return False
        return st.connector is None or any(a["step"] == step_type for a in self.actions.values())

    def setup_needed(self, used: set[str], secret_names: list[str]) -> list[str]:
        """What a person still has to connect before a flow using these actions can go live."""
        out = []
        for name in sorted(used):
            act = self.actions[name]
            if act.get("url") and not isinstance(dig(self.config, act["url"]), str):
                out.append(f"{act['system']}: the address for '{act['does']}' is not set (config.{act['url']})")
            if act.get("secret") and act["secret"] not in secret_names:
                out.append(f"{act['system']}: the access key '{act['secret']}' is not stored yet")
        return out

    def runtime_config(self) -> dict:
        """The config a real case of an approved flow is started with."""
        return {**self.config, "people": self.people}

    def for_model(self, masker) -> dict:
        """What the AI model may see: no phone numbers, addresses, system URLs, config values or secrets."""
        return {
            "name": masker.text(self.name), "about": masker.text(self.about),
            "people": {pid: p.get("role", "") for pid, p in sorted(self.people.items())},
            "message_channels": self.channels,
            "connected_actions": {
                name: {"system": a["system"], "does": a.get("does", ""), "step_type": a["step"],
                       **({"url_param": f"=config.{a['url']}"} if a.get("url") else {}),
                       **({"auth_secret": a["secret"]} if a.get("secret") else {}),
                       **({"auth_as": a["secret_as"]} if a.get("secret_as") else {}),
                       **({"accepts_fields": a["sends"]} if a.get("sends") else {}),
                       **({"sample_answer": masker.mask(a["returns"])} if a.get("returns") is not None else {}),
                       "needs_approval_first": a["needs_approval"]}
                for name, a in sorted(self.actions.items())},
            "other_config_available": sorted(k for k in _leaf_paths(self.config)
                                             if k not in {a.get("url") for a in self.actions.values()}),
        }


def _leaf_paths(obj: dict, prefix: str = "") -> list[str]:
    out = []
    for k, v in obj.items():
        out.extend(_leaf_paths(v, f"{prefix}{k}.") if isinstance(v, dict) else [f"{prefix}{k}"])
    return out
