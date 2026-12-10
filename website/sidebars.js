/** @type {import('@docusaurus/plugin-content-docs').SidebarsConfig} */
const sidebars = {
  docs: [
    'intro',
    {
      type: 'category',
      label: 'Fundamentals',
      items: ['two-bots', 'project-map', 'boot-sequence', 'cogs', 'commands', 'views-buttons', 'permissions', 'config-helpers'],
    },
    {
      type: 'category',
      label: 'Data',
      items: ['postgres', 'data-layer', 'adding-a-table'],
    },
    {
      type: 'category',
      label: 'Systems',
      items: ['level-system', 'eat-it-or-yeet-it', 'adding-a-food-source', 'watch-list', 'logger', 'bot-settings', 'building-mode-batch'],
    },
    {
      type: 'category',
      label: 'Guides',
      items: ['recipes', 'testing', 'checklist'],
    },
    {
      type: 'category',
      label: 'Little Haven Modpack',
      items: [
        'little-haven/index',
        'little-haven/biomes-world',
        'little-haven/building-decoration',
        'little-haven/furniture-home',
        'little-haven/pets-companions',
        'little-haven/farming-cooking',
        'little-haven/jobs-trading-travel',
        'little-haven/quality-of-life',
        'little-haven/performance',
        'little-haven/libraries',
        'little-haven/havenly-nexus',
        'little-haven/mod-index',
      ],
    },
  ],
};

module.exports = sidebars;
