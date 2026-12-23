// Engine data visualizer view — layout v5 "GR Motorsport Telemetry" (racing skin).
// On-screen strings stay in Spanish (device language; the HU HMI is Spanish) —
// annotated inline with English where helpful.
// CLASSES VERIFIED by compilation against director_fw.swc (2026-12-18):
//   starling.display.Quad / starling.display.Sprite / starling.text.TextField / starling.events.Event
//   starling.display.Shape and starling.graphics.Graphics DO NOT EXIST in the HU framework
//   -> all drawing is quads (panels = border quad + inset fill quad; arc LEDs = rotated quads).
// TextField: 3-arg ctor + props .text/.fontSize/.color/.x/.y [V previously compiled skeleton].
// Design space 800x480.
package view {

    import framework.screen.BaseScreen;
    import starling.display.Quad;
    import starling.text.TextField;

    public class EngineDataView extends BaseScreen {

        private static const FONT:String = "Verdana";
        private static const CYAN:uint   = 0x00E5FF;
        private static const RED:uint    = 0xEB0A1E;
        private static const RED_BR:uint = 0xFF1744;
        private static const GREEN:uint  = 0x00E676;
        private static const AMBER:uint  = 0xFFC400;
        private static const BLUE:uint   = 0x2979FF;
        private static const PURPLE:uint = 0xD500F9;
        private static const WHITE:uint  = 0xF2F4F8;
        private static const GRAY:uint   = 0x8A93A3;
        private static const DIM:uint    = 0x7A8291;
        private static const PANEL:uint  = 0x10131A;
        private static const BORDER:uint = 0x3A3F4A;
        private static const LED_OFF:uint= 0x23252B;

        // RPM arc: center (400,430), radius 390; LEDs span x 110..690
        private static const ACX:Number = 400;
        private static const ACY:Number = 430;
        private static const AR:Number  = 390;
        private static const PHI_MIN:Number = Math.asin(-290/390);
        private static const PHI_MAX:Number = Math.asin( 290/390);

        private var _leds:Array = [];
        private var _cyanSegs:Array = [];
        private var _rpmTxt:TextField;
        private var _gearTxt:TextField;
        private var _speedTxt:TextField;
        private var _speedUnit:TextField;
        private var _tireUnit:TextField;
        private var _simulated:Boolean;
        private var _odoTxt:TextField;
        private var _tireVal:TextField;
        private var _tireBar:Quad;
        private var _igOut:Quad; private var _igIn:Quad; private var _igTxt:TextField;
        private var _accOut:Quad; private var _accIn:Quad; private var _accTxt:TextField;
        private var _fuelOut:Quad; private var _fuelIn:Quad; private var _fuelTxt:TextField;
        private var _strVal:TextField;
        private var _transVal:TextField;
        private var _avhVal:TextField; private var _hbaVal:TextField;
        private var _canTxt:TextField;
        private var _chipVals:Array = [];
        private var _chipTags:Array = [];
        private var _simBadge:TextField;

        public function EngineDataView() {
            super();
        }

        override public function create():void {
            // background + header
            addQ(0, 0, 800, 480, 0x0C0E13);
            addQ(0, 0, 800, 30, 0x10131A);
            addC("GR86  ///  MOTORSPORT TELEMETRY", 400, 8, 15, WHITE);
            addQ(300, 26, 200, 3, RED);
            // simulation-mode badge (set by the presenter; hidden on a real HU)
            _simBadge = addL("", 555, 9, 9, AMBER);
            _simBadge.visible = false;

            buildArc();
            buildRpmDigital();
            buildCenter();
            buildLeft();
            buildRight();
            buildBottomChips();

            _initializeStatus = true;
        }

        // ---------- helpers ----------
        private function addQ(x:Number, y:Number, w:Number, h:Number, color:uint, alpha:Number = 1):Quad {
            var q:Quad = new Quad(w, h, color);
            q.alpha = alpha; q.x = x; q.y = y;
            addChild(q);
            return q;
        }

        private function addL(t:String, x:Number, y:Number, size:int, color:uint):TextField {
            var tf:TextField = new TextField(360, size + 10, t, FONT, size, color);
            tf.hAlign = "left";
            tf.x = x; tf.y = y;
            addChild(tf);
            return tf;
        }

        private function addC(t:String, cx:Number, y:Number, size:int, color:uint):TextField {
            var tf:TextField = new TextField(500, size + 10, t, FONT, size, color);
            tf.x = cx - tf.width / 2; tf.y = y;
            addChild(tf);
            return tf;
        }

        private function arcPt(phi:Number, r:Number):Array {
            return [ACX + r * Math.sin(phi), ACY - r * Math.cos(phi)];
        }

        // ---------- RPM arc + shift LEDs ----------
        private function buildArc():void {
            var i:int;
            // LEDs (28: 7 green, 7 amber, 7 red, 4 blue, 3 purple)
            for (i = 0; i < 28; i++) {
                var phi:Number = PHI_MIN + (i / 27) * (PHI_MAX - PHI_MIN);
                var p:Array = arcPt(phi, AR);
                var led:Quad = new Quad(11, 8, LED_OFF);
                led.pivotX = 5.5; led.pivotY = 4;
                led.x = p[0]; led.y = p[1];
                led.rotation = phi;
                addChild(led);
                _leds.push(led);
            }
            // redline band 7.4-8 (red segments under the LEDs)
            var phiA:Number = Math.asin((110 + (7.4 / 8) * 580 - ACX) / AR);
            for (i = 0; i < 6; i++) {
                var pr:Number = phiA + ((PHI_MAX - phiA) * (i + 0.5)) / 6;
                var pp:Array = arcPt(pr, AR - 12);
                var seg:Quad = new Quad(10, 5, RED_BR);
                seg.pivotX = 5; seg.pivotY = 2.5;
                seg.x = pp[0]; seg.y = pp[1]; seg.rotation = pr;
                addChild(seg);
            }
            // RPM fill band (cyan, switchable segments)
            for (i = 0; i < 28; i++) {
                var pc:Number = PHI_MIN + (i / 27) * (PHI_MAX - PHI_MIN);
                var pq:Array = arcPt(pc, AR - 20);
                var cy:Quad = new Quad(9, 4, CYAN);
                cy.pivotX = 4.5; cy.pivotY = 2;
                cy.x = pq[0]; cy.y = pq[1]; cy.rotation = pc;
                cy.visible = false;
                addChild(cy);
                _cyanSegs.push(cy);
            }
            // numbers 0..8 + unit label
            for (i = 0; i <= 8; i++) {
                var xn:Number = 110 + (i / 8) * 580;
                var pn:Number = Math.asin((xn - ACX) / AR);
                var np:Array = arcPt(pn, AR - 32);
                addC(String(i), np[0], np[1] - 8, 13, WHITE);
            }
            addL("x1000 RPM", 700, 190, 9, GRAY);
        }

        private function buildRpmDigital():void {
            _rpmTxt = addC("----", 400, 78, 30, DIM);
            // "RPM · cutoff 7400" / "[CAN 0x040 helper pending — no ANE source]"
            addC("RPM · corte 7400", 400, 116, 10, GRAY);
            addC("[helper CAN 0x040 pendiente — sin fuente en ANE]", 400, 130, 8, DIM);
        }

        // ---------- center: gear + speed + odo ----------
        private function buildCenter():void {
            addQ(348, 196, 104, 64, RED_BR);
            addQ(350.5, 198.5, 99, 59, 0x1A0D10);
            _gearTxt = addC("--", 400, 202, 40, DIM);
            addC("MARCHA", 400, 264, 10, GRAY); // "gear"
            _speedTxt = addC("--", 400, 282, 42, WHITE);
            _speedUnit = addC("RAW", 400, 330, 12, GRAY);
            _odoTxt = addC("ODO  ----- km", 400, 348, 12, 0xC9D3DE);
        }

        // ---------- left column ----------
        private function buildLeft():void {
            // TIRE
            mkPanel(24, 196, 164, 52, "TIRE  [can_param]");
            _tireVal = addL("--", 32, 216, 19, WHITE);
            _tireUnit = addL("RAW", 90, 222, 10, GRAY);
            addQ(32, 238, 148, 3, 0x23252B);
            _tireBar = addQ(32, 238, 148, 3, GREEN);
            _tireBar.visible = false;
            // IG / ACC
            _igOut = addQ(24, 256, 80, 40, BORDER);
            _igIn  = addQ(25.5, 257.5, 77, 37, 0x1A1C22);
            _igTxt = addC("IG", 64, 266, 13, DIM);
            _accOut = addQ(108, 256, 80, 40, BORDER);
            _accIn  = addQ(109.5, 257.5, 77, 37, 0x1A1C22);
            _accTxt = addC("ACC", 148, 266, 13, DIM);
            // LOW FUEL
            _fuelOut = addQ(24, 304, 164, 34, BORDER);
            _fuelIn  = addQ(25.5, 305.5, 161, 31, 0x1A1C22);
            _fuelTxt = addC("LOW FUEL", 106, 312, 12, DIM);
            // STR ANG (SteeringAngleProperty — real source)
            mkPanel(24, 346, 164, 52, "STR ANG  [vehicleinformation]");
            _strVal = addL("--", 32, 366, 19, WHITE);
            addL("°", 90, 372, 10, GRAY);
        }

        // ---------- right column ----------
        private function buildRight():void {
            mkPanel(612, 196, 164, 44, "TRANS  [can_param]");
            _transVal = addL("--", 620, 212, 19, WHITE);
            // AVH · HBA
            mkPanel(612, 248, 164, 44, "AVH · HBA  [can_param]");
            _avhVal = addL("--", 620, 264, 17, WHITE);
            _hbaVal = addL("--", 704, 264, 17, WHITE);
            // CAN STATUS
            addQ(612, 300, 164, 98, CYAN);
            addQ(613.5, 301.5, 161, 95, PANEL);
            // "CONECTANDO..." = connecting; "bus VI + diag one-shot"; "RPM helper: pending"
            _canTxt = addC("CONECTANDO...", 694, 316, 13, AMBER);
            addC("DU_VehicleParamInfoReq", 694, 344, 8, GRAY);
            addC("bus VI + diag one-shot", 694, 358, 8, GRAY);
            addC("RPM helper: pendiente", 694, 378, 8, DIM);
        }

        // ---------- bottom chip row (CAN-helper values pending) ----------
        private function buildBottomChips():void {
            var labels:Array = ["OIL TEMP", "WATER TEMP", "OIL PRESS", "FUEL", "CLOCK"];
            for (var i:int = 0; i < 5; i++) {
                var x:int = 12 + i * 158;
                addQ(x, 434, 150, 38, BORDER);
                addQ(x + 1.5, 435.5, 147, 35, PANEL);
                addL(labels[i], x + 8, 438, 8, GRAY);
                var tag:TextField = addL("[GAP]", x + 100, 438, 7, 0xFF5252);
                _chipTags.push(tag);
                var v:TextField = addL("--", x + 8, 450, 14, DIM);
                _chipVals.push(v);
            }
        }

        private function mkPanel(x:int, y:int, w:int, h:int, label:String):void {
            addQ(x, y, w, h, CYAN);
            addQ(x + 1.5, y + 1.5, w - 3, h - 3, PANEL);
            addL(label, x + 8, y + 4, 9, GRAY);
        }

        // ---------- presenter API ----------
        public function setRpm(frac:Number, rpmText:String = null):void {
            var lit:int = Math.round(frac * 28);
            for (var i:int = 0; i < 28; i++) {
                var c:uint = LED_OFF;
                if (i < lit) {
                    c = (i < 7) ? GREEN : ((i < 14) ? AMBER : ((i < 21) ? RED : ((i < 25) ? BLUE : PURPLE)));
                }
                _leds[i].color = c;
                _cyanSegs[i].visible = (i < lit);
            }
            if (rpmText != null) {
                _rpmTxt.text = rpmText;
            }
            _rpmTxt.color = (lit > 0 || (rpmText != null && rpmText != "----")) ? WHITE : DIM;
        }

        // Simulation-mode badge + status (presenter: startSim/fallback)
        public function setSimMode(on:Boolean, reason:String = ""):void {
            _simulated = on;
            _speedUnit.text = on ? "km/h" : "RAW";
            _tireUnit.text = on ? "PSI" : "RAW";
            _tireBar.visible = on;
            if (_simBadge == null) return;
            _simBadge.visible = on;
            if (on) {
                // "SIMULACIÓN" = SIMULATION
                _simBadge.text = "SIMULACIÓN" + ((reason != null && reason != "") ? " · " + reason : "");
                _simBadge.color = AMBER;
            }
        }

        // Fills the 5 bottom chips with simulated values ([GAP] -> SIM)
        public function setChips(oil:String, water:String, oilp:String, fuel:String, clock:String):void {
            var vals:Array = [oil, water, oilp, fuel, clock];
            for (var i:int = 0; i < 5 && i < _chipVals.length; i++) {
                _chipVals[i].text = vals[i];
                _chipVals[i].color = WHITE;
                if (_chipTags[i] != null) {
                    _chipTags[i].text = "SIM";
                    _chipTags[i].color = CYAN;
                }
            }
        }

        public function setSpeed(v:Number):void {
            _speedTxt.text = isNaN(v) ? "--" : String(_simulated ? Math.round(v) : v);
        }

        public function setGear(s:String):void {
            _gearTxt.text = s;
            _gearTxt.color = (s == "--") ? DIM : WHITE;
        }

        public function setOdo(v:Object):void {
            _odoTxt.text = "ODO  " + String(v) + " km";
        }

        public function setIg(on:Boolean):void {
            _igOut.color = on ? RED_BR : BORDER;
            _igIn.color  = on ? 0xB0071A : 0x1A1C22;
            _igTxt.color = on ? WHITE : DIM;
        }

        public function setAcc(on:Boolean):void {
            _accOut.color = on ? RED_BR : BORDER;
            _accIn.color  = on ? 0xB0071A : 0x1A1C22;
            _accTxt.color = on ? WHITE : DIM;
        }

        public function setFuelWarning(on:Boolean):void {
            _fuelOut.color = on ? RED_BR : BORDER;
            _fuelIn.color  = on ? 0xB0071A : 0x1A1C22;
            _fuelTxt.color = on ? WHITE : DIM;
        }

        public function setCan(tire:Object, trans:Object, avh:Object, hba:Object):void {
            _tireVal.text = String(tire);
            if (_simulated) _tireBar.scaleX = Math.min(1, Math.max(0, Number(tire) / 50));
            _transVal.text = String(trans);
            _avhVal.text = String(avh);
            _hbaVal.text = String(hba);
        }

        public function setStrAng(v:Number):void {
            _strVal.text = String(v);
        }

        public function setCanStatus(active:Boolean):void {
            // "CONECTANDO..." = connecting; ACTIVE stays English (status word)
            _canTxt.text = active ? "ACTIVE" : "CONECTANDO...";
            _canTxt.color = active ? GREEN : AMBER;
        }

        override public function destroy():void {
        }

        override public function show():void {
        }

        override public function hide():void {
        }

        override public function stateUpdate(param1:String):void {
        }
    }
}
