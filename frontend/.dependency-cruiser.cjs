const path = require('node:path')

module.exports = {
  forbidden: [
    {
      name: 'no-circular',
      severity: 'error',
      from: { path: '^src' },
      to: { circular: true },
    },
    {
      name: 'no-unresolved',
      severity: 'error',
      from: { path: '^src' },
      to: { couldNotResolve: true },
    },
    {
      name: 'ui-does-not-import-app-code',
      severity: 'error',
      from: { path: '^src/components/ui' },
      to: { path: '^src/(composables|features|layouts|pages|services|stores)' },
    },
    {
      name: 'composables-do-not-depend-on-pages-or-features',
      severity: 'error',
      from: { path: '^src/composables/' },
      to: { path: '^src/(features|layouts|pages)/' },
    },
    {
      name: 'features-stay-on-their-own-page',
      severity: 'error',
      from: { path: '^src/features/([^/]+)' },
      to: { path: '^src/features/(?!$1(?:/|$))' },
    },
    {
      name: 'services-do-not-depend-on-ui-or-stores',
      severity: 'error',
      from: { path: '^src/services/' },
      to: { path: '^src/(components|composables|features|layouts|pages|stores)/' },
    },
    {
      name: 'stores-do-not-depend-on-ui',
      severity: 'error',
      from: { path: '^src/stores/' },
      to: { path: '^src/(components|composables|features|layouts|pages)/' },
    },
  ],
  options: {
    webpackConfig: {
      fileName: path.resolve(__dirname, 'dependency-cruiser.resolve.cjs'),
    },
    doNotFollow: { path: '^node_modules' },
    enhancedResolveOptions: {
      extensions: ['.js', '.vue', '.json', '.svg'],
    },
  },
}
