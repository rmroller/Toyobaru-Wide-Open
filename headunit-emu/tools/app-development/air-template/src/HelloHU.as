// HelloHU.as — plantilla mínima AIR para la HU GR86/BRZ (issue #42).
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
