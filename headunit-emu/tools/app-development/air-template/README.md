# Plantilla AIR offline para la HU GR86/BRZ (issues #42 y #46)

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
