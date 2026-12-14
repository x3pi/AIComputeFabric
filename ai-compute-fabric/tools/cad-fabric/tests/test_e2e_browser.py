"""Real headless Chrome E2E browser tests for /choose 3D editor & /studio."""
import json
import os
import shutil
import tempfile
import threading
import unittest

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

CHROME_BIN = "/usr/bin/google-chrome"
HAS_CHROME = os.path.isfile(CHROME_BIN) and os.access(CHROME_BIN, os.X_OK)


class FakeLLM:
    model = "fake"

    def chat(self, *a, **k):
        return {"choices": [{"message": {"content": "ok"}}]}


@unittest.skipUnless(sync_playwright is not None and HAS_CHROME, "needs playwright and google-chrome")
class EditorAndStudioE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cadfabric import web
        from cadfabric.arch import cost_vn, ifc_builder, nl_planner, qto_engine, viewer_bridge

        cls.tmp = tempfile.mkdtemp(prefix="cf-e2e-")
        cls.cfg_dir = os.path.join(cls.tmp, "cfg")
        cls.ws = os.path.join(cls.tmp, "proj")
        os.makedirs(cls.cfg_dir, exist_ok=True)
        rev1 = os.path.join(cls.ws, "revisions", "rev1")
        bdir = os.path.join(rev1, "build")
        os.makedirs(bdir, exist_ok=True)
        os.environ["CADFABRIC_CONFIG"] = os.path.join(cls.cfg_dir, "config.json")
        os.environ["XDG_DATA_HOME"] = cls.cfg_dir
        os.environ["XDG_CONFIG_HOME"] = cls.cfg_dir

        spec = nl_planner.compile_building_program_to_spec(
            {"building_type": "townhouse", "name": "Nhà phố E2E", "width_mm": 5000, "depth_mm": 17000, "floors": 2},
            project_id="E2E-01",
        )
        with open(os.path.join(rev1, "design_spec.json"), "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False)
        ifc_p = os.path.join(bdir, "design.ifc")
        glb_p = os.path.join(bdir, "building.glb")
        map_p = os.path.join(bdir, "element_map.json")
        ifc_builder.compile_ifc4(spec, ifc_p)
        qto = qto_engine.compute_project_qto(spec)
        est = cost_vn.estimate_project_cost(spec, qto)
        viewer_bridge.export_glb_and_element_map(ifc_p, spec, est, glb_p, map_p)

        cfg = {"design_mode": "arch", "workspace": cls.ws, "planner": "off", "relay": {}, "data_dir": cls.cfg_dir, "require_token": False}
        with open(os.environ["CADFABRIC_CONFIG"], "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        cls.srv = web.serve(FakeLLM(), cfg, port=0, token="e2etok", quiet=True)
        cls.port = cls.srv.port
        cls.srv.hosts.add(f"127.0.0.1:{cls.port}")
        cls.srv.hosts.add(f"localhost:{cls.port}")
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

        cls._pw = sync_playwright().start()
        cls.browser = cls._pw.chromium.launch(
            executable_path=CHROME_BIN,
            headless=True,
            args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--no-sandbox"],
        )

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
        finally:
            cls._pw.stop()
            cls.srv.shutdown()
            cls.srv.sess.close()
            shutil.rmtree(cls.tmp, ignore_errors=True)
            for k in ("CADFABRIC_CONFIG", "XDG_DATA_HOME", "XDG_CONFIG_HOME"):
                os.environ.pop(k, None)

    def test_choose_3d_place_rotate_undo_redo_detail_tab_and_commit(self):
        ctx = self.browser.new_context(viewport={"width": 1366, "height": 840})
        page = ctx.new_page()
        errors = []
        bad_urls = []
        page.on("pageerror", lambda err: errors.append(f"pageerror: {err}"))
        page.on("response", lambda resp: bad_urls.append(f"{resp.status} {resp.url}") if resp.status >= 400 else None)
        page.on("console", lambda msg: errors.append(f"console.{msg.type}: {msg.text}") if msg.type == "error" and "404" not in msg.text else None)

        try:
            page.goto(f"{self.base_url}/choose", wait_until="domcontentloaded")
            page.wait_for_selector("#view canvas", timeout=15000)
            # Wait for 3D scene & furnish state to finish initial load
            page.wait_for_selector("#vbar button", timeout=10000)
            canvas_box = page.locator("#view canvas").bounding_box()
            self.assertIsNotNone(canvas_box)
            self.assertGreater(canvas_box["width"], 300)
            self.assertGreater(canvas_box["height"], 300)

            # Switch to top-down view so the building center sits squarely under the canvas center
            page.locator("#vtop").click()
            page.wait_for_timeout(200)

            # Switch to "➕ Thêm món" tab and click a compact catalog item (triggers sticky placement preview)
            page.locator('#mtabs button[data-k="lib"]').click()
            page.wait_for_selector('#lc .place-card', timeout=8000)
            page.fill("#lq", "FURN-BEDROOM-DESK-1200")
            page.wait_for_timeout(150)
            card = page.locator('#lc .place-card').first
            card.click()
            page.wait_for_selector("#placebar.on", timeout=5000)

            # Sweep over front/rear room areas (avoiding center stair_hall & exterior) until inside a listed room
            cx = canvas_box["x"] + canvas_box["width"] * 0.5
            cy = canvas_box["y"] + canvas_box["height"] * 0.5
            drop_xy = (cx, cy)
            for oy in (110, -110, 70, -70, 140, -140, 0):
                for ox in (0, -30, 30):
                    tx, ty = cx + ox, cy + oy
                    page.mouse.move(tx, ty)
                    page.wait_for_timeout(80)
                    st_ok = page.evaluate("() => { const n = document.querySelector('#vnote')?.textContent || ''; return n.includes('Vùng:') && !n.includes('Ngoài') && !n.includes('cầu thang'); }")
                    if st_ok:
                        drop_xy = (tx, ty)
                        break
                else:
                    continue
                break
            page.mouse.click(drop_xy[0], drop_xy[1])

            # Wait for pending bar to show 1 change, then switch to 🔍 Chi tiết tab and verify #insp is in the right sidebar
            page.wait_for_selector("#savebtn", timeout=10000)
            page.locator('#mtabs button[data-k="detail"]').click()
            page.wait_for_selector("#insp", timeout=8000)
            insp_box = page.locator("#insp").bounding_box()
            view_box = page.locator("#view").bounding_box()
            self.assertIsNotNone(insp_box)
            self.assertGreaterEqual(insp_box["x"], view_box["x"] + view_box["width"] - 2, "Detail panel overlapped 3D view!")

            # Press R to rotate (+1 change = 2), Ctrl+Z twice to undo rotate then add (= 0), Ctrl+Y to redo add (= 1)
            page.keyboard.press("r")
            page.wait_for_function("() => (document.querySelector('.bar')?.innerText || '').includes('2 thay đổi')", timeout=8000)
            page.keyboard.press("Control+z")
            page.wait_for_function("() => (document.querySelector('.bar')?.innerText || '').includes('1 thay đổi')", timeout=8000)
            page.keyboard.press("Control+z")
            page.wait_for_function("() => !document.querySelector('#savebtn')", timeout=8000)
            page.keyboard.press("Control+y")
            page.wait_for_selector("#savebtn", timeout=8000)

            # Fill architect name & commit to rev2
            page.fill("#who", "KTS E2E")
            page.locator("#savebtn").click()
            try:
                page.wait_for_function(
                    "() => typeof S !== 'undefined' && S && S.rev === 'rev2' && !SAVING",
                    timeout=90000,
                )
                page.wait_for_selector("#view canvas", timeout=15000)
            except Exception as ex:
                msg_txt = page.locator("#msg").inner_text() if page.locator("#msg").count() else ""
                raise AssertionError(f"Commit timeout; #msg={msg_txt!r}; errors={errors!r}") from ex
            self.assertTrue(os.path.isdir(os.path.join(self.ws, "revisions", "rev2")))
            non_fav_4xx = [u for u in bad_urls if not u.endswith("/favicon.ico")]
            self.assertEqual(non_fav_4xx, [], f"Unexpected 4xx/5xx responses on /choose: {non_fav_4xx}")
            self.assertEqual(errors, [], f"Uncaught browser errors on /choose: {errors}")
        finally:
            ctx.close()

    def test_choose_bundled_glb_opening_slide_multiselect_align_and_copypaste(self):
        ctx = self.browser.new_context(viewport={"width": 1366, "height": 840})
        page = ctx.new_page()
        errors = []
        bad_urls = []
        page.on("pageerror", lambda err: errors.append(f"pageerror: {err}"))
        page.on("response", lambda resp: bad_urls.append(f"{resp.status} {resp.url}") if resp.status >= 400 else None)
        page.on("console", lambda msg: errors.append(f"console.{msg.type}: {msg.text}") if msg.type == "error" and "404" not in msg.text else None)

        try:
            page.goto(f"{self.base_url}/choose", wait_until="domcontentloaded")
            page.wait_for_selector("#view canvas", timeout=15000)
            page.wait_for_selector('#main .item[data-item]', timeout=10000)
            page.wait_for_function("() => typeof H3 !== 'undefined' && !!H3", timeout=10000)

            # 1. Verify bundled procedural .glb route serves glTF for core furniture SKU
            glb_ok = page.evaluate("""async () => {
                const r = await fetch('/api/arch/furnish/model_glb?sku=FURN-SOFA-LIVING-SET');
                const buf = await r.arrayBuffer();
                const hdr = new TextDecoder().decode(new Uint8Array(buf, 0, 4));
                return r.status === 200 && hdr === 'glTF';
            }""")
            self.assertTrue(glb_ok)

            # 1b. Drag-drop consecutive items without wiping #lq filter or rebuilding unchanged ghosts + place inside stair_hall
            page.fill("#who", "KTS E2E")
            page.locator('#mtabs button[data-k="lib"]').click()
            page.wait_for_selector("#lc .card.place-card", timeout=8000)
            page.fill("#lq", "FURN-")
            page.wait_for_timeout(120)
            vbox = page.locator("#view").bounding_box()
            placed_ids = []
            first_uuid = None
            for idx_drop, drop_dx in ((0, -40), (0, 60), (1, 10)):
                card = page.locator('#lc .card.place-card').nth(idx_drop)
                cbox = card.bounding_box()
                page.mouse.move(cbox["x"] + cbox["width"] / 2, cbox["y"] + cbox["height"] / 2)
                page.mouse.down()
                page.mouse.move(vbox["x"] + vbox["width"] * 0.5 + drop_dx, vbox["y"] + vbox["height"] * 0.55, steps=8)
                page.wait_for_timeout(120)
                page.mouse.up()
                page.wait_for_function(
                    "(n) => (BK.items || []).length === n",
                    arg=len(placed_ids) + 1,
                    timeout=8000,
                )
                nid = page.evaluate("() => SEL && SEL.id")
                placed_ids.append(nid)
                if len(placed_ids) == 1:
                    first_uuid = page.evaluate("(id) => H3.ghostNodeUuid(id)", nid)
                else:
                    # Existing ghost node UUID must remain identical (no teardown/recreate flicker)
                    self.assertEqual(page.evaluate("(id) => H3.ghostNodeUuid(id)", placed_ids[0]), first_uuid)
                page.wait_for_timeout(150)
            # Search filter must remain intact in "➕ Thêm món" (no full drawLib() wipe on drop)
            self.assertEqual(page.input_value("#lq"), "FURN-")
            # Also drop an item into stair_hall coordinates and verify it stays in S + 3D ghosts
            hall_ok = page.evaluate("""async () => {
                const st = S.storeys[0];
                const ok = await quickApply({kind: 'add', storey_id: st.id, pos_mm: [2800, 7600], sku: 'FURN-DINING-TABLE-4SEAT', rot_deg: 0, snap: false}, 'Thêm sảnh test', 'Đã thêm: ');
                return ok && SEL && SEL.id && H3.ghostIds().includes(SEL.id) && !H3.isPartHidden(SEL.id);
            }""")
            self.assertTrue(hall_ok, "Item placed inside stair_hall vanished from S or H3.ghostIds()")
            kept_ok = page.evaluate("""(ids) => {
                if (!H3 || !ids || ids.length !== 3) return false;
                const gids = new Set(H3.ghostIds());
                return ids.every(id => !!id && gids.has(id) && !H3.isPartHidden(id) && H3.partScreenPos(id) !== null);
            }""", placed_ids)
            self.assertTrue(kept_ok, f"Some placed ghosts vanished from 3D scene: {placed_ids}")
            page.locator("#dropall").click()
            page.wait_for_function("() => !document.querySelector('#savebtn')", timeout=8000)

            # 1c. Verify seeded 3D library model (.gltf + external .bin + PNG texture) loads via #lm,
            # previews on drag, drops into 3D scene with sharedGeoCount > 0 & texturedCount > 0 (NOT a box fallback!)
            import base64
            import struct
            from cadfabric.arch.archviz import registry as _reg
            lib_dir = os.path.join(_reg.archviz_cache_dir({"data_dir": self.cfg_dir}), "assets", "mod_e2e_sofa")
            os.makedirs(lib_dir, exist_ok=True)
            png_b = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
            with open(os.path.join(lib_dir, "tex.png"), "wb") as f:
                f.write(png_b)
            with open(os.path.join(lib_dir, "thumbnail.png"), "wb") as f:
                f.write(png_b)
            verts = struct.pack("<12f", -0.5, 0, -0.5, 0.5, 0, -0.5, 0.5, 0.8, 0.5, -0.5, 0.8, 0.5)
            uvs = struct.pack("<8f", 0, 0, 1, 0, 1, 1, 0, 1)
            inds = struct.pack("<6H", 0, 1, 2, 0, 2, 3)
            bin_b = verts + uvs + inds
            with open(os.path.join(lib_dir, "mesh.bin"), "wb") as f:
                f.write(bin_b)
            gltf_p = os.path.join(lib_dir, "mod_e2e_sofa.gltf")
            with open(gltf_p, "w", encoding="utf-8") as f:
                json.dump({
                    "asset": {"version": "2.0"},
                    "buffers": [{"uri": "mesh.bin", "byteLength": len(bin_b)}],
                    "bufferViews": [
                        {"buffer": 0, "byteOffset": 0, "byteLength": len(verts)},
                        {"buffer": 0, "byteOffset": len(verts), "byteLength": len(uvs)},
                        {"buffer": 0, "byteOffset": len(verts) + len(uvs), "byteLength": len(inds)},
                    ],
                    "accessors": [
                        {"bufferView": 0, "componentType": 5126, "count": 4, "type": "VEC3"},
                        {"bufferView": 1, "componentType": 5126, "count": 4, "type": "VEC2"},
                        {"bufferView": 2, "componentType": 5123, "count": 6, "type": "SCALAR"},
                    ],
                    "images": [{"uri": "tex.png"}],
                    "textures": [{"source": 0}],
                    "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
                    "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "indices": 2, "material": 0}]}],
                    "nodes": [{"mesh": 0, "name": "E2ESofa"}],
                    "scenes": [{"nodes": [0]}],
                    "scene": 0,
                }, f)
            conn = _reg.init_registry_db(_reg.archviz_cache_dir({"data_dir": self.cfg_dir}))
            conn.execute(
                "INSERT OR REPLACE INTO assets VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "mod_e2e_sofa", 1, "vault", "e2e_sofa", "model_3d", "furniture.sofa",
                    json.dumps(["sofa", "e2e"]), lib_dir, gltf_p, json.dumps({"gltf": gltf_p}),
                    "e2e00001", "CC0-1.0", 1, 1, "APPROVED", "2026-12-14T00:00:00Z",
                    json.dumps({"dimensions_mm": [1800, 900, 800]}),
                ),
            )
            conn.commit()
            conn.close()

            page.fill("#lq", "e2e")
            page.wait_for_selector("#lm .card.place-card", timeout=8000)
            mcard = page.locator("#lm .card.place-card").first
            mbox = mcard.bounding_box()
            page.mouse.move(mbox["x"] + mbox["width"] / 2, mbox["y"] + mbox["height"] / 2)
            page.mouse.down()
            page.mouse.move(vbox["x"] + vbox["width"] * 0.45, vbox["y"] + vbox["height"] * 0.52, steps=8)
            page.wait_for_timeout(200)
            page.mouse.up()
            page.wait_for_function("() => (BK.items || []).length === 1", timeout=10000)
            added_id = page.evaluate("() => SEL && SEL.id")
            self.assertTrue(added_id)
            page.wait_for_function(
                "(id) => { const i = H3.ghostMeshInfo(id); return i && i.exists && i.sharedGeoCount > 0 && i.texturedCount > 0; }",
                arg=added_id,
                timeout=10000,
            )
            page.locator("#dropall").click()
            page.wait_for_function("() => !document.querySelector('#savebtn')", timeout=8000)

            page.locator('#mtabs button[data-k="edit"]').click()
            page.wait_for_selector('#main .item[data-item]', timeout=8000)

            # 2. Multi-select 2 fixtures on F1 with Shift+click -> Align X -> Copy -> switch to F2 -> Paste
            items = page.locator('#main .item[data-item]')
            n_items = items.count()
            self.assertGreaterEqual(n_items, 2)
            first_id = items.nth(0).get_attribute("data-item")
            second_id = None
            for i in range(1, n_items):
                cand = items.nth(i).get_attribute("data-item")
                if not str(cand).startswith(("D-", "W-")):
                    second_id = cand
                    idx2 = i
                    break
            self.assertIsNotNone(second_id)
            items.nth(0).click()
            page.wait_for_selector("#sel .selbar", timeout=5000)
            page.locator('#main .item[data-item]').nth(idx2).click(modifiers=["Shift"])
            page.wait_for_selector("#mbar #malx", timeout=5000)

            # Align X
            page.locator("#malx").click()
            page.wait_for_selector("#savebtn", timeout=8000)

            # Copy & Paste onto F2
            page.keyboard.press("Control+c")
            page.wait_for_selector("#mpaste", timeout=5000)
            page.locator('#vbar button[data-f="F2"]').click()
            page.wait_for_timeout(150)
            before_f2 = page.evaluate("() => (S.storeys.find(s => s.id === 'F2')?.rooms || []).reduce((n, r) => n + r.items.length, 0)")
            page.keyboard.press("Control+v")
            page.wait_for_function(
                "(prev) => (S.storeys.find(s => s.id === 'F2')?.rooms || []).reduce((n, r) => n + r.items.length, 0) === prev + 2",
                arg=before_f2,
                timeout=10000,
            )

            # 3. Verify opening slide along host wall updates base_offset_mm via quickApply
            slid = page.evaluate("""async () => {
                const st = S.storeys[0];
                const op = (st.openings || []).find(o => Number(o.wall_len_mm) > Number(o.width_mm || 900) + 400);
                if (!op) return false;
                const nextOff = op.offset_mm > 300 ? op.offset_mm - 100 : op.offset_mm + 100;
                const ok = await quickApply({kind: 'attr', target_id: op.id, changes: {offset_mm: nextOff / 10}}, 'Dời cửa test', 'Đã dời: ', op.id);
                if (!ok) return false;
                const op2 = S.storeys[0].openings.find(o => o.id === op.id);
                return op2 && op2.offset_mm === nextOff && op2.base_offset_mm !== undefined;
            }""")
            self.assertTrue(slid)

            # 3b. Inline input validation: invalid elev_cm (999 > max 600) shows .field-err + aria-invalid without sending; valid 80 clears and applies
            page.locator('#main .item[data-item]').nth(0).click()
            page.locator('#mtabs button[data-k="detail"]').click()
            elev_inp = page.locator('#insp input[data-attr="elev_cm"]')
            elev_inp.wait_for(timeout=5000)
            elev_inp.fill("999")
            page.locator("#attrapply").click()
            self.assertEqual(elev_inp.get_attribute("aria-invalid"), "true")
            err_id = elev_inp.get_attribute("data-error")
            self.assertTrue(bool(err_id))
            self.assertTrue(page.locator(f"#{err_id}").is_visible())
            elev_inp.fill("80")
            elev_inp.press("Enter")
            page.wait_for_function(
                """() => {
                    const el = document.querySelector('#insp input[data-attr="elev_cm"]');
                    return typeof APPLYING === 'number' && APPLYING === 0 && el && el.getAttribute('aria-invalid') !== 'true' && Number(el.value) === 80;
                }""",
                timeout=10000,
            )
            # 3c. Dynamic elev_cm max + quick elevation presets + cross-storey transfer (#istorey + vertical gizmo dz)
            max_elev = int(elev_inp.get_attribute("max"))
            self.assertLess(max_elev, 600)
            page.locator('#insp button[data-elevd="10"]').click()
            page.wait_for_function("() => { const el = document.querySelector('#insp input[data-attr=\"elev_cm\"]'); return typeof APPLYING === 'number' && APPLYING === 0 && el && Number(el.value) === 90; }", timeout=10000)
            page.locator('#insp button[data-elevq="0"]').click()
            page.wait_for_function("() => { const el = document.querySelector('#insp input[data-attr=\"elev_cm\"]'); return typeof APPLYING === 'number' && APPLYING === 0 && el && Number(el.value) === 0; }", timeout=10000)

            sel_info = page.evaluate("() => { const f = findAny(SEL.id); return { id: SEL.id, sid: f.st.id, all: S.storeys.map(s => s.id) }; }")
            old_sid = sel_info["sid"]
            other_sid = next(s for s in sel_info["all"] if s != old_sid)
            page.select_option("#istorey", other_sid)
            page.wait_for_function(
                "([id, sid]) => { const f = findAny(id); return typeof APPLYING === 'number' && APPLYING === 0 && f && f.st.id === sid && floorOf(id) === sid; }",
                arg=[sel_info["id"], other_sid],
                timeout=10000,
            )
            page.locator(f'#vbar button[data-f="{other_sid}"]').click()
            self.assertFalse(page.evaluate("(id) => H3.isPartHidden(id)", sel_info["id"]))
            page.locator(f'#vbar button[data-f="{old_sid}"]').click()
            self.assertTrue(page.evaluate("(id) => H3.isPartHidden(id)", sel_info["id"]))

            # Vertical gizmo drag back to old storey
            dz_back = page.evaluate(
                "([id, oldSid]) => { const f = findAny(id); const os = S.storeys.find(s => s.id === oldSid); return (os.elevation_mm || 0) - (f.it.pos_mm[2] || 0); }",
                [sel_info["id"], old_sid],
            )
            back_ok = page.evaluate(
                "([id, dz]) => quickMove(id, 0, 0, { dz, alt: true, exact: true, gizmo: true })",
                [sel_info["id"], dz_back],
            )
            self.assertTrue(back_ok)
            self.assertEqual(page.evaluate("(id) => findAny(id).st.id", sel_info["id"]), old_sid)
            page.locator('#vbar button[data-f=""]').click()
            page.wait_for_timeout(150)

            # 3d. Depth-pick menu + Hidden items popover (#hiddenpop: individual & restore-all) + Fixture resize (#szw/#szlock/#szapply/#szreset) + prewarm API
            pre_ok = page.evaluate("async () => { const r = await fetch('/api/arch/furnish/prewarm', { method: 'POST', headers: {'X-Requested-With':'cadfabric','Content-Type':'application/json'}, body: '{}' }); return r.ok; }")
            self.assertTrue(pre_ok)
            # Resize the currently selected fixture proportionally, verify bbox_mm updates, then reset to default
            page.locator("#szw").fill("140")
            page.locator("#szapply").click()
            page.wait_for_function("() => typeof APPLYING === 'number' && APPLYING === 0 && Number(document.querySelector('#szw')?.value) === 140", timeout=10000)
            self.assertEqual(page.evaluate("() => findAny(SEL.id).it.bbox_mm[0]"), 1400)
            page.locator("#szreset").click()
            page.wait_for_function("() => typeof APPLYING === 'number' && APPLYING === 0 && document.querySelector('#szreset')?.disabled === true", timeout=10000)

            pt = page.evaluate("""() => {
                const r = document.querySelector('#view canvas').getBoundingClientRect();
                for (let fx = 0.3; fx <= 0.72; fx += 0.06) {
                    for (let fy = 0.28; fy <= 0.72; fy += 0.06) {
                        const x = r.left + r.width * fx, y = r.top + r.height * fy;
                        const ids = H3.raycastIdsAt(x, y);
                        if (ids.length >= 2) return { x, y, ids };
                    }
                }
                return null;
            }""")
            self.assertIsNotNone(pt, "Expected at least one overlapping multi-layer raycast hit in 3D view")
            page.mouse.click(pt["x"], pt["y"], button="right")
            page.wait_for_selector(".v3-depth-menu", state="visible", timeout=5000)
            self.assertGreaterEqual(page.locator('.v3-depth-menu [role="menuitem"]').count(), 2)
            # Pick the 2nd (occluded!) object behind the front object
            page.locator('.v3-depth-menu [role="menuitem"]').nth(1).locator("button").first.click()
            page.wait_for_function("(id) => SEL && SEL.id === id && H3.selected === id", arg=pt["ids"][1], timeout=5000)
            # Hide BOTH the 1st and 2nd hit parts, open #hiddenpop, restore ONLY 1, then restore all via #unhideall
            front_id, back_id = pt["ids"][0], pt["ids"][1]
            page.evaluate("([a, b]) => { tempHidePart(a); tempHidePart(b); }", [front_id, back_id])
            page.wait_for_function("([a, b]) => H3.isPartHidden(a) && H3.isPartHidden(b) && !document.querySelector('#vunhide').hidden", arg=[front_id, back_id], timeout=5000)
            page.locator("#vunhide").click()
            page.wait_for_selector("#hiddenpop", state="visible", timeout=5000)
            self.assertEqual(page.locator("#hiddenpop .hprow").count(), 2)
            page.locator(f'#hiddenpop [data-unhide="{front_id}"]').click()
            page.wait_for_function("([a, b]) => !H3.isPartHidden(a) && H3.isPartHidden(b) && document.querySelectorAll('#hiddenpop .hprow').length === 1", arg=[front_id, back_id], timeout=5000)
            page.locator("#unhideall").click()
            page.wait_for_function("(b) => !H3.isPartHidden(b) && document.querySelector('#vunhide').hidden", arg=back_id, timeout=5000)

            # Clean draft so other E2E tests start with a fresh basket on rev1
            page.locator("#dropall").click()
            page.wait_for_function("() => !document.querySelector('#savebtn')", timeout=8000)
            non_fav_4xx = [u for u in bad_urls if not u.endswith("/favicon.ico")]
            self.assertEqual(non_fav_4xx, [], f"Unexpected 4xx/5xx responses: {non_fav_4xx}")
            self.assertEqual(errors, [], f"Uncaught browser errors: {errors}")
        finally:
            ctx.close()

    def test_studio_loads_and_switches_tabs_without_errors(self):
        ctx = self.browser.new_context(viewport={"width": 1366, "height": 840})
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda err: errors.append(f"pageerror: {err}"))
        page.on("console", lambda msg: errors.append(f"console.{msg.type}: {msg.text}") if msg.type == "error" else None)

        try:
            page.goto(f"{self.base_url}/studio#pipe", wait_until="domcontentloaded")
            page.wait_for_selector("#pipeMain [data-node='interior']", timeout=8000)

            # Pipeline uses steps as root anchor: no overlapping #pipeMore or global #dShow
            self.assertEqual(page.locator("#pipeMore").count(), 0)
            self.assertEqual(page.locator("#dShow").count(), 0)

            # 1) Step 'interior': brief, options & style label (not just 'Nội thất')
            node1 = page.locator("#pipeMain [data-node='interior']")
            node1_text = node1.inner_text()
            self.assertIn("Đề bài & phong cách", node1_text)
            self.assertNotIn("1. Nội thất", node1_text)
            overflows = page.evaluate("""() => {
                const bad = [];
                document.querySelectorAll('#pipeMain .node').forEach(node => {
                    const r = node.getBoundingClientRect();
                    const nn = node.querySelector('.nn');
                    const ns = node.querySelector('.ns');
                    if (node.scrollWidth > node.clientWidth + 1)
                        bad.push({id: node.dataset.node, reason: 'scrollWidth', sw: node.scrollWidth, cw: node.clientWidth});
                    if (nn && nn.getBoundingClientRect().right > r.right + 1)
                        bad.push({id: node.dataset.node, reason: 'nn_right', text: nn.textContent});
                    if (ns && ns.getBoundingClientRect().right > r.right + 1)
                        bad.push({id: node.dataset.node, reason: 'ns_right', text: ns.textContent});
                });
                return bad;
            }""")
            self.assertEqual(overflows, [], f"Pipeline pill text overflowed: {overflows}")
            node1.click()
            page.locator("#inBrief").wait_for(timeout=5000)
            self.assertEqual(page.locator("[data-step-stage='interior']").count(), 1)
            self.assertIn("Đề bài, phương án & phong cách thiết kế", page.locator("[data-step-stage='interior'] .step-hd").inner_text())
            self.assertEqual(page.locator("#t-edit").count(), 0)
            self.assertEqual(page.locator("#t-req").count(), 0)
            self.assertEqual(page.locator("#t-rounds").count(), 0)

            # 2) Step 'site': step-specific planning/survey data_needs only
            page.locator("#pipeMain [data-node='site']").click()
            page.wait_for_function("() => { const s = document.querySelector('#stepNeeds'); return s && !s.hidden; }", timeout=5000)
            self.assertEqual(page.locator("[data-step-stage='site']").count(), 1)
            self.assertTrue(page.locator('#stepNeeds button[data-save="planning_cert"]').is_visible())
            self.assertNotIn(">", page.locator('#stepNeeds input[data-pl="nguon"]').input_value())
            self.assertGreaterEqual(page.locator('#stepNeeds .unit-tag').count(), 5)
            self.assertEqual(page.locator("#inBrief").count(), 0)
            self.assertEqual(page.locator("#t-edit").count(), 0)
            self.assertEqual(page.locator("#t-req").count(), 0)
            self.assertEqual(page.locator("#t-rounds").count(), 0)

            # 3) Step 'edit': positioned immediately after 'build' (Step 4); 3D editor banner + verbal edit only; no brief/req/rounds/needs
            order = page.evaluate("() => Array.from(document.querySelectorAll('#pipeMain [data-node]')).map(n => n.dataset.node)")
            self.assertEqual(order[order.index("build") + 1], "edit")
            page.locator("#pipeMain [data-node='edit']").click()
            page.locator("#editOpen").wait_for(timeout=5000)
            page.locator("#edT").wait_for(timeout=5000)
            self.assertEqual(page.locator("#inBrief").count(), 0)
            self.assertEqual(page.locator("#t-req").count(), 0)
            self.assertEqual(page.locator("#t-rounds").count(), 0)
            self.assertTrue(page.locator("#stepNeeds").is_hidden())

            # 4) Step 'studio': coordination rounds + run button only
            page.locator("#pipeMain [data-node='studio']").click()
            page.locator("#t-rounds").wait_for(timeout=5000)
            page.locator("#bRun").wait_for(timeout=5000)
            self.assertEqual(page.locator("#inBrief").count(), 0)
            self.assertEqual(page.locator("#edT").count(), 0)
            self.assertEqual(page.locator("#t-req").count(), 0)

            # 5) Step 'requirements': requirement matrix only
            page.locator("#pipeMain [data-node='requirements']").click()
            page.locator("#reqOut").wait_for(timeout=5000)
            self.assertEqual(page.locator("#inBrief").count(), 0)
            self.assertEqual(page.locator("#edT").count(), 0)
            self.assertEqual(page.locator("#t-rounds").count(), 0)

            # 6) Step 'render': parameters + files only
            page.locator("#pipeMain [data-node='render']").click()
            page.wait_for_selector("[data-step-stage='render'] #ioFiles", timeout=5000)
            self.assertEqual(page.locator("#inBrief").count(), 0)
            self.assertEqual(page.locator("#edT").count(), 0)
            self.assertEqual(page.locator("#t-req").count(), 0)
            self.assertEqual(page.locator("#t-rounds").count(), 0)
            self.assertTrue(page.locator("#stepNeeds").is_hidden())

            # Top tab bar: redundant 'assets' tab removed; 'toolbox' holds both Gán mẫu & Tạo mẫu 3D
            self.assertEqual(page.locator('button[data-tab="assets"]').count(), 0)
            page.locator('button[data-tab="toolbox"]').click()
            page.locator('[data-tb="gen"]').wait_for(timeout=5000)
            page.locator('[data-tb="assets"]').wait_for(timeout=5000)
            page.locator('[data-tb="assets"]').click()
            page.locator('#t-toolbox #t-assets').wait_for(timeout=5000)
            page.locator('#tbBack').click()
            page.locator('[data-tb="gen"]').click()
            # Test Ctrl+V clipboard image paste in AI mode (#sgm_ref_img) & Multi-View auto-advance (#sgm_pv_front -> #sgm_pv_left)
            _paste_js = """() => {
                const raw = Uint8Array.from(atob("iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAADklEQVR4nGNgGAWjABAAAUQAAX2S8lIAAAAASUVORK5CYII="), c => c.charCodeAt(0));
                const dt = new DataTransfer();
                dt.items.add(new File([raw], "paste.png", { type: "image/png" }));
                document.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
            }"""
            page.evaluate(_paste_js)
            page.locator("#sgm_ref_img:not([hidden])").wait_for(timeout=5000)
            page.locator('#sgm_tab_mv').click()
            page.wait_for_function("() => document.querySelectorAll('#sgm_engine option').length >= 4", timeout=8000)
            page.evaluate(_paste_js)
            page.locator("#sgm_pv_front:not([hidden])").wait_for(timeout=5000)
            page.evaluate(_paste_js)
            page.locator("#sgm_pv_left:not([hidden])").wait_for(timeout=5000)
            page.locator('#sgm_tab_ai').click()
            page.fill("#who", "KTS Studio")
            page.fill("#sgm_name", "Ghế studio tạo mẫu")
            page.fill("#sgm_prompt", "Ghế armchair gỗ sồi")
            page.locator("#sgm_go").click()
            page.locator("#sgm_done .gm-done").wait_for(timeout=20000)
            self.assertIn("USR-", page.locator("#sgm_done code").inner_text())

            # Open '📦 Bộ sưu tập của tôi' -> click a 3D model card to spin & inspect in the 3D modal (#dlg3d)
            page.locator("#sgm_mine").click()
            page.locator(".lc .im.can3d").first.wait_for(timeout=8000)
            page.locator(".lc .bt [data-v3d]").first.click()
            page.locator("#dlg3d #v3dHost canvas").wait_for(timeout=10000)
            cbox = page.locator("#dlg3d #v3dHost canvas").bounding_box()
            self.assertIsNotNone(cbox)
            self.assertGreater(cbox["width"], 200)
            self.assertGreater(cbox["height"], 200)
            page.locator('#dlg3d [data-v3v="front"]').click()
            # Drag-rotate smoothly inside open dialog (no RAF block), toggle auto-rotate & adjust brightness
            page.mouse.move(cbox["x"] + cbox["width"] * 0.5, cbox["y"] + cbox["height"] * 0.5)
            page.mouse.down()
            page.mouse.move(cbox["x"] + cbox["width"] * 0.72, cbox["y"] + cbox["height"] * 0.42, steps=6)
            page.mouse.up()
            page.locator("#dlg3d #v3dSpin").click()
            self.assertIn("on", page.locator("#dlg3d #v3dSpin").get_attribute("class") or "")
            page.wait_for_timeout(160)
            page.locator("#dlg3d #v3dBright").fill("1.7")
            page.locator("#dlg3d #v3dBright").dispatch_event("input")
            page.locator('#dlg3d [data-v3s="wireframe"]').click()
            page.locator("#dlg3d #v3dClose").click()

            # Switch across top-level tabs without errors
            tabs = page.locator("button[data-tab]").all()
            for btn in tabs[:4]:
                if btn.is_visible() and btn.is_enabled():
                    btn.click()
                    page.wait_for_timeout(150)
            self.assertEqual(errors, [], f"Uncaught browser errors on /studio: {errors}")
        finally:
            ctx.close()

    def test_z_generate_3d_models_and_save_to_collection(self):
        from PIL import Image, ImageDraw

        ctx = self.browser.new_context(viewport={"width": 1366, "height": 840})
        page = ctx.new_page()
        errors = []
        bad_urls = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("response", lambda resp: bad_urls.append((resp.status, resp.url)) if resp.status >= 400 and "thumb" not in resp.url else None)

        img_dir = os.path.join(self.tmp, "mv_imgs")
        os.makedirs(img_dir, exist_ok=True)
        for fname, is_side in (("front.png", False), ("left.png", True)):
            im = Image.new("RGB", (96, 96), (250, 250, 250))
            dr = ImageDraw.Draw(im)
            if not is_side:
                dr.rectangle([28, 16, 68, 86], fill=(45, 110, 145))
            else:
                dr.rectangle([32, 16, 64, 86], fill=(45, 110, 145))
            im.save(os.path.join(img_dir, fname))

        try:
            page.goto(f"{self.base_url}/choose?t=e2etok", wait_until="domcontentloaded")
            page.wait_for_selector("#view canvas", timeout=15000)
            page.wait_for_selector("#vbar button", timeout=10000)
            page.wait_for_function("() => typeof S !== 'undefined' && S && typeof H3 !== 'undefined' && H3", timeout=15000)
            page.locator("#vtop").click()
            page.wait_for_timeout(150)
            page.fill("#who", "KTS Gen")

            # Open Library tab -> click '✨ Tạo mẫu 3D'
            page.locator('#mtabs button[data-k="lib"]').click()
            page.locator("#lgen").wait_for(timeout=8000)
            page.locator("#lgen").click()
            page.locator("#gm_prompt").wait_for(timeout=5000)

            # Verify Ctrl+V clipboard image paste populates #gm_ref_img on /choose too
            page.evaluate("""() => {
                const raw = Uint8Array.from(atob("iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAADklEQVR4nGNgGAWjABAAAUQAAX2S8lIAAAAASUVORK5CYII="), c => c.charCodeAt(0));
                const dt = new DataTransfer();
                dt.items.add(new File([raw], "paste_ref.png", { type: "image/png" }));
                document.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
            }""")
            page.locator("#gm_ref_img:not([hidden])").wait_for(timeout=5000)
            page.locator("#gm_ref_clr").click()

            # 1) Create via AI Prompt -> verify saved to collection + place directly into 3D
            page.fill("#gm_name", "Armchair E2E AI")
            page.fill("#gm_prompt", "Ghế armchair gỗ óc chó bọc da bò")
            page.fill("#gm_w", "75")
            page.fill("#gm_d", "80")
            page.fill("#gm_h", "85")
            page.locator("#gm_go").click()
            page.locator("#gm_done .gm-done").wait_for(timeout=20000)
            ai_sku = page.locator("#gm_done code").inner_text().strip()
            self.assertTrue(ai_sku.startswith("USR-"))
            self.assertTrue(page.evaluate("(s) => S.catalog.some(c => c.sku === s)", ai_sku))
            # Place into 3D scene inside a valid listed room
            page.locator("#gm_place_now").click()
            page.wait_for_selector("#placebar.on", timeout=5000)
            vbox = page.locator("#view canvas").bounding_box()
            cx = vbox["x"] + vbox["width"] * 0.5
            cy = vbox["y"] + vbox["height"] * 0.5
            drop_xy = (cx, cy)
            for oy in (110, -110, 70, -70, 140, -140, 0):
                for ox in (0, -30, 30):
                    tx, ty = cx + ox, cy + oy
                    page.mouse.move(tx, ty)
                    page.wait_for_timeout(80)
                    if page.evaluate("() => { const n = document.querySelector('#vnote')?.textContent || ''; return n.includes('Vùng:') && !n.includes('Ngoài') && !n.includes('cầu thang'); }"):
                        drop_xy = (tx, ty)
                        break
                else:
                    continue
                break
            page.mouse.click(drop_xy[0], drop_xy[1])
            page.wait_for_function("(s) => (BK.items || []).some(b => (b.ops || []).some(o => o.sku === s))", arg=ai_sku, timeout=10000)
            placed_id = page.evaluate("() => SEL && SEL.id")
            self.assertTrue(placed_id)
            page.wait_for_function(
                "(id) => { const i = H3.ghostMeshInfo(id); return i && i.exists && i.sharedGeoCount > 0; }",
                arg=placed_id,
                timeout=10000,
            )
            page.keyboard.press("Escape")

            # 2) Open again -> switch to Open-Source Multi-View Photos tab -> verify 4 open-source engines + reconstruct from front+left
            page.locator("#lgen").click()
            page.locator("#gm_tab_mv").click()
            page.wait_for_function("() => document.querySelectorAll('#gm_engine option').length >= 4", timeout=8000)
            opts = page.evaluate("() => Array.from(document.querySelectorAll('#gm_engine option')).map(o => o.value)")
            for req_eng in ("multiview_hull", "hunyuan3d_2mv", "triposr", "instantmesh"):
                self.assertIn(req_eng, opts)
            page.set_input_files("#gm_img_front", os.path.join(img_dir, "front.png"))
            page.set_input_files("#gm_img_left", os.path.join(img_dir, "left.png"))
            page.fill("#gm_name", "Bình E2E Đa Góc")
            page.fill("#gm_w", "42")
            page.fill("#gm_d", "42")
            page.fill("#gm_h", "70")
            page.locator("#gm_go").click()
            page.locator("#gm_done .gm-done").wait_for(timeout=20000)
            mv_sku = page.locator("#gm_done code").inner_text().strip()
            self.assertTrue(mv_sku.startswith("USR-"))
            self.assertTrue(page.evaluate("(s) => S.catalog.some(c => c.sku === s)", mv_sku))
            page.locator("#gm_cancel").click()
            # Item stays visible inside Collection (#lc + #lm)
            page.fill("#lq", "E2E")
            page.wait_for_timeout(450)
            self.assertGreaterEqual(page.locator("#lc .card").count(), 2)
            self.assertEqual(errors, [], f"Uncaught browser errors: {errors}")
            self.assertEqual(bad_urls, [], f"HTTP >=400 errors: {bad_urls}")
        finally:
            ctx.close()


if __name__ == "__main__":
    unittest.main()
