#!/usr/bin/env python3
"""P0 live-run wrapper (no-spend local glue).

Pins the corpus to the synced chaba pack copy and runs the glue call against
tony-macbook's local Ollama over ssh (its Ollama listens on localhost only and
port forwarding is administratively prohibited).

Deviation from composition_lane.glue_call(): transport (ssh + curl) and glue
model (qwen3:4b instead of qwen3:8b). The glue prompt, strict-retry suffix,
JSON contract, temperature/seed/num_predict options and scoring are unchanged.
"""
import json
import subprocess
from pathlib import Path

import structure_content as sc

sc.PACKS = Path("/home/tony/ncm-code-blocks/corpus-chaba-packs")

import composition_lane as cl  # noqa: E402
import bestofk as b  # noqa: E402

GLUE_HOST = "tony-macbook"
GLUE_MODEL = "qwen3:4b"
GLUE_REMOTE_URL = "http://127.0.0.1:11434/api/chat"


def glue_call(block, seed, strict=False):
    prompt = b.GLUE_PROMPT.format(block=block)
    if strict:
        prompt += (" CRITICAL: 'produces' MUST be a non-empty list of "
                   "artifact-kind tokens; all 7 keys required.")
    payload = {"model": GLUE_MODEL,
               "messages": [{"role": "user", "content": prompt}],
               "stream": False, "think": False, "format": "json",
               "options": {"temperature": 0, "seed": seed,
                           "num_predict": 160}}
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", GLUE_HOST,
           "curl -s --max-time 180 -X POST " + GLUE_REMOTE_URL +
           " -H 'Content-Type: application/json' --data-binary @-"]
    try:
        r = subprocess.run(cmd, input=cl.canon(payload), capture_output=True,
                           text=True, timeout=200)
        if r.returncode:
            return {"output": "", "error": "ssh failed"}
        d = json.loads(r.stdout)
        return {"output": d.get("message", {}).get("content", ""),
                "tokens_out": d.get("eval_count", 0)}
    except Exception as e:
        return {"output": "", "error": str(e)[:100]}


cl.glue_call = glue_call

if __name__ == "__main__":
    cl.main()
