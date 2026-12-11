import asyncio
import json
import os
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.environ['COMFYUI_PATH'])
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from iridio_test_support import module
from test_folder_image_files import FolderFixture

picker = module('folder_image_picker')
routes = module('folder_image_routes')
files = module('folder_image_files')


class PickerTests(FolderFixture, unittest.TestCase):
    def test_native_pick_persists_only_os_result_and_preserves_existing_roots(self):
        outside = self.root / 'external "images"'
        outside.mkdir()
        self.config.parent.mkdir()
        self.config.write_text(json.dumps({'folders': [str(self.output)], 'custom': 'keep'}))
        with patch.object(picker, 'native_folder_dialog', return_value={'path': str(outside)}) as dialog:
            result = asyncio.run(picker.pick_folder(str(self.input)))
        self.assertEqual(result['path'], str(outside))
        self.assertEqual(files.resolve_folder(str(outside)), outside)
        saved = json.loads(self.config.read_text())
        self.assertEqual(saved['custom'], 'keep')
        self.assertEqual(saved['folders'], [str(self.output), str(outside)])
        self.assertEqual(dialog.call_args.args, (str(self.input),))

    def test_cancel_or_unavailable_does_not_grant_request_path_or_overwrite_bad_config(self):
        outside = self.root / 'unapproved'
        outside.mkdir()
        for answer in ({'cancelled': True}, {'unavailable': True}):
            with patch.object(picker, 'native_folder_dialog', return_value=answer) as dialog:
                self.assertEqual(asyncio.run(picker.pick_folder(str(outside))), answer)
            self.assertEqual(dialog.call_args.args, ('',))
            self.assertFalse(self.config.exists())
        self.config.parent.mkdir()
        self.config.write_text('{broken')
        with patch.object(picker, 'native_folder_dialog', return_value={'path': str(outside)}):
            with self.assertRaises(ValueError):
                asyncio.run(picker.pick_folder(''))
        self.assertEqual(self.config.read_text(), '{broken')

    def test_tk_dialog_select_cancel_reopen_and_cleanup(self):
        tk = Mock()
        tk.TclError = RuntimeError
        start = '/tmp/folder "quoted"'
        tk.filedialog.askdirectory.side_effect = ['/tmp/chosen folder', '', RuntimeError('no display')]
        with patch.dict(sys.modules, {'tkinter': tk}):
            self.assertEqual(picker.tk_folder_dialog(start), {'path': '/tmp/chosen folder'})
            self.assertEqual(tk.filedialog.askdirectory.call_args.kwargs['initialdir'], start)
            self.assertTrue(tk.filedialog.askdirectory.call_args.kwargs['mustexist'])
            self.assertEqual(picker.tk_folder_dialog(''), {'cancelled': True})
            self.assertEqual(picker.tk_folder_dialog(''), {'unavailable': True})
        self.assertEqual(tk.Tk.return_value.destroy.call_count, 3)

    def test_missing_tk_or_display_falls_back(self):
        with patch.dict(sys.modules, {'tkinter': None}):
            self.assertEqual(picker.tk_folder_dialog(''), {'unavailable': True})
        tk = Mock()
        tk.TclError = RuntimeError
        tk.Tk.side_effect = RuntimeError('no display')
        with patch.dict(sys.modules, {'tkinter': tk}):
            self.assertEqual(picker.tk_folder_dialog(''), {'unavailable': True})

    def test_oversized_update_preserves_readable_original_config(self):
        self.config.parent.mkdir()
        original = json.dumps({'folders': [], 'padding': 'x' * 65500})
        self.assertLessEqual(len(original), 65536)
        self.config.write_text(original)
        with patch.object(picker, 'native_folder_dialog', return_value={'path': str(self.output)}):
            with self.assertRaises(ValueError):
                asyncio.run(picker.pick_folder(''))
        self.assertEqual(self.config.read_text(), original)

    def test_pending_dialog_yields_and_rejects_duplicate_requests(self):
        async def exercise():
            started, release = asyncio.Event(), asyncio.Event()
            async def dialog(start):
                started.set()
                await release.wait()
                return {'cancelled': True}
            with patch.object(picker, 'native_folder_dialog', dialog):
                first = asyncio.create_task(picker.pick_folder(''))
                await asyncio.wait_for(started.wait(), 1)
                self.assertEqual(await picker.pick_folder(''), {'busy': True})
                release.set()
                self.assertEqual(await first, {'cancelled': True})
        asyncio.run(exercise())

    def test_mac_dialog_center_accounts_for_negative_screen_origins(self):
        self.assertEqual(picker.center_origin((-1920, 40, 1920, 1040), (800, 600)), (-1360, 260))
        self.assertEqual(picker.center_origin((0, -900, 1200, 900), (800, 600)), (200, -750))

    def test_non_mac_tk_runs_off_the_server_thread(self):
        def dialog(start):
            self.assertIsNot(threading.current_thread(), threading.main_thread())
            return {'cancelled': True}
        with patch.object(sys, 'platform', 'linux'), patch.object(picker, 'tk_folder_dialog', dialog):
            self.assertEqual(asyncio.run(picker.native_folder_dialog('')), {'cancelled': True})

    def test_route_is_post_only_same_origin_local_and_runs_on_main_thread(self):
        async def exercise():
            server = type('Server', (), {'routes': web.RouteTableDef()})()
            routes.register_folder_image_routes(server)
            app = web.Application()
            app.add_routes(server.routes)
            async with TestClient(TestServer(app)) as client:
                url = str(client.make_url('/')).rstrip('/')
                main_thread = threading.get_ident()
                def picked(start):
                    self.assertEqual(threading.get_ident(), main_thread)
                    return {'cancelled': True}
                with patch.object(routes, 'pick_folder', side_effect=picked) as run:
                    response = await client.get('/iridio/folder-images/pick-native')
                    self.assertEqual(response.status, 405)
                    response = await client.post('/iridio/folder-images/pick-native', json={'path': str(self.input)}, headers={'Origin': 'https://other.example'})
                    self.assertEqual(response.status, 403)
                    self.assertEqual(run.call_count, 0)
                    response = await client.post('/iridio/folder-images/pick-native', json={'path': str(self.input)}, headers={'Origin': url, 'X-Forwarded-For': '203.0.113.1'})
                    self.assertEqual(await response.json(), {'unavailable': True})
                    self.assertEqual(run.call_count, 0)
                    response = await client.post('/iridio/folder-images/pick-native', json={'path': str(self.input)}, headers={'Origin': 'https://pod.example', 'X-Forwarded-Proto': 'https', 'X-Forwarded-For': '203.0.113.1'})
                    self.assertEqual(await response.json(), {'unavailable': True})
                    self.assertEqual(run.call_count, 0)
                    response = await client.post('/iridio/folder-images/pick-native', json={'path': str(self.input)}, headers={'Origin': url})
                    self.assertEqual(await response.json(), {'cancelled': True})
                    self.assertEqual(run.call_count, 1)
        asyncio.run(exercise())
