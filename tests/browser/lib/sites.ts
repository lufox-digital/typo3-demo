/** The two sites of the instance and the pages the suite opens in a browser. */

export interface PageUnderTest {
  /** Key in accessibility-baseline.json: renaming it orphans its entries. */
  name: string;
  path: string;
}

export interface Site {
  name: string;
  /** Origin, without a trailing slash. Empty: this site is not tested. */
  url: string;
  credentials?: { username: string; password: string; origin: string; send: 'always' };
  pages: PageUnderTest[];
  sitemaps: string[];
  newsList: string;
  form: string;
  /** Stated here, so that a notice that disappears fails instead of skipping its test. */
  cookieNotice: boolean;
}

export const viewports = {
  mobile: { width: 390, height: 844 },
  desktop: { width: 1280, height: 900 },
};

const origin = (value: string | undefined) => (value ? new URL(value).origin : '');

const demoUrl = origin(process.env.BASE_URL);
if (!demoUrl) {
  throw new Error('BASE_URL is not set, for example BASE_URL=https://typo3-demo.lufox.de');
}

const falkenquellUrl = origin(process.env.FALKENQUELL_URL);
if (process.env.CI && !falkenquellUrl) {
  // Without this a lost variable would skip half of the suite in a green job.
  throw new Error('FALKENQUELL_URL is not set; CI tests both sites');
}

export const demo: Site = {
  name: 'demo',
  url: demoUrl,
  pages: [
    { name: 'home', path: '/' },
    { name: 'home-de', path: '/de/' },
    { name: 'content-examples', path: '/content-examples' },
    { name: 'page-layouts', path: '/pages' },
    { name: 'page-examples', path: '/page-examples' },
    { name: 'extensions', path: '/extensions' },
    { name: 'extension-page', path: '/extensions/rte-ckeditor-image' },
    { name: 'news-list', path: '/blog' },
    { name: 'contact-form', path: '/content-examples/default-title' },
    { name: 'login', path: '/login' },
  ],
  sitemaps: ['/sitemap.xml', '/de/sitemap.xml'],
  newsList: '/blog',
  form: '/content-examples/default-title',
  cookieNotice: true,
};

export const falkenquell: Site = {
  name: 'falkenquell',
  url: falkenquellUrl,
  credentials: process.env.FALKENQUELL_USER
    ? {
        username: process.env.FALKENQUELL_USER,
        password: process.env.FALKENQUELL_PASSWORD ?? '',
        origin: falkenquellUrl,
        send: 'always',
      }
    : undefined,
  pages: [
    { name: 'home', path: '/' },
    { name: 'town-hall', path: '/rathaus-service/buergerbuero' },
    { name: 'living', path: '/leben-in-falkenquell/freizeit-kultur' },
    { name: 'town', path: '/stadt-entwicklung/stadtportrait' },
    { name: 'news-list', path: '/aktuelles/news' },
    { name: 'report-form', path: '/mitmachen/maengelmelder' },
  ],
  sitemaps: ['/sitemap.xml', '/en/sitemap.xml'],
  newsList: '/aktuelles/news',
  form: '/mitmachen/maengelmelder',
  cookieNotice: false,
};

export const sites = [demo, falkenquell];
