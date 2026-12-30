import { readdirSync, readFileSync } from 'node:fs'
import { cruise, format } from 'dependency-cruiser'
import postcss from 'postcss'
import selectorParser from 'postcss-selector-parser'
import { parse } from 'vue/compiler-sfc'
import rules from '../.dependency-cruiser.cjs'
import resolver from '../dependency-cruiser.resolve.cjs'

const errors = []
const folders = ['components', 'composables', 'features', 'layouts', 'pages', 'services', 'stores', 'styles', 'assets']
const { output } = await cruise(['src'], {
  ...rules.options,
  ruleSet: { forbidden: rules.forbidden },
  validate: true,
}, resolver.resolve)
const report = await format(output, { outputType: 'err' })
console.log(report.output)
if (report.exitCode) process.exitCode = 1
const importers = new Map(output.modules.map(m => [m.source, m.dependents]))

// Check authored CSS selectors, leaving Tailwind utilities in templates alone.
for (const file of importers.keys()) {
  if (!file.startsWith('src/') || !/\.(css|vue)$/.test(file)) continue
  const source = readFileSync(file, 'utf8')
  const styles = file.endsWith('.vue') ? parse(source, { filename: file }).descriptor.styles : [{ content: source }]
  for (const { content } of styles) {
    const css = postcss.parse(content, { from: file })
    css.walkRules(rule => {
      selectorParser().astSync(rule.selector).walkClasses(({ value }) => {
        if (!/^[a-z][a-z0-9]*(-[a-z0-9]+)*$/.test(value)) errors.push(file + ': expected kebab-case for .' + value)
      })
    })
    if (file === 'src/styles/tokens.css') {
      css.walkDecls(/^--/, ({ prop }) => {
        if (!/^--hk-[a-z][a-z0-9]*(-[a-z0-9]+)*$/.test(prop)) errors.push(file + ': expected --hk- prefix and kebab-case for ' + prop)
      })
    }
  }
}

function entries(directory) {
  return readdirSync(directory, { withFileTypes: true })
}

for (const entry of entries('src')) {
  if (entry.isDirectory() && !folders.includes(entry.name)) errors.push('Unexpected directory: src/' + entry.name)
}

const pages = new Set()
for (const entry of entries('src/pages')) {
  const page = /^([A-Z][A-Za-z0-9]*)Page\.vue$/.exec(entry.name)
  if (!entry.isFile() || !page) errors.push('Page must be *Page.vue: ' + entry.name)
  else if (!importers.get('src/pages/' + entry.name)?.includes('src/router.js')) {
    errors.push('Page missing from router.js: ' + entry.name)
  } else pages.add(page[1].toLowerCase())
}

for (const page of entries('src/features')) {
  if (!page.isDirectory() || !pages.has(page.name)) errors.push('Unknown feature page: ' + page.name)
  if (!page.isDirectory()) continue
  for (const feature of entries('src/features/' + page.name)) {
    if (!feature.isDirectory() || !/^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/.test(feature.name)) {
      errors.push('Expected a snake_case feature directory: src/features/' + page.name + '/' + feature.name)
    }
  }
}

for (const store of entries('src/stores')) {
  if (!store.isFile() || !/^[a-z][A-Za-z0-9]*Store\.js$/.test(store.name)) errors.push('Store must be *Store.js: ' + store.name)
}

const ui = 'src/components/ui/'
const files = readdirSync(ui).filter(name => name.endsWith('.vue'))
const remaining = new Set(files.map(name => ui + name))
// ponytail: the inventory uses four quoted fields before the note. Use a CSV parser if notes span lines.
const rows = readFileSync('ui-components.csv', 'utf8').trim().split(/\r?\n/)
for (const [i, row] of rows.entries()) {
  if (!i) continue
  const fields = /^"([^"]+)","[^"]*","([^"]+)","([^"]*)",/.exec(row)
  if (!fields || fields[2] !== ui + fields[1] + '.vue' || !remaining.delete(fields[2])) {
    errors.push('Invalid or duplicate component in ui-components.csv at line ' + (i + 1))
    continue
  }
  const actual = importers.get(fields[2])?.toSorted().join(' | ')
  if (fields[3].split(' | ').sort().join(' | ') !== actual) {
    errors.push(fields[1] + ': update direct imports in ui-components.csv to "' + actual + '"')
  }
}
for (const file of remaining) errors.push('Missing entry in ui-components.csv: ' + file)

if (errors.length) {
  console.error(errors.map(error => 'FS rule: ' + error).join('\n'))
  process.exitCode = 1
} else {
  console.log('FS rules passed for ' + pages.size + ' pages and ' + files.length + ' UI components.')
}
