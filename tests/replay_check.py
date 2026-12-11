"""Replay check: a duel can be replayed exactly from its seed + the answers given (host crash recovery).

  py tests/replay_check.py <duel-engine.exe> <cards.cdb> <CardScripts.zip> [games] [seed] [views]

views: "split" (online, per-player events), "all", or "both" (default: every game once in each view).

1. Record: one engine process plays random duels (tests/selfplay.py's random player; the decks in tests/decks, every
   ordered pairing, mirrors included) and keeps every command sent (start, each answer, including illegal ones the
   engine asked again for, surrenders) and every line the engine printed. A third of the games start without a seed
   and take the one "started" echoes (what a host does when it doesn't pick the seed); the rest send a full 64-bit
   seed as decimal strings, which "started" must echo back unchanged.
2. Replay: a second, fresh engine process replays every duel in reverse order (other memory layout, other timing) by
   writing the recorded commands blind: it never looks at a prompt. Every other replay sends the seed as JSON numbers
   instead of strings. Each duel ends with a resync of both players (the final board, in full).
3. A duel matches when the two output streams are identical, line for line. Fails if any duel doesn't match. A
   mismatch is also compared with each run of "effect ended" messages sorted, to tell "same duel, messages in another
   order" from a duel that went differently. REPLAY_DUMP=<folder> writes both streams of each mismatch there.
REPLAY_ENGINE=<program or library> replays with another build than the one that recorded (e.g. the library, mdd.dll /
libmdd.so / libmdd.dylib, which tests/libengine.py runs in-process): every line must still be identical.
tests/parity.py imports record() from here.
"""
import json, os, random, sys, threading, time
from itertools import product

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import selfplay   # answer() (the random player)
import libengine  # the program or the library

ENG = CDB = ZIP = None
GAMES, SEED, VIEWS = 60, 1, ["split", "all"]
DUMP = os.environ.get("REPLAY_DUMP")   # folder: write both streams of each duel that doesn't match
REPLAY_ENG = os.environ.get("REPLAY_ENGINE")   # replay with this build instead of ENG


def configure(argv):
    global ENG, CDB, ZIP, GAMES, SEED, VIEWS
    ENG, CDB, ZIP = argv[1:4]
    GAMES = int(argv[4]) if len(argv) > 4 else 60
    SEED = int(argv[5]) if len(argv) > 5 else 1
    view = argv[6] if len(argv) > 6 else "both"
    VIEWS = ["split", "all"] if view == "both" else [view]

DECKDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "decks")
DECKS = [(n[:-5], json.load(open(os.path.join(DECKDIR, n)))) for n in sorted(os.listdir(DECKDIR)) if n.endswith(".json")]
PAIRS = list(product(range(len(DECKS)), repeat=2))


class Engine:
    def __init__(self, path=None):
        self.p = libengine.start(path or ENG)
        self.send({"cmd": "init", "cdb": CDB, "scripts": ZIP})
        r = json.loads(self.line())
        assert r.get("ev") == "ready", r
        self.ready = r

    def send(self, o): self.p.stdin.write(json.dumps(o) + "\n"); self.p.stdin.flush()

    def line(self):
        s = self.p.stdout.readline()
        if not s: raise SystemExit("engine exited")
        return s.rstrip("\n")

    def quit(self):
        self.send({"cmd": "quit"}); self.p.wait(10)


def done_marker(tag): return {"cmd": "cards", "codes": [], "id": tag}   # a harmless command whose answer ends a duel's stream


def record(eng, g, view, players, seed4):
    """Plays one duel with the random player. Returns (commands sent, lines printed, problems, stats)."""
    rng = random.Random(SEED * 1000 + g)
    selfplay.decks = players   # announce_card picks from these
    cmds, lines, problems = [], [], []
    def cmd(o): cmds.append(o); eng.send(o)
    start = {"cmd": "start", "players": players, "view": view}
    if seed4 is not None: start["seed"] = [str(x) for x in seed4]
    cmd(start)
    st = {"tries": 0, "acts": 0}
    t0, k, turns, retries = time.time(), 0, 0, 0
    while True:
        s = eng.line(); lines.append(s)
        e = json.loads(s)
        ev = e.get("ev")
        if ev == "started":
            if seed4 is not None and e.get("seed") != start["seed"]: problems.append(f"started echoed {e.get('seed')}, sent {start['seed']}")
            start["seed"] = e.get("seed")   # what the replay sends (a host that didn't pick the seed logs this one)
        elif ev == "msg" and e["msg"]["t"] == "new_turn" and e.get("to", 0) == 0: turns += 1; st["acts"] = 0
        elif ev in ("prompt", "retry"):
            pr = e["prompt"]
            if ev == "retry":
                retries += 1; st["tries"] += 1
                if st["tries"] == 50: problems.append(f"stuck on {pr['t']}")
            else: st["tries"] = 0; k += 1
            if turns > 60 or k > 6000 or time.time() - t0 > 120:   # random players can stall; call it
                cmd({"cmd": "surrender", "player": pr["player"]}); continue
            cmd({"cmd": "respond", "player": pr["player"], "answer": selfplay.answer(rng, pr, st)})
        elif ev == "end":
            for v in (0, 1): cmd({"cmd": "resync", "player": v})
            tag = f"done-{g}-{view}"
            cmd(done_marker(tag))
            while True:
                s = eng.line(); lines.append(s)
                e = json.loads(s)
                if e.get("ev") == "cards" and e.get("id") == tag: break
            return cmds, lines, problems, {"turns": turns, "prompts": k, "retries": retries, "secs": time.time() - t0}
        elif ev == "error":
            problems.append(e["error"])
            if len(lines) == 1: raise SystemExit(f"start failed: {e['error']}")


def replay(eng, cmds):
    """Writes every command at once (from a thread, so a full pipe can't block us) and reads the engine's lines up to
    the end marker. Nothing here looks at a prompt."""
    tag = cmds[-1]["id"]
    w = threading.Thread(target=lambda: [eng.send(c) for c in cmds], daemon=True)
    t0 = time.time()
    w.start()
    lines = []
    while True:
        s = eng.line(); lines.append(s)
        if f'"id":"{tag}"' in s and json.loads(s).get("ev") == "cards": break
    w.join()
    return lines, time.time() - t0


def removal(s):
    """An "effect ended" message (hint removed / counter removed): the core sends a batch of these in the order it
    keeps effects in memory (pointer order), which differs from process to process."""
    if '"ev":"msg"' not in s: return False
    m = json.loads(s)["msg"]
    return (m["t"] in ("player_hint", "card_hint") and m.get("type") == 7) or m["t"] == "remove_counter"


def order_free(lines):
    """The stream with every run of consecutive removal messages sorted (diagnostic: "same duel, other order")."""
    out, run = [], []
    for s in lines + [""]:
        if s and removal(s): run.append(s); continue
        out += sorted(run); run = []
        if s: out.append(s)
    return out


def first_diff(a, b):
    for i in range(max(len(a), len(b))):
        x = a[i] if i < len(a) else "<none>"
        y = b[i] if i < len(b) else "<none>"
        if x != y: return i, x, y
    return None


def main():
    configure(sys.argv)
    seeder = random.Random(SEED)
    games = []   # (game, view, deck names, commands, lines, stats)
    problems = []
    eng = Engine()
    print("ready:", eng.ready)
    t0 = time.time()
    for g in range(GAMES):
        a, b = PAIRS[g % len(PAIRS)]
        players = [DECKS[a][1], DECKS[b][1]]
        names = f"{DECKS[a][0]} vs {DECKS[b][0]}"
        for view in VIEWS:
            seed4 = None if g % 3 == 0 else [seeder.getrandbits(64) for _ in range(4)]
            cmds, lines, pr, stats = record(eng, g, view, players, seed4)
            problems += [f"game {g} ({view}): {x}" for x in pr]
            games.append((g, view, names, cmds, lines, stats))
            end = next((e for e in map(json.loads, lines) if e.get("ev") == "end"), {})
            print(f"game {g:3} {view:5} {names:22} winner={end.get('winner')} reason={end.get('reason')} turns={stats['turns']} "
                  f"answers={sum(c['cmd'] == 'respond' for c in cmds)} retries={stats['retries']} lines={len(lines)} {stats['secs']:.1f}s")
    eng.quit()
    print(f"recorded {len(games)} duels in {time.time() - t0:.0f}s")

    eng = Engine(REPLAY_ENG)   # fresh process: what a restarted host would run
    if REPLAY_ENG: print("replaying with", REPLAY_ENG, eng.ready)
    matched, order_only, slow = 0, 0, []
    for i, (g, view, names, cmds, lines, stats) in enumerate(reversed(games)):
        cmds = json.loads(json.dumps(cmds))
        if i % 2 == 1: cmds[0]["seed"] = [int(x) for x in cmds[0]["seed"]]   # the same seed as JSON numbers
        got, secs = replay(eng, cmds)
        slow.append((secs, sum(c["cmd"] == "respond" for c in cmds), g, view))
        d = first_diff(lines, got)
        if d is None: matched += 1; continue
        if DUMP:
            for tag, ls in (("recorded", lines), ("replayed", got)):
                open(os.path.join(DUMP, f"g{g}-{view}-{tag}.jsonl"), "w", encoding="utf-8").write("\n".join(ls) + "\n")
        k, x, y = d
        d2 = first_diff(order_free(lines), order_free(got))
        if d2 is None:
            order_only += 1
            problems.append(f"game {g} ({view}, {names}): same duel, but removal messages in another order (first at line {k}):\n"
                            f"      recorded: {x[:300]}\n      replayed: {y[:300]}")
            continue
        k, x, y = d2
        problems.append(f"game {g} ({view}, {names}, seed as {'numbers' if i % 2 else 'strings'}): replay DIVERGES at line {k} of {len(lines)}:\n"
                        f"      recorded: {x[:600]}\n      replayed: {y[:600]}")
    eng.quit()

    total = len(games)
    secs = sorted(slow, reverse=True)
    print(f"\nreplayed {total} duels: {matched} of {total} identical ({100.0 * matched / max(1, total):.1f}%), "
          f"{order_only} the same duel with removal messages in another order, {total - matched - order_only} diverged")
    print(f"replay time: total {sum(s for s, *_ in slow):.1f}s, longest {secs[0][0]:.2f}s ({secs[0][1]} answers, game {secs[0][2]} {secs[0][3]})")
    for x in problems[:40]: print("PROBLEM:", x)
    sys.exit(1 if problems or matched != total else 0)


if __name__ == "__main__":
    main()
