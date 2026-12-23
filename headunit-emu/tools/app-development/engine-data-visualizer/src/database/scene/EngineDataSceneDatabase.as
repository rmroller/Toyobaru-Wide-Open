// Scene registry — mirrors the stock database/scene/AppsSceneDatabase.as.
// The outer key must match the modeID (applicationName) and the targetScene of the
// TransitionDatabase. layerLevel 0 = same layer as the stock views.
package database.scene {

    import framework.scene.BaseSceneDatabase;
    import view.EngineDataView;

    public class EngineDataSceneDatabase extends BaseSceneDatabase {

        public static const data:Object = {"VIEW_MODE_ENGINEDATA":{
            "DEFAULT":"ENGINEDATA001ViewScene",
            "ENGINEDATA001ViewScene":[{
                "screenClass":EngineDataView,
                "layerLevel":0
            }]
        }};

        public function EngineDataSceneDatabase() {
            super();
        }

        override protected function get SCENE_LIST():Object {
            return data;
        }
    }
}
