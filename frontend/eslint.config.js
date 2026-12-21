import eslint from '@eslint/js'
import vue from 'eslint-plugin-vue'
import globals from 'globals'

const handlerPrefix = 'VAttribute[directive=true][key.name.name="on"] > VExpressionContainer > '

export default [
  { ignores: ['dist/**', 'node_modules/**'] },
  eslint.configs.recommended,
  ...vue.configs['flat/recommended'],
  {
    files: ['src/**/*.{js,vue}'],
    rules: {
      camelcase: ['error', { properties: 'never' }],
      'no-restricted-syntax': [
        'error',
        {
          selector: 'FunctionDeclaration[id.name=/^[A-Z]/]',
          message: 'Name functions in camelCase.',
        },
        {
          selector: 'VariableDeclarator[id.type="Identifier"][id.name=/^[A-Z]/][id.name!=/^[A-Z][A-Z0-9]*(_[A-Z0-9]+)*$/]',
          message: 'Use camelCase for variables or UPPER_SNAKE_CASE for constants.',
        },
        {
          selector: ':matches(Program, ExportNamedDeclaration) > VariableDeclaration[kind="const"] > VariableDeclarator[init.type="Literal"][id.name!=/^[A-Z][A-Z0-9]*(_[A-Z0-9]+)*$/]',
          message: 'Use UPPER_SNAKE_CASE for module constants.',
        },
        {
          selector: 'VariableDeclarator[init.callee.name="defineStore"][id.name!=/^use[A-Z][a-zA-Z0-9]*Store$/]',
          message: 'Name Pinia stores use…Store, e.g. useCameraStore.',
        },
      ],
      'vue/no-restricted-syntax': ['error', {
        selector: handlerPrefix + 'Identifier[name!=/^handle[A-Z]/], ' +
          handlerPrefix + 'VOnExpression > ExpressionStatement > CallExpression[callee.type="Identifier"][callee.name!=/^handle[A-Z]/][callee.name!="emit"][callee.name!="$emit"]',
        message: 'Start local event handlers with handle, e.g. handleRefresh.',
      }],
    },
  },
  {
    files: ['**/*.cjs'],
    languageOptions: {
      sourceType: 'commonjs',
      globals: globals.node,
    },
  },
  {
    files: ['**/*.{js,mjs,vue}'],
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: { ...globals.browser, ...globals.node },
    },
    rules: {
      'no-console': 'off',
      'vue/attributes-order': 'off',
      'vue/first-attribute-linebreak': 'off',
      'vue/html-closing-bracket-newline': 'off',
      'vue/html-indent': 'off',
      'vue/html-self-closing': 'off',
      'vue/max-attributes-per-line': 'off',
      'vue/multiline-html-element-content-newline': 'off',
      'vue/require-default-prop': 'off',
      'vue/singleline-html-element-content-newline': 'off',
    },
  },
]
