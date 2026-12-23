// AllWords (i18n) — mirrors the stock resource/allWords/VIEW_MODE_APPS/AppsAllWords.as but
// WITHOUT XLIFF files: the view is text-only with strings hardcoded in EngineDataView, so
// no translations are needed. The (empty) manager is instantiated so BaseScreen.allWords
// is not null (the framework queries it when mounting the screen).
package resource.allWords.VIEW_MODE_ENGINEDATA {

    import framework.resource.AllWordsManager;
    import framework.resource.IAllWordsCreator;

    public class EngineDataAllWords implements IAllWordsCreator {

        private static var _allWords:AllWordsManager = null;

        public function EngineDataAllWords() {
            super();
        }

        public function get allWordsManager():AllWordsManager {
            return _allWords;
        }

        public function create(param1:String):void {
            if (param1 == null || param1 == "") {
                return;
            }
            if (_allWords == null) {
                _allWords = new AllWordsManager();
                // No addAllWordsFile(...): strings are hardcoded in the view.
            }
        }

        public function dispose():void {
            _allWords = null;
        }
    }
}
