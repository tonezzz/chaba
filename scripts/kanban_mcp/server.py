"""Minimal stdio JSON-RPC MCP server for Kanban board ops."""
from __future__ import annotations
import json, sys, traceback
from .tools import (
    kanban_list, kanban_get, kanban_next_untriaged, kanban_close_candidates,
    kanban_comment, kanban_set_fields, kanban_create, kanban_move,
)

TOOLS = [
    {
        "name": "kanban_list",
        "description": "List Kanban cards (compact). Read-only.",
        "inputSchema": {"type":"object","properties":{
            "column":{"type":"string","default":"backlog"},
            "limit":{"type":"integer","default":100},
            "status":{"type":"string"},
            "tag":{"type":"string"},
        }},
    },
    {
        "name": "kanban_get",
        "description": "Get a Kanban card by id. Read-only.",
        "inputSchema": {"type":"object","properties":{
            "id":{"type":"string"},
            "comms":{"type":"integer","default":5},
        },"required":["id"]},
    },
    {
        "name": "kanban_next_untriaged",
        "description": "List next untriaged cards in a column (skips cards with marker comment from from_). Read-only.",
        "inputSchema": {"type":"object","properties":{
            "column":{"type":"string","default":"backlog"},
            "limit":{"type":"integer","default":20},
            "marker":{"type":"string","default":"Triage (2026-12-29):"},
            "from_":{"type":"string","default":"devin"},
        }},
    },
    {
        "name": "kanban_close_candidates",
        "description": "Read-only close-candidate scorer. NEVER closes; returns candidates with evidence. Suppresses reopened/moved-back cards.",
        "inputSchema": {"type":"object","properties":{
            "column":{"type":"string","default":"backlog"},
            "min_score":{"type":"integer","default":4},
            "limit":{"type":"integer","default":200},
        }},
    },
    {
        "name": "kanban_comment",
        "description": "Add a comment to a card. Mutation (supports dry_run).",
        "inputSchema": {"type":"object","properties":{
            "id":{"type":"string"},"text":{"type":"string"},"from_":{"type":"string","default":"devin"},"dry_run":{"type":"boolean","default":False},
        },"required":["id","text"]},
    },
    {
        "name": "kanban_set_fields",
        "description": "Set ansible/spec_verified metadata on a card. Mutation (supports dry_run).",
        "inputSchema": {"type":"object","properties":{
            "id":{"type":"string"},"from_":{"type":"string","default":"devin"},
            "ansible":{"type":"string"},"spec_verified":{"type":"string"},"reason":{"type":"string"},"dry_run":{"type":"boolean","default":False},
        },"required":["id"]},
    },
    {
        "name": "kanban_create",
        "description": "Create a Kanban card via board-api POST /card. Mutation — requires confirm=true (dry_run supported); refuses existing ids and column=done.",
        "inputSchema": {"type":"object","properties":{
            "id":{"type":"string"},
            "title":{"type":"string"},
            "brief":{"type":"string"},
            "spec":{"type":"string"},
            "column":{"type":"string","enum":["backlog","doing","review"],"default":"backlog"},
            "priority":{"type":"string","enum":["high","medium","low"]},
            "tags":{"type":"array","items":{"type":"string"}},
            "program":{"type":"string"},
            "confirm":{"type":"boolean","default":False},
            "dry_run":{"type":"boolean","default":False},
        },"required":["id","title"]},
    },
    {
        "name": "kanban_move",
        "description": "Guarded card move/close via board-cli action verbs (close|queue|move|release|claim|retry). "
                       "move requires column (backlog|doing|review|done). Requires confirm=true. "
                       "Refuses close on reopened/moved-back cards unless force=true.",
        "inputSchema": {"type":"object","properties":{
            "id":{"type":"string"},"action":{"type":"string","enum":["close","queue","move","release","claim","retry"]},
            "column":{"type":"string","enum":["backlog","doing","review","done"]},
            "from_":{"type":"string","default":"devin"},"confirm":{"type":"boolean","default":False},
            "force":{"type":"boolean","default":False},"dry_run":{"type":"boolean","default":False},
        },"required":["id","action"]},
    },
]

HANDLERS = {
    'kanban_list': kanban_list,
    'kanban_get': kanban_get,
    'kanban_next_untriaged': kanban_next_untriaged,
    'kanban_close_candidates': kanban_close_candidates,
    'kanban_comment': kanban_comment,
    'kanban_set_fields': kanban_set_fields,
    'kanban_create': kanban_create,
    'kanban_move': kanban_move,
}


def _respond(id_, result=None, error=None):
    msg = {"jsonrpc": "2.0", "id": id_}
    if error is not None:
        msg["error"] = {"code": -32000, "message": str(error)}
    else:
        msg["result"] = result
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle(msg):
    id_ = msg.get('id')
    method = msg.get('method')
    params = msg.get('params') or {}
    if method == 'initialize':
        return _respond(id_, {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "kanban-mcp", "version": "0.1.0"},
        })
    if method == 'notifications/initialized':
        return None
    if method == 'tools/list':
        return _respond(id_, {"tools": TOOLS})
    if method == 'tools/call':
        name = params.get('name')
        args = params.get('arguments') or {}
        fn = HANDLERS.get(name)
        if not fn:
            return _respond(id_, error=f'unknown tool: {name}')
        try:
            res = fn(**args)
            return _respond(id_, {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=2)}]})
        except TypeError as e:
            return _respond(id_, error=f'bad args: {e}')
        except Exception as e:
            return _respond(id_, error=f'{e}\n{traceback.format_exc(limit=3)}')
    if method == 'ping':
        return _respond(id_, {})
    # ignore unknown notifications
    if id_ is not None:
        return _respond(id_, error=f'unknown method: {method}')
    return None


def main():
    for line in sys.stdin:
        line=line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        handle(msg)

if __name__ == '__main__':
    main()
