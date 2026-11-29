import { releaseBranch, repository } from './urls';

export const DEPLOY_BUTTONS_LIVE = false;
const RENDER_DEPLOY_LIVE = true;
const RAILWAY_DEPLOY_LIVE = true;
const renderBlueprint = `https://render.com/deploy?repo=${repository}/tree/${releaseBranch}`;

export const deployProviders = {
  fly: {
    mark: 'fly',
    name: 'Fly.io',
    href: '/docs/deploy#fly',
    enabled: true,
    label: {
      en: 'Free with a card',
      'zh-Hans': '添加付款卡即可免费',
      'zh-Hant': '新增付款卡即可免費',
      es: 'Gratis con tarjeta',
      fr: 'Gratuit avec une carte',
      de: 'Kostenlos mit Karte',
      ko: '결제 카드 등록 시 무료',
      ja: 'カード登録で無料',
    },
  },
  render: {
    mark: 'render',
    name: 'Render',
    href: DEPLOY_BUTTONS_LIVE
      ? `https://render.com/deploy?repo=${encodeURIComponent(`${repository}/tree/${releaseBranch}`)}`
      : `${repository}/blob/${releaseBranch}/deploy/README.md#render`,
    oneClickHref: RENDER_DEPLOY_LIVE ? renderBlueprint : undefined,
    enabled: true,
    label: {
      en: 'From $7.25 per month',
      'zh-Hans': '每月 7.25 美元起',
      'zh-Hant': '每月 7.25 美元起',
      es: 'Desde 7,25 USD al mes',
      fr: 'Dès 7,25 $ US par mois',
      de: 'Ab 7,25 USD im Monat',
      ko: '월 7.25달러부터',
      ja: '月額 7.25 米ドルから',
    },
  },
  railway: {
    mark: 'railway',
    name: 'Railway',
    href: '/docs/deploy#railway',
    oneClickHref: RAILWAY_DEPLOY_LIVE ? 'https://railway.com/deploy/swb' : undefined,
    enabled: true,
    label: {
      en: 'Hobby from $5 per month',
      'zh-Hans': 'Hobby 每月 5 美元起',
      'zh-Hant': 'Hobby 每月 5 美元起',
      es: 'Hobby desde 5 USD al mes',
      fr: 'Hobby dès 5 $ US par mois',
      de: 'Hobby ab 5 USD im Monat',
      ko: 'Hobby 월 5달러부터',
      ja: 'Hobby 月額 5 米ドルから',
    },
  },
} as const;
