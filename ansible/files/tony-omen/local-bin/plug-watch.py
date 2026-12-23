#!/usr/bin/env python3
"""plug-watch — attribute switch.plug_tv state changes to their caller.

HA does not log which client issued a service call, so on every plug_tv
state change we snapshot the event bus context: the call_service record
whose context matches this state change (or its parent). Also logs
call_service events that touch plug_tv directly.
Log: ~/.local/share/plug-watch.log
"""
import asyncio, json, time, os
import aiohttp

HA = "http://127.0.0.1:8123"
TOKEN = open("/home/tony/.config/secrets/home-assistant-token.env")\
    .read().split("HA_LONG_LIVED_TOKEN=")[1].splitlines()[0].strip()
LOG = os.path.expanduser("~/.local/share/plug-watch.log")
TRIG = {"switch.plug_tv"}


def say(msg):
    line = "%s %s" % (time.strftime("%F %T"), msg)
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


async def main():
    eid = 0
    pending = {}
    while True:
        try:
            async with aiohttp.ClientSession() as sess:
                async with sess.ws_connect("%s/api/websocket" % HA) as ws:
                    r0 = await ws.receive_json()   # auth_required
                    if r0.get("type") != "auth_required":
                        say("unexpected hello: %s" % r0)
                        await asyncio.sleep(10)
                        continue
                    await ws.send_json({"type": "auth", "access_token": TOKEN})
                    r = await ws.receive_json()
                    if r.get("type") != "auth_ok":
                        say("auth failed: %s" % r)
                        await asyncio.sleep(10)
                        continue
                    eid += 1
                    await ws.send_json({"id": eid, "type": "subscribe_events",
                                        "event_type": "call_service"})
                    await ws.receive_json()
                    eid += 1
                    await ws.send_json({"id": eid, "type": "subscribe_events",
                                        "event_type": "state_changed"})
                    await ws.receive_json()
                    say("subscribed")
                    async for msg in ws:
                        if msg.type != aiohttp.WSMsgType.TEXT:
                            break
                        m = json.loads(msg.data)
                        if m.get("type") != "event":
                            continue
                        ev = m["event"]
                        et = ev.get("event_type")
                        ctx = ev.get("context") or {}
                        cid = ctx.get("id")
                        uid = (ctx.get("user_id") or "")[:8]
                        par = ctx.get("parent_id")
                        if et == "call_service":
                            d = ev.get("data", {})
                            desc = "%s.%s %s" % (d.get("domain"), d.get("service"),
                                                 d.get("service_data"))
                            pending[cid] = desc
                            if len(pending) > 5000:
                                pending.clear()
                            if "plug_tv" in str(d.get("service_data", "")):
                                say("CALL %s ctx=%s user=%s" % (desc, cid, uid))
                        elif et == "state_changed":
                            d = ev.get("data", {})
                            if d.get("entity_id") in TRIG:
                                ns = (d.get("new_state") or {}).get("state")
                                via = pending.get(par or cid, "?")
                                say("STATE %s -> %s ctx=%s parent=%s user=%s via=%s"
                                    % (d.get("entity_id"), ns, cid, par, uid, via))
        except Exception as e:
            say("error: %s" % e)
            await asyncio.sleep(10)


asyncio.run(main())
