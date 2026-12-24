from app.api.gateway import create_app
from app.execution.service import handle

app = create_app(handle)
