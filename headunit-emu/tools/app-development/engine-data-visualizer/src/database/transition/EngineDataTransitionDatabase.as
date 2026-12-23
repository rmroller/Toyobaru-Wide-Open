// Transition registry — mirrors the stock database/transition/AppsTransitionDatabase.as.
// actionType "Start" (scoped to this application) => SceneTransitionFacade.defaultTransition()
// launches the view. targetScene = modeID.
package database.transition {

    import framework.transition.BaseTransitionDatabase;

    public class EngineDataTransitionDatabase extends BaseTransitionDatabase {

        private static const data:Array = [{
            "currentScene":"Global",
            "actionType":"Start",
            "validationClasses":[],
            "targetScene":"VIEW_MODE_ENGINEDATA",
            "animationClass":null
        }];

        public function EngineDataTransitionDatabase() {
            super();
        }

        override protected function get TRANSITION_LIST():Array {
            return data;
        }
    }
}
