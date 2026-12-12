#!/usr/bin/env python3
"""SENTRA BLE gateway: phone --BLE--> this device --LAN--> hub.

Runs on a Raspberry Pi (BlueZ) or on a Windows/macOS laptop with Bluetooth, as a stand-in for the Pi.

  pip install -r requirements.txt
  python3 ble_gateway.py --hub http://<hub-ip>:5080

Protocol: shared/protocols/ble-gateway.md. Envelopes arrive already signed by the phone; this script never changes them.
"""
import argparse
import asyncio
import json
import logging
import os
import sys

from bless import BlessServer, GATTAttributePermissions, GATTCharacteristicProperties

from frames import HubForwarder, Reassembler, result

SERVICE = "39530001-996d-4089-838b-bbf647d690c1"
INBOX = "39530002-996d-4089-838b-bbf647d690c1"
RESULT = "39530003-996d-4089-838b-bbf647d690c1"
RETRY_S = 10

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

    def on_write(characteristic, value, **kwargs):
        if str(characteristic.uuid).lower() != INBOX:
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
    await server.start()
    log.info("advertising '%s' (service %s), forwarding to %s", a.name, SERVICE, a.hub)

    while True:  # store-and-forward: retry what the hub could not take
        await asyncio.sleep(RETRY_S)
        sent = await loop.run_in_executor(None, forwarder.retry_queue)
        if sent:
            log.info("delivered %d queued envelope(s) to the hub", sent)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--hub", default="http://localhost:5080", help="hub base URL")
    p.add_argument("--name", default="SENTRA-GW", help="BLE name and gateway_id sent to the hub")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S", stream=sys.stdout)
    try:
        asyncio.run(main(args))
    except KeyboardInterrupt:
        pass
