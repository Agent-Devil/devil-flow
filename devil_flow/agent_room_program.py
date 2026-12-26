"""The program our own agents run in their room: ask the model, do what it wants to look at, repeat until it answers.

Who the agent is and what it knows stands in its AGENT.md, RULES.md and SKILL.md files, not here. Only Python's own library.
"""
import subprocess
import sys

LONGEST_RUN = 30  # seconds for one piece of code the model wrote
MOST_LETTERS = 20_000


def run_code(code: str) -> str:
    try:
        done = subprocess.run([sys.executable, "-I", "-B", "-u", "-c", code], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=LONGEST_RUN, cwd="/tmp")
    except subprocess.TimeoutExpired:
        return f"stopped after {LONGEST_RUN} seconds"
    except (OSError, ValueError) as e:
        return f"could not start: {type(e).__name__}"
    said = done.stdout.decode("utf-8", "replace")
    return (said if len(said) <= MOST_LETTERS else said[:MOST_LETTERS] + "\n(cut off here)") + (f"\nended with {done.returncode}" if done.returncode else "")


def main(door, task):
    reply = door.think()
    while True:
        if reply["more"]:
            for call in reply["calls"]:
                if call["inside"]:
                    door.result(call, run_code(call["args"]["code"]))
                else:
                    door.do(call)
            reply = door.think()
            continue
        wrong = door.answer()
        if not wrong:
            return
        reply = door.think("This answer can't be used. " + wrong)
