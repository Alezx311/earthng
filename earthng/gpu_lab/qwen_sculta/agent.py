"""Qwen4-35B-A3B будує деталь через Sculta (MCP) і пише звіт.

Запуск у pod після setup.sh:  python agent.py task_rim.md
Результат: /workspace/carng-parts (glb, png, sculta) і /workspace/logs/report.json
"""
import json
import os
import pathlib
import sys
import time

os.environ.setdefault("QWEN_AGENT_MAX_LLM_CALL_PER_RUN", "12")  # не більше ~10 спроб
from qwen_agent.agents import Assistant  # noqa: E402

ROOT = "/workspace/carng-parts"
LOGS = pathlib.Path("/workspace/logs")
task = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")

SYSTEM = (
    "You are a CAD modeller. Build the requested part with the Sculta MCP tools. "
    "Write Sculta-Pipe code, run it with the eval tool, read the report "
    "(WT=ok, NM=0, B=0, one connected solid, sizes in mm) and fix the code until it passes. "
    "Then export the final part to the files named in the task. Be brief between tool calls."
)
llm = {
    "model": "qwen4",
    "model_server": "http://127.0.0.1:8080/v1",
    "api_key": "EMPTY",
    "generate_cfg": {"temperature": 0.6, "top_p": 0.95, "max_tokens": 8192},
}
tools = [{"mcpServers": {"sculta": {"command": "sculta-mcp", "args": ["--root", ROOT]}}}]
bot = Assistant(llm=llm, function_list=tools, system_message=SYSTEM)

t0 = time.time()
last = []
for last in bot.run(messages=[{"role": "user", "content": task}]):
    pass
secs = round(time.time() - t0, 1)

calls = [m["function_call"] for m in last if m.get("function_call")]
LOGS.mkdir(parents=True, exist_ok=True)
(LOGS / "transcript.json").write_text(json.dumps(last, ensure_ascii=False, indent=1), encoding="utf-8")
report = {
    "seconds": secs,
    "tool_calls": len(calls),
    "tools_used": [c.get("name") for c in calls],
    "files": sorted(p.name for p in pathlib.Path(ROOT).glob("*")),
    "final_answer": next((m.get("content") for m in reversed(last)
                          if m.get("role") == "assistant" and m.get("content")), ""),
}
(LOGS / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=1))
