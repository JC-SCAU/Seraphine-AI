import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from app.ai.service import DraftService, automatic_draft, valid_draft_dataset
from app.ai.guide_runtime import GuideRuntime
from app.ai.guide import bundled_data


class Transport:
    async def close(self):
        pass


class DraftRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_selection_changes_recompute_and_emit_only_latest_result(self):
        runtime = GuideRuntime(bundled_data()['champions'], Transport())
        runtime.tracker.context.phase = 'ChampSelect'
        runtime.tracker.context.mode = 'sr'
        runtime.draft_paths = ['unused', 'unused']
        runtime.draft_input = {'ally': [], 'enemy': [], 'bans': []}
        results = []
        runtime.draftReady.connect(results.append)
        loop = asyncio.get_running_loop()
        started, release = asyncio.Event(), asyncio.Event()
        calls = []
        def analyze(request, *paths):
            calls.append(request)
            if len(calls) == 1:
                loop.call_soon_threadsafe(started.set)
                asyncio.run_coroutine_threadsafe(release.wait(), loop).result(timeout=5)
            return {'selection': request['bans'][:]}
        with patch.object(DraftService, 'analyze', side_effect=analyze):
            task = asyncio.create_task(runtime.analyze_draft())
            await started.wait()
            runtime.draft_input['bans'] = ['99']
            release.set()
            await task
            self.assertEqual(len(calls), 2)
            self.assertEqual([r['selection'] for r in results], [['99']])
            await runtime.analyze_draft()
            self.assertEqual(len(calls), 2)
        await runtime.close()

    async def test_auto_session_contains_public_roster_bans_and_local_role_only(self):
        draft = automatic_draft({'localPlayerCellId': 4, 'myTeam': [
            {'cellId': 4, 'championId': 103, 'assignedPosition': 'middle', 'puuid': 'private'}],
            'theirTeam': [{'championId': 238, 'assignedPosition': ''}], 'actions': [
                [{'type': 'ban', 'completed': True, 'championId': 99}]]})
        self.assertEqual(draft['role'], 2)
        self.assertFalse(draft['replaceRole'])
        self.assertEqual(draft['unknownEnemy'], ['238'])
        self.assertEqual(draft['bans'], [99])
        self.assertNotIn('private', json.dumps(draft))

    async def test_download_accepts_actual_patch_metadata_and_uses_atomic_cache(self):
        fixture = Path(__file__).resolve().parents[1] / 'integration/demo-dataset.json'
        data = json.loads(fixture.read_text(encoding='utf-8'))
        data['version'] = '16.23.1'
        self.assertTrue(valid_draft_dataset(data))
        self.assertFalse(valid_draft_dataset({'version': '5', 'date': 'today', 'championData': {'x': {}}}))
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, limit): return json.dumps(data).encode()
        with tempfile.TemporaryDirectory() as folder, patch('urllib.request.urlopen', return_value=Response()) as fetch:
            paths = DraftService(folder).download()
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(len(paths), 2)
            self.assertTrue(all(valid_draft_dataset(json.loads(Path(p).read_text())) for p in paths))
            DraftService(folder).download()
            self.assertEqual(fetch.call_count, 2)
