#!/usr/bin/env python3
"""SENTRA BLE gateway: phones <--BLE--> this device <--LAN--> hub.

Runs on a Raspberry Pi (BlueZ) or on a Windows/macOS laptop with Bluetooth, as a stand-in for the Pi.

  pip install -r requirements.txt
  python3 ble_gateway.py --hub http://<hub-ip>:5080 --key-file gateway.key

Up: phones write signed envelopes, the gateway forwards them unchanged to the hub.
Down: the gateway long-polls the hub outbox (assignments, incident updates, messages, signed by the hub)
and broadcasts them over BLE; phones verify the hub signature themselves.
Protocol: shared/protocols/ble-gateway.md and shared/protocols/gateway.md.
"""
import argparse
import asyncio
import json
import logging
import os
import sys

from bless import BlessServer, GATTAttributePermissions, GATTCharacteristicProperties

import base64

from downlink import DownlinkBuffer, HubDownlink, downlink_record, pull_once, split
from frames import HubForwarder, Reassembler, result

SERVICE = "39530001-996d-4089-838b-bbf647d690c1"
INBOX = "39530002-996d-4089-838b-bbf647d690c1"
RESULT = "39530003-996d-4089-838b-bbf647d690c1"
DOWNLINK = "39530004-996d-4089-838b-bbf647d690c1"
SYNC = "39530005-996d-4089-838b-bbf647d690c1"
HUB_KEY = "39530006-996d-4089-838b-bbf647d690c1"
EVENT_ID = "00000000-0000-0000-0000-000000000001"
RETRY_S = 10
FRAME_SIZE = 180          # safe below the MTU most phones negotiate; the phone reassembles by header
FRAME_GAP_S = 0.02        # small gap so notifications are not dropped

log = logging.getLogger("sentra-gw")


async def main(a):
    loop = asyncio.get_running_loop()
    here = os.path.dirname(os.path.abspath(__file__))
    forwarder = HubForwarder(a.hub, a.name, os.path.join(here, "queue.jsonl"))
    reassembler = Reassembler()
    server = BlessServer(name=a.name, loop=loop)
    buffer = DownlinkBuffer(os.path.join(here, "downlink.jsonl"))
    hub = HubDownlink(a.hub, EVENT_ID, a.key_id, base64.b64decode(open(a.key_file).read().strip())) if a.key_file else None
    down_tid = [0]
    send_lock = asyncio.Lock()

    def notify(payload: bytes):
        server.get_characteristic(RESULT).value = bytearray(payload)
        server.update_value(SERVICE, RESULT)

    async def broadcast(entries):
        """Sends {"seq", "envelope"} records on `downlink`, framed; every subscribed phone receives them."""
        async with send_lock:
            for seq, env in entries:
                down_tid[0] = (down_tid[0] + 1) & 0xFFFF
                for frame in split(downlink_record(seq, env), down_tid[0], FRAME_SIZE):
                    server.get_characteristic(DOWNLINK).value = bytearray(frame)
                    server.update_value(SERVICE, DOWNLINK)
                    await asyncio.sleep(FRAME_GAP_S)
                log.info("down      %s seq=%s %s", env.get("type"), seq, env.get("message_id"))

    async def pull_loop():
        if hub is None:
            log.warning("no --key-file: downlink disabled (phones will not receive assignments)")
            return
        while True:
            try:
                pem = await loop.run_in_executor(None, hub.hub_key_pem)
                server.get_characteristic(HUB_KEY).value = bytearray(pem.encode())
                break
            except Exception as ex:
                log.warning("hub key: %s, retrying", ex)
                await asyncio.sleep(RETRY_S)
        log.info("downlink from hub, cursor %d", buffer.cursor)
        while True:
            try:
                fresh = await loop.run_in_executor(None, pull_once, hub, buffer, frozenset(forwarder.carried_up))
                if fresh:
                    await broadcast(fresh)
            except Exception as ex:
                log.warning("downlink: %s, retrying", ex)
                await asyncio.sleep(RETRY_S)

    async def handle(envelope_bytes: bytes):
        try:
            envelope = json.loads(envelope_bytes.decode("utf-8"))
            mid = envelope["message_id"]
        except (UnicodeDecodeError, ValueError, KeyError, TypeError):
            log.warning("bad_json (%d bytes)", len(envelope_bytes))
            notify(result(None, "rejected", "bad_json"))
            return
        outcome, reason = await loop.run_in_executor(None, forwarder.forward, envelope)
        log.info("%-9s %s %s %s", outcome, envelope.get("type"), mid, reason or "")
        notify(result(mid, outcome, reason))

    def on_write(characteristic, value, **kwargs):
        uuid = str(characteristic.uuid).lower()
        if uuid == SYNC:
            # a phone asks for everything after the last seq it has (it was out of range, or just connected)
            try:
                after = int(json.loads(bytes(value).decode("utf-8")).get("after", 0))
            except (ValueError, AttributeError, UnicodeDecodeError):
                return
            asyncio.run_coroutine_threadsafe(broadcast(buffer.after(after)), loop)
            return
        if uuid != INBOX:
            return
        characteristic.value = value
        try:
            whole = reassembler.add(bytes(value))
        except ValueError:
            log.warning("bad_frame (%d bytes)", len(value))
            loop.call_soon_threadsafe(notify, result(None, "rejected", "bad_frame"))
            return
        if whole is not None:
            asyncio.run_coroutine_threadsafe(handle(whole), loop)

    def on_read(characteristic, **kwargs):
        return characteristic.value

    server.read_request_func = on_read
    server.write_request_func = on_write
    await server.add_new_service(SERVICE)
    await server.add_new_characteristic(SERVICE, INBOX, GATTCharacteristicProperties.write, None,
                                        GATTAttributePermissions.writeable)
    await server.add_new_characteristic(SERVICE, RESULT,
                                        GATTCharacteristicProperties.notify | GATTCharacteristicProperties.read,
                                        None, GATTAttributePermissions.readable)
    await server.add_new_characteristic(SERVICE, DOWNLINK,
                                        GATTCharacteristicProperties.notify | GATTCharacteristicProperties.read,
                                        None, GATTAttributePermissions.readable)
    await server.add_new_characteristic(SERVICE, SYNC, GATTCharacteristicProperties.write, None,
                                        GATTAttributePermissions.writeable)
    await server.add_new_characteristic(SERVICE, HUB_KEY, GATTCharacteristicProperties.read, None,
                                        GATTAttributePermissions.readable)
    await server.start()
    log.info("advertising '%s' (service %s), hub %s", a.name, SERVICE, a.hub)
    asyncio.ensure_future(pull_loop())

    while True:  # store-and-forward: retry what the hub could not take
        await asyncio.sleep(RETRY_S)
        sent = await loop.run_in_executor(None, forwarder.retry_queue)
        if sent:
            log.info("delivered %d queued envelope(s) to the hub", sent)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--hub", default="http://localhost:5080", help="hub base URL")
    p.add_argument("--name", default="SENTRA-GW", help="BLE name and gateway_id sent to the hub")
    p.add_argument("--key-file", help="base64 gateway key (the hub's Gateway:Keys:<key-id>); enables the downlink")
    p.add_argument("--key-id", default="pi1", help="key id configured on the hub")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S", stream=sys.stdout)
    try:
        asyncio.run(main(args))
    except KeyboardInterrupt:
        pass
