#!/usr/bin/env python3
"""SENTRA BLE gateway: phone --BLE--> this device --LAN--> hub.

Runs on a Raspberry Pi (BlueZ) or on a Windows/macOS laptop with Bluetooth, as a stand-in for the Pi.

  pip install -r requirements.txt
  python3 ble_gateway.py --hub http://<hub-ip>:5080

Protocol: shared/protocols/ble-gateway.md. Envelopes arrive already signed by the phone; this script never changes them.
"""
import argparse
import asyncio
import base64
import json
import logging
import os
import sys
import threading
import time

from bless import BlessServer, GATTAttributePermissions, GATTCharacteristicProperties

from frames import DOWN_HEADER, HubForwarder, Outbox, Reassembler, downlink_frames, result

SERVICE = "39530001-996d-4089-838b-bbf647d690c1"
INBOX = "39530002-996d-4089-838b-bbf647d690c1"
RESULT = "39530003-996d-4089-838b-bbf647d690c1"
DOWNLINK = "39530004-996d-4089-838b-bbf647d690c1"  # phone writes [after:u32][chunk:u16], gateway notifies frames
HUB_KEY = "39530006-996d-4089-838b-bbf647d690c1"  # read: hub public key (PEM), so phones can verify downlink offline
RETRY_S = 10
PUSH_MIN_CHUNK = 176  # fits an MTU of 185 (iPhone, older Androids); Android asks for 517

log = logging.getLogger("sentra-gw")


async def main(a):
    loop = asyncio.get_running_loop()
    here = os.path.dirname(os.path.abspath(__file__))
    forwarder = HubForwarder(a.hub, a.name, os.path.join(here, "queue.jsonl"))
    reassembler = Reassembler()
    server = BlessServer(name=a.name, loop=loop)

    def notify(payload: bytes):
        server.get_characteristic(RESULT).value = bytearray(payload)
        server.update_value(SERVICE, RESULT)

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

    outbox = None
    if a.key:
        with open(a.key) as f:
            outbox = Outbox(a.hub, base64.b64decode(f.read().strip()), a.key_id, a.event)

    def notify_down(payload: bytes):
        server.get_characteristic(DOWNLINK).value = bytearray(payload)
        server.update_value(SERVICE, DOWNLINK)

    down_lock = asyncio.Lock()  # one transfer at a time, or the phone gets interleaved frames
    push_chunk = []  # smallest chunk any phone asked for; set once a phone listens, so new messages are pushed

    async def send_down(after: int, chunk: int):
        if outbox and after > outbox.cursor:
            after = 0  # hub database was reset: the phone's cursor is from the old one
        async with down_lock:
            frames = downlink_frames(outbox.entries if outbox else [], after, chunk)
            for frame in frames:
                notify_down(frame)
                await asyncio.sleep(0.03)  # BlueZ can merge notifications sent back to back
        if len(frames) > 1:
            log.info("downlink  %d frame(s) after seq %d", len(frames) - 1, after)

    def on_write(characteristic, value, **kwargs):
        uuid = str(characteristic.uuid).lower()
        if uuid == DOWNLINK and len(value) >= 6:
            after, chunk = int.from_bytes(value[0:4], "big"), int.from_bytes(value[4:6], "big")
            chunk = max(1, chunk - DOWN_HEADER)
            # floor: one device with a tiny MTU (e.g. a laptop test) must not shrink pushes for every phone until
            # restart; such a device still gets whole messages on its own pull, which uses its chunk
            push_chunk[:] = [min(push_chunk + [max(chunk, PUSH_MIN_CHUNK)])]
            asyncio.run_coroutine_threadsafe(send_down(after, chunk), loop)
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
                                        GATTCharacteristicProperties.write | GATTCharacteristicProperties.notify,
                                        None, GATTAttributePermissions.writeable | GATTAttributePermissions.readable)
    await server.add_new_characteristic(SERVICE, HUB_KEY, GATTCharacteristicProperties.read, None,
                                        GATTAttributePermissions.readable)
    await server.start()
    log.info("advertising '%s' (service %s), forwarding to %s", a.name, SERVICE, a.hub)

    if outbox:
        def poll_forever():
            while not server.get_characteristic(HUB_KEY).value:
                try:
                    server.get_characteristic(HUB_KEY).value = bytearray(outbox.hub_key_pem().encode())
                    log.info("hub key loaded for phones")
                except Exception as ex:
                    log.warning("hub key unavailable (%s), retrying", ex)
                    time.sleep(3)
            while True:
                try:
                    before = outbox.cursor
                    new = outbox.poll_once()
                    if new:
                        log.info("downlink  %d new envelope(s) from the hub (seq %d)", len(new), outbox.cursor)
                        if push_chunk:  # push right away to phones that keep a connection open
                            asyncio.run_coroutine_threadsafe(send_down(before, push_chunk[0]), loop)
                except Exception as ex:  # hub down or slow: keep trying
                    if "timed out" in str(ex):
                        continue  # long-poll ended with nothing new: ask again at once
                    log.warning("downlink  hub unreachable (%s)", ex)
                    time.sleep(3)
        threading.Thread(target=poll_forever, daemon=True).start()
    else:
        log.info("downlink off: pass --key to deliver hub messages to phones")

    while True:  # store-and-forward: retry what the hub could not take
        await asyncio.sleep(RETRY_S)
        sent = await loop.run_in_executor(None, forwarder.retry_queue)
        if sent:
            log.info("delivered %d queued envelope(s) to the hub", sent)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--hub", default="http://localhost:5080", help="hub base URL")
    p.add_argument("--name", default="SENTRA-GW", help="BLE name and gateway_id sent to the hub")
    p.add_argument("--key", help="file with the gateway's base64 HMAC key; enables downlink (hub -> phones)")
    p.add_argument("--key-id", default="pi1")
    p.add_argument("--event", default="00000000-0000-0000-0000-000000000001", help="event id to relay")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S", stream=sys.stdout)
    try:
        asyncio.run(main(args))
    except KeyboardInterrupt:
        pass
