import { zhCN } from '@fumadocs/language/zh-cn';
import { zhTW } from '@fumadocs/language/zh-tw';
import { uiTranslations } from 'fumadocs-ui/i18n';
import { i18n, localeNames } from './i18n';
import es from './ui/es.json';
import fr from './ui/fr.json';
import de from './ui/de.json';
import ko from './ui/ko.json';
import ja from './ui/ja.json';

export const translations = i18n.translations()
  .extend(uiTranslations())
  .preset('zh-Hans', zhCN())
  .preset('zh-Hant', zhTW())
  .add({
    en: {
      displayName: localeNames.en,
      'Open(page actions)': 'Open in',
    },
    'zh-Hans': {
      displayName: localeNames['zh-Hans'],
      'Search(search trigger)': '搜索文档',
      'Search(search dialog)': '搜索文档',
      'On this page(table of contents)': '本页内容',
      'Open(page actions)': '打开方式',
    },
    'zh-Hant': {
      displayName: localeNames['zh-Hant'],
      'Search(search trigger)': '搜尋文件',
      'Search(search dialog)': '搜尋文件',
      'On this page(table of contents)': '本頁內容',
      'Open(page actions)': '開啟方式',
    },
    es: { ...es, displayName: localeNames.es },
    fr: { ...fr, displayName: localeNames.fr },
    de: { ...de, displayName: localeNames.de },
    ko: { ...ko, displayName: localeNames.ko },
    ja: { ...ja, displayName: localeNames.ja },
  });
