// Robotlegs mediator mapping — mirrors the stock context/AppsContextConfig.as, including
// the "namespace1::toMediator" namespace trick (robotlegs mediatorMap DSL).
package context {

    import presenter.EngineDataPresenter;
    import robotlegs.bender.extensions.mediatorMap.api.IMediatorMap;
    import robotlegs.bender.framework.api.IConfig;
    import view.EngineDataView;

    public class EngineDataContextConfig implements IConfig {

        [Inject]
        public var mediatorMap:IMediatorMap;

        public function EngineDataContextConfig() {
            super();
        }

        public function configure():void {
            mediatorMap.map(EngineDataView).namespace1::toMediator(EngineDataPresenter);
        }
    }
}

namespace namespace1 = "robotlegs.bender.extensions.mediatorMap.dsl:IMediatorMapper";
