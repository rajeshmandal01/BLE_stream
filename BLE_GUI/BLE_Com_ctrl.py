from bleak import BleakClient, BleakScanner
import asyncio
import threading
import time
from tkinter import messagebox

SERVICE_UUID = "12345678-1234-1234-1234-1234567890ab"
CHAR_UUID = "abcdefab-1234-5678-1234-abcdefabcdef"

class BLECtrl:
    def __init__(self):
        self.device = None
        self.client = None
        self.threading = False

    async def connect(self):
        print("[BLE] Scanning for ESP...")
        devices = await BleakScanner.discover()
        print("[BLE] Found devices:")
        for d in devices:
            print(f"  - {d.name or 'None'} / {d.address}")

        for d in devices:
            if d.name and ("ESP" in d.name):
                self.device = d
                break

        if self.device is None:
            print("❌ ESP BLE device not found!")
            return False

        self.client = BleakClient(self.device)
        await self.client.connect()
        print(f"[BLE] ✅ Connected to {self.device.name}")
        return True

    async def _sync_process(self, gui):
        connected = await self.connect()
        if not connected:
            messagebox.showerror("BLE Error", "ESP BLE device not found!")
            return

        print("[BLE] Sending sync request...")

        response_received = asyncio.Event()  # ✅ Use Event to wait for sync response

        def sync_handler(sender, data):
            msg = data.decode("utf-8").strip()
            print("[BLE RX]", msg)
            if "#!#" in msg:
                try:
                    ch = int(msg.split("#")[2])
                    gui.conn.sync_status["text"] = "OK"
                    gui.conn.sync_status["fg"] = "green"
                    gui.conn.ch_status["text"] = str(ch)
                    gui.conn.ch_status["fg"] = "green"
                    gui.data.SynchChannel = ch
                    gui.data.GenChannels()
                    print(gui.data.Channels,gui.data.YData)
                    gui.data.buildYdata()
                    gui.data.buildYdata()
                    print(f"[SYNC] YData initialized with {len(gui.data.YData)} channels")
                    print("[SYNC] Channels:", gui.data.Channels)
                    gui.data.FileNameFunc()
                    gui.conn.btn_start_stream["state"] = "active"
                    self.threading = False
                    response_received.set()  # ✅ Signal that response was received
                except Exception as e:
                    print("[BLE SYNC ERROR]", e)

        await self.client.start_notify(CHAR_UUID, sync_handler)
        await self.client.write_gatt_char(CHAR_UUID, b"#?#\n")

        try:
            await asyncio.wait_for(response_received.wait(), timeout=3.0)
        except asyncio.TimeoutError:
            print("❌ Sync timeout: No response received.")
            messagebox.showerror("BLE Timeout", "No sync response from ESP.")

        await self.client.stop_notify(CHAR_UUID)


    def BLESync(self, gui):
        def run_loop():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            loop.run_until_complete(self._sync_process(gui))
        threading.Thread(target=run_loop, daemon=True).start()

    def BLEStart(self, gui):
        self.threading = True
        threading.Thread(target=self._run_stream, args=(gui,), daemon=True).start()

    def BLEStop(self):
        self.threading = False
        print("[BLE] Stopping stream...")

    def _run_stream(self, gui):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(self._stream(gui))

    async def _stream(self, gui):
        print("[BLE] Starting stream...")
        await self.client.write_gatt_char(CHAR_UUID, b"#A#\n")

        def data_handler(sender, data):
            gui.data.RowMsg = data
            gui.data.DecodeMsg()
            gui.data.StreamDataCheck() # dat are ciming or not
            if gui.data.StreamData:
                gui.data.SetRefTime()
                gui.data.UpdataXdata()
                gui.data.UpdataYdata()
                gui.data.AdjustData()
                gui.data.DataReady = True
                gui.data.SaveData(gui)


        await self.client.start_notify(CHAR_UUID, data_handler)
        gui.UpdateChart()

        while self.threading:
            await asyncio.sleep(0.04)

        await self.client.write_gatt_char(CHAR_UUID, b"#S#\n")
        await self.client.stop_notify(CHAR_UUID)
