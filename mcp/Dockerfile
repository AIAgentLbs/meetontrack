# Glama's automated MCP check (MEETONTRACK-229). Stdlib only; tools/list works without the app,
# tool calls answer that MeetOnTrack is not running, which is the truth inside a container.
FROM python:3.12-slim
COPY copilot/web/mcp_server.py /app/mcp_server.py
USER nobody
CMD ["python", "-u", "/app/mcp_server.py"]
