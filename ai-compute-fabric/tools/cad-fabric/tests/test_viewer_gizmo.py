"""The 3D editor's move/turn handles are three.js TransformControls, bundled with the app (no internet, same MIT licence as three.js)."""
import os
import re
import unittest

_STATIC = os.path.join(os.path.dirname(__file__), "..", "src", "cadfabric", "static")


def _read(*p):
    with open(os.path.join(_STATIC, *p), encoding="utf-8") as f:
        return f.read()


class TestGizmoBundled(unittest.TestCase):
    def test_vendored_file_imports_only_the_bundled_three_and_loads_nothing_remote(self):
        src = _read("vendor", "TransformControls.js")
        self.assertIn("from './three.module.js'", src)
        self.assertNotIn("from 'three'", src)
        self.assertIsNone(re.search(r"https?://(?!threejs\.org|github\.com)", src.replace("https://threejs.org", "")), "remote address in a bundled library")
        self.assertNotRegex(src, r"\bfetch\(|XMLHttpRequest|\beval\(")
        self.assertTrue(os.path.isfile(os.path.join(_STATIC, "licenses", "three.js.txt")))

    def test_viewer_uses_it_and_exposes_the_switch(self):
        v = _read("viewer3d.js")
        self.assertIn('from "./vendor/TransformControls.js"', v)
        for api in ("setGizmo(mode)", "getGizmo()", "onRotate"):
            self.assertIn(api, v)
        self.assertIn("gizBusy()", v)                                   # the floor-drag must not start while a handle is grabbed

    def test_editor_page_wires_rotation_and_the_toolbar_switch(self):
        h = _read("..", "choose_page.html")
        for needle in ("onRotate:rotateBy", 'data-a="gizmo"', "cycleGizmo"):
            self.assertIn(needle, h)


if __name__ == "__main__":
    unittest.main()


class TestNoBasketForStaff(unittest.TestCase):
    """Staff edit directly: edits apply at once and save by themselves; the 'basket' tab exists only for guests (who can only propose)."""

    def setUp(self):
        self.h = _read("..", "choose_page.html")

    def test_there_is_no_basket_tab_or_basket_wording_for_anyone(self):
        self.assertNotIn('"🧺', self.h)
        self.assertNotIn("function drawBasket", self.h)
        self.assertNotIn("giỏ", self.h)
        self.assertIn("function guestBoxHtml()", self.h)                 # guests' proposals are accepted/rejected by the architect in a box

    def test_a_refused_edit_is_a_toast_not_a_dialog(self):
        self.assertIn("Không thực hiện được", self.h)
        self.assertNotIn("propose(b2,label)", self.h)

    def test_staff_edits_stay_pending_until_the_user_presses_save(self):
        self.assertNotIn("scheduleAuto", self.h)
        self.assertNotIn("autoSave", self.h)
        for needle in ("async function saveNow()", 'id="savebtn"', 'id="dropall"', 'id="undosv"', '"/api/arch/revert"'):
            self.assertIn(needle, self.h)
        self.assertIn("if(SAVING){note(", self.h)                      # no editing while the new revision is being built


class TestPendingItemsAreRealParts(unittest.TestCase):
    """A dropped item (pending until saved) is a virtual part the user can click, drag and turn - not a dead outline."""

    def test_ghost_boxes_are_registered_as_pickable_parts(self):
        js = _read("..", "static", "viewer3d.js")
        a = js.index("setGhosts(list)")
        body = js[a:js.index("setPartHidden(id, hidden)")]
        for needle in ("parsed.partsMap.set(g.id, entry)", "ghost: true", "m.userData.partId = g.id", "heldId", "g.parts"):
            self.assertIn(needle, body)

    def test_viewer_has_live_preview_snap_guides_pivot_rotation_and_cleanup(self):
        js = _read("..", "static", "viewer3d.js")
        for needle in ("setPreview(spec)", "setSnapGuides(guides)", "entry.localCenter", "applyEntryTransform", "gizmo.camera = camera", "gizmo.dispose()", "clearPreviewGeo()", "opts.hideSelHud", "resolveMove", "translationSnap = null", "glbProtoCache", "buildGlbVisual"):
            self.assertIn(needle, js)

    def test_editor_has_pointer_placement_client_snap_and_redo(self):
        h = _read("..", "choose_page.html")
        for needle in ("const PLACER=", "function clientSnap(", "id=\"placebar\"", "function redoLast()", "hideSelHud:true", "updatePlanGhost(", "function drawDetail()", "function resolveLiveMove(", "APPLYING", "function glbUrlOf(", "function startProgPoll(", "/api/arch/basket/progress", "/static/choose_tools.js", "getGroupIds", "copyMulti", "alignMulti"):
            self.assertIn(needle, h)
        self.assertNotIn('$("view").parentElement.appendChild(box)', h)
        self.assertNotIn("giỏ", h.lower())
        tools = _read("..", "static", "choose_tools.js")
        for needle in ("export function canSlideOpening(", "export function resolveOpeningSlide(", "export function openingOffsetDelta(", "export async function applyCombinedProposals(", "export function multiBarHtml("):
            self.assertIn(needle, tools)
        self.assertNotIn("giỏ", tools.lower())
        vjs = _read("..", "static", "viewer3d.js")
        self.assertIn("setMultiSelected", vjs)
        self.assertIn("getGroupIds", vjs)
        self.assertIn("o.userData.sharedGeo = true", vjs)
        self.assertNotIn("sharedGeo = false", vjs)
        self.assertIn("if (o.geometry && !o.userData.sharedGeo) o.geometry.dispose()", vjs)

        fux_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "src", "cadfabric", "static", "form_ux.js")
        self.assertTrue(os.path.isfile(fux_path))
        fux = open(fux_path, encoding="utf-8").read()
        self.assertIn("parseFieldNum", fux)
        self.assertIn("isImeEnter", fux)
        self.assertNotIn("giỏ", fux.lower())
        for pg in ("choose_page.html", "studio_page.html", "web_page.html"):
            p = os.path.join(os.path.dirname(os.path.dirname(__file__)), "src", "cadfabric", pg)
            txt = open(p, encoding="utf-8").read()
            self.assertIn("/static/form_ux.js", txt)
            self.assertIn('inputmode="decimal"', txt)
        ch = open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "src", "cadfabric", "choose_page.html"), encoding="utf-8").read()
        self.assertNotIn("giỏ", ch.lower())
        for tok in ("LOAD_SEQ", "STATE_GEN", "patchLibChrome", "PLACER.active", "upsertCatalogModel", "replaceBim", "istorey", "moveToStorey", "storeyAtAbsZ", "data-elevq", 'id="pbelev"', "partLabelOf", "tempHiddenIds", "tempHidePart", "clearTempHidden", 'id="vunhide"', 'id="ihide"', 'id="szw"', 'id="szlock"', 'id="szapply"', 'id="szreset"', 'id="hiddenpop"', "tempUnhidePart", "/api/arch/furnish/prewarm", "data-fsw", "FINISH_SWATCHES", "setPartColors", "applyPartColors3d", "setVnote", "planRaf", "let px=Math.round(tx),py=Math.round(ty)"):
            self.assertIn(tok, ch)
        for tok in ("glbProtoReady", "ghostSig", "ghostNodeUuid", "isBusy()", "TEXCOORD_0", "COLOR_0", "vertexColors", "setPartColors", "baseColorTexture", "alphaTest", "skipEdges", "replacedBimParts", "ghostMeshInfo", "dz: d.dz", "v3-depth-menu", "openDepthMenu", "openDepthMenuAt", "raycastIdsAt", "onDepthKey", "labelFor", "onTempHide", "partSlices", "syncProxyMask", "updateEntryMatrices", "dragRaf", "snapGuidePool", "partDragging"):
            self.assertIn(tok, vjs)
        self.assertNotIn("!(dragState && dragState.moved)", vjs)
