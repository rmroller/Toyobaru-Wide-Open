// Application config of the view — mirrors the stock database/layer/AppsApplicationConfig.as.
// applicationName = modeID => the Director loads "VIEW_MODE_ENGINEDATA.swf" by convention.
package database.layer {

    import database.scene.EngineDataSceneDatabase;
    import database.transition.EngineDataTransitionDatabase;
    import framework.layer.BaseApplicationConfig;
    import resource.allWords.VIEW_MODE_ENGINEDATA.EngineDataAllWords;
    import resource.design.VIEW_MODE_ENGINEDATA.EngineDataAssets;

    public class EngineDataApplicationConfig extends BaseApplicationConfig {

        private static var mySelf:EngineDataApplicationConfig = null;

        public function EngineDataApplicationConfig(param1:EngineDataSingletonEnforcer) {
            super();
            if (param1 == null) {
                throw new Error("Direct caller of the constructer is prohibited");
            }
        }

        public static function getInstance():EngineDataApplicationConfig {
            if (mySelf == null) {
                mySelf = new EngineDataApplicationConfig(new EngineDataSingletonEnforcer());
            }
            return mySelf;
        }

        override public function get applicationName():String {
            return "VIEW_MODE_ENGINEDATA";
        }

        override public function get sceneDatabaseClass():Class {
            return EngineDataSceneDatabase;
        }

        override public function get transitionDatabaseClass():Class {
            return EngineDataTransitionDatabase;
        }

        override public function get assetsClass():Class {
            return EngineDataAssets;
        }

        override public function get useDefaultTheme():Boolean {
            return true;
        }

        override public function get allWordsClass():Class {
            return EngineDataAllWords;
        }

        override public function get defaultLayerLevel():int {
            return 1;
        }

        override public function get nativeWidth():Number {
            return 800;
        }

        override public function get nativeHeight():Number {
            return 480;
        }

        override public function get relationDirector():Boolean {
            return true;
        }

        override public function get autoBeepPlay():Boolean {
            return true;
        }
    }
}

// Enforcer with a unique name (the stock one is "SingletonEnforcer" in the default
// package; renamed to avoid colliding with the one director_fw.swc may bring).
class EngineDataSingletonEnforcer {

    public function EngineDataSingletonEnforcer() {
        super();
    }
}
