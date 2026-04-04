from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from ecosystem.memory.knowledge import KnowledgeBase
from ecosystem.runtime.orchestrator import run_turn
from ecosystem.observability.events import register_callback

app = FastAPI(title="Autonomous AI Ecosystem API", version="1.0.0")


class ConnectionManager:
    def __init__(self):
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        stale_connections: list[WebSocket] = []
        for connection in list(self.active_connections):
            try:
                await connection.send_json(message)
            except Exception:
                stale_connections.append(connection)

        for connection in stale_connections:
            self.disconnect(connection)


manager = ConnectionManager()


# Log bridge: register a callback to broadcast events as logs
async def event_broadcast_callback(event: dict):
    await manager.broadcast({
        "type": "log",
        "kind": event["kind"],
        "payload": event["payload"]
    })

register_callback(event_broadcast_callback)


class ChatRequest(BaseModel):
    message: str


class ChatResponse(BaseModel):
    content: str
    model: str
    mode: str
    intent: str


class KnowledgeHitResponse(BaseModel):
    path: str
    zone: str
    source: str
    score: float


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}




@app.get("/")
async def root():
    return RedirectResponse(url="/dashboard/index.html")


@app.post("/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest) -> ChatResponse:
    result = await run_turn(payload.message)
    # Broadcast stats to the dashboard pulse
    await manager.broadcast({
        "type": "turn_completed",
        "mode": result["mode"],
        "intent": result["intent"],
        "model": result["model"],
        "complexity": result["complexity"]
    })
    return ChatResponse(
        content=result["content"],
        model=result["model"],
        mode=result["mode"],
        intent=result["intent"],
    )


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)


@app.get("/knowledge/status")
async def knowledge_status() -> dict:
    kb = KnowledgeBase()
    return kb.status()


@app.get("/knowledge/search", response_model=list[KnowledgeHitResponse])
async def knowledge_search(query: str = Query(..., min_length=3)) -> list[KnowledgeHitResponse]:
    kb = KnowledgeBase()
    hits = kb.search(query)
    return [
        KnowledgeHitResponse(path=hit.path, zone=hit.zone, source=hit.source, score=hit.score)
        for hit in hits
    ]


app.mount("/dashboard", StaticFiles(directory="static"), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
