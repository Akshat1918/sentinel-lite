"""WebSocket broadcast manager with optional per-connection service scoping."""
import asyncio
import json


class WSManager:
    def __init__(self):
        self.connections = {}  # ws -> set(service_id) or None (all, internal use only)
        self.loop = None
        self.queue = None
        self.task = None

    def attach_loop(self, loop):
        self.loop = loop
        self.queue = asyncio.Queue(maxsize=4000)
        if self.task is None:
            self.task = loop.create_task(self._broadcaster())

    async def _broadcaster(self):
        while True:
            msg = await self.queue.get()
            if not self.connections:
                continue
            data = msg["data"]
            sid = msg.get("service_id")
            dead = []
            for ws, allowed in list(self.connections.items()):
                try:
                    if allowed is not None and sid is not None and sid not in allowed:
                        continue
                    await ws.send_text(data)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self.connections.pop(ws, None)

    async def connect(self, ws, allowed_service_ids=None):
        await ws.accept()
        self.connections[ws] = set(allowed_service_ids) if allowed_service_ids is not None else None

    def disconnect(self, ws):
        self.connections.pop(ws, None)

    def set_allowed(self, ws, allowed_service_ids):
        if ws in self.connections:
            self.connections[ws] = set(allowed_service_ids)

    def publish(self, message: dict):
        if self.loop is None or self.queue is None:
            return
        try:
            sid = None
            payload = message.get("data")
            if isinstance(payload, dict):
                sid = payload.get("service_id")
            data = json.dumps(message, default=str)
            self.loop.call_soon_threadsafe(self._put, {"data": data, "service_id": sid})
        except Exception:
            pass

    def _put(self, item):
        try:
            self.queue.put_nowait(item)
        except asyncio.QueueFull:
            pass


ws_manager = WSManager()
