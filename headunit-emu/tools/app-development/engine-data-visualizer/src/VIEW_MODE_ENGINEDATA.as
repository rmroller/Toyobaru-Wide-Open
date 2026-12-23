// VIEW_MODE_ENGINEDATA — document class (main entry) of the engine-data view.
// Mirrors the stock VIEW_MODE_APPS pattern (studied via FFDec decompilation, see
// docs/apps/re/): extends launcher.BaseApplication + super(applicationConfig,
// contextConfig) + launcher/standAlone transition overrides. The Director loads this
// SWF by name convention (ApplicationLauncher.loadApplication =>
// URLRequest("VIEW_MODE_ENGINEDATA.swf")).
package {

    import context.EngineDataContextConfig;
    import database.layer.EngineDataApplicationConfig;
    import director.ActiveContentsMonitorEvent;
    import feathers.themes.BasicTheme;
    import framework.systemLanguage.SystemLanguage;
    import framework.transition.SceneTransitionFacade;
    import launcher.BaseApplication;

    [SWF(width="1080",height="1192",backgroundColor="#ffffff",frameRate="60")]
    public class VIEW_MODE_ENGINEDATA extends BaseApplication {

        public function VIEW_MODE_ENGINEDATA() {
            super(EngineDataApplicationConfig.getInstance(), EngineDataContextConfig);
        }

        override protected function launcherStartTransition(param1:ActiveContentsMonitorEvent):void {
            sceneTransitionFacade.historyClear();
            sceneTransitionFacade.defaultTransition();
        }

        override protected function launcherStopTransition(param1:ActiveContentsMonitorEvent):void {
            sceneTransitionFacade.hide();
        }

        override protected function refreshStartTransition():void {
            var _loc1_:* = activeContentsMonitor.optionInfo;
        }

        override public function finalize():void {
            super.finalize();
        }

        override protected function standAloneStartTransition():void {
            sceneTransitionFacade.defaultTransition();
        }

        override protected function standAlonePrepare():void {
            SceneTransitionFacade.defaultTheme = BasicTheme;
        }

        override protected function setDefaultSystemLanguageOnStandAlone():void {
            SystemLanguage.defaultLanguage = "en-us";
        }
    }
}
