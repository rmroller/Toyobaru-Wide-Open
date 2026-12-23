#!/usr/bin/env python3
"""Genera los ficheros de la plantilla AIR offline (issue #42) y del visor
de datos sintéticos (issue #46). Esta misma herramienta vuelve a crearlos
en cualquier host — nada propietario dentro."""
import os

BASE = os.path.dirname(os.path.abspath(__file__))

HELLO_AS = r'''// HelloHU.as — plantilla mínima AIR para la HU GR86/BRZ (issue #42).
// Sin ANE, sin servicios: sólo prueba de toolchain (compila y renderiza texto).
// Compilar: bash build.sh   -> hello.swf (SWF v21, igual formato que los VIEW_MODE de la HU)
package {
    import flash.display.Sprite;
    import flash.text.TextField;
    import flash.events.Event;

    public class HelloHU extends Sprite {
        private var tf:TextField;
        private var frames:int = 0;
        public function HelloHU() {
            tf = new TextField();
            tf.width = 800; tf.height = 200;
            tf.x = 40; tf.y = 200;
            tf.text = "HU TEMPLATE OK";
            addChild(tf);
            addEventListener(Event.ENTER_FRAME, tick);
        }
        private function tick(e:Event):void {
            frames++;
            tf.text = "HU TEMPLATE OK  frame " + frames;
        }
    }
}
'''

SYNTH_AS = r'''// SynthViewer.as — visor de datos sintéticos (issue #46).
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
'''

BUILD_SH = r'''#!/usr/bin/env bash
# Compila la plantilla AIR offline (AIR SDK 32 compiler + JDK >= 11).
#   bash build.sh            -> hello.swf y synthviewer.swf (SWF v21 como los VIEW_MODE de la HU)
#   AMXMLC=/ruta/bin/amxmlc bash build.sh
set -euo pipefail
cd "$(dirname "$0")"
AMXMLC="${AMXMLC:-}"
if [ -z "$AMXMLC" ]; then
  for c in amxmlc /opt/adobe/air_sdk/bin/amxmlc; do
    if command -v "$c" >/dev/null 2>&1 || [ -x "$c" ]; then AMXMLC="$c"; break; fi
  done
fi
[ -n "$AMXMLC" ] || { echo "ERROR: exporta AMXMLC=/ruta/bin/amxmlc (AIR SDK 32 compiler)" >&2; exit 1; }

"$AMXMLC" -swf-version=21 -o hello.swf        src/HelloHU.as
"$AMXMLC" -swf-version=21 -o synthviewer.swf  src/SynthViewer.as
echo "OK: hello.swf, synthviewer.swf"
'''

README = r'''# Plantilla AIR offline para la HU GR86/BRZ (issues #42 y #46)

Plantilla mínima de vista AIR (AIR SDK 32 compiler, `-swf-version=21` — el mismo
formato v21/LZMA que los `VIEW_MODE_*.swf` de fábrica) + visor de datos sintéticos.
**Sin ANE, sin ServiceContainer, sin hardware**: sólo `flash.*`.

## Ficheros

| Fichero | Papel |
|---|---|
| `src/HelloHU.as` | plantilla mínima (texto + ENTER_FRAME): prueba de toolchain. |
| `src/SynthViewer.as` | visor de datos sintéticos: marcha/velocidad/RPM simulados a 10 Hz con la misma forma de datos que la vista real (ShiftPos / VehicleSpeed / RPM CAN 0x040). |
| `build.sh` | compila ambos SWF con amxmlc. |

## Uso

```sh
AMXMLC=/ruta/airsdk/bin/amxmlc bash build.sh
# -> hello.swf, synthviewer.swf (SWF v21)
```

El visor sintético sirve para iterar layout/lógica de presentación sin CAN ni
unidad; la vista real (`VIEW_MODE_ENGINEDATA`, ../engine-data-visualizer/README.md) consume los mismos datos del ANE en la unidad.

Para previsualizar el SWF sin la HU: Ruffle (soporte Stage3D parcial) o el
AIRPlayer del guest con el entorno de la skill `gr86-radio-firmware`
(hmi-emulacion-graficos) [GAP en VM: el HMI completo requiere Stage3D/banco].
'''

os.makedirs(os.path.join(BASE, 'src'), exist_ok=True)
files = {
    'src/HelloHU.as': HELLO_AS,
    'src/SynthViewer.as': SYNTH_AS,
    'build.sh': BUILD_SH,
    'README.md': README,
}
for rel, content in files.items():
    with open(os.path.join(BASE, rel), 'w') as f:
        f.write(content)
os.chmod(os.path.join(BASE, 'build.sh'), 0o755)
print("generados:", ", ".join(files))
