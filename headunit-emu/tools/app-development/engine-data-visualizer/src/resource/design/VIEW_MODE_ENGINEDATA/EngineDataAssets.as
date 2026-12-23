// Assets (design atlas) — mirrors the stock resource/design/VIEW_MODE_APPS/AppsAssets.as but
// WITHOUT an own ATF atlas: the view draws with Starling quads + TextField only, no
// icons/images needed. Empty AssetManager so BaseScreen.assets is not null.
package resource.design.VIEW_MODE_ENGINEDATA {

    import starling.utils.AssetManager;
    import starling.utils.IAssetsCreator;

    public class EngineDataAssets implements IAssetsCreator {

        private static var _assets:AssetManager = null;

        public function EngineDataAssets() {
            super();
        }

        public function get assetManager():AssetManager {
            return _assets;
        }

        public function create():void {
            if (_assets == null) {
                _assets = new AssetManager();
                // No enqueue(...atf/.xml): quad/text-only view.
            }
        }

        public function dispose():void {
            if (_assets != null) {
                _assets.dispose();
                _assets = null;
            }
        }
    }
}
