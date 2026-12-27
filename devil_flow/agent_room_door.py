"""The inside of a room's door. Starts first, makes the room's limits final, then hands over to the agent's program.

Uses only Python's own library, because nothing of ours is in the room. What it says is not believed outside: see agent_room.py.
An agent's program is one file with

    def main(door, task):        # task: {"question": ..., "limits": {...}}
        reply = door.think()     # {"text", "calls": [{"id", "name", "args", "inside"}], "more"}
        ...
        door.answer()            # "" when it was taken, or what is wrong with it
"""
import json
import os
import resource
import sys


class Door:
    def __init__(self, inp, out):
        self._in, self._out = inp, out

    def _ask(self, message: dict) -> dict:
        self._out.write(json.dumps(message).encode() + b"\n")
        self._out.flush()
        line = self._in.readline()
        if not line:
            os._exit(0)  # the room is being closed
        return json.loads(line)

    def think(self, text: str | None = None) -> dict:
        """Ask the model. The question and the results of its calls are already with it; `text` is added to them."""
        return self._ask({"ask": "think", **({} if text is None else {"text": text})})

    def look(self, name: str, args: dict | None = None) -> dict:
        """{"text", "worked"}: a look the program wants itself."""
        return self._ask({"ask": "look", "name": name, "args": args or {}})

    def do(self, call: dict) -> dict:
        """{"text", "worked"}: a look the model asked for. The model sees the result in the next round."""
        return self._ask({"ask": "look", "id": call["id"]})

    def result(self, call: dict, text: str) -> None:
        """What a tool inside the room gave back."""
        self._ask({"ask": "result", "id": call["id"], "text": text})

    def step(self, name: str) -> str:
        """For agent.work: do what is due, and hear what comes next."""
        return self._ask({"ask": name})["next"]

    def answer(self, answer=None) -> str:
        """Nothing given: the model's last words are the answer."""
        return self._ask({"ask": "answer", "answer": answer})["wrong"]


def start() -> None:
    memory_mb, processes, open_files, scratch_mb = json.loads(sys.argv[1])
    for what, most in ((resource.RLIMIT_AS, memory_mb * 1_000_000), (resource.RLIMIT_NPROC, processes), (resource.RLIMIT_NOFILE, open_files),
                       (resource.RLIMIT_FSIZE, scratch_mb * 1_000_000), (resource.RLIMIT_CORE, 0), (resource.RLIMIT_MEMLOCK, 0)):
        resource.setrlimit(what, (most, most))
    os.nice(15)  # the server's own work goes first
    door = Door(os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb"))
    nothing = os.open("/dev/null", os.O_RDWR)
    os.dup2(nothing, 0)
    os.dup2(2, 1)  # what the program prints is not a message
    door._out.write(b"ready\n")
    door._out.flush()
    task = json.loads(door._in.readline())
    sys.argv = ["/room/agent.py"]
    sys.path[:0] = [p for p in ("/room/packages",) if os.path.isdir(p)]
    space: dict = {"__name__": "agent", "__file__": "/room/agent.py"}
    with open("/room/agent.py", encoding="utf-8") as f:
        exec(compile(f.read(), "/room/agent.py", "exec"), space)  # noqa: S102  this is what the room is for
    space["main"](door, task)


if __name__ == "__main__":
    start()
