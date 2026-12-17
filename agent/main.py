from contextlib import asynccontextmanager
from fastapi import FastAPI

from api.chat import router as chat_router
import utils.graph as graph_module
from utils.rag import build_index


@asynccontextmanager
async def lifespan(app: FastAPI):
    await graph_module.init_graph()
    print("知识库片段数:", build_index())
    yield


app = FastAPI(title="sa-agent", lifespan=lifespan)
app.include_router(chat_router)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=9000)
