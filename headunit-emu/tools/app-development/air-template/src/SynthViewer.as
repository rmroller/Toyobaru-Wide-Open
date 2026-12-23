// SynthViewer.as — visor de datos sintéticos (issue #46).
// Muestra marcha / velocidad / RPM simulados (ticker de 10 Hz) con la MISMA
// forma de datos que la vista real consume del ANE ServiceContainer
// (ShiftPos.value, VehicleSpeed.speed, RPM por CAN 0x040 bytes 2-3).
// Sirve para validar layout y lógica de presentación sin CAN ni hardware.
package {
    import flash.display.Sprite;
    import flash.text.TextField;
    import flash.utils.Timer;
    import flash.events.TimerEvent;

    public class SynthViewer extends Sprite {
        private static const GEARS:Array = ["P","R","N","1","2","3","4","5","6"];
        private var gearTF:TextField;
        private var speedTF:TextField;
        private var rpmTF:TextField;
        private var t:uint = 0;

        public function SynthViewer() {
            gearTF  = mkText(40, 140, 120);
            speedTF = mkText(40, 260, 300);
            rpmTF   = mkText(40, 380, 300);
            var timer:Timer = new Timer(100);       // 10 Hz, como el refresco CAN
            timer.addEventListener(TimerEvent.TIMER, tick);
            timer.start();
        }
        private function mkText(x:int, y:int, w:int):TextField {
            var tf:TextField = new TextField();
            tf.x = x; tf.y = y; tf.width = w; tf.height = 90;
            addChild(tf);
            return tf;
        }
        private function tick(e:TimerEvent):void {
            t++;
            // Curva sintética: aceleración hasta 6ª, ~220 km/h máx, RPM 1000-7200.
            var speed:int = Math.min(220, (t / 30) * 8);              // km/h
            var gear:int  = Math.min(8, 3 + int(t / 150));            // índice GEARS
            var rpm:int   = 1000 + int((t % 150) * 41);               // 1000-7100
            gearTF.text  = "GEAR:  " + GEARS[gear];
            speedTF.text = "SPEED: " + speed + " km/h";
            rpmTF.text   = "RPM:   " + (speed > 0 ? String(rpm) : "----");
        }
    }
}
