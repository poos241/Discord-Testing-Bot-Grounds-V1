// @ts-check

/** @type {import('@docusaurus/types').Config} */
const config = {
  title: 'Havenly Bot 2.0 & Havenly Helper Handbook',
  tagline: 'How the two bots are built — architecture, patterns, and examples',
  url: 'https://poos241.github.io',
  baseUrl: '/Discord-Testing-Bot-Grounds-V1/',
  organizationName: 'poos241',
  projectName: 'Discord-Testing-Bot-Grounds-V1',
  onBrokenLinks: 'throw',
  i18n: {
    defaultLocale: 'en',
    locales: ['en'],
  },
  presets: [
    [
      'classic',
      /** @type {import('@docusaurus/preset-classic').Options} */
      ({
        docs: {
          sidebarPath: './sidebars.js',
          editUrl:
            'https://github.com/poos241/Discord-Testing-Bot-Grounds-V1/edit/main/website/',
        },
        blog: false,
        theme: {
          customCss: './src/css/custom.css',
        },
      }),
    ],
  ],
  // Second docs instance: the Little Haven modpack guide, with its own
  // sidebar. Same public URLs as before (routeBasePath 'docs/little-haven').
  plugins: [
    [
      '@docusaurus/plugin-content-docs',
      /** @type {import('@docusaurus/plugin-content-docs').Options} */
      ({
        id: 'little-haven',
        path: 'little-haven-docs',
        routeBasePath: 'docs/little-haven',
        sidebarPath: './sidebars-little-haven.js',
        editUrl:
          'https://github.com/poos241/Discord-Testing-Bot-Grounds-V1/edit/main/website/',
      }),
    ],
  ],
  themeConfig:
    /** @type {import('@docusaurus/preset-classic').ThemeConfig} */
    ({
      navbar: {
        title: 'Havenly Handbook',
        items: [
          {
            type: 'docSidebar',
            sidebarId: 'docs',
            position: 'left',
            label: 'Docs',
          },
          {
            type: 'docSidebar',
            sidebarId: 'littleHaven',
            docsPluginId: 'little-haven',
            position: 'left',
            label: 'Little Haven Modpack',
          },
          {
            href: 'https://github.com/poos241/Discord-Testing-Bot-Grounds-V1',
            label: 'GitHub',
            position: 'right',
          },
        ],
      },
      colorMode: {
        defaultMode: 'dark',
        respectPrefersColorScheme: false,
      },
    }),
  themes: ['@easyops-cn/docusaurus-search-local'],
};

module.exports = config;
