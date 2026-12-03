"""Automatic local-only match collection and background reference loading."""
import asyncio
import json
import time
from PyQt5.QtCore import QObject, QTimer, pyqtSignal
import aiohttp
from app.ai.game_context import GameTracker
from app.ai.reference_store import ReferenceStore
from app.ai.augment_ocr import capture_game_png, read_game_cards, extract_offers, OfferStabilizer


class LocalGameTransport:
    def __init__(self, connector):
        self.connector = connector
        self.live_session = None

    async def lcu(self, path):
        session = self.connector.lcuSess
        if session is None or session.closed:
            return None
        try:
            async with session.get(path, ssl=False, allow_redirects=False,
                                   timeout=aiohttp.ClientTimeout(total=2)) as response:
                return await response.json() if response.status == 200 else None
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            return None

    async def live(self):
        if self.live_session is None or self.live_session.closed:
            self.live_session = aiohttp.ClientSession(trust_env=False, timeout=aiohttp.ClientTimeout(total=1.5))
        try:
            async with self.live_session.get("https://127.0.0.1:2999/liveclientdata/allgamedata",
                                              ssl=False, allow_redirects=False) as response:
                return await response.json() if response.status == 200 else None
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            return None

    async def close(self):
        if self.live_session and not self.live_session.closed:
            await self.live_session.close()


class GuideRuntime(QObject):
    contextChanged = pyqtSignal(dict)
    referencesChanged = pyqtSignal(dict)
    statisticsReady = pyqtSignal(list)
    draftReady = pyqtSignal(dict)
    draftStatus = pyqtSignal(str)
    mayhemStatisticsReady = pyqtSignal(dict)

    def __init__(self, champions, transport, parent=None, store=None):
        super().__init__(parent)
        self.tracker = GameTracker(champions)
        self.transport = transport
        self.store = store or ReferenceStore()
        self.references = self.store.load()
        self.timer = QTimer(self)
        self.timer.setInterval(4000)
        self.timer.timeout.connect(self.request_refresh)
        self.poll_task = None
        self.reference_task = None
        self.statistics_task = None
        self.ocr_task = None
        self.stabilizer = OfferStabilizer()
        self.last_ocr = 0.0
        self.ocr_enabled = True
        self.ocr_status = "waiting"
        self.last_signature = None
        self.stopped = False
        self.epoch = 0
        self.draft_input = None
        self.draft_paths = []
        self.draft_signature = None
        self.draft_task = None
        self.pickable = None
        self.last_pickable = 0
        self.last_statistics_check = 0
        self.draft_role = None
        self.statisticsReady.connect(self.set_statistics)
        self.started = False
        self.mayhem_task = None
        self.mayhem_request = None
        self.mayhem_attempts = {}

    def request_mayhem_statistics(self, champion, patch):
        if not self.started or self.stopped:
            return
        key = (str(champion), patch)
        self.mayhem_request = key
        if time.monotonic() - self.mayhem_attempts.get(key, -10000) < 300:
            return
        if self.mayhem_task is None or self.mayhem_task.done():
            self.mayhem_task = self.schedule(self.refresh_mayhem_statistics())

    async def refresh_mayhem_statistics(self):
        from app.ai.mayhem_statistics import MayhemStatistics
        while not self.stopped:
            key = self.mayhem_request
            if key is None or time.monotonic() - self.mayhem_attempts.get(key, -10000) < 300:
                return
            self.mayhem_attempts[key] = time.monotonic()
            try:
                data = await asyncio.to_thread(MayhemStatistics().load, *key)
                if not self.stopped:
                    self.mayhemStatisticsReady.emit({'champion': key[0], 'data': data})
            except Exception:
                pass  # UI explicitly keeps an ungraded mechanism fallback.
            if key == self.mayhem_request:
                return

    def set_statistics(self, paths):
        self.draft_paths = paths
        self.draft_signature = None
        self.request_draft()

    def set_draft_session(self, session):
        from app.ai.service import automatic_draft
        self.draft_input = automatic_draft(session)
        if self.pickable is not None:
            self.draft_input['owned'] = self.pickable
        self.request_draft()

    def request_draft(self):
        if not self.draft_input or self.tracker.context.mode != 'sr' or self.tracker.context.phase != 'ChampSelect':
            return
        if not self.draft_paths:
            self.draftStatus.emit('正在自动加载 DraftGap 统计数据…')
            return
        if self.draft_task is None or self.draft_task.done():
            self.draft_task = self.schedule(self.analyze_draft())

    def draft_request(self):
        request = json.loads(json.dumps(self.draft_input))
        if self.draft_role is not None:
            request['role'] = self.draft_role
            request['replaceRole'] = any(p['role'] == self.draft_role for p in request.get('ally', []))
        return request

    async def analyze_draft(self):
        from app.ai.service import DraftService
        while not self.stopped and self.tracker.context.phase == 'ChampSelect' and self.tracker.context.mode == 'sr':
            request = self.draft_request()
            signature = json.dumps([request, self.draft_paths], sort_keys=True)
            if signature == self.draft_signature:
                return
            self.draftStatus.emit('正在根据双方选人计算推荐…')
            epoch = self.epoch
            try:
                result = await asyncio.to_thread(DraftService().analyze, request, *self.draft_paths[:2])
                if self.stopped or epoch != self.epoch:
                    return
                if self.tracker.context.phase != 'ChampSelect' or self.draft_input is None:
                    return
                current = json.dumps([self.draft_request(), self.draft_paths], sort_keys=True)
                if current != signature:
                    continue
                self.draft_signature = signature
                result['replaceRole'] = request.get('replaceRole', False)
                result['role'] = request.get('role')
                self.draftReady.emit(result)
                self.draftStatus.emit('选人变化后自动重新计算')
            except Exception as exc:
                self.draftStatus.emit('选人分析暂不可用：' + str(exc)[:160])
                return

    @staticmethod
    def schedule(coroutine):
        try:
            loop = asyncio.get_event_loop()
            if loop.is_closed():
                coroutine.close()
                return None
            return loop.create_task(coroutine)
        except RuntimeError:
            coroutine.close()
            return None

    def start(self):
        self.started = True
        self.stopped = False
        self.timer.start()
        self.request_refresh()
        if self.reference_task is None:
            self.reference_task = self.schedule(self.refresh_references())
        if self.statistics_task is None:
            self.statistics_task = self.schedule(self.refresh_statistics())

    def request_refresh(self):
        if not self.stopped and (self.poll_task is None or self.poll_task.done()):
            self.poll_task = self.schedule(self.poll())

    def publish(self):
        snapshot = self.tracker.snapshot()
        snapshot["ocr_status"] = self.ocr_status
        signature = json.dumps(snapshot, sort_keys=True)
        if signature != self.last_signature:
            self.last_signature = signature
            self.contextChanged.emit(snapshot)
        self.request_draft()

    def on_phase(self, phase):
        previous = self.tracker.context.phase
        self.tracker.on_phase(phase)
        if phase in ("None", "Lobby", "Matchmaking", "EndOfGame", "PreEndOfGame") or (phase == "ChampSelect" and previous != phase):
            self.epoch += 1
            self.stabilizer = OfferStabilizer()
            self.ocr_status = "waiting"
            self.draft_signature = None
            self.draft_input = None
            self.pickable = None
        self.publish()
        self.request_refresh()

    def on_champ_select(self, event):
        if event.get("eventType") == "Delete":
            # Deletion on entering the game must preserve the confirmed roster.
            self.tracker.context.offered = []
            self.publish()
            self.request_refresh()
            return
        self.tracker.from_champ_select(event.get("data", event))
        self.set_draft_session(event.get("data", event))
        self.publish()
        self.request_refresh()

    def on_disconnect(self):
        if not self.tracker.context.live:
            self.tracker.clear(connected=False)
            self.epoch += 1
        self.publish()

    async def poll(self):
        now = time.monotonic()
        try:
            summoner, flow, live = await asyncio.gather(
                self.transport.lcu("/lol-summoner/v1/current-summoner"),
                self.transport.lcu("/lol-gameflow/v1/session"), self.transport.live())
            if self.stopped:
                return
            if summoner:
                self.tracker.set_summoner(summoner)
            if flow:
                phase = flow.get("phase")
                if phase and phase != self.tracker.context.phase:
                    self.tracker.on_phase(phase)
                    self.epoch += 1
                    self.stabilizer = OfferStabilizer()
                self.tracker.from_gameflow(flow)
                if self.tracker.context.phase == "ChampSelect":
                    session = await self.transport.lcu("/lol-champ-select/v1/session")
                    if session:
                        self.tracker.from_champ_select(session)
                        if now - self.last_pickable > 10:
                            self.last_pickable = now
                            pickable = await self.transport.lcu('/lol-champ-select/v1/pickable-champion-ids')
                            if isinstance(pickable, list) and all(isinstance(key, int) for key in pickable):
                                self.pickable = [str(key) for key in pickable]
                        self.set_draft_session(session)
            live_phase = not flow or flow.get("phase") in (None, "GameStart", "InProgress", "Reconnect")
            if live and live_phase:
                self.tracker.from_live(live, now)
            else:
                self.tracker.expire_live(now)
                if not flow and not self.tracker.context.live and self.tracker.context.source != "waiting":
                    self.tracker.clear(connected=False)
                    self.epoch += 1
            ctx = self.tracker.context
            if now - self.last_statistics_check > 300 and (self.statistics_task is None or self.statistics_task.done()):
                self.statistics_task = self.schedule(self.refresh_statistics())
            self.timer.setInterval(2000 if ctx.live or ctx.phase == "ChampSelect" else 5000)
            self.publish()
            if (self.ocr_enabled and ctx.live and (ctx.mode or "").startswith("mayhem")
                    and now - self.last_ocr >= (45 if self.ocr_status == "unavailable" else 3)
                    and (self.ocr_task is None or self.ocr_task.done())):
                self.last_ocr = now
                png = capture_game_png()
                if png:
                    self.ocr_task = self.schedule(self.read_cards(png, self.epoch))
        except asyncio.CancelledError:
            raise
        except Exception:
            # A missing or changing optional endpoint must never break the main app.
            self.tracker.expire_live(time.monotonic())
            self.publish()

    async def read_cards(self, png, epoch):
        try:
            result = await asyncio.to_thread(read_game_cards, png)
            if self.stopped or epoch != self.epoch or not self.tracker.context.live:
                return
            pool = "KIWI_JADE" if self.tracker.context.mode == "mayhem_classic" else "KIWI"
            offers = extract_offers(result.get("lines", []), result.get("width"), result.get("height"),
                                    self.references["mayhem"]["augments"], pool)
            self.tracker.context.offered = self.stabilizer.feed(offers)
            self.ocr_status = "ready" if self.tracker.context.offered else "waiting"
            self.publish()
        except Exception:
            self.ocr_status = "unavailable"
            self.publish()

    async def refresh_references(self):
        try:
            data = await asyncio.to_thread(self.store.refresh)
            if data and not self.stopped:
                self.references = data
                self.tracker.champions = data["champions"]
                self.referencesChanged.emit(data)
                self.last_signature = None
                self.publish()
        except Exception:
            pass  # Bundled or last-known-good references remain immediately available.

    async def refresh_statistics(self):
        from app.ai.service import DraftService
        service = DraftService()
        self.last_statistics_check = time.monotonic()
        current = service.cache / "current-patch.json"
        full = service.cache / "30-days.json"
        if current.exists() and full.exists():
            self.statisticsReady.emit([str(current), str(full)])
        try:
            marker = service.cache / "last-auto-success.json"
            if marker.exists() and time.time() - json.loads(marker.read_text())["time"] < 21600:
                return
            service.cache.mkdir(parents=True, exist_ok=True)
            paths = await asyncio.to_thread(service.download)
            marker.write_text(json.dumps({"time": time.time()}))
            if not self.stopped:
                self.statisticsReady.emit(paths)
        except Exception as exc:
            self.draftStatus.emit('统计更新失败，已有缓存仍可使用。' if self.draft_paths else '统计数据暂不可用，联网后自动重试。')

    async def close(self):
        self.stopped = True
        self.timer.stop()
        tasks = [task for task in (self.poll_task, self.reference_task, self.statistics_task, self.ocr_task, self.draft_task, self.mayhem_task)
                 if task and not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await self.transport.close()
