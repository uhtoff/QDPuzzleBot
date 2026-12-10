"""THROWAWAY spike: relay penpa grid edits between browsers. One grid, in memory."""
import asyncio, json, pathlib
from quart import Quart, websocket, send_from_directory

ROOT = pathlib.Path(__file__).parent / "penpa"  # penpa-edit's docs/ folder, with sync_bridge.js in js/
app = Quart(__name__, static_folder=None)
state = {"base": None, "ops": {}}
clients: set[asyncio.Queue] = set()

@app.route("/")
async def index():
    return await send_from_directory(ROOT, "index.html")

@app.route("/<path:p>")
async def static_file(p):
    return await send_from_directory(ROOT, p)

@app.route("/reset")
async def reset():
    state["base"], state["ops"] = None, {}
    return "reset\n"

def broadcast(msg, skip=None):
    out = json.dumps(msg)
    for q in clients:
        if q is not skip:
            q.put_nowait(out)

@app.websocket("/ws")
async def ws():
    q: asyncio.Queue = asyncio.Queue()
    clients.add(q)
    await websocket.send(json.dumps({"t": "init", **state, "peers": len(clients)}))
    broadcast({"t": "peers", "peers": len(clients)}, skip=q)

    async def sender():
        while True:
            await websocket.send(await q.get())
    task = asyncio.ensure_future(sender())
    try:
        while True:
            msg = json.loads(await websocket.receive())
            if msg["t"] == "base":
                state["base"], state["ops"] = msg["base"], dict(msg["ops"])
            elif msg["t"] == "ops":
                state["ops"].update(msg["ops"])
            else:
                continue
            broadcast(msg, skip=q)
    finally:
        clients.discard(q)
        task.cancel()
        broadcast({"t": "peers", "peers": len(clients)})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8765)
